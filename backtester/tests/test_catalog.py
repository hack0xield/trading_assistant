"""SQLite: MT5 accounts (B1-walking-skeleton AC-11, D-3, 6.6) and specs snapshots
(B1-reference-data AC-37, plan 1.13)."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backtester.adapters.storage.catalog import SCHEMA, SqliteCatalog

ADDED = datetime(2026, 12, 7, 10, 2, 11, tzinfo=UTC)


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "db" / "backtester.sqlite3"


def test_account_round_trip(db: Path) -> None:
    catalog = SqliteCatalog(db)
    assert catalog.account_profile(5012345, "MetaQuotes-Demo") is None
    catalog.add_account(5012345, "MetaQuotes-Demo", "metaquotes-demo", ADDED)
    assert catalog.account_profile(5012345, "MetaQuotes-Demo") == "metaquotes-demo"
    assert catalog.account_profile(5012345, "Other-Server") is None
    assert catalog.account_profile(1, "MetaQuotes-Demo") is None


def test_account_row_holds_the_time_added_in_utc(db: Path) -> None:
    SqliteCatalog(db).add_account(5012345, "MetaQuotes-Demo", "metaquotes-demo", ADDED)
    rows = sqlite3.connect(db).execute("SELECT * FROM mt5_accounts").fetchall()
    assert rows == [(5012345, "MetaQuotes-Demo", "metaquotes-demo", "2026-12-07T10:02:11Z")]


def test_second_account_insert_keeps_the_first_row(db: Path) -> None:
    a, b = SqliteCatalog(db), SqliteCatalog(db)
    a.add_account(5012345, "MetaQuotes-Demo", "first", ADDED)
    b.add_account(5012345, "MetaQuotes-Demo", "second", ADDED)
    assert a.account_profile(5012345, "MetaQuotes-Demo") == "first"


# B1-reference-data AC-37, plan 1.13


def test_opening_drops_the_instruments_table(db: Path) -> None:
    db.parent.mkdir(parents=True)
    old = sqlite3.connect(db)
    old.execute(
        "CREATE TABLE instruments (profile_id TEXT, symbol TEXT, digits INTEGER, "
        "contract_size REAL, currency_profit TEXT, read_utc TEXT)"
    )
    old.execute("INSERT INTO instruments VALUES ('p', 'EURUSD', 5, 100000.0, 'USD', 'x')")
    old.commit()
    old.close()
    SqliteCatalog(db)
    tables = {r[0] for r in sqlite3.connect(db).execute("SELECT name FROM sqlite_master")}
    assert "instruments" not in tables
    assert {"mt5_accounts", "specs_snapshots"} <= tables


def test_snapshot_success_round_trip(db: Path) -> None:
    catalog = SqliteCatalog(db)
    assert catalog.last_snapshot("metaquotes-demo") is None
    catalog.snapshot_succeeded("metaquotes-demo", ADDED)
    later = datetime(2026, 12, 8, 0, 30, 1, tzinfo=UTC)
    catalog.snapshot_succeeded("metaquotes-demo", later)
    assert SqliteCatalog(db).last_snapshot("metaquotes-demo") == later
    assert catalog.last_snapshot("other") is None


def test_kept_across_opens(db: Path) -> None:
    first = SqliteCatalog(db)
    first.add_account(1, "S", "p", ADDED)
    first.close()
    assert SqliteCatalog(db).account_profile(1, "S") == "p"


def test_wal_mode_and_schema_version(db: Path) -> None:
    SqliteCatalog(db)
    conn = sqlite3.connect(db)
    assert conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert conn.execute("PRAGMA user_version").fetchone() == (11,)  # B3-live-runner 2.3


def test_schema_6_jobs_table_gains_origin_and_save_as(db: Path) -> None:
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    schema_6 = SCHEMA.replace(",\n    origin_json TEXT,\n    save_as TEXT", "")
    assert schema_6 != SCHEMA
    conn.executescript(schema_6)
    conn.execute(
        "INSERT INTO jobs (job_id, status, type, name, config_json, from_day, to_day, seed, "
        "accept_short_history, requester, request_sha256, created_utc) "
        "VALUES ('J1', 'queued', 't', 'n', '{}', 'a', 'b', 0, 0, 'r', 'h', 'c')"
    )
    conn.execute("PRAGMA user_version = 6")
    conn.commit()
    conn.close()
    SqliteCatalog(db).close()
    conn = sqlite3.connect(db)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
    assert {"origin_json", "save_as"} <= columns
    assert conn.execute("SELECT origin_json, save_as FROM jobs").fetchone() == (None, None)
    assert conn.execute("PRAGMA user_version").fetchone() == (11,)


def test_schema_7_runs_table_gains_mode_and_status_as_backtest_and_done(db: Path) -> None:
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    added = ",\n    run_mode TEXT NOT NULL DEFAULT 'backtest'"
    added += ",\n    run_status TEXT NOT NULL DEFAULT 'done'"
    schema_7 = SCHEMA.replace(added, "").replace(",\n    replay_of TEXT\n);", "\n);", 1)
    assert schema_7 != SCHEMA
    conn.executescript(schema_7)
    conn.execute(
        "INSERT INTO runs VALUES ('R1', 'c', 't', 'n', 'S', 'M1', 'a', 'b', 'admin', 'h', 1, 2.0)"
    )
    conn.execute("PRAGMA user_version = 7")
    conn.commit()
    conn.close()
    SqliteCatalog(db).close()
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT run_mode, run_status FROM runs").fetchone() == ("backtest", "done")
    assert conn.execute("PRAGMA user_version").fetchone() == (11,)


def test_schema_10_gains_replay_columns(db: Path) -> None:
    """B3-drift-check AC-19: `runs.replay_of`, and the jobs' `replay_of` and `replay_json`."""
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    schema_10 = SCHEMA.replace(",\n    replay_of TEXT\n);", "\n);", 1)
    schema_10 = schema_10.replace(",\n    replay_of TEXT,\n    replay_json TEXT", "")
    assert schema_10.count("replay") == 0
    conn.executescript(schema_10)
    conn.execute(
        "INSERT INTO runs VALUES ('R1', 'c', 't', 'n', 'S', 'M1', 'a', 'b', 'admin', 'h', 1, 2.0, "
        "'backtest', 'done')"
    )
    conn.execute("PRAGMA user_version = 10")
    conn.commit()
    conn.close()
    SqliteCatalog(db).close()
    conn = sqlite3.connect(db)
    jobs = {row[1] for row in conn.execute("PRAGMA table_info(jobs)")}
    assert {"replay_of", "replay_json"} <= jobs
    assert conn.execute("SELECT replay_of FROM runs").fetchone() == (None,)
    assert conn.execute("PRAGMA user_version").fetchone() == (11,)
