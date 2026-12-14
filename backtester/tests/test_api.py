"""The REST API: health, the spike MT5 endpoints and the request log (B0-deploy-skeleton 2.2)."""

import json
import re
import socket
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from api_server import api_client
from conftest import RunningBridge
from fastapi.testclient import TestClient

PROJECT = Path(__file__).resolve().parent.parent
BROKERS = PROJECT / "brokers"
VERSION = "abc1234"
NOW = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)  # a Monday, EET (UTC+2) on the server


def server_seconds(year: int, month: int, day: int, hour: int, minute: int = 0) -> int:
    """A server wall time as the package gives it: seconds counted as if UTC."""
    return int(datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp())


def rate(t: int, close: float) -> dict:
    return {
        "time": t,
        "open": 1.1,
        "high": 1.2,
        "low": 1.0,
        "close": close,
        "tick_volume": 7,
        "spread": 3,
        "real_volume": 0,
    }


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def api(bridge: RunningBridge) -> TestClient:
    """The app in a `TestClient` against the real bridge over HTTP (opens a socket: `slow`)."""
    kwargs = {"bridge_url": bridge.url, "brokers_dir": BROKERS, "version": VERSION}
    return api_client(**kwargs, now=lambda: NOW)


@pytest.fixture
def api_no_bridge() -> TestClient:
    bridge_url = f"http://127.0.0.1:{free_port()}"  # nobody listens there
    kwargs = {"bridge_url": bridge_url, "brokers_dir": BROKERS, "version": VERSION}
    return api_client(**kwargs, now=lambda: NOW)


@pytest.fixture
def api_offline() -> TestClient:
    """For answers that never reach the bridge: a request that did would fail with 503."""
    kwargs = {"bridge_url": "http://127.0.0.1:9", "brokers_dir": BROKERS, "version": VERSION}
    return api_client(**kwargs, now=lambda: NOW)


def degraded(reason: str) -> dict:
    return {"status": "degraded", "version": VERSION, "reason": reason}


# AC-20


@pytest.mark.slow
def test_ac20_health_ok_with_demo_account(api: TestClient) -> None:
    r = api.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "version": VERSION,
        "mt5": {"connected": True, "server": "MetaQuotes-Demo", "build": 6380, "mode": "demo"},
    }


@pytest.mark.slow
def test_ac20_version_and_bridge_url_from_the_environment(
    bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_VERSION", "f00dbad")
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    monkeypatch.setenv("BT_BROKERS_DIR", str(BROKERS))
    r = api_client().get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["version"] == "f00dbad"


@pytest.mark.slow
def test_ac20_version_defaults_to_dev(
    bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("APP_VERSION", raising=False)
    r = api_client(bridge_url=bridge.url, brokers_dir=BROKERS).get("/api/v1/health")
    assert r.json()["version"] == "dev"


# AC-21


@pytest.mark.slow
def test_ac21_bridge_not_listening(api_no_bridge: TestClient) -> None:
    r = api_no_bridge.get("/api/v1/health")
    assert r.status_code == 503
    assert r.json() == degraded("bridge unavailable")


@pytest.mark.parametrize("field", ["connected", "alive"])
@pytest.mark.slow
def test_ac21_terminal_not_connected(bridge: RunningBridge, api: TestClient, field: str) -> None:
    setattr(bridge.fake, field, False)
    r = api.get("/api/v1/health")
    assert r.status_code == 503
    assert r.json() == degraded("terminal not connected")


@pytest.mark.parametrize("trade_mode", [1, 2])  # contest, real
@pytest.mark.slow
def test_ac21_not_a_demo_account(bridge: RunningBridge, api: TestClient, trade_mode: int) -> None:
    bridge.fake.trade_mode = trade_mode
    r = api.get("/api/v1/health")
    assert r.status_code == 503
    assert r.json() == degraded("not a demo account")


@pytest.mark.slow
def test_ac21_bridge_slower_than_5_s(bridge: RunningBridge, api: TestClient) -> None:
    bridge.fake.delay = 6
    start = time.monotonic()
    r = api.get("/api/v1/health")
    elapsed = time.monotonic() - start
    assert r.status_code == 503
    assert r.json() == degraded("bridge unavailable")
    assert 4.5 <= elapsed < 10


@pytest.mark.slow
def test_ac21_health_recovers_when_the_terminal_reconnects(
    bridge: RunningBridge, api: TestClient
) -> None:
    bridge.fake.connected = False
    assert api.get("/api/v1/health").status_code == 503
    bridge.fake.connected = True
    assert api.get("/api/v1/health").status_code == 200


# AC-24

LOG_KEYS = {"time", "method", "path", "status", "ms"}
UTC_ISO = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$")


def log_lines(capfd: pytest.CaptureFixture[str], path: str, want: int) -> list[dict]:
    """The request-log lines for `path` so far, waiting up to 2 s for `want` of them."""
    found: list[dict] = []
    end = time.monotonic() + 2
    while True:
        for line in capfd.readouterr().out.splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and entry.get("path") == path:
                found.append(entry)
        if len(found) >= want or time.monotonic() > end:
            return found
        time.sleep(0.05)


@pytest.mark.slow
def test_ac24_one_json_line_per_request(api: TestClient, capfd: pytest.CaptureFixture[str]) -> None:
    capfd.readouterr()
    assert api.get("/api/v1/health").status_code == 200
    [entry] = log_lines(capfd, "/api/v1/health", 1)
    assert set(entry) == LOG_KEYS
    assert entry["method"] == "GET"
    assert entry["status"] == 200
    assert isinstance(entry["ms"], int) and entry["ms"] >= 0
    assert UTC_ISO.match(entry["time"]), entry["time"]
    logged = datetime.fromisoformat(entry["time"].replace("Z", "+00:00"))
    assert logged.tzinfo is not None


def test_ac24_path_has_no_query_and_status_is_logged(
    api_offline: TestClient, capfd: pytest.CaptureFixture[str]
) -> None:
    capfd.readouterr()
    assert api_offline.get("/api/v1/mt5/price", params={"symbol": "XXXUSD"}).status_code == 422
    [entry] = log_lines(capfd, "/api/v1/mt5/price", 1)
    assert entry["path"] == "/api/v1/mt5/price"
    assert entry["status"] == 422
    assert entry["method"] == "GET"


@pytest.mark.slow
def test_ac24_lines_for_failed_requests_too(
    api_no_bridge: TestClient, capfd: pytest.CaptureFixture[str]
) -> None:
    capfd.readouterr()
    assert api_no_bridge.get("/api/v1/health").status_code == 503
    [entry] = log_lines(capfd, "/api/v1/health", 1)
    assert entry["status"] == 503


# AC-31


@pytest.mark.parametrize(
    ("path", "params"),
    [("/api/v1/mt5/price", {"symbol": "EURUSD"}), ("/api/v1/mt5/account", {})],
)
@pytest.mark.slow
def test_ac31_spike_endpoints_when_bridge_unavailable(
    api_no_bridge: TestClient, path: str, params: dict
) -> None:
    r = api_no_bridge.get(path, params=params)
    assert r.status_code == 503
    assert r.json() == {"detail": "MT5 bridge unavailable"}


# The spike endpoints (plan 2.2; the MCP tools on top of them are 2.3).


@pytest.mark.slow
def test_price_is_the_newest_m1_bar_in_utc(bridge: RunningBridge, api: TestClient) -> None:
    # Server time 2026-12-04 23:59 (Europe/Athens, EET, UTC+2) is 21:59 UTC.
    bridge.fake.rates["EURUSD"] = [
        rate(server_seconds(2026, 12, 4, 23, 58), close=1.16001),
        rate(server_seconds(2026, 12, 4, 23, 59), close=1.16543),
        rate(server_seconds(2026, 12, 4, 23, 57), close=1.16002),
    ]
    r = api.get("/api/v1/mt5/price", params={"symbol": "EURUSD"})
    assert r.status_code == 200
    assert r.json() == {"symbol": "EURUSD", "close": 1.16543, "time": "2026-12-04T21:59:00Z"}
    [call] = [c for c in bridge.fake.calls if c.name == "copy_rates_range"]
    assert call.args[0] == "EURUSD"
    assert call.args[1] == bridge.fake.TIMEFRAME_M1
    # now - 7 days .. now, sent as server time (UTC+2).
    assert call.args[2].timestamp() == server_seconds(2026, 11, 30, 12)
    assert call.args[3].timestamp() == server_seconds(2026, 12, 7, 12)


@pytest.mark.slow
def test_price_ignores_bars_older_than_7_days(bridge: RunningBridge, api: TestClient) -> None:
    bridge.fake.rates["EURUSD"] = [rate(server_seconds(2026, 11, 27, 23, 59), close=1.1)]
    r = api.get("/api/v1/mt5/price", params={"symbol": "EURUSD"})
    assert r.status_code == 404
    assert r.json() == {"detail": "no bars in the last 7 days for EURUSD"}


@pytest.mark.slow
def test_price_no_bars_gives_404(bridge: RunningBridge, api: TestClient) -> None:
    # Spec 6.10: the terminal lists EURUSD but has no M1 bar of it in the last 7 days.
    assert "EURUSD" in bridge.fake.symbols and not bridge.fake.rates.get("EURUSD")
    r = api.get("/api/v1/mt5/price", params={"symbol": "EURUSD"})
    assert r.status_code == 404
    assert r.json() == {"detail": "no bars in the last 7 days for EURUSD"}
    assert bridge.fake.count("copy_rates_range") == 1


@pytest.mark.slow
def test_price_profile_symbol_the_terminal_lacks_gives_503(
    bridge: RunningBridge, api: TestClient
) -> None:
    # GBPUSD is a plain symbol of the profile, but this terminal doesn't list it: the bridge
    # answers `unknown symbol: GBPUSD`, an Mt5Error other than Mt5Unavailable (plan 2.2).
    assert "GBPUSD" not in bridge.fake.symbols
    r = api.get("/api/v1/mt5/price", params={"symbol": "GBPUSD"})
    assert r.status_code == 503
    assert r.json() == {"detail": "unknown symbol: GBPUSD"}


@pytest.mark.parametrize("cached", [False, True])
@pytest.mark.slow
def test_price_unknown_symbol_gives_422_and_no_bridge_call(
    bridge: RunningBridge, api: TestClient, cached: bool
) -> None:
    if cached:
        assert api.get("/api/v1/health").status_code == 200
    before = len(bridge.fake.calls)
    r = api.get("/api/v1/mt5/price", params={"symbol": "XXXUSD"})
    assert r.status_code == 422
    assert r.json() == {"detail": "unknown symbol: XXXUSD"}
    assert len(bridge.fake.calls) == before


@pytest.mark.slow
def test_price_broker_name_is_not_a_plain_symbol(bridge: RunningBridge, api: TestClient) -> None:
    before = len(bridge.fake.calls)
    r = api.get("/api/v1/mt5/price", params={"symbol": "eurusd"})
    assert r.status_code == 422
    assert r.json() == {"detail": "unknown symbol: eurusd"}
    assert len(bridge.fake.calls) == before


def test_price_unknown_symbol_is_cleaned(api_offline: TestClient) -> None:
    r = api_offline.get("/api/v1/mt5/price", params={"symbol": "XAU\nGBP\x1b[2J"})
    assert r.status_code == 422
    assert r.json() == {"detail": "unknown symbol: XAU GBP[2J"}


@pytest.mark.slow
def test_price_without_cached_profile_reads_the_account_once(
    bridge: RunningBridge, api: TestClient
) -> None:
    bridge.fake.rates["EURUSD"] = [rate(server_seconds(2026, 12, 4, 23, 59), close=1.2)]
    assert api.get("/api/v1/mt5/price", params={"symbol": "EURUSD"}).status_code == 200
    assert bridge.fake.count("account_info") == 1


@pytest.mark.slow
def test_account_fields_and_mode_names(api: TestClient) -> None:
    r = api.get("/api/v1/mt5/account")
    assert r.status_code == 200
    assert r.json() == {
        "login": 5012345,
        "server": "MetaQuotes-Demo",
        "trade_mode": "demo",
        "margin_mode": "hedging",
        "leverage": 100,
        "currency": "USD",
        "balance": 10_000.0,
        "equity": 10_050.5,
    }


@pytest.mark.parametrize(
    ("trade_mode", "margin_mode", "names"),
    [(1, 0, ("contest", "netting")), (2, 1, ("real", "exchange"))],
)
@pytest.mark.slow
def test_account_other_mode_names(
    bridge: RunningBridge,
    api: TestClient,
    trade_mode: int,
    margin_mode: int,
    names: tuple[str, str],
) -> None:
    bridge.fake.trade_mode, bridge.fake.margin_mode = trade_mode, margin_mode
    body = api.get("/api/v1/mt5/account").json()
    assert (body["trade_mode"], body["margin_mode"]) == names


@pytest.mark.slow
def test_other_bridge_error_gives_503_with_its_text(bridge: RunningBridge, api: TestClient) -> None:
    bridge.fake.connected = False
    r = api.get("/api/v1/mt5/account")
    assert r.status_code == 503
    assert r.json() == {"detail": "MT5 not connected"}


def test_uvicorn_and_error_log_lines_are_json(capfd: pytest.CaptureFixture[str]) -> None:
    """Spec 7.4: every log line on stdout or stderr is JSON, uvicorn's own and tracebacks too."""
    import logging

    from backtester.entrypoints.api import create_app

    create_app(bridge_url=f"http://127.0.0.1:{free_port()}", brokers_dir=BROKERS, version=VERSION)
    create_app(bridge_url=f"http://127.0.0.1:{free_port()}", brokers_dir=BROKERS, version=VERSION)
    capfd.readouterr()
    log = logging.getLogger("uvicorn.error")
    log.info("Started server process [7]")
    try:
        raise ValueError("boom")
    except ValueError:
        log.exception("Exception in ASGI application")
    lines = [json.loads(line) for line in capfd.readouterr().err.splitlines()]
    assert [(e["level"], e["logger"], e["message"]) for e in lines] == [
        ("INFO", "uvicorn.error", "Started server process [7]"),
        ("ERROR", "uvicorn.error", "Exception in ASGI application"),
    ]
    assert all(UTC_ISO.match(e["time"]) for e in lines)
    assert "ValueError: boom" in lines[1]["exc"]
