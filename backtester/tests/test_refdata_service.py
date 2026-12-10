"""The `refdata` service (B1-reference-data AC-38, AC-39, AC-52, plan 1.13; B1-market-data AC-45,
AC-46, plan 1.12)."""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import fields
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from conftest import RunningBridge
from fakes import MemoryClient, calendar_rows, store_calendar

from backtester.adapters.mt5.client import Mt5
from backtester.adapters.mt5.terminal import Mt5Terminal
from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.app.specs import check_account
from backtester.domain.market.broker import ServerTimeRule
from backtester.entrypoints import refdata

PROJECT = Path(__file__).resolve().parents[1]
RULE = ServerTimeRule(zone="Europe/Athens")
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
        "BT_CACHE_DIR": str(tmp_path / "cache"),
        "MT5_LOGIN": "5012345",
        "MT5_SERVER": "MetaQuotes-Demo",
        "MT5_BRIDGE_URL": "http://127.0.0.1:9",
    }
    for k, v in values.items():
        monkeypatch.setenv(k, v)
    # A calendar that covers 2026-11, the last ended month at NOW, so no rebuild is due.
    rows = calendar_rows(["EURUSD"], RULE, date(2026, 11, 1), date(2026, 11, 30))
    store_calendar(FileDatasetStore(tmp_path / "datasets"), "metaquotes-demo", rows, NOW)
    return values


def on_memory(service: refdata.Service, bridge: RunningBridge) -> refdata.Service:
    """`service` with its terminals on the bridge in this process, so no socket is opened."""

    class OnMemory(refdata.Service):
        def terminal(self) -> Mt5Terminal:
            terminal = Mt5Terminal(Mt5(MemoryClient(bridge.bridge), self.profile))  # type: ignore[arg-type]
            check_account(terminal, self.login, self.server)
            return terminal

    return OnMemory(**{f.name: getattr(service, f.name) for f in fields(service)})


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


@pytest.mark.slow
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
    del bridge.fake.symbols["EURUSD"]
    clock = Clock(NOW)
    service = on_memory(refdata.setup(clock.now()), bridge)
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
    older_bridge(bridge, monkeypatch)
    clock = Clock(NOW)
    service = on_memory(refdata.setup(clock.now()), bridge)
    refdata.serve(service, clock.now, refdata.threading.Event(), 3, clock.wait)
    found = lines(capsys)
    assert [(x["time"], x["outcome"], x["error"]) for x in found] == [
        (t, "failed", "MT5 bridge sent an unexpected answer: symbols")
        for t in ("2026-12-08T14:00:00Z", "2026-12-08T14:15:00Z", "2026-12-08T14:30:00Z")
    ]
    assert service.catalog.last_snapshot("metaquotes-demo") is None


@pytest.mark.slow
def test_bridge_down_is_a_failed_attempt_not_an_exit(env: dict, capsys) -> None:
    clock = Clock(NOW)
    service = refdata.setup(clock.now())
    refdata.serve(service, clock.now, refdata.threading.Event(), 1, clock.wait)
    [line] = lines(capsys)
    assert line["outcome"] == "failed" and "MT5 bridge" in line["error"]


def test_a_success_today_waits_for_00_30(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    clock = Clock(NOW)
    refdata.setup(clock.now()).catalog.snapshot_succeeded(
        "metaquotes-demo", NOW - timedelta(hours=1)
    )
    service = on_memory(refdata.setup(clock.now()), bridge)
    refdata.serve(service, clock.now, refdata.threading.Event(), 1, clock.wait)
    [line] = lines(capsys)
    assert line["time"] == "2026-12-09T00:30:00Z"


def test_health_needs_a_snapshot_within_25_hours(env: dict) -> None:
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


@pytest.mark.slow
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


# B1-market-data AC-45, AC-46: the monthly calendar rebuild


def lagging(env: dict) -> None:
    """The profile has no calendar version, so the rebuild is due."""
    shutil.rmtree(Path(env["BT_DATASETS_DIR"]) / "trading_calendar")


def m1_rates(first: datetime, last: datetime) -> list[dict]:
    """M1 rates every minute on weekdays, timed in server wall time counted as UTC."""
    out, t = [], first
    while t < last:
        if t.weekday() < 5:
            out.append({"time": int(t.timestamp()), "open": 1.1, "high": 1.1, "low": 1.1}
                       | {"close": 1.1, "tick_volume": 1, "spread": 1})  # fmt: skip
        t += timedelta(minutes=1)
    return out


def bridge_ops(bridge: RunningBridge) -> list[str]:
    lines = bridge.out.getvalue().splitlines()
    return [json.loads(line)["op"] for line in lines if '"op"' in line]


def events(found: list[dict], event: str) -> list[dict]:
    return [x for x in found if x["event"] == event]


@pytest.mark.slow
def test_a_lagging_calendar_is_rebuilt_after_the_snapshot(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    lagging(env)
    bridge.fake.empty_before_history = True
    # 2026-11-02 00:00 server = 2026-11-01 22:00 UTC, a Monday.
    bridge.fake.rates["EURUSD"] = m1_rates(datetime(2026, 11, 2, tzinfo=UTC), NOW)
    clock = Clock(NOW)
    service = refdata.setup(clock.now())
    refdata.serve(service, clock.now, refdata.threading.Event(), 2, clock.wait)
    found = lines(capsys)
    assert [(x["time"], x["event"], x["outcome"]) for x in found] == [
        ("2026-12-08T14:00:00Z", "snapshot", "stored"),
        ("2026-12-08T14:00:00Z", "calendar", "stored"),
        ("2026-12-09T00:30:00Z", "snapshot", "unchanged"),
    ]
    assert events(found, "calendar")[0] == {
        "time": "2026-12-08T14:00:00Z",
        "event": "calendar",
        "profile": "metaquotes-demo",
        "outcome": "stored",
        "version": 1,
    }
    [info] = service.store.versions("trading_calendar", "metaquotes-demo")
    assert RULE.to_server(info.last_utc).date() == date(2026, 11, 30)
    month = Path(env["BT_CACHE_DIR"]) / "metaquotes-demo" / "EURUSD" / "M1" / "2026-11.parquet"
    assert month.is_file()


def test_a_covered_calendar_is_not_rebuilt(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    clock = Clock(NOW)
    service = on_memory(refdata.setup(clock.now()), bridge)
    refdata.serve(service, clock.now, refdata.threading.Event(), 2, clock.wait)
    assert events(lines(capsys), "calendar") == []
    assert "bars" not in bridge_ops(bridge)


def test_a_failed_snapshot_makes_no_rebuild(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    # Spec 6.21.
    lagging(env)
    del bridge.fake.symbols["EURUSD"]
    clock = Clock(NOW)
    service = on_memory(refdata.setup(clock.now()), bridge)
    refdata.serve(service, clock.now, refdata.threading.Event(), 2, clock.wait)
    found = lines(capsys)
    assert events(found, "calendar") == []
    assert [x["outcome"] for x in events(found, "snapshot")] == ["failed", "failed"]
    assert "bars" not in bridge_ops(bridge)


def test_a_failed_rebuild_is_retried_every_15_min_that_utc_day(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    lagging(env)
    bridge.fake.empty_before_history = True  # no rates: the rebuild finds no bars
    start = datetime(2026, 12, 8, 23, 20, tzinfo=UTC)
    clock = Clock(start)
    service = on_memory(refdata.setup(clock.now()), bridge)
    refdata.serve(service, clock.now, refdata.threading.Event(), 4, clock.wait)
    found = lines(capsys)
    assert [(x["time"], x["event"], x["outcome"]) for x in found] == [
        ("2026-12-08T23:20:00Z", "snapshot", "stored"),
        ("2026-12-08T23:20:00Z", "calendar", "failed"),
        ("2026-12-08T23:35:00Z", "calendar", "failed"),
        ("2026-12-08T23:50:00Z", "calendar", "failed"),
        # 00:05 is another UTC day: no retry; the next day's snapshot starts over (spec 6.16).
        ("2026-12-09T00:30:00Z", "snapshot", "unchanged"),
        ("2026-12-09T00:30:00Z", "calendar", "failed"),
    ]
    assert events(found, "calendar")[0]["error"] == (
        "no M1 bars for any symbol of broker profile metaquotes-demo"
    )
    # AC-46: the health check still reads only the snapshot.
    assert refdata.main(["--health"], now=clock.now) == 0


@pytest.mark.slow
def test_a_rebuild_on_another_account_fails_and_stores_nothing(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    lagging(env)
    clock = Clock(NOW)
    service = refdata.setup(clock.now())
    bridge.fake.rates["EURUSD"] = m1_rates(datetime(2026, 11, 2, tzinfo=UTC), NOW)
    monkeypatch.setattr(service, "login", 777)
    assert service.rebuild(NOW) is False
    [line] = lines(capsys)
    assert line["error"] == (
        "the terminal is logged in to 5012345 on MetaQuotes-Demo, not 777 on MetaQuotes-Demo"
    )
    assert service.store.versions("trading_calendar", "metaquotes-demo") == []


def test_setup_needs_the_calendar_definition(env: dict, monkeypatch, tmp_path: Path, capsys):
    definitions = tmp_path / "definitions"
    definitions.mkdir()
    shutil.copy(PROJECT / "datasets" / "instrument_specs.json", definitions)
    monkeypatch.setenv("BT_DEFINITIONS_DIR", str(definitions))
    assert refdata.main([], now=lambda: NOW) == 1
    [line] = lines(capsys)
    assert line["error"] == "unknown dataset: trading_calendar"


def test_a_slow_failed_rebuild_waits_15_min_after_it_ends(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    # AC-46: the retry counts from the end of the failed rebuild, which can take an hour.
    lagging(env)
    bridge.fake.empty_before_history = True
    clock = Clock(NOW)
    service = on_memory(refdata.setup(clock.now()), bridge)
    real = service.rebuild
    started: list[datetime] = []

    def slow(now: datetime) -> bool:
        started.append(clock.t)
        clock.t += timedelta(minutes=20)
        return real(now)

    monkeypatch.setattr(service, "rebuild", slow)
    refdata.serve(service, clock.now, refdata.threading.Event(), 2, clock.wait)
    assert started == [NOW, NOW + timedelta(minutes=35)]


def test_a_failed_rebuild_ending_after_midnight_is_not_retried_that_night(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    lagging(env)
    bridge.fake.empty_before_history = True
    clock = Clock(datetime(2026, 12, 8, 23, 50, tzinfo=UTC))
    service = on_memory(refdata.setup(clock.now()), bridge)
    real = service.rebuild
    started: list[datetime] = []

    def slow(now: datetime) -> bool:
        started.append(clock.t)
        clock.t += timedelta(minutes=20)
        return real(now)

    monkeypatch.setattr(service, "rebuild", slow)
    refdata.serve(service, clock.now, refdata.threading.Event(), 2, clock.wait)
    # No retry on 2026-12-08 once it ended. 2026-12-09 has no snapshot yet, so it snapshots at
    # once (B1-reference-data AC-38) and the rebuild starts over after it (spec 6.16).
    found = lines(capsys)
    assert [(x["time"], x["event"]) for x in found] == [
        ("2026-12-08T23:50:00Z", "snapshot"),
        ("2026-12-08T23:50:00Z", "calendar"),
        ("2026-12-09T00:10:00Z", "snapshot"),
        ("2026-12-09T00:10:00Z", "calendar"),
    ]
    assert started == [datetime(2026, 12, 8, 23, 50, tzinfo=UTC),
                       datetime(2026, 12, 9, 0, 10, tzinfo=UTC)]  # fmt: skip


def test_after_a_rebuild_that_ends_after_midnight_a_failed_snapshot_makes_no_rebuild(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    # Spec 6.21, AC-45: a rebuild runs only after that UTC day's snapshot succeeded.
    lagging(env)
    bridge.fake.empty_before_history = True
    clock = Clock(datetime(2026, 12, 8, 23, 50, tzinfo=UTC))
    service = on_memory(refdata.setup(clock.now()), bridge)
    real = service.rebuild

    def slow_then_snapshots_fail(now: datetime) -> bool:
        clock.t += timedelta(minutes=20)
        ok = real(now)
        bridge.fake.symbols.pop("EURUSD", None)
        return ok

    monkeypatch.setattr(service, "rebuild", slow_then_snapshots_fail)
    refdata.serve(service, clock.now, refdata.threading.Event(), 4, clock.wait)
    found = lines(capsys)
    assert [(x["time"], x["event"], x["outcome"]) for x in found] == [
        ("2026-12-08T23:50:00Z", "snapshot", "stored"),
        ("2026-12-08T23:50:00Z", "calendar", "failed"),
        ("2026-12-09T00:10:00Z", "snapshot", "failed"),
        ("2026-12-09T00:25:00Z", "snapshot", "failed"),
        ("2026-12-09T00:40:00Z", "snapshot", "failed"),
    ]


@pytest.mark.slow
def test_a_corrupt_cached_month_fails_the_rebuild_without_stopping_the_service(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    lagging(env)
    bridge.fake.rates["EURUSD"] = m1_rates(datetime(2026, 11, 2, tzinfo=UTC), NOW)
    month = Path(env["BT_CACHE_DIR"]) / "metaquotes-demo" / "EURUSD" / "M1" / "2026-11.parquet"
    month.parent.mkdir(parents=True)
    month.write_bytes(b"not parquet")
    clock = Clock(NOW)
    service = refdata.setup(clock.now())
    assert service.rebuild(NOW) is False
    [line] = lines(capsys)
    assert (line["event"], line["outcome"]) == ("calendar", "failed")
    assert "Parquet magic bytes not found" in line["error"]


def test_an_unreadable_calendar_store_is_a_failed_rebuild_not_an_exit(
    env: dict, bridge: RunningBridge, monkeypatch, capsys
) -> None:
    clock = Clock(NOW)
    service = on_memory(refdata.setup(clock.now()), bridge)

    real = service.store.versions

    def versions(name: str, *args: object) -> object:
        if name == "trading_calendar":
            raise OSError("disk gone")
        return real(name, *args)  # type: ignore[arg-type]

    monkeypatch.setattr(service.store, "versions", versions)
    refdata.serve(service, clock.now, refdata.threading.Event(), 1, clock.wait)
    found = lines(capsys)
    assert [(x["event"], x["outcome"]) for x in found] == [
        ("snapshot", "stored"),
        ("calendar", "failed"),
    ]
    assert found[1]["error"] == "disk gone"
