"""The service: health, version, startup, request log and chat app (A0-skeleton AC-5–AC-10)."""

import asyncio
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from fakes import ScriptedModel
from fastapi.testclient import TestClient
from test_events import FlakyBacktester, event

from assistant.adapters.calendar import ForexFactory
from assistant.adapters.store import Store
from assistant.app.ports import BacktesterError
from assistant.domain.calendar import SourceWeek
from assistant.entrypoints.api import create_app

NOW = datetime(2026, 1, 10, 12, 30, 5, 250_000, tzinfo=UTC)


def answering(status: int) -> Callable[[httpx.Request], httpx.Response]:
    return lambda request: httpx.Response(status, json=[])


def refused(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


@pytest.fixture
def client(tmp_path: Path) -> Callable[..., TestClient]:
    def make(handler=None, **settings) -> TestClient:
        settings.setdefault("db_path", tmp_path / "assistant.sqlite3")
        settings.setdefault("web_dist", tmp_path / "dist")
        settings.setdefault("model", ScriptedModel())
        app = create_app(
            version="abc1234",
            backtester_url="http://backtester:8000",
            backtester_transport=httpx.MockTransport(handler or answering(200)),
            now=lambda: NOW,
            chat_base_url="http://testserver",
            **settings,
        )
        return TestClient(app)

    return make


def test_health_is_ok_and_reads_the_backtester_without_mt5(client) -> None:
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(f"{request.method} {request.url}")
        return httpx.Response(200, json=[])

    response = client(handler).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": "abc1234",
        "db": "ok",
        "backtester": "ok",
        "calendar_fetched": None,
        "event_cursor": None,
        "events_read": None,
        "event_feed": "ok",
    }
    assert asked == ["GET http://backtester:8000/api/v1/strategy-types"]


@pytest.mark.parametrize("fault", ["read-only", "removed"])
def test_health_is_degraded_when_the_store_cannot_be_written(
    client, tmp_path: Path, fault: str
) -> None:
    api = client()
    db = tmp_path / "assistant.sqlite3"
    if fault == "read-only":
        db.chmod(0o400)
    else:
        db.unlink()

    response = api.get("/api/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "degraded",
        "version": "abc1234",
        "db": "error",
        "backtester": "ok",
        "calendar_fetched": None,
        "event_cursor": None,
        "events_read": None,
        "event_feed": "ok",
    }


@pytest.mark.parametrize("handler", [refused, answering(302), answering(500)])
def test_a_backtester_that_does_not_answer_2xx_is_unreachable(client, handler) -> None:
    response = client(handler).get("/api/health")

    assert response.status_code == 200
    assert response.json()["backtester"] == "unreachable"


@pytest.mark.slow
def test_a_backtester_slower_than_2_s_is_unreachable(client) -> None:
    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(10)
        return httpx.Response(200)

    started = time.monotonic()
    response = client(hang).get("/api/health")

    assert response.json()["backtester"] == "unreachable"
    assert 2 <= time.monotonic() - started < 4


def test_ac19_ac21_health_gives_the_last_calendar_fetch(client, tmp_path: Path) -> None:
    api = client()
    fetched = datetime(2020, 1, 1, 3, 0, 5, tzinfo=UTC)  # long stale: the status stays ok
    week = SourceWeek(fetched, fetched + timedelta(days=7), [])
    Store.open(tmp_path / "assistant.sqlite3").replace_calendar([week], fetched)

    response = api.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["calendar_fetched"] == "2020-01-01T03:00:05.000Z"


def test_bc_ac32_health_gives_the_event_cursor_and_the_last_read_or_an_unreadable_feed(
    client,
) -> None:
    fake = FlakyBacktester(feed=[event(1), event(2)])
    api = client(backtester=fake)
    feed = api.app.state.feed

    asyncio.run(feed.read())  # the start's catch-up: to the feed's end

    body = api.get("/api/health").json()
    assert (body["event_cursor"], body["events_read"], body["event_feed"]) == (
        2,
        "2026-01-10T12:30:05.250Z",
        "ok",
    )

    fake.down = BacktesterError("unreachable")
    asyncio.run(feed.read())

    response = api.get("/api/health")
    body = response.json()
    assert (body["event_cursor"], body["events_read"], body["event_feed"]) == (
        2,
        "2026-01-10T12:30:05.250Z",
        "unreachable",
    )
    assert (response.status_code, body["status"]) == (200, "ok")


def test_the_service_runs_the_calendar_fetch_until_it_stops(tmp_path: Path) -> None:
    asked: list[str] = []
    ended: list[str] = []

    def feed(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(503)

    async def main() -> None:
        sleeping = asyncio.Event()

        async def sleep(seconds: float) -> None:
            sleeping.set()
            try:
                await asyncio.Event().wait()
            finally:
                ended.append("cancelled")

        app = create_app(
            db_path=tmp_path / "db.sqlite3",
            model=ScriptedModel(),
            web_dist=tmp_path / "dist",
            make_calendar=lambda settings: ForexFactory(transport=httpx.MockTransport(feed)),
            calendar_sleep=sleep,
        )
        async with app.router.lifespan_context(app):
            await asyncio.wait_for(sleeping.wait(), 5)

    asyncio.run(main())

    assert len(asked) == 1
    assert ended == ["cancelled"]


def test_version(client) -> None:
    assert client().get("/api/version").json() == {"version": "abc1234"}


def test_startup_fails_and_logs_the_path_when_the_store_cannot_be_opened(
    client, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "missing" / "assistant.sqlite3"

    with pytest.raises(SystemExit) as stop:
        client(db_path=db)

    assert stop.value.code == 1
    line = json.loads(capsys.readouterr().err)
    assert line["level"] == "ERROR"
    assert str(db) in line["message"]


@pytest.mark.slow
def test_startup_under_uvicorn_exits_non_zero(tmp_path: Path) -> None:
    db = tmp_path / "missing" / "assistant.sqlite3"

    done = subprocess.run(
        [sys.executable, "-m", "uvicorn", "--factory", "assistant.entrypoints.api:create_app",
         "--port", "0"],
        env={**os.environ, "ASSISTANT_DB": str(db)},
        capture_output=True,
        text=True,
        timeout=30,
    )  # fmt: skip

    assert done.returncode != 0
    assert str(db) in done.stderr


def test_each_request_writes_one_json_log_line_without_its_contents(
    client, capsys: pytest.CaptureFixture[str]
) -> None:
    api = client()
    api.cookies.set("session", "secret-cookie")
    capsys.readouterr()

    api.post(
        "/api/nothing?q=secret-query",
        content="secret-body",
        headers={"X-K": "secret-head", "Origin": "http://testserver"},
    )

    out = capsys.readouterr().out
    assert "secret" not in out
    (line,) = [json.loads(x) for x in out.splitlines()]
    assert isinstance(line.pop("ms"), int)
    assert line == {
        "time": "2026-01-10T12:30:05.250Z",
        "method": "POST",
        "path": "/api/nothing",
        "status": 404,
    }


def test_chat_app_is_served_from_its_build_folder(client, tmp_path: Path) -> None:
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("<title>Trading Assistant</title>")
    (tmp_path / "dist" / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("outside")
    api = client()

    page = api.get("/")

    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert page.headers["cache-control"] == "no-cache"
    assert "Trading Assistant" in page.text
    assert api.get("/assets/app.js").text == "console.log(1)"
    assert api.get("/%2e%2e/secret.txt").status_code == 404
    assert api.get("/api/version").status_code == 200


def test_a_reload_of_a_chat_app_route_gets_the_app(client, tmp_path: Path) -> None:
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("<title>Trading Assistant</title>")
    api = client()

    for path in ("/login", "/chats", "/chats/abc"):
        page = api.get(path)
        assert page.status_code == 200, path
        assert "Trading Assistant" in page.text
        assert page.headers["cache-control"] == "no-cache"
    assert api.get("/assets/missing.js").status_code == 404
    assert api.get("/api/nothing").status_code == 404


def settings_env(monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
    for name in ("MODEL_PROVIDER", "MODEL", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in values.items():
        monkeypatch.setenv(name, value)


@pytest.mark.parametrize(
    ("provider", "model", "key"),
    [
        ("anthropic", "claude-sonnet-5-6", "ANTHROPIC_API_KEY"),
        ("openrouter", "deepseek/deepseek-chat", "OPENROUTER_API_KEY"),
    ],
)
def test_rt_ac32_the_service_builds_the_provider_the_settings_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: str, model: str, key: str
) -> None:
    settings_env(monkeypatch, MODEL_PROVIDER=provider, MODEL=model, **{key: "dummy-key"})

    app = create_app(db_path=tmp_path / "db.sqlite3")

    built = app.state.chats.model
    assert (built.provider, built.model) == (provider, model)


def test_rt_ac33_the_service_does_not_start_and_its_log_names_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings_env(monkeypatch, MODEL_PROVIDER="anthropic", MODEL="claude-sonnet-5-6")

    with pytest.raises(SystemExit) as stop:
        create_app(db_path=tmp_path / "db.sqlite3")

    assert stop.value.code == 1
    line = json.loads(capsys.readouterr().err)
    assert line["level"] == "ERROR"
    assert "ANTHROPIC_API_KEY" in line["message"]


@pytest.mark.parametrize("value", [None, "", "-1", "abc", "1.005"])
def test_rl_ac7_the_service_does_not_start_without_a_default_budget(
    client,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    value: str | None,
) -> None:
    if value is None:
        monkeypatch.delenv("TRADER_MONTHLY_BUDGET_USD")
    else:
        monkeypatch.setenv("TRADER_MONTHLY_BUDGET_USD", value)

    with pytest.raises(SystemExit) as stop:
        client()

    assert stop.value.code == 1
    line = json.loads(capsys.readouterr().err)
    assert line["level"] == "ERROR"
    assert "TRADER_MONTHLY_BUDGET_USD" in line["message"]


def test_rl_ac7_a_given_default_budget_wins_over_the_env(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRADER_MONTHLY_BUDGET_USD", "abc")

    assert client(budget_default=Decimal("5")).get("/api/version").status_code == 200


@pytest.mark.slow
def test_the_running_service_keeps_the_stores_write_log_small(client, tmp_path: Path) -> None:
    db = tmp_path / "assistant.sqlite3"
    log = tmp_path / "assistant.sqlite3-wal"
    store = Store.open(db)
    for _ in range(300):
        store.writable()
    left_over = log.stat().st_size

    offline = ForexFactory(transport=httpx.MockTransport(answering(503)))
    with client(make_calendar=lambda settings: offline):
        started = log.stat().st_size
        for _ in range(2000):  # 8 MB of log when it is never reused
            store.writable()
        grown = log.stat().st_size

    assert left_over > 1_000_000
    assert started < 200_000
    assert grown < 5_000_000
    assert not log.exists()
