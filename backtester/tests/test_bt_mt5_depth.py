import json
import socket
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from conftest import RunningBridge
from fake_mt5 import FakeMt5

from backtester.adapters.mt5.client import BridgeClient, Mt5
from backtester.adapters.mt5.depth import bar_times
from backtester.domain.market.broker import BrokerProfile
from backtester.entrypoints import cli

NOW = datetime(2026, 7, 1, 9, 0, 30, tzinfo=UTC)
PROFILE = {
    "id": "metaquotes-demo",
    "mt5_server": "MetaQuotes-Demo",
    "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
    "symbols": {"EURUSD": "EURUSD", "XAUUSD": "XAUUSD"},
    "demo_expiry": {"rule": "r", "source": "s"},
}
BAR_MINUTES = {1: 1, 5: 5, 16385: 60, 16388: 240, 16408: 1440}  # fake TIMEFRAME_* constants
MISSING_GOLD_DAY = date(2026, 6, 10)


def days(first: date, last: date, skip: date | None = None) -> list[dict]:
    """One rate at server midnight per day. The fake returns them for every timeframe."""
    out, d = [], first
    while d <= last:
        if d != skip:
            server = int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp())
            out.append({"time": server, "open": 1.1, "high": 1.2, "low": 1.0, "close": 1.15})
            out[-1] |= {"tick_volume": 7, "spread": 3}
        d += timedelta(days=1)
    return out


def set_up(fake: FakeMt5) -> None:
    fake.rates["EURUSD"] = days(date(2024, 1, 1), date(2026, 6, 30))
    fake.rates["XAUUSD"] = days(date(2025, 1, 1), date(2026, 6, 30), skip=MISSING_GOLD_DAY)


@pytest.fixture
def env(bridge: RunningBridge, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "metaquotes-demo.json").write_text(json.dumps(PROFILE))
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    monkeypatch.setenv("BT_BROKERS_DIR", str(tmp_path))
    return tmp_path


def run_depth() -> int:
    return cli.main(["mt5", "depth"], now=lambda: NOW)


EXPECTED = [
    "EURUSD M1: 2024-01-01 00:00 Kyiv .. 2026-06-30 00:00 Kyiv, 912 bars, 0 gaps, longest - h",
    "EURUSD M5: 2024-01-01 00:00 Kyiv .. 2026-06-30 00:00 Kyiv, 912 bars, 0 gaps, longest - h",
    "EURUSD H1: 2024-01-01 00:00 Kyiv .. 2026-06-30 00:00 Kyiv, 912 bars, 0 gaps, longest - h",
    "EURUSD H4: 2024-01-01 00:00 Kyiv .. 2026-06-30 00:00 Kyiv, 912 bars, 0 gaps, longest - h",
    "EURUSD D1: 2024-01-01 00:00 Kyiv .. 2026-06-30 00:00 Kyiv, 912 bars, 0 gaps, longest - h",
    "XAUUSD M1: 2025-01-01 00:00 Kyiv .. 2026-06-30 00:00 Kyiv, 545 bars, 1 gaps, longest 48.0 h",
    "XAUUSD M5: 2025-01-01 00:00 Kyiv .. 2026-06-30 00:00 Kyiv, 545 bars, 1 gaps, longest 47.9 h",
    "XAUUSD H1: 2025-01-01 00:00 Kyiv .. 2026-06-30 00:00 Kyiv, 545 bars, 1 gaps, longest 47.0 h",
    "XAUUSD H4: 2025-01-01 00:00 Kyiv .. 2026-06-30 00:00 Kyiv, 545 bars, 1 gaps, longest 44.0 h",
    "XAUUSD D1: 2025-01-01 00:00 Kyiv .. 2026-06-30 00:00 Kyiv, 545 bars, 1 gaps, longest 24.0 h",
]


# AC-1, AC-3, AC-6


@pytest.mark.usefixtures("env")
def test_depth_prints_one_line_per_symbol_and_timeframe(
    bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    set_up(bridge.fake)

    assert run_depth() == 0
    assert capsys.readouterr().out.splitlines() == EXPECTED


# AC-2, edge case 6.1


@pytest.mark.usefixtures("env")
def test_depth_finds_the_oldest_bar_before_local_history(
    bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    set_up(bridge.fake)
    bridge.fake.empty_before_history = True

    assert run_depth() == 0
    assert capsys.readouterr().out.splitlines() == EXPECTED


@pytest.mark.usefixtures("env")
def test_depth_reads_backwards_in_ranges_of_at_most_100000_bars(bridge: RunningBridge) -> None:
    set_up(bridge.fake)
    bridge.fake.empty_before_history = True

    assert run_depth() == 0
    calls = [c for c in bridge.fake.calls if c.name == "copy_rates_range"]
    for c in calls:
        _, tf, start, end = c.args
        assert end - start <= timedelta(minutes=100_000 * BAR_MINUTES[tf])
    m1 = [c for c in calls if c.args[0] == "EURUSD" and c.args[1] == 1]
    assert m1[0].args[3] >= NOW  # the first range ends now
    assert len({c.args[3] for c in m1}) > 10  # 2.5 years of M1 need many ranges
    ends = [c.args[3] for c in m1]
    assert ends == sorted(ends, reverse=True)  # from the newest end backwards


# AC-4


@pytest.mark.usefixtures("env")
def test_symbol_without_bars(
    bridge: RunningBridge, env: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_up(bridge.fake)
    bridge.fake.empty_before_history = True
    bridge.fake.symbols["GBPUSD"] = {"volume_min": 0.01, "digits": 5, "filling_mode": 1}
    profile = PROFILE | {"symbols": {"EURUSD": "EURUSD", "GBPUSD": "GBPUSD", "XAUUSD": "XAUUSD"}}
    (env / "metaquotes-demo.json").write_text(json.dumps(profile))

    assert run_depth() == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:5] == EXPECTED[:5]
    assert lines[5:10] == [f"GBPUSD {tf}: no bars" for tf in ("M1", "M5", "H1", "H4", "D1")]
    assert lines[10:] == EXPECTED[5:]


# AC-5


def test_bridge_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    (tmp_path / "metaquotes-demo.json").write_text(json.dumps(PROFILE))
    monkeypatch.setenv("MT5_BRIDGE_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("BT_BROKERS_DIR", str(tmp_path))

    assert run_depth() == 1
    captured = capsys.readouterr()
    assert captured.err.strip() == f"MT5 bridge unavailable at 127.0.0.1:{port}"
    assert captured.out == ""


# AC-2: a hole in the data longer than one range, but shorter than two (plan 1.2)


def test_bar_times_reads_across_a_hole_longer_than_one_range(bridge: RunningBridge) -> None:
    older = days(date(2025, 6, 1), date(2025, 7, 20))
    newer = days(date(2025, 10, 28), date(2026, 6, 30))  # 100 days without bars before it
    bridge.fake.rates["EURUSD"] = older + newer
    bridge.fake.empty_before_history = True
    mt5 = Mt5(BridgeClient(bridge.url), BrokerProfile.model_validate(PROFILE))

    times = bar_times(mt5, "EURUSD", "M1", NOW)  # one M1 range is about 69 days

    assert len(times) == len(older) + len(newer)
    assert times == sorted(times)
