"""The morning briefs the service sends (`A3-morning-brief` AC-5 to AC-9, AC-19 to AC-24,
AC-28, AC-29), on the scripted fake model, the fake `backtester` and the real store."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fakes import FakeBacktester, Gate, ScriptedModel

from assistant.adapters.calendar import ForexFactory
from assistant.adapters.store import Store
from assistant.app.briefs import run_briefs
from assistant.app.chat import ChatService
from assistant.app.ports import ModelFailed, TextDelta, TurnEnd, Usage
from assistant.domain.chats import Message
from assistant.domain.traders import EVAL_TRADER, TEST_TRADERS, ModelChoice, Profile
from assistant.domain.usage import parse_models
from assistant.entrypoints.api import create_app

PROJECT = Path(__file__).resolve().parent.parent
MODELS = parse_models(json.loads((PROJECT / "config" / "prices.json").read_text()))
EARLIER = datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
TUESDAY = datetime(2026, 3, 10, 8, 0, tzinfo=UTC)  # the default brief time, in UTC
ADDED = datetime(2026, 3, 9, 12, 0, tzinfo=UTC)  # after Monday's brief, so none is owed before
DEFAULT = "claude-sonnet-5-6"
USAGE = Usage(1000, 200, 0, 0, None, True)
_ids = itertools.count(1)


def new_id() -> str:
    return f"id{next(_ids)}"


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "assistant.sqlite3"


@pytest.fixture
def store(path: Path) -> Store:
    store = Store.open(path)
    store.add_trader("ann", "hash", ADDED)
    return store


def answer(text: str, gate: Gate | None = None) -> list:
    end = TurnEnd("end_turn", "req_a", [{"type": "text", "text": text}])
    return [*([gate] if gate else []), TextDelta(text), USAGE, end]


class Clock:
    def __init__(self, now: datetime = TUESDAY) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def service(
    store: Store, *scripts: list, clock: Clock | None = None
) -> tuple[ChatService, ScriptedModel]:
    model = ScriptedModel(*scripts)
    clock = clock or Clock()
    chats = ChatService(
        store, model, "Instructions", MODELS, clock, new_id, budget_default=Decimal(200)
    )
    return chats, model


async def settle(chats: ChatService) -> None:
    async with asyncio.timeout(20):
        while chats._tasks:
            await asyncio.gather(*list(chats._tasks.values()), return_exceptions=True)


async def a_round(chats: ChatService, now: datetime) -> int:
    """One round of the brief task."""
    added = await run_briefs(chats.store, FakeBacktester(), now)
    chats.review_due()
    return added


def brief(chats: ChatService, now: datetime = TUESDAY) -> int:
    async def run() -> int:
        added = await a_round(chats, now)
        await settle(chats)
        return added

    return asyncio.run(run())


def chats_of(store: Store, trader: str = "ann") -> dict[str, list[Message]]:
    """By title."""
    return {c.title: store.messages(trader, c.id) for c in store.chats(trader)}


def briefs_of(store: Store, trader: str = "ann") -> list[Message]:
    return chats_of(store, trader).get("Morning brief", [])


def text_of(message: Message) -> str:
    return "".join(p["text"] for p in message.parts if p["type"] == "text")


def bundle_of(turn: dict[str, Any]) -> dict[str, Any]:
    assert turn["role"] == "user"
    [text] = [b["text"] for b in turn["content"] if b.get("type") == "text"]
    assert text.startswith("<brief>")
    return json.loads(text.removeprefix("<brief>").removesuffix("</brief>"))


@pytest.mark.parametrize(("day", "sent"), [(13, 1), (14, 0), (15, 0), (16, 1)])
def test_mb_ac5_a_brief_is_sent_from_monday_to_friday(store: Store, day: int, sent: int) -> None:
    chats, _ = service(store, answer("Good morning."))
    assert brief(chats, TUESDAY.replace(day=day)) == sent
    assert len(briefs_of(store)) == sent


def test_mb_ac6_a_date_gets_one_brief(store: Store) -> None:
    chats, model = service(store, answer("Good morning."))
    brief(chats)
    assert brief(chats, TUESDAY + timedelta(hours=1)) == 0
    assert store.add_brief("ann", TUESDAY.date(), TUESDAY, {}) is None
    assert (len(briefs_of(store)), len(model.requests)) == (1, 1)


def test_mb_ac7_a_start_within_three_hours_sends_the_brief(store: Store, path: Path) -> None:
    model = ScriptedModel(answer("Good morning."))
    offline = httpx.MockTransport(lambda _: httpx.Response(503))
    app = create_app(
        db_path=path,
        web_dist=path.parent / "dist",
        model=model,
        backtester=FakeBacktester(),
        make_calendar=lambda _: ForexFactory(transport=offline),
        now=lambda: TUESDAY + timedelta(hours=3),
        chat_base_url="http://testserver",
    )

    async def run() -> None:
        async with app.router.lifespan_context(app), asyncio.timeout(1):
            while not model.requests or app.state.chats._tasks:
                await asyncio.sleep(0.001)

    asyncio.run(run())

    [message] = briefs_of(store)
    assert text_of(message) == "Good morning."


def test_mb_ac8_a_later_start_logs_the_skip_once(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    chats, model = service(store)
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()
    late = TUESDAY + timedelta(hours=3, minutes=1)

    brief(chats, late)
    brief(chats, late + timedelta(minutes=1))

    skips = [r.getMessage() for r in caplog.records if "outcome=skipped" in r.getMessage()]
    assert skips == ["brief trader=ann date=2026-03-10 events=- runs=- outcome=skipped"]
    assert (model.requests, chats_of(store)) == ([], {})


def test_mb_ac8_a_start_days_later_logs_each_missed_date_once(
    path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    friday = TUESDAY - timedelta(days=4)
    store = Store.open(path)
    store.add_trader("ann", "hash", friday - timedelta(hours=1))
    chats, model = service(store, answer("Friday."), answer("Tuesday."))
    brief(chats, friday)
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()
    # Down from Friday until Wednesday 07:00: Monday 9th and Tuesday 10th are past 3 h
    wednesday = TUESDAY + timedelta(days=1, hours=-1)

    assert brief(chats, wednesday) == 0
    assert brief(chats, wednesday + timedelta(minutes=1)) == 0

    skips = [r.getMessage() for r in caplog.records if "outcome=skipped" in r.getMessage()]
    assert skips == [
        f"brief trader=ann date=2026-03-{day} events=- runs=- outcome=skipped"
        for day in ("09", "10")
    ]
    assert store.briefs_done("ann") == {date(2026, 3, d) for d in (6, 9, 10)}
    assert brief(chats, wednesday + timedelta(hours=1)) == 1  # Wednesday's own brief
    assert len(model.requests) == 2


def test_mb_ac8_with_no_brief_yet_a_date_missed_while_down_is_logged(
    path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # Added Friday 6th at 12:00, after that date's brief; down from Monday 07:00 to Tuesday 07:00:
    # Monday 9th is past 3 h; Friday 6th came before the trader, Tuesday's time has not come yet
    store = Store.open(path)
    store.add_trader("ann", "hash", datetime(2026, 3, 6, 12, 0, tzinfo=UTC))
    chats, model = service(store)
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    assert brief(chats, TUESDAY - timedelta(hours=1)) == 0

    skips = [r.getMessage() for r in caplog.records if "outcome=skipped" in r.getMessage()]
    assert skips == ["brief trader=ann date=2026-03-09 events=- runs=- outcome=skipped"]
    assert store.briefs_done("ann") == {date(2026, 3, 9)}
    assert model.requests == []


def test_mb_ac9_a_brief_time_already_passed_brings_no_brief(store: Store) -> None:
    chats, model = service(store)
    nine = TUESDAY.replace(hour=9)
    store.set_profile("ann", Profile("en", "soft", "short", "UTC", None, "08:30"), nine)
    assert brief(chats, nine) == 0
    assert model.requests == []


def test_mb_ac19_one_turn_in_the_morning_brief_chat_holds_the_bundle(store: Store) -> None:
    chats, model = service(store, answer("Tuesday."), answer("Wednesday."))
    brief(chats)
    brief(chats, TUESDAY + timedelta(days=1))

    [(title, [first, second])] = chats_of(store).items()
    assert title == "Morning brief"
    assert (first.role, first.status, text_of(first)) == ("assistant", "complete", "Tuesday.")
    part = first.parts[0]
    assert (part["type"], part["kind"]) == ("review", "brief")
    assert bundle_of(model.requests[0].messages[-1]) == part["bundle"]
    assert part["bundle"]["date"] == "2026-03-10"
    assert second.parts[0]["bundle"]["runs"]["since"] == "2026-03-10T08:00:00Z"


def test_mb_ac19_the_chat_is_titled_in_the_profiles_language(store: Store) -> None:
    store.set_profile("ann", Profile("ru", "soft", "short", "UTC", None), EARLIER)
    chats, _ = service(store, answer("Доброе утро."))
    brief(chats)
    assert list(chats_of(store)) == ["Утренний брифинг"]


def test_mb_ac20_a_failed_turn_leaves_a_notice_with_the_facts(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    chats, _ = service(store, [ModelFailed("unavailable", None)])
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    brief(chats)

    reply, notice = briefs_of(store)
    assert (reply.status, notice.role) == ("failed", "notice")
    # No fetch was stored, the fake lists no run, the first brief reads the last 24 h
    assert text_of(notice) == (
        "The morning brief for 2026-03-10 could not be written. Here are its facts.\n"
        "The calendar does not cover the next 24 hours. Last successful fetch: none; its range "
        "ends: none.\n"
        "No high- or medium-impact event is stored for the next 24 hours.\n"
        "The platform's live and signal runs on our demo account (not your accounts or trades) "
        "since 2026-03-09 08:00 (UTC+00:00):\n"
        "No run is running or has ended since then."
    )
    logged = [r.getMessage() for r in caplog.records if r.getMessage().startswith("brief ")]
    assert logged == [
        f"brief trader=ann date=2026-03-10 events=0 runs=0 outcome={outcome}"
        for outcome in ("model message", "fallback notice")
    ]


def test_mb_ac21_a_brief_waits_for_the_reply_running_in_its_chat(store: Store) -> None:
    gate = Gate()
    chats, model = service(store, answer("First."), answer("Busy.", gate), answer("Second."))
    brief(chats)
    [chat] = store.chats("ann")

    async def run() -> None:
        sent = chats.send("ann", chat.id, "Why?", TUESDAY)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        await a_round(chats, TUESDAY + timedelta(days=1))
        assert len(model.requests) == 2  # none while the reply runs
        gate.opened.set()
        await settle(chats)

    asyncio.run(run())

    assert [text_of(m) for m in briefs_of(store)] == ["First.", "Why?", "Busy.", "Second."]


@pytest.mark.parametrize(("hours", "notices"), [(1, 1), (4, 0)])
def test_mb_ac22_a_brief_not_sent_at_a_stop_is_sent_once_unless_late(
    store: Store, hours: int, notices: int
) -> None:
    chats, _ = service(store)
    asyncio.run(run_briefs(store, FakeBacktester(), TUESDAY))  # stopped before the send
    after = Clock(TUESDAY + timedelta(hours=hours))
    again, model = service(store, answer("Good morning."), clock=after)

    again.recover()
    brief(again, after.now)
    brief(again, after.now)

    assert len(briefs_of(store)) == len(model.requests) == notices
    assert store.briefs_done("ann") == {TUESDAY.date()}
    assert (store.last_brief_send("ann") is None) == (notices == 0)


@pytest.mark.parametrize(("hours", "notices"), [(1, 1), (4, 0)])
def test_mb_ac22_a_reply_cut_by_a_stop_leaves_one_notice_unless_late(
    store: Store, monkeypatch: pytest.MonkeyPatch, hours: int, notices: int
) -> None:
    chats, _ = service(store)
    monkeypatch.setattr(chats, "start", lambda *_: None)  # killed before the reply was written
    brief(chats)
    again, _ = service(store, clock=Clock(TUESDAY + timedelta(hours=hours)))

    again.recover()
    again.recover()

    assert [m.role for m in briefs_of(store)] == ["assistant", *["notice"] * notices]


@pytest.mark.parametrize("cut", [False, True])
def test_mb_ac22_lateness_at_a_restart_counts_from_the_brief_time_not_the_add_time(
    store: Store, monkeypatch: pytest.MonkeyPatch, cut: bool
) -> None:
    # Brief 08:00, added 10:30 (2 h 30 late), restart 12:00: 4 h after the brief time, though
    # only 1 h 30 after the add, so skipped with no fallback notice (AC-8 wins)
    added = Clock(TUESDAY + timedelta(hours=2, minutes=30))
    chats, _ = service(store, clock=added)
    if cut:
        monkeypatch.setattr(chats, "start", lambda *_: None)  # killed before the reply was written
        brief(chats, added.now)
    else:
        asyncio.run(run_briefs(store, FakeBacktester(), added.now))  # stopped before the send
    restart = Clock(TUESDAY + timedelta(hours=4))
    again, model = service(store, answer("Good morning."), clock=restart)

    again.recover()
    brief(again, restart.now)

    assert [m.role for m in briefs_of(store)] == (["assistant"] if cut else [])
    assert model.requests == []
    assert store.last_brief_send("ann") is None


def test_mb_ac23_a_brief_runs_on_the_default_model_under_purpose_brief(store: Store) -> None:
    store.set_model_choice("ann", ModelChoice("claude-opus-5-6", "max"), EARLIER)
    store.set_budget("ann", Decimal("0"), EARLIER)
    chats, model = service(store, answer("Good morning."))

    brief(chats)

    [request] = model.requests
    assert (request.model, request.effort, request.purpose) == (DEFAULT, "medium", "brief")
    [entry] = store.usage(TUESDAY - timedelta(1), TUESDAY + timedelta(1))
    assert (entry.trader_id, entry.purpose) == ("ann", "brief")


def test_mb_ac24_the_brief_reaches_an_open_app_and_tops_the_list(store: Store) -> None:
    store.add_chat("ann", "older", "Older", TUESDAY - timedelta(hours=1))
    chats, _ = service(store, answer("Good morning."))

    async def run() -> list[dict[str, Any]]:
        with chats.trader_events("ann") as events:
            await a_round(chats, TUESDAY)
            await settle(chats)
            found: list[dict[str, Any]] = []
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(0.01):
                    async for event in events:
                        found.append(event)
            return found

    events = asyncio.run(run())

    top = store.chats("ann")[0]
    assert (top.title, top.unread) == ("Morning brief", True)
    assert {"chat", "message"} <= {e["type"] for e in events}
    assert [m.role for m in briefs_of(store)] == ["assistant"]


def test_mb_ac28_each_trader_gets_their_own_brief_and_the_eval_one_none(store: Store) -> None:
    store.add_trader("bob", "hash", ADDED)
    store.add_trader(EVAL_TRADER, "hash", EARLIER)
    store.set_profile("bob", Profile("ru", "soft", "short", "UTC", None), EARLIER)
    chats, model = service(store, answer("One."), answer("Two."))

    assert brief(chats) == 2

    assert list(chats_of(store)) == ["Morning brief"]
    assert list(chats_of(store, "bob")) == ["Утренний брифинг"]
    assert chats_of(store, EVAL_TRADER) == {}
    assert len(model.requests) == 2


def test_mb_ac28_no_test_trader_gets_a_scheduled_brief(store: Store) -> None:
    # The evals' `eval-a`, `eval-b` and the isolation check's two traders (paid turns, 1.9)
    assert TEST_TRADERS == {"eval-a", "eval-b", "isolation-a", "isolation-b"}
    for trader in sorted(TEST_TRADERS):
        store.add_trader(trader, "hash", EARLIER)

    assert store.brief_traders() == ["ann"]


def test_mb_ac29_a_sent_date_survives_a_restart(store: Store, path: Path) -> None:
    chats, _ = service(store, answer("Good morning."))
    brief(chats)

    again, model = service(Store.open(path))

    assert brief(again, TUESDAY + timedelta(minutes=1)) == 0
    assert model.requests == []
