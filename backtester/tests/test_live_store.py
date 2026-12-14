"""The live-run state (B3-live-runner D-2, AC-8, AC-25, AC-35, AC-48 storage)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from backtester.adapters.storage.live_runs import SqliteLiveRuns
from backtester.adapters.storage.ulid import ulid
from backtester.app.live import StopRequest

T0 = datetime(2026, 12, 14, 9, 0, 30, tzinfo=UTC)
CONFIG = {"type": "sample_ma_cross", "instruments": ["EURUSD"]}


def run_id(n: int) -> str:
    return ulid(1_800_000_000_000 + n, bytes(10))


@pytest.fixture
def runs(tmp_path: Path) -> SqliteLiveRuns:
    return SqliteLiveRuns(tmp_path / "db" / "catalog.sqlite")


def create(runs: SqliteLiveRuns, n: int, mode: str = "live") -> int:
    return runs.create(
        run_id(n), mode=mode, config=CONFIG, name="ma", requester="admin",
        warmup_from="2026-11-01", login=7, server="S", seed=3, now=T0,
    )  # fmt: skip


def test_a_new_row_is_starting_with_its_facts_and_a_unique_magic(runs: SqliteLiveRuns) -> None:
    first, second = create(runs, 1), create(runs, 2, "signal")
    assert first != second
    row = runs.get(run_id(1))
    assert row is not None
    assert (row.status, row.mode, row.config, row.requester, row.warmup_from) == (
        "starting", "live", CONFIG, "admin", "2026-11-01",
    )  # fmt: skip
    assert (row.magic, row.login, row.server, row.seed, row.started_utc) == (
        first, 7, "S", 3, None,
    )  # fmt: skip
    assert runs.get(run_id(9)) is None


def test_ac_16_the_signals_flag_is_kept_and_defaults_off(runs: SqliteLiveRuns) -> None:
    create(runs, 1)
    runs.create(
        run_id(2), mode="live", config=CONFIG, name="ma", requester="admin",
        warmup_from="2026-11-01", login=7, server="S", seed=3, now=T0, signals=True,
    )  # fmt: skip
    first, second = runs.get(run_id(1)), runs.get(run_id(2))
    assert first is not None and second is not None
    assert (first.signals, second.signals) == (False, True)
    assert [r.signals for r in runs.all()] == [False, True]


def test_events_ac_16_a_schema_9_table_gains_the_signals_flag_off_for_its_rows(
    tmp_path: Path,
) -> None:
    path = tmp_path / "db" / "catalog.sqlite"
    first = SqliteLiveRuns(path)
    create(first, 1)
    first.close()
    old = sqlite3.connect(path, isolation_level=None)  # as schema 9 made it
    old.execute("ALTER TABLE live_runs DROP COLUMN signals")
    old.execute("PRAGMA user_version = 9")
    old.close()
    runs = SqliteLiveRuns(path)
    try:
        row = runs.get(run_id(1))
        assert row is not None and row.signals is False
        create(runs, 2)
        assert [r.signals for r in runs.all()] == [False, False]
    finally:
        runs.close()
    db = sqlite3.connect(path)
    try:
        columns = [c[1] for c in db.execute("PRAGMA table_info(live_runs)")]
        assert columns.count("signals") == 1
    finally:
        db.close()


def test_ac_8_an_abandoned_run_is_never_claimed(runs: SqliteLiveRuns) -> None:
    create(runs, 1)
    assert runs.abandon(run_id(1), T0 + timedelta(seconds=30))
    assert not runs.claim(run_id(1), T0 + timedelta(seconds=31))
    row = runs.get(run_id(1))
    assert row is not None and row.status == "abandoned" and row.started_utc is None
    assert runs.active() == []


def test_ac_8_a_claimed_run_cannot_be_abandoned_and_is_claimed_once(
    runs: SqliteLiveRuns,
) -> None:
    create(runs, 1)
    assert runs.claim(run_id(1), T0)
    assert not runs.claim(run_id(1), T0 + timedelta(seconds=5))
    assert not runs.abandon(run_id(1), T0 + timedelta(seconds=6))
    row = runs.get(run_id(1))
    assert row is not None and row.status == "running" and row.started_utc == T0


def test_active_lists_starting_and_running_in_start_order(runs: SqliteLiveRuns) -> None:
    for n in (1, 2, 3):
        create(runs, n)
    runs.claim(run_id(2), T0)
    runs.finish(run_id(3), "failed", "boom", T0)
    assert [r.run_id for r in runs.active()] == [run_id(1), run_id(2)]
    assert [r.status for r in runs.all()] == ["starting", "running", "failed"]


def test_a_stop_is_asked_once_for_a_running_run_and_taken_once(runs: SqliteLiveRuns) -> None:
    create(runs, 1)
    assert not runs.request_stop(run_id(1), True, T0)  # not running yet
    runs.claim(run_id(1), T0)
    assert runs.stop_request(run_id(1)) is None
    assert runs.request_stop(run_id(1), True, T0 + timedelta(seconds=1))
    assert not runs.request_stop(run_id(1), False, T0 + timedelta(seconds=2))
    assert runs.stop_request(run_id(1)) == StopRequest(keep_positions=True)
    runs.stop_taken(run_id(1), T0 + timedelta(seconds=3))
    runs.stop_taken(run_id(1), T0 + timedelta(seconds=9))
    taken = runs._db.execute("SELECT stop_taken_utc FROM live_runs").fetchone()[0]
    assert taken == "2026-12-14T09:00:33Z"


def test_finish_ends_an_active_run_once(runs: SqliteLiveRuns) -> None:
    create(runs, 1)
    runs.claim(run_id(1), T0)
    assert runs.finish(run_id(1), "stopped", None, T0)
    assert not runs.finish(run_id(1), "failed", "late", T0)
    row = runs.get(run_id(1))
    assert row is not None and (row.status, row.error) == ("stopped", None)


def test_ac_35_a_running_row_keeps_what_a_resume_needs_across_opens(tmp_path: Path) -> None:
    path = tmp_path / "db" / "catalog.sqlite"
    first = SqliteLiveRuns(path)
    magic = create(first, 1, "signal")
    first.claim(run_id(1), T0)
    first.close()
    row = SqliteLiveRuns(path).get(run_id(1))
    assert row is not None
    assert (row.status, row.mode, row.requester, row.started_utc, row.warmup_from) == (
        "running", "signal", "admin", T0, "2026-11-01",
    )  # fmt: skip
    assert (row.config, row.name, row.magic) == (CONFIG, "ma", magic)


def test_an_event_is_stored_in_the_feed(runs: SqliteLiveRuns) -> None:
    runs.add(
        {
            "type": "live_run.status", "time_utc": "2026-12-14T09:00:30Z", "job_id": None,
            "run_id": run_id(1), "requester": "admin",
            "data": {"status": "started", "mode": "live"},
        }
    )  # fmt: skip
    stored = runs._db.execute("SELECT type, job_id, run_id, data_json FROM events").fetchall()
    assert stored == [("live_run.status", None, run_id(1), '{"status":"started","mode":"live"}')]


def test_the_heartbeat_is_read_back(runs: SqliteLiveRuns) -> None:
    assert runs.last_heartbeat() is None
    runs.heartbeat(T0)
    assert runs.last_heartbeat() == T0
