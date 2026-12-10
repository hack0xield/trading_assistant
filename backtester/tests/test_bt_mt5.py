import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import RunningBridge
from fake_mt5 import ACCOUNT_MARGIN_MODE_RETAIL_NETTING
from fakes import run_mt5

from backtester.entrypoints import cli

NOW = datetime(2026, 7, 1, 9, 0, 0, tzinfo=UTC)  # 12:00 on an Athens-time server (EEST)
SERVER_NOW_MS = int(datetime(2026, 7, 1, 12, 0, tzinfo=UTC).timestamp()) * 1000

PROFILE = {
    "id": "metaquotes-demo",
    "mt5_server": "MetaQuotes-Demo",
    "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
    "symbols": {"EURUSD": "EURUSD", "XAUUSD": "XAUUSD"},
    "demo_expiry": {"rule": "r", "source": "s"},
}


class Clock:
    """Fake wall clock, monotonic clock and sleep. Ticks advance while `ticking`."""

    def __init__(self, running: RunningBridge) -> None:
        fake = running.fake
        self.bridge = running.bridge
        self.fake = fake
        self.utc = NOW
        self.mono = 0.0
        self.sleeps: list[float] = []
        self.ticking = True
        fake.last_tick_msc["EURUSD"] = SERVER_NOW_MS
        fake.last_tick_msc["XAUUSD"] = SERVER_NOW_MS

    def now(self) -> datetime:
        return self.utc

    def monotonic(self) -> float:
        return self.mono

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.mono += seconds
        self.utc += timedelta(seconds=seconds)
        if self.ticking:
            for name in self.fake.last_tick_msc:
                self.fake.last_tick_msc[name] += int(seconds * 1000)


@pytest.fixture
def brokers(tmp_path: Path) -> Path:
    (tmp_path / "metaquotes-demo.json").write_text(json.dumps(PROFILE))
    return tmp_path


@pytest.fixture
def env(bridge: RunningBridge, brokers: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    monkeypatch.setenv("BT_BROKERS_DIR", str(brokers))


@pytest.fixture
def memory_env(brokers: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BT_BROKERS_DIR", str(brokers))


@pytest.fixture
def clock(bridge: RunningBridge) -> Clock:
    return Clock(bridge)


def run(clock: Clock, *argv: str) -> int:
    """`bt mt5 <argv>` over the bridge in this process, with no socket."""
    return run_mt5(clock.bridge, argv, now=clock.now, sleep=clock.sleep, monotonic=clock.monotonic)


def run_cli(clock: Clock, *argv: str) -> int:
    """`bt mt5 <argv>` through `cli.main` and the HTTP bridge (the `env` fixture)."""
    return cli.main(["mt5", *argv], now=clock.now, sleep=clock.sleep, monotonic=clock.monotonic)


def bar(server_seconds: int, close: float = 1.15) -> dict:
    return {
        "time": server_seconds,
        "open": 1.1,
        "high": 1.2,
        "low": 1.0,
        "close": close,
        "tick_volume": 7,
        "spread": 3,
    }


# AC-20, AC-21, AC-22, AC-26, AC-31


@pytest.mark.slow
@pytest.mark.usefixtures("env")
def test_smoke_runs_every_step(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = bridge.fake
    start = SERVER_NOW_MS // 1000
    fake.rates["EURUSD"] = [bar(start - 60 * i, close=1.0 + i / 100) for i in range(15)]
    fake.ticks["EURUSD"] = [{"time_msc": SERVER_NOW_MS - 1000, "bid": 1.1, "ask": 1.2}] * 4
    other = {"ticket": 7, "symbol": "EURUSD", "type": 1, "volume": 0.5, "magic": 3, "comment": "x"}
    fake.positions = [dict(other)]

    code = run_cli(clock, "smoke")

    out = capsys.readouterr().out
    assert code == 0, out
    assert "15 M1 bars" in out
    # Without BT_TIMEZONE every time is UTC (B1-walking-skeleton AC-41).
    assert out.count("+00:00") >= 10
    assert "2026-07-01 09:00:00 +00:00" in out  # the newest bar
    assert "2026-07-01 08:51:00 +00:00" in out  # the 10th newest
    assert "2026-07-01 08:50:00 +00:00" not in out  # the 11th is not printed
    assert "4 ticks" in out
    [opened, closed] = fake.sent_orders()
    assert opened["magic"] == 990001
    assert opened["comment"] == "bt-smoke"
    assert opened["volume"] == 0.01
    assert opened["type"] == fake.ORDER_TYPE_BUY
    assert closed["position"] != 7
    assert fake.positions == [other]  # AC-22
    # Market open check: the last tick was read every 5 s (AC-31).
    assert set(clock.sleeps) == {5}


@pytest.mark.usefixtures("memory_env")
def test_smoke_maps_the_symbol_to_its_broker_name(
    bridge: RunningBridge, clock: Clock, brokers: Path
) -> None:
    profile = PROFILE | {"symbols": {"EURUSD": "EURUSD.r"}}
    (brokers / "metaquotes-demo.json").write_text(json.dumps(profile))
    fake = bridge.fake
    fake.symbols["EURUSD.r"] = fake.symbols.pop("EURUSD")
    fake.last_tick_msc["EURUSD.r"] = fake.last_tick_msc.pop("EURUSD")

    assert run(clock, "smoke", "--symbol", "EURUSD") == 0
    assert {o["symbol"] for o in fake.sent_orders()} == {"EURUSD.r"}


# AC-32


@pytest.mark.usefixtures("memory_env")
def test_smoke_with_no_bars_and_no_ticks(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run(clock, "smoke")

    out = capsys.readouterr().out
    assert code == 0, out
    assert "0 M1 bars" in out
    assert "0 ticks" in out
    assert len(bridge.fake.sent_orders()) == 2


# AC-23, AC-31


@pytest.mark.usefixtures("memory_env")
def test_smoke_market_closed(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    clock.ticking = False

    code = run(clock, "smoke", "--symbol", "XAUUSD")

    out = capsys.readouterr().out
    assert code == 1
    assert out.splitlines()[-1] == "market closed for XAUUSD, no order placed"
    assert bridge.fake.count("order_send") == 0
    assert clock.sleeps == [5] * 24  # 120 s, read every 5 s


@pytest.mark.usefixtures("memory_env")
def test_market_open_when_the_tick_changes_late(
    bridge: RunningBridge, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock.ticking = False
    sleep = clock.sleep

    def sleep_then_tick(seconds: float) -> None:
        sleep(seconds)
        if clock.mono == 120:
            bridge.fake.last_tick_msc["EURUSD"] += 1

    monkeypatch.setattr(clock, "sleep", sleep_then_tick)

    assert run(clock, "smoke") == 0
    assert clock.sleeps[:24] == [5] * 24


# AC-33


@pytest.mark.usefixtures("memory_env")
def test_smoke_refuses_on_netting_with_a_position(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = bridge.fake
    fake.margin_mode = ACCOUNT_MARGIN_MODE_RETAIL_NETTING
    fake.positions = [
        {"ticket": 7, "symbol": "EURUSD", "type": 0, "volume": 0.5, "magic": 3, "comment": "x"}
    ]

    code = run(clock, "smoke")

    out = capsys.readouterr().out
    assert code == 1
    assert out.splitlines()[-1] == "netting account has an open EURUSD position, no order placed"
    assert fake.count("order_send") == 0


@pytest.mark.usefixtures("memory_env")
def test_smoke_trades_on_netting_without_a_position(bridge: RunningBridge, clock: Clock) -> None:
    bridge.fake.margin_mode = ACCOUNT_MARGIN_MODE_RETAIL_NETTING
    bridge.fake.positions = [
        {"ticket": 7, "symbol": "XAUUSD", "type": 0, "volume": 0.5, "magic": 3, "comment": "x"}
    ]

    assert run(clock, "smoke") == 0


# AC-24


@pytest.mark.usefixtures("memory_env")
def test_smoke_order_rejected(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    bridge.fake.open_retcode = 10018

    code = run(clock, "smoke")

    assert code == 1
    assert capsys.readouterr().out.splitlines()[-1] == "order rejected: 10018 Market closed"


# AC-25


@pytest.mark.usefixtures("memory_env")
def test_smoke_close_fails_three_times(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    bridge.fake.close_failures = 3

    code = run(clock, "smoke")

    out = capsys.readouterr().out
    ticket = bridge.fake.positions[0]["ticket"]
    assert code == 1
    assert out.splitlines()[-1] == f"position {ticket} left open"
    closes = [o for o in bridge.fake.sent_orders() if "position" in o]
    assert len(closes) == 3
    assert clock.sleeps[-2:] == [2, 2]


@pytest.mark.usefixtures("memory_env")
def test_smoke_close_works_on_the_third_try(bridge: RunningBridge, clock: Clock) -> None:
    bridge.fake.close_failures = 2

    assert run(clock, "smoke") == 0
    assert bridge.fake.positions == []


# AC-16, spec 6.9


@pytest.mark.slow
@pytest.mark.usefixtures("env")
def test_no_profile_for_the_server(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    bridge.fake.server = "Other-Server"

    for command in ("smoke", "info"):
        assert run_cli(clock, command) == 1
        assert capsys.readouterr().err.strip() == "no broker profile for server Other-Server"
    called = set(bridge.fake.names())
    assert called <= {"initialize", "terminal_info", "account_info"}


# AC-17


@pytest.mark.slow
@pytest.mark.usefixtures("env")
def test_broken_profile(clock: Clock, brokers: Path, capsys: pytest.CaptureFixture[str]) -> None:
    broken = {k: v for k, v in PROFILE.items() if k != "symbols"} | {"mt5_server": "Other"}
    (brokers / "broken.json").write_text(json.dumps(broken))

    for command in ("smoke", "info"):
        assert run_cli(clock, command) == 1
        err = capsys.readouterr().err
        assert "broken.json" in err
        assert "symbols" in err


# AC-18


@pytest.mark.slow
def test_bridge_unavailable(
    clock: Clock, brokers: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv("MT5_BRIDGE_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("BT_BROKERS_DIR", str(brokers))

    assert run_cli(clock, "info") == 1
    assert capsys.readouterr().err.strip() == f"MT5 bridge unavailable at 127.0.0.1:{port}"


def test_default_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MT5_BRIDGE_URL", raising=False)
    monkeypatch.delenv("BT_BROKERS_DIR", raising=False)

    assert cli.settings() == ("http://mt5:8100", Path("brokers"))


# AC-27, AC-28


@pytest.mark.slow
@pytest.mark.usefixtures("env")
def test_info(bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]) -> None:
    code = run_cli(clock, "info")

    out = capsys.readouterr().out
    assert code == 0, out
    for text in (
        "login=5012345",
        "server=MetaQuotes-Demo",
        "mode=demo",
        "leverage=1:100",
        "currency=USD",
        "profile=metaquotes-demo",
        "EURUSD -> EURUSD: known",
        "XAUUSD -> XAUUSD: known",
    ):
        assert text in out
    assert bridge.fake.count("order_send") == 0


@pytest.mark.usefixtures("memory_env")
def test_info_unknown_symbol(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    del bridge.fake.symbols["XAUUSD"]

    code = run(clock, "info")

    assert code == 1
    assert "XAUUSD -> XAUUSD: unknown" in capsys.readouterr().out


@pytest.mark.usefixtures("memory_env")
def test_info_time_rule_mismatch(
    bridge: RunningBridge, clock: Clock, brokers: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    profile = PROFILE | {"server_time": {"zone": "UTC", "shift_hours": 2}}
    (brokers / "metaquotes-demo.json").write_text(json.dumps(profile))

    code = run(clock, "info")

    out = capsys.readouterr().out
    assert code == 1
    assert out.splitlines()[-1] == "server time rule mismatch: measured +03:00, profile +02:00"


@pytest.mark.usefixtures("memory_env")
def test_info_measures_the_offset_rounded_to_30_min(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    # The last tick is 70 s old when read: the offset still rounds to +03:00.
    bridge.fake.last_tick_msc["EURUSD"] -= 70_000

    assert run(clock, "info") == 0
    assert "+03:00" in capsys.readouterr().out


@pytest.mark.usefixtures("memory_env")
def test_info_skips_the_time_check_while_closed(
    bridge: RunningBridge, clock: Clock, brokers: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    profile = PROFILE | {"server_time": {"zone": "UTC", "shift_hours": 2}}
    (brokers / "metaquotes-demo.json").write_text(json.dumps(profile))
    clock.ticking = False

    code = run(clock, "info")

    assert code == 0
    assert "mismatch" not in capsys.readouterr().out


def test_help_lists_the_mt5_commands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        cli.main(["mt5", "--help"])

    assert e.value.code == 0
    out = capsys.readouterr().out
    assert "smoke" in out
    assert "info" in out


@pytest.mark.usefixtures("memory_env")
def test_smoke_open_error_names_the_smoke_positions(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str], monkeypatch
) -> None:
    # The order reached the terminal, but its answer was lost (AC-19 timeout).
    fake = bridge.fake
    send = fake.order_send

    def send_then_fail(request: dict):
        send(request)
        raise RuntimeError("answer lost")

    monkeypatch.setattr(fake, "order_send", send_then_fail)

    code = run(clock, "smoke")

    out = capsys.readouterr().out.splitlines()
    ticket = fake.positions[0]["ticket"]
    assert code == 1
    assert out[-2].startswith("order step failed: ")
    assert out[-1] == f"open bt-smoke positions (magic 990001): {ticket}"


@pytest.mark.usefixtures("memory_env")
def test_smoke_close_answer_lost_then_position_gone(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str], monkeypatch
) -> None:
    fake = bridge.fake
    send = fake.order_send
    lost = {"first_close": True}

    def close_then_lose_answer(request: dict):
        result = send(request)
        if "position" in request and lost["first_close"]:
            lost["first_close"] = False
            raise RuntimeError("answer lost")
        return result

    monkeypatch.setattr(fake, "order_send", close_then_lose_answer)

    code = run(clock, "smoke")

    out = capsys.readouterr().out
    assert code == 0, out
    assert fake.positions == []
    assert "closed: ticket=" in out


# AC-20, AC-22: MT5 only usually gives a position the ticket of the order that opened it.


@pytest.mark.usefixtures("memory_env")
def test_smoke_closes_its_own_position_when_its_ticket_differs_from_the_order(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = bridge.fake
    fake.position_ticket_offset = 5
    # An older bt-smoke position (spec 6.8) and another position stay open.
    older = {"ticket": 7, "symbol": "EURUSD", "type": 0, "volume": 0.01}
    older |= {"magic": 990001, "comment": "bt-smoke"}
    other = {"ticket": 8, "symbol": "EURUSD", "type": 1, "volume": 0.5, "magic": 3, "comment": "x"}
    fake.positions = [dict(older), dict(other)]

    code = run(clock, "smoke")

    out = capsys.readouterr().out
    [opened, closed] = fake.sent_orders()
    assert code == 0, out
    assert closed["position"] == 900006  # order 900001 opened position 900006
    assert fake.positions == [older, other]
    assert f"opened: ticket={closed['position']} " in out
    assert f"closed: ticket={closed['position']} " in out


@pytest.mark.usefixtures("memory_env")
def test_smoke_leaves_others_open_when_it_cannot_find_its_position(
    bridge: RunningBridge, clock: Clock, capsys: pytest.CaptureFixture[str], monkeypatch
) -> None:
    # The order is filled, but no new position shows: smoke closes nothing (AC-22, AC-25).
    fake = bridge.fake
    other = {"ticket": 8, "symbol": "EURUSD", "type": 1, "volume": 0.5, "magic": 3, "comment": "x"}
    fake.positions = [dict(other)]
    send = fake.order_send

    def fill_without_position(request: dict):
        result = send(request)
        if "position" not in request:
            fake.positions = [p for p in fake.positions if p["ticket"] != result.order]
        return result

    monkeypatch.setattr(fake, "order_send", fill_without_position)

    code = run(clock, "smoke")

    out = capsys.readouterr().out.splitlines()
    assert code == 1
    assert out[-1] == "position 900001 left open"
    assert len(fake.sent_orders()) == 1  # the open; no close order reached the terminal
    assert fake.positions == [other]
