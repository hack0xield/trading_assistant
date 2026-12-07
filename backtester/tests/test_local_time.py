"""Times for people in `BT_TIMEZONE`, or UTC without it (B1-walking-skeleton AC-40, AC-41)."""

import json
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from conftest import RunningBridge

from backtester.domain.market.broker import format_time
from backtester.entrypoints import cli

NEW_YORK = ZoneInfo("America/New_York")
WINTER = datetime(2026, 1, 15, 15, 4, 5, tzinfo=UTC)  # EST, UTC-5
SUMMER = datetime(2026, 7, 1, 9, 0, 30, tzinfo=UTC)  # EDT, UTC-4
PROFILE = {
    "id": "metaquotes-demo",
    "mt5_server": "MetaQuotes-Demo",
    "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
    "symbols": {"EURUSD": "EURUSD"},
    "demo_expiry": {"rule": "r", "source": "s"},
}


# AC-40, edge case 6.12


def test_new_york_winter_and_summer_show_their_own_offsets() -> None:
    assert format_time(WINTER, NEW_YORK) == "2026-01-15 10:04:05 -05:00"
    assert format_time(SUMMER, NEW_YORK) == "2026-07-01 05:00:30 -04:00"


def test_kyiv() -> None:
    kyiv = ZoneInfo("Europe/Kyiv")
    assert format_time(WINTER, kyiv) == "2026-01-15 17:04:05 +02:00"
    assert format_time(SUMMER, kyiv) == "2026-07-01 12:00:30 +03:00"


def test_without_seconds() -> None:
    assert format_time(WINTER, NEW_YORK, seconds=False) == "2026-01-15 10:04 -05:00"


def test_half_hour_offset() -> None:
    assert format_time(WINTER, ZoneInfo("Asia/Kolkata")) == "2026-01-15 20:34:05 +05:30"


# AC-41


def test_no_zone_is_utc() -> None:
    assert format_time(WINTER, None) == "2026-01-15 15:04:05 +00:00"


def test_display_zone_unset_or_empty_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BT_TIMEZONE", raising=False)
    assert cli.display_zone() is None
    monkeypatch.setenv("BT_TIMEZONE", "")
    assert cli.display_zone() is None


def test_display_zone_reads_the_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BT_TIMEZONE", "America/New_York")
    assert cli.display_zone() == NEW_YORK


@pytest.mark.parametrize("value", ["Mars/Olympus", "../etc/passwd", "Etc/GMT+15"])
def test_unknown_zone_exits_1_before_any_bridge_call(
    value: str,
    bridge: RunningBridge,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "metaquotes-demo.json").write_text(json.dumps(PROFILE))
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    monkeypatch.setenv("BT_BROKERS_DIR", str(tmp_path))
    monkeypatch.setenv("BT_TIMEZONE", value)
    before = bridge.fake.names()

    code = cli.main(["mt5", "info"], now=lambda: SUMMER)

    assert code == 1
    assert capsys.readouterr().err == f"unknown time zone in BT_TIMEZONE: {value}\n"
    assert bridge.fake.names() == before


def test_info_shows_its_time_in_bt_timezone(
    bridge: RunningBridge,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "metaquotes-demo.json").write_text(json.dumps(PROFILE))
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    monkeypatch.setenv("BT_BROKERS_DIR", str(tmp_path))
    monkeypatch.setenv("BT_TIMEZONE", "America/New_York")

    mono = [0.0]  # the market looks closed: no new tick before the 120 s wait ends

    def sleep(seconds: float) -> None:
        mono[0] += seconds

    cli.main(["mt5", "info"], now=lambda: SUMMER, sleep=sleep, monotonic=lambda: mono[0])

    assert "profile=metaquotes-demo (2026-07-01 05:00:30 -04:00)" in capsys.readouterr().out
