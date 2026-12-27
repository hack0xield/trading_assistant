"""The chat API and its streams (`A0-runtime` AC-9, AC-10, AC-12, AC-14, AC-20, AC-21, AC-47,
AC-48).

The app is driven as ASGI on one event loop, as under uvicorn: a reply's task outlives its
request, and a stream can be read while it is open (`TestClient` waits for a response's end).
"""

from __future__ import annotations

import asyncio
import itertools
import json
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fakes import FakeBacktester, Gate, ScriptedModel

from assistant.adapters.calendar import ForexFactory
from assistant.adapters.store import Store
from assistant.app.ports import ModelFailed, TextDelta, ToolUse, TurnEnd, Usage
from assistant.app.traders import add_trader, set_password
from assistant.domain.passwords import Scrypt
from assistant.entrypoints.api import create_app

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)
ORIGIN = "https://chat.example"
PASSWORDS = Scrypt(n=16, p=1)
SALT = b"salt-of-16-bytes"
PASSWORD = "correct-horse-9"
WAIT = 2.0  # seconds a test waits for what must happen


def answer(*deltas: str, gate: Gate | None = None) -> list:
    """One model call: the first delta, the gate, the rest."""
    text = "".join(deltas)
    steps: list[Any] = [TextDelta(d) for d in deltas]
    if gate is not None:
        steps.insert(1, gate)
    return [*steps, TurnEnd("end_turn", "req", [{"type": "text", "text": text}])]


class Stream:
    """One open SSE response."""

    def __init__(self, app: Any, path: str, cookie: str) -> None:
        self.status: int | None = None
        self.headers: dict[str, str] = {}
        self._chunks: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._buffer = b""
        self._gone = asyncio.Event()
        self._started = asyncio.Event()
        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "https",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"chat.example"), (b"cookie", cookie.encode())],
            "server": ("chat.example", 443),
            "client": ("127.0.0.1", 1),
        }
        self.task = asyncio.create_task(app(scope, self._receive, self._send))

    async def _receive(self) -> dict:
        await self._gone.wait()
        return {"type": "http.disconnect"}

    async def _send(self, message: dict) -> None:
        if message["type"] == "http.response.start":
            self.status = message["status"]
            self.headers = {k.decode(): v.decode() for k, v in message["headers"]}
            self._started.set()
            return
        if message.get("body"):
            self._chunks.put_nowait(message["body"])
        if not message.get("more_body"):
            self._chunks.put_nowait(None)

    async def opened(self) -> Stream:
        await asyncio.wait_for(self._started.wait(), WAIT)
        return self

    async def next_frame(self) -> tuple[str, str] | None:
        """`(event, data)`; None when the stream has ended."""
        while b"\n\n" not in self._buffer:
            chunk = await asyncio.wait_for(self._chunks.get(), WAIT)
            if chunk is None:
                return None
            self._buffer += chunk
        frame, self._buffer = self._buffer.split(b"\n\n", 1)
        fields = dict(line.split(": ", 1) for line in frame.decode().split("\n"))
        return fields.get("event", "message"), fields["data"]

    async def next_data(self) -> dict:
        """The next event that is no ping."""
        while (frame := await self.next_frame()) is not None:
            if frame[0] != "ping":
                return json.loads(frame[1])
        raise AssertionError("the stream ended")

    async def rest(self) -> list[dict]:
        """Every event up to the stream's end."""
        events = []
        while (frame := await self.next_frame()) is not None:
            if frame[0] != "ping":
                events.append(json.loads(frame[1]))
        return events

    async def silent(self, seconds: float = 0.05) -> bool:
        try:
            async with asyncio.timeout(seconds):
                await self.next_data()
        except TimeoutError:
            return True
        return False

    async def disconnect(self) -> None:
        self._gone.set()
        await asyncio.wait_for(self.task, WAIT)


class Browser:
    def __init__(self, service: Service, client: httpx.AsyncClient) -> None:
        self.service = service
        self.client = client

    async def get(self, path: str) -> httpx.Response:
        return await self.client.get(path)

    async def post(self, path: str, body: Any = None) -> httpx.Response:
        return await self.client.post(path, json=body)

    async def stream(self, path: str) -> Stream:
        cookie = f"session={self.client.cookies['session']}"
        stream = await Stream(self.service.app, path, cookie).opened()
        self.service.streams.append(stream)
        return stream

    async def new_chat(self, text: str) -> str:
        """Sends a first message and waits for its reply to end."""
        sent = (await self.post("/api/chats", {"text": text})).json()
        await self.service.app.state.chats.wait(sent["reply_id"])
        return sent["chat"]["id"]


class Service:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.clients: list[httpx.AsyncClient] = []
        self.streams: list[Stream] = []

    def browser(self) -> Browser:
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(self.app), base_url=ORIGIN, headers={"Origin": ORIGIN}
        )
        self.clients.append(client)
        return Browser(self, client)

    async def log_in(self, trader_id: str) -> Browser:
        browser = self.browser()
        body = {"trader_id": trader_id, "password": PASSWORD}
        assert (await browser.post("/api/login", body)).status_code == 204
        return browser


def running(
    db: Path, model: ScriptedModel, scenario: Callable[[Service], Awaitable[None]], **settings: Any
) -> None:
    """Runs `scenario` on a started service over `db` with the traders `anna` and `boris`."""
    store = Store.open(db)
    for trader_id in ["anna", "boris"]:
        add_trader(store, PASSWORDS, trader_id, PASSWORD, SALT, NOW)
    ticks = itertools.count()
    ids = itertools.count(1)
    app = create_app(
        db_path=db,
        web_dist=db.parent / "no-dist",
        chat_base_url=ORIGIN,
        passwords=PASSWORDS,
        model=model,
        now=lambda: NOW + timedelta(seconds=next(ticks)),
        new_id=lambda: f"id{next(ids)}",
        notice_every=0.01,
        make_calendar=lambda _: ForexFactory(  # the daily fetch never reaches the network
            transport=httpx.MockTransport(lambda _: httpx.Response(503))
        ),
        **settings,
    )

    @asynccontextmanager
    async def started():
        async with app.router.lifespan_context(app):
            service = Service(app)
            try:
                yield service
            finally:
                for stream in service.streams:
                    await stream.disconnect()
                for client in service.clients:
                    await client.aclose()

    async def main() -> None:
        async with started() as service:
            await scenario(service)

    asyncio.run(main())


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "assistant.sqlite3"


def test_rt_ac9_the_first_message_opens_a_chat_titled_by_its_first_60_characters(db: Path) -> None:
    text = "a" * 60 + "bcd"

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")

        response = await anna.post("/api/chats", {"text": text})

        assert response.status_code == 201
        sent = response.json()
        chat_id = sent["chat"]["id"]
        assert sent["chat"]["title"] == "a" * 60
        assert sent["chat"]["writing"] is True
        assert sent["chat"]["unread"] is False
        assert sent["message"]["role"] == "user"
        assert sent["message"]["chat_id"] == chat_id
        assert sent["message"]["parts"] == [{"type": "text", "text": text}]
        assert sent["message"]["status"] == "complete"
        assert sent["message"]["created_at"].endswith("Z")
        await service.app.state.chats.wait(sent["reply_id"])
        listed = (await anna.get("/api/chats")).json()
        assert [(c["id"], c["title"], c["writing"]) for c in listed] == [(chat_id, "a" * 60, False)]
        chat = (await anna.get(f"/api/chats/{chat_id}")).json()
        assert (chat["id"], chat["title"]) == (chat_id, "a" * 60)
        assert [m["role"] for m in chat["messages"]] == ["user", "assistant"]
        assert chat["messages"][1]["id"] == sent["reply_id"]
        assert chat["messages"][1]["status"] == "complete"
        assert chat["messages"][1]["parts"] == [{"type": "text", "text": "Hi"}]

    running(db, ScriptedModel(answer("Hi")), scenario)


def test_rt_ac10_the_list_is_the_traders_own_chats_most_recent_activity_first(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        boris = await service.log_in("boris")
        first = await anna.new_chat("first")
        second = await anna.new_chat("second")
        theirs = await boris.new_chat("theirs")
        assert [c["id"] for c in (await anna.get("/api/chats")).json()] == [second, first]

        sent = await anna.post(f"/api/chats/{first}/messages", {"text": "again"})
        assert sent.status_code == 202
        assert sent.json()["message"]["parts"] == [{"type": "text", "text": "again"}]
        await service.app.state.chats.wait(sent.json()["reply_id"])

        assert [c["id"] for c in (await anna.get("/api/chats")).json()] == [first, second]
        assert [c["id"] for c in (await boris.get("/api/chats")).json()] == [theirs]

    running(db, ScriptedModel(*[answer("ok")] * 4), scenario)


def test_rt_ac12_another_traders_chat_answers_as_a_missing_one(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        boris = await service.log_in("boris")
        sent = (await anna.post("/api/chats", {"text": "secret plan"})).json()
        chat, reply = sent["chat"]["id"], sent["reply_id"]
        await service.app.state.chats.wait(reply)
        own = await boris.new_chat("mine")

        def requests(chat: str, reply: str) -> list[tuple[str, str, Any]]:
            base = f"/api/chats/{chat}"
            return [
                ("GET", base, None),
                ("POST", f"{base}/messages", {"text": "hello"}),
                ("POST", f"{base}/replies/{reply}/stop", None),
                ("POST", f"{base}/replies/{reply}/retry", None),
                ("GET", f"{base}/replies/{reply}/stream", None),
            ]

        # Anna's chat, and her reply named under Boris's own chat
        tries = requests(chat, reply) + requests(own, reply)[2:]
        missing = requests("none", "none") + requests(own, "none")[2:]
        for (method, path, body), (_, no_path, _) in zip(tries, missing, strict=True):
            response = await boris.client.request(method, path, json=body)
            absent = await boris.client.request(method, no_path, json=body)
            assert (response.status_code, response.json()) == (404, {"code": "not_found"}), path
            assert (absent.status_code, absent.content) == (404, response.content), no_path

        messages = (await anna.get(f"/api/chats/{chat}")).json()["messages"]
        assert [m["status"] for m in messages] == ["complete", "complete"]

    running(db, ScriptedModel(answer("yes"), answer("ok")), scenario)


@pytest.mark.parametrize(
    "path",
    ["/api/chats", "/api/chats/x", "/api/chats/x/replies/y/stream", "/api/events"],
)
def test_the_chat_routes_need_a_session(db: Path, path: str) -> None:
    async def scenario(service: Service) -> None:
        response = await service.browser().get(path)

        assert (response.status_code, response.json()) == (401, {"code": "unauthorized"})

    running(db, ScriptedModel(), scenario)


def test_rt_ac14_the_reply_streams_as_it_is_written(db: Path) -> None:
    gate = Gate()

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        sent = (await anna.post("/api/chats", {"text": "hi"})).json()
        chat, reply = sent["chat"]["id"], sent["reply_id"]
        await gate.reached.wait()

        stream = await anna.stream(f"/api/chats/{chat}/replies/{reply}/stream")

        assert stream.status == 200
        assert stream.headers["content-type"].startswith("text/event-stream")
        assert stream.headers["cache-control"] == "no-cache"
        assert stream.headers["x-accel-buffering"] == "no"
        snapshot = await stream.next_data()
        assert snapshot["type"] == "snapshot"
        assert (snapshot["message"]["id"], snapshot["message"]["status"]) == (reply, "writing")
        assert snapshot["message"]["parts"] == [{"type": "text", "text": "Hel"}]
        gate.opened.set()
        assert await stream.rest() == [
            {"type": "text", "delta": "lo"},
            {"type": "end", "status": "complete"},
        ]

    running(db, ScriptedModel(answer("Hel", "lo", gate=gate)), scenario)


def test_rt_ac48_a_chat_opened_during_a_reply_shows_it_so_far_and_to_its_end(db: Path) -> None:
    gate = Gate()

    async def scenario(service: Service) -> None:
        first = await service.log_in("anna")
        sent = (await first.post("/api/chats", {"text": "hi"})).json()
        chat, reply = sent["chat"]["id"], sent["reply_id"]
        await gate.reached.wait()

        second = await service.log_in("anna")
        opened = (await second.get(f"/api/chats/{chat}")).json()
        assert opened["messages"][-1]["status"] == "writing"
        stream = await second.stream(f"/api/chats/{chat}/replies/{reply}/stream")
        snapshot = await stream.next_data()
        assert snapshot["message"]["parts"] == [{"type": "text", "text": "one "}]
        gate.opened.set()
        assert (await stream.rest())[-1] == {"type": "end", "status": "complete"}

        ended = await second.stream(f"/api/chats/{chat}/replies/{reply}/stream")
        snapshot = await ended.next_data()
        assert snapshot["message"]["parts"] == [{"type": "text", "text": "one two"}]
        assert await ended.rest() == [{"type": "end", "status": "complete"}]

    running(db, ScriptedModel(answer("one ", "two", gate=gate)), scenario)


def test_rt_ac20_a_reply_is_finished_and_stored_when_its_browser_goes_away(db: Path) -> None:
    gate = Gate()

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        sent = (await anna.post("/api/chats", {"text": "hi"})).json()
        chat, reply = sent["chat"]["id"], sent["reply_id"]
        stream = await anna.stream(f"/api/chats/{chat}/replies/{reply}/stream")
        await gate.reached.wait()

        await stream.disconnect()
        gate.opened.set()
        await service.app.state.chats.wait(reply)

        message = (await anna.get(f"/api/chats/{chat}")).json()["messages"][-1]
        assert message["status"] == "complete"
        assert message["parts"] == [{"type": "text", "text": "Hello"}]

    running(db, ScriptedModel(answer("Hel", "lo", gate=gate)), scenario)


@pytest.mark.parametrize(
    ("text", "code"),
    [("", "empty"), (" \n\t", "empty"), ("x" * 20_001, "too_long")],
    ids=["empty", "blank", "20001"],
)
def test_rt_ac21_an_empty_or_over_long_message_is_refused(db: Path, text: str, code: str) -> None:
    model = ScriptedModel(answer("ok"))

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        chat = await anna.new_chat("x" * 20_000)  # the longest that is taken

        for path in ["/api/chats", f"/api/chats/{chat}/messages"]:
            response = await anna.post(path, {"text": text})
            assert (response.status_code, response.json()) == (422, {"code": code})

        assert len((await anna.get("/api/chats")).json()) == 1
        assert len((await anna.get(f"/api/chats/{chat}")).json()["messages"]) == 2
        assert len(model.requests) == 1

    running(db, model, scenario)


def test_rt_ac47_a_chat_being_written_takes_no_message_or_retry(db: Path) -> None:
    gate = Gate()
    model = ScriptedModel(answer("Hel", "lo", gate=gate))

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        sent = (await anna.post("/api/chats", {"text": "hi"})).json()
        chat, reply = sent["chat"]["id"], sent["reply_id"]
        await gate.reached.wait()

        other_tab = await service.log_in("anna")
        for path, body in [("messages", {"text": "more"}), (f"replies/{reply}/retry", None)]:
            response = await other_tab.post(f"/api/chats/{chat}/{path}", body)
            assert (response.status_code, response.json()) == (409, {"code": "reply_in_progress"})

        assert len((await anna.get(f"/api/chats/{chat}")).json()["messages"]) == 2
        assert len(model.requests) == 1
        gate.opened.set()
        await service.app.state.chats.wait(reply)

    running(db, model, scenario)


def test_stop_keeps_the_partial_reply_and_retry_refuses_a_stopped_one(db: Path) -> None:
    gate = Gate()

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        sent = (await anna.post("/api/chats", {"text": "hi"})).json()
        chat, reply = sent["chat"]["id"], sent["reply_id"]
        await gate.reached.wait()
        stream = await anna.stream(f"/api/chats/{chat}/replies/{reply}/stream")

        response = await anna.post(f"/api/chats/{chat}/replies/{reply}/stop")

        assert response.status_code == 202
        assert (await stream.rest())[-1] == {"type": "end", "status": "stopped"}
        retry = await anna.post(f"/api/chats/{chat}/replies/{reply}/retry")
        assert (retry.status_code, retry.json()) == (409, {"code": "not_retryable"})

    running(db, ScriptedModel(answer("Hel", "lo", gate=gate)), scenario)


def test_retry_writes_a_new_reply_in_place_of_a_failed_one(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        sent = (await anna.post("/api/chats", {"text": "hi"})).json()
        chat, failed = sent["chat"]["id"], sent["reply_id"]
        await service.app.state.chats.wait(failed)

        response = await anna.post(f"/api/chats/{chat}/replies/{failed}/retry")

        assert response.status_code == 202
        new = response.json()["reply_id"]
        assert response.json() == {"reply_id": new} and new != failed
        await service.app.state.chats.wait(new)
        messages = (await anna.get(f"/api/chats/{chat}")).json()["messages"]
        assert [(m["id"], m["status"]) for m in messages[1:]] == [(new, "complete")]

    running(db, ScriptedModel([ModelFailed("unavailable", None)], answer("ok")), scenario)


def test_rl_ac9_a_send_or_retry_over_the_budget_is_answered_402_with_the_figures(db: Path) -> None:
    spent = [Usage(1, 1, 0, 0, Decimal("2.5"), True), ModelFailed("unavailable", None)]

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        sent = (await anna.post("/api/chats", {"text": "hi"})).json()
        chat, reply = sent["chat"]["id"], sent["reply_id"]
        await service.app.state.chats.wait(reply)
        figures = {
            "code": "budget_used_up",
            "spend_usd": "2.50",
            "budget_usd": "2.00",
            "resets_at": "2026-02-01T00:00:00.000Z",
        }

        for path, body in [
            ("/api/chats", {"text": "more"}),
            (f"/api/chats/{chat}/messages", {"text": "more"}),
        ]:
            response = await anna.post(path, body)
            assert (response.status_code, response.json()) == (402, figures)

        messages = (await anna.get(f"/api/chats/{chat}")).json()["messages"]
        assert [m["role"] for m in messages] == ["user", "assistant"]
        assert messages[1]["status"] == "budget"
        part = {k: v for k, v in figures.items() if k != "code"}
        assert messages[1]["parts"] == [{"type": "budget", **part}]

    running(db, ScriptedModel(spent), scenario, budget_default=Decimal(2))


def test_cr_ac19_a_reply_at_the_round_ceiling_reads_with_its_rounds(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("assistant.app.chat.MAX_ROUNDS", 2)
    use = {"type": "tool_use", "id": "tu", "name": "current_time", "input": {}}
    calls = [[ToolUse("tu", "current_time", {}), TurnEnd("tool_use", "req", [use])]] * 2

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        chat = await anna.new_chat("loop")

        messages = (await anna.get(f"/api/chats/{chat}")).json()["messages"]

        assert [(m["status"], m["rounds"]) for m in messages] == [
            ("complete", None),
            ("limit", 2),
        ]

    running(db, ScriptedModel(*calls), scenario)


def test_cr_ac19_the_reply_stream_ends_a_limit_reply_with_its_rounds(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("assistant.app.chat.MAX_ROUNDS", 2)
    gate = Gate()
    use = {"type": "tool_use", "id": "tu", "name": "current_time", "input": {}}
    call = [ToolUse("tu", "current_time", {}), TurnEnd("tool_use", "req", [use])]

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        sent = (await anna.post("/api/chats", {"text": "loop"})).json()
        chat, reply = sent["chat"]["id"], sent["reply_id"]
        await gate.reached.wait()

        live = await anna.stream(f"/api/chats/{chat}/replies/{reply}/stream")
        assert (await live.next_data())["message"]["rounds"] is None
        gate.opened.set()
        assert (await live.rest())[-1] == {"type": "end", "status": "limit", "rounds": 2}

        ended = await anna.stream(f"/api/chats/{chat}/replies/{reply}/stream")
        assert (await ended.next_data())["message"]["rounds"] == 2
        assert await ended.rest() == [{"type": "end", "status": "limit", "rounds": 2}]

    running(db, ScriptedModel([gate, *call], call), scenario)


def test_a_reply_fails_when_the_model_is_unavailable(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        chat = await anna.new_chat("hi")

        messages = (await anna.get(f"/api/chats/{chat}")).json()["messages"]

        assert messages[-1]["status"] == "failed"

    running(db, ScriptedModel([ModelFailed("unavailable", None)]), scenario)


def test_streams_ping_while_idle_and_end_when_the_session_does(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        events = await anna.stream("/api/events")
        assert events.headers["cache-control"] == "no-cache"
        assert events.headers["x-accel-buffering"] == "no"
        for _ in range(3):
            assert await events.next_frame() == ("ping", "{}")

        set_password(Store.open(db), PASSWORDS, "anna", "another-horse-9", SALT)

        assert await events.rest() == []

    running(db, ScriptedModel(), scenario, ping_every=0.01)


def test_streams_end_when_the_service_is_told_to_stop(db: Path) -> None:
    stopping = False

    async def scenario(service: Service) -> None:
        nonlocal stopping
        anna = await service.log_in("anna")
        events = await anna.stream("/api/events")
        assert await events.next_frame() == ("ping", "{}")

        stopping = True

        assert await events.rest() == []

    running(db, ScriptedModel(), scenario, ping_every=0.01, exiting=lambda: stopping)


def test_a_reply_left_writing_by_a_restart_is_interrupted_at_start(db: Path) -> None:
    gate = Gate()

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        sent = (await anna.post("/api/chats", {"text": "hi"})).json()
        await gate.reached.wait()

        # A second service over the same store, as after a kill
        restarted = Service(
            create_app(
                db_path=db,
                chat_base_url=ORIGIN,
                passwords=PASSWORDS,
                now=lambda: NOW,
                model=ScriptedModel(),
            )
        )
        again = await restarted.log_in("anna")
        messages = (await again.get(f"/api/chats/{sent['chat']['id']}")).json()["messages"]
        assert messages[-1]["status"] == "interrupted"
        await restarted.clients[0].aclose()

    running(db, ScriptedModel(answer("Hel", "lo", gate=gate)), scenario)


JOBS = ("20261227T120000-abcd", "20261227T120000-ef01")


def marking(tool_id: str, *job_ids: str) -> list:
    args = {"job_ids": list(job_ids), "note": "compare them"}
    block = {"type": "tool_use", "id": tool_id, "name": "wait_for_jobs", "input": args}
    return [ToolUse(tool_id, "wait_for_jobs", args), TurnEnd("tool_use", "req_m", [block])]


def waiting_jobs() -> FakeBacktester:
    return FakeBacktester(
        jobs={j: {"job_id": j, "status": "queued", "requester": "anna"} for j in JOBS}
    )


def test_aa_ac26_the_chat_gives_each_mark_with_its_job_count_and_events_announce_it(
    db: Path,
) -> None:
    gate = Gate()
    model = ScriptedModel([gate, *marking("tu_1", *JOBS)], answer("I wait."))

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        events = await anna.stream("/api/events")
        sent = (await anna.post("/api/chats", {"text": "Search"})).json()
        chat_id, reply_id = sent["chat"]["id"], sent["reply_id"]
        gate.opened.set()
        await service.app.state.chats.wait(reply_id)
        while (event := await events.next_data())["type"] != "mark":
            pass

        chat = (await anna.get(f"/api/chats/{chat_id}")).json()
        [mark] = chat["marks"]
        assert mark == {"id": mark["id"], "reply_id": reply_id, "jobs": 2, "state": "waiting"}
        assert event == {"type": "mark", "chat_id": chat_id, "mark": mark}

    running(db, model, scenario, backtester=waiting_jobs())


def test_aa_ac27_aa_ac28_stop_waiting_cancels_that_mark_and_no_other_and_no_job(
    db: Path,
) -> None:
    fake = waiting_jobs()
    model = ScriptedModel(marking("tu_1", JOBS[0]), marking("tu_2", JOBS[1]), answer("I wait."))

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        boris = await service.log_in("boris")
        chat_id = await anna.new_chat("Search")
        first, second = (await anna.get(f"/api/chats/{chat_id}")).json()["marks"]
        path = f"/api/chats/{chat_id}/marks/{first['id']}/stop"

        refused = await boris.post(path)
        missing = await anna.post(f"/api/chats/{chat_id}/marks/none/stop")
        assert (refused.status_code, missing.status_code) == (404, 404)
        assert refused.json() == {"code": "not_found"}

        events = await anna.stream("/api/events")
        assert (await anna.post(path)).status_code == 202
        cancelled = {**first, "state": "cancelled"}
        assert await events.next_data() == {"type": "mark", "chat_id": chat_id, "mark": cancelled}
        assert (await anna.post(path)).status_code == 202  # no longer waits: nothing changes
        marks = (await anna.get(f"/api/chats/{chat_id}")).json()["marks"]
        assert marks == [cancelled, second]
        assert [name for name, _, _ in fake.calls if name not in ("job", "events")] == []

    running(db, model, scenario, backtester=fake)
