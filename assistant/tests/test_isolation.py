"""`asst isolation-check` against the service on a real port (`A0-runtime` AC-13, AC-42).

A broken service is the real one behind a wrapper that answers one route as the other test
trader, as a route with no trader filter would.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from fakes import ScriptedModel

from assistant.adapters.calendar import ForexFactory
from assistant.adapters.store import Store
from assistant.app import tools
from assistant.domain.discipline import Setting
from assistant.domain.passwords import Scrypt
from assistant.entrypoints.api import create_app
from assistant.entrypoints.cli import main
from assistant.entrypoints.isolation import CHAT_ROUTES, PROFILE_ROUTES

ORIGIN = "https://chat.example"  # https: the session cookie is Secure, the check speaks http
PASSWORDS = Scrypt(n=16, p=1)
TRADERS = ["isolation-a", "isolation-b"]
LEAKY_TOKEN = "leaky-"


class Service:
    def __init__(self, db: Path, leak: tuple[str, str] | None) -> None:
        self.db = db
        self.model = ScriptedModel()  # no script: any model call would raise
        self.seen: list[tuple[str, str, str]] = []  # (trader, method, path)
        self.leak = leak
        self.server: uvicorn.Server | None = None
        self.app = create_app(
            db_path=db,
            web_dist=db.parent / "no-dist",
            chat_base_url=ORIGIN,
            passwords=PASSWORDS,
            model=self.model,
            notice_every=0.01,
            exiting=lambda: self.server is not None and self.server.should_exit,
            make_calendar=lambda _: ForexFactory(  # the daily fetch never reaches the network
                transport=httpx.MockTransport(lambda _: httpx.Response(503))
            ),
        )
        self.url = ""

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            scope = self._as_the_service_sees_it(scope)
        await self.app(scope, receive, send)

    def _as_the_service_sees_it(self, scope: dict) -> dict:
        headers = dict(scope["headers"])
        cookie = headers.get(b"cookie", b"").decode()
        if not cookie.startswith("session="):
            return scope
        store = Store.open(self.db)
        session = store.session(sha256(cookie.removeprefix("session=").encode()).hexdigest())
        if session is None:
            return scope
        self.seen.append((session.trader_id, scope["method"], scope["path"]))
        if self.leak is None or not matches(self.leak, scope["method"], scope["path"]):
            return scope
        other = next(t for t in TRADERS if t != session.trader_id)
        token = f"{LEAKY_TOKEN}{len(self.seen)}"
        store.add_session(sha256(token.encode()).hexdigest(), other, session.created_at)
        headers[b"cookie"] = f"session={token}".encode()
        return {**scope, "headers": list(headers.items())}


def matches(route: tuple[str, str], method: str, path: str) -> bool:
    pattern = re.sub(r"\{\w+\}", "[^/]+", route[1])
    return route[0] == method and re.fullmatch(pattern, path) is not None


@contextmanager
def serving(db: Path, leak: tuple[str, str] | None = None) -> Iterator[Service]:
    service = Service(db, leak)
    server = uvicorn.Server(uvicorn.Config(service, port=0, log_config=None, lifespan="on"))
    service.server = server
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(500):
            if server.started:
                break
            time.sleep(0.01)
        assert server.started
        port = server.servers[0].sockets[0].getsockname()[1]
        service.url = f"http://127.0.0.1:{port}"
        yield service
    finally:
        server.should_exit = True
        thread.join(10)


def check(service: Service) -> int:
    return main(["isolation-check", "--url", service.url], passwords=PASSWORDS)


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "assistant.sqlite3"
    monkeypatch.setenv("ASSISTANT_DB", str(path))
    monkeypatch.setenv("CHAT_BASE_URL", ORIGIN)
    return path


@pytest.mark.slow
def test_rt_ac13_passes_after_trying_every_route_as_both_traders(db: Path, capsys) -> None:
    with serving(db) as service:
        assert check(service) == 0, capsys.readouterr().err
    store = Store.open(db)
    for trader, other in [TRADERS, TRADERS[::-1]]:
        [chat] = store.chats(other)
        for method, route in CHAT_ROUTES:
            path = route.replace("{chat_id}", chat.id).replace("{reply_id}", "[^/]+")
            path = path.replace("{mark_id}", "[^/]+")
            assert any(
                t == trader and m == method and re.fullmatch(path, p) for t, m, p in service.seen
            ), f"{method} {route} as {trader}"
    assert service.model.requests == []
    for trader in TRADERS:
        [chat] = store.chats(trader)
        assert not chat.writing  # the reply the check added is ended


@pytest.mark.slow
@pytest.mark.parametrize(
    "route",
    [r for r in CHAT_ROUTES if r != ("POST", "/api/chats")],  # takes nothing of the other's
    ids=" ".join,
)
def test_rt_ac13_fails_naming_a_route_that_serves_the_other_trader(
    db: Path, capsys, route: tuple[str, str]
) -> None:
    with serving(db, leak=route) as service:
        assert check(service) == 1
    assert f"isolation check failed: {route[0]} {route[1]} " in capsys.readouterr().err
    assert service.model.requests == []


def test_rt_ac13_every_chat_route_of_the_app_is_checked(db: Path) -> None:
    app = create_app(db_path=db, chat_base_url=ORIGIN, model=ScriptedModel())
    routes = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
        if path.startswith(("/api/chats", "/api/events"))
    }
    assert routes == set(CHAT_ROUTES)


@pytest.mark.slow
def test_st_ac30_passes_after_trying_the_profile_and_model_choice_as_both(db: Path, capsys) -> None:
    with serving(db) as service:
        assert check(service) == 0, capsys.readouterr().err
    for trader in TRADERS:
        for method, path in PROFILE_ROUTES:
            assert (trader, method, path) in service.seen
    assert service.model.requests == []
    store = Store.open(db)
    # `A3-morning-brief` AC-28: no test trader is left with a brief to be sent
    assert [store.profile(trader).brief_time for trader in TRADERS] == ["off", "off"]


@pytest.mark.slow
@pytest.mark.parametrize("route", PROFILE_ROUTES, ids=" ".join)
def test_st_ac30_fails_naming_a_route_that_serves_the_other_trader(
    db: Path, capsys, route: tuple[str, str]
) -> None:
    with serving(db, leak=route) as service:
        assert check(service) == 1
    assert f"isolation check failed: {route[0]} {route[1]} " in capsys.readouterr().err
    assert service.model.requests == []


def test_st_ac30_every_profile_and_model_choice_route_is_checked(db: Path) -> None:
    app = create_app(db_path=db, chat_base_url=ORIGIN, model=ScriptedModel())
    routes = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
        if path.startswith(("/api/profile", "/api/model"))
    }
    assert routes == set(PROFILE_ROUTES)


@pytest.mark.slow
def test_rt_ac42_creates_the_traders_resets_passwords_and_adds_chats(db: Path) -> None:
    with serving(db) as service:
        assert check(service) == 0
        store = Store.open(db)
        first = {t: store.password_hash(t) for t in TRADERS}
        for trader in TRADERS:
            for _ in range(5):  # someone guessing at the public login locks it (AC-7)
                store.add_failed_login(trader, store.chats(trader)[0].updated_at)
        assert check(service) == 0
    for trader in TRADERS:
        assert store.password_hash(trader) != first[trader]
        [chat] = store.chats(trader)  # the second notice joins the chat of the first
        notices = [m for m in store.messages(trader, chat.id) if m.role == "notice"]
        assert len(notices) >= 2
        assert chat.title == f"isolation check: {trader}"
        assert json.dumps(notices[0].parts).count(trader) == 1


def _other(trader_id: str) -> str:
    return next(t for t in TRADERS if t != trader_id)


@pytest.mark.slow
def test_dc_ac42_passes_and_leaves_no_account_or_changed_rule(db: Path, capsys) -> None:
    with serving(db) as service:
        assert check(service) == 0, capsys.readouterr().err
    store = Store.open(db)
    assert store.linked_accounts() == []
    for trader in TRADERS:  # every stored choice is back at its default
        assert set(store.discipline_rules(trader).values()) == {Setting(on=True, threshold=None)}
    assert service.model.requests == []


# What each tool calls, to be given the other trader as a tool with no trader filter would serve
TOOL_CALLS = {
    "get_flags": "flags",
    "get_discipline_rules": "rules",
    "update_discipline_rules": "update_rules",
}


@pytest.mark.slow
@pytest.mark.parametrize("tool", TOOL_CALLS)
def test_dc_ac42_fails_naming_a_tool_that_serves_the_other_trader(
    db: Path, capsys, monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    real = getattr(tools, TOOL_CALLS[tool])
    monkeypatch.setattr(
        tools, TOOL_CALLS[tool], lambda store, trader, *args: real(store, _other(trader), *args)
    )
    with serving(db) as service:
        assert check(service) == 1
    assert f"isolation check failed: {tool} " in capsys.readouterr().err
    assert Store.open(db).linked_accounts() == []


def test_fails_when_the_service_does_not_answer(db: Path, capsys) -> None:
    assert main(["isolation-check", "--url", "http://127.0.0.1:1"], passwords=PASSWORDS) == 1
    assert "isolation check failed: " in capsys.readouterr().err


@pytest.mark.slow
def test_cg_ac30_passes_and_leaves_no_account_or_challenge_rules(db: Path, capsys) -> None:
    with serving(db) as service:
        assert check(service) == 0, capsys.readouterr().err
    assert Store.open(db).linked_accounts() == []
    with sqlite3.connect(db) as connection:
        assert connection.execute("SELECT count(*) FROM challenge_rules").fetchone() == (0,)
    assert service.model.requests == []


# A tool that serves the other trader, on one kind of call each
LEAKS = {
    "read": ("get_challenge", "challenge", lambda args: True),
    "set": ("set_challenge_rules", "set_rules", lambda args: not args[2]),
    "clear": ("set_challenge_rules", "set_rules", lambda args: args[2]),
}


@pytest.mark.slow
@pytest.mark.parametrize("leak", LEAKS)
def test_cg_ac30_fails_naming_a_challenge_tool_that_serves_the_other_trader(
    db: Path, capsys, monkeypatch: pytest.MonkeyPatch, leak: str
) -> None:
    tool, name, leaks = LEAKS[leak]
    real = getattr(tools, name)

    def serve(store: Store, trader: str, *args: Any) -> Any:  # args: account, fields, clear, now
        return real(store, _other(trader) if leaks(args) else trader, *args)

    monkeypatch.setattr(tools, name, serve)
    with serving(db) as service:
        assert check(service) == 1
    assert f"isolation check failed: {tool} " in capsys.readouterr().err
    assert Store.open(db).linked_accounts() == []
