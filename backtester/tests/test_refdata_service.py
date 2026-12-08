"""The `refdata` service (B1-reference-data AC-38, AC-39, AC-52, plan 1.13)."""

import json
import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import RunningBridge

from backtester.entrypoints import refdata

PROJECT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 8, 14, tzinfo=UTC)
PROFILE = {
    "id": "metaquotes-demo",
    "mt5_server": "MetaQuotes-Demo",
    "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
    "symbols": {"EURUSD": "EURUSD"},
    "demo_expiry": {"rule": "r", "source": "s"},
}


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    brokers = tmp_path / "brokers"
    brokers.mkdir()
    (brokers / "metaquotes-demo.json").write_text(json.dumps(PROFILE))
    values = {
        "BT_BROKERS_DIR": str(brokers),
        "BT_DEFINITIONS_DIR": str(PROJECT / "datasets"),
        "BT_DATASETS_DIR": str(tmp_path / "datasets"),
        "BT_DB_PATH": str(tmp_path / "db" / "backtester.sqlite3"),
        "MT5_LOGIN": "5012345",
        "MT5_SERVER": "MetaQuotes-Demo",
        "MT5_BRIDGE_URL": "http://127.0.0.1:9",
    }
    for k, v in values.items():
        monkeypatch.setenv(k, v)
    return values


def lines(capsys: pytest.CaptureFixture[str]) -> list[dict]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


class Clock:
    """A clock that `wait` moves forward, so the loop never sleeps."""

    def __init__(self, t: datetime) -> None:
        self.t = t

    def now(self) -> datetime:
        return self.t

    def wait(self, seconds: float) -> bool:
        self.t += timedelta(seconds=seconds)
        return False


# plan 1.13: unusable settings exit 1


@pytest.mark.parametrize(
    ("var", "value", "error"),
    [
        ("MT5_LOGIN", "", "MT5_LOGIN and MT5_SERVER must be set"),
        ("MT5_LOGIN", "abc", "MT5_LOGIN must be a number"),
        ("MT5_SERVER", "Nobody-Demo", "no broker profile for server Nobody-Demo"),
    ],
)
def test_unusable_settings_exit_1(
    env: dict, monkeypatch: pytest.MonkeyPatch, capsys, var: str, value: str, error: str
) -> None:
    monkeypatch.setenv(var, value)
    assert refdata.main([], now=lambda: NOW) == 1
    [line] = lines(capsys)
    assert (line["event"], line["outcome"], line["error"]) == ("start", "failed", error)


def test_a_database_it_cannot_open_exits_1(env: dict, monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("BT_DB_PATH", str(tmp_path / "file" / "db.sqlite3"))
    assert refdata.main([], now=lambda: NOW) == 1


# AC-38, AC-39, AC-52


def test_a_snapshot_at_start_then_daily(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    clock = Clock(NOW)
    service = refdata.setup(clock.now())
    refdata.serve(service, clock.now, refdata.threading.Event(), 2, clock.wait)
    found = lines(capsys)
    assert [(x["time"], x["outcome"]) for x in found] == [
        ("2026-12-08T14:00:00Z", "stored"),
        ("2026-12-09T00:30:00Z", "unchanged"),
    ]
    assert found[0]["version"] == 1 and found[0]["profile"] == "metaquotes-demo"
    assert service.catalog.last_snapshot("metaquotes-demo") == clock.t


def test_a_failed_snapshot_is_logged_and_retried_every_15_min(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    del bridge.fake.symbols["EURUSD"]
    clock = Clock(NOW)
    service = refdata.setup(clock.now())
    refdata.serve(service, clock.now, refdata.threading.Event(), 3, clock.wait)
    found = lines(capsys)
    assert [(x["time"], x["outcome"]) for x in found] == [
        ("2026-12-08T14:00:00Z", "failed"),
        ("2026-12-08T14:15:00Z", "failed"),
        ("2026-12-08T14:30:00Z", "failed"),
    ]
    assert found[0]["error"] == "unknown symbol: EURUSD"


def older_bridge(bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch) -> None:
    """A bridge older than the app: its `symbols` answer lacks the AC-32 properties (6.16)."""
    real = bridge.bridge._op_symbols
    kept = {"name", "known", "last_tick_msc", "digits"}

    def older(args: dict) -> list[dict]:
        return [{k: v for k, v in e.items() if k in kept} for e in real(args)]

    monkeypatch.setattr(bridge.bridge, "_op_symbols", older)


def test_unexpected_answer_from_an_older_bridge_is_retried(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    """AC-39, AC-54, 6.16: the service logs and retries; it does not crash."""
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    older_bridge(bridge, monkeypatch)
    clock = Clock(NOW)
    service = refdata.setup(clock.now())
    refdata.serve(service, clock.now, refdata.threading.Event(), 3, clock.wait)
    found = lines(capsys)
    assert [(x["time"], x["outcome"], x["error"]) for x in found] == [
        (t, "failed", "MT5 bridge sent an unexpected answer: symbols")
        for t in ("2026-12-08T14:00:00Z", "2026-12-08T14:15:00Z", "2026-12-08T14:30:00Z")
    ]
    assert service.catalog.last_snapshot("metaquotes-demo") is None


def test_bridge_down_is_a_failed_attempt_not_an_exit(env: dict, capsys) -> None:
    clock = Clock(NOW)
    service = refdata.setup(clock.now())
    refdata.serve(service, clock.now, refdata.threading.Event(), 1, clock.wait)
    [line] = lines(capsys)
    assert line["outcome"] == "failed" and "MT5 bridge" in line["error"]


def test_a_success_today_waits_for_00_30(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    clock = Clock(NOW)
    refdata.setup(clock.now()).catalog.snapshot_succeeded(
        "metaquotes-demo", NOW - timedelta(hours=1)
    )
    service = refdata.setup(clock.now())
    refdata.serve(service, clock.now, refdata.threading.Event(), 1, clock.wait)
    [line] = lines(capsys)
    assert line["time"] == "2026-12-09T00:30:00Z"


def test_health_needs_a_snapshot_within_25_hours(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    assert refdata.main(["--health"], now=lambda: NOW) == 1
    refdata.setup(NOW).catalog.snapshot_succeeded("metaquotes-demo", NOW)
    assert refdata.main(["--health"], now=lambda: NOW + timedelta(hours=25)) == 0
    assert refdata.main(["--health"], now=lambda: NOW + timedelta(hours=25, seconds=1)) == 1


def test_health_is_per_profile(env: dict, monkeypatch) -> None:
    refdata.setup(NOW).catalog.snapshot_succeeded("other", NOW)
    assert refdata.main(["--health"], now=lambda: NOW) == 1


def test_health_with_unusable_settings(env: dict, monkeypatch) -> None:
    monkeypatch.setenv("MT5_LOGIN", "")
    assert refdata.main(["--health"], now=lambda: NOW) == 1


# plan 1.13: SIGTERM


def test_sigterm_stops_the_service(env: dict) -> None:
    proc = subprocess.Popen(
        [sys.executable, "-m", "backtester.entrypoints.refdata"],
        env=os.environ | env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        first = proc.stdout.readline()  # type: ignore[union-attr]
        assert json.loads(first)["event"] == "start"
        second = proc.stdout.readline()  # type: ignore[union-attr]
        assert json.loads(second)["outcome"] == "failed"  # the bridge is down: retry in 15 min
        started = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=10) == 0
        assert time.monotonic() - started < 5
    finally:
        proc.kill()
