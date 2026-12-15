"""SQLite: MT5 accounts with their broker profiles (D-3), the last instrument specs snapshot
per broker profile (B1-reference-data plan 1.13), and the derived `runs` index (B1-run-store
AC-28; `run_index.py`).

WAL mode, a 5 s busy timeout, and `INSERT OR IGNORE`, so two runs at once keep the first row
(6.6, `backtester/main-spec` 4.2.3).
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from backtester.domain.market.broker import iso_utc

SCHEMA_VERSION = 11
SCHEMA = """
CREATE TABLE IF NOT EXISTS mt5_accounts (
    login INTEGER NOT NULL,
    server TEXT NOT NULL,
    profile_id TEXT NOT NULL,
    added_utc TEXT NOT NULL,
    PRIMARY KEY (login, server)
);
DROP TABLE IF EXISTS instruments;
CREATE TABLE IF NOT EXISTS specs_snapshots (
    profile_id TEXT PRIMARY KEY,
    last_success_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    created_utc TEXT NOT NULL,
    type TEXT NOT NULL,
    name TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    first_day TEXT NOT NULL,
    last_day TEXT NOT NULL,
    requester TEXT NOT NULL,
    record_sha256 TEXT NOT NULL,
    trades INTEGER NOT NULL,
    net_usd REAL NOT NULL,
    run_mode TEXT NOT NULL DEFAULT 'backtest',
    run_status TEXT NOT NULL DEFAULT 'done',
    replay_of TEXT
);
CREATE INDEX IF NOT EXISTS runs_type_name ON runs (type, name);
CREATE INDEX IF NOT EXISTS runs_symbol ON runs (symbol);
CREATE INDEX IF NOT EXISTS runs_requester ON runs (requester);
CREATE INDEX IF NOT EXISTS runs_created ON runs (created_utc);
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    type TEXT NOT NULL,
    name TEXT NOT NULL,
    config_json TEXT NOT NULL,
    from_day TEXT NOT NULL,
    to_day TEXT NOT NULL,
    seed INTEGER NOT NULL,
    accept_short_history INTEGER NOT NULL,
    requester TEXT NOT NULL,
    request_sha256 TEXT NOT NULL,
    created_utc TEXT NOT NULL,
    started_utc TEXT,
    finished_utc TEXT,
    progress TEXT,
    run_id TEXT,
    link TEXT,
    reused INTEGER NOT NULL DEFAULT 0,
    error_code TEXT,
    error TEXT,
    available_from TEXT,
    attempt_run_id TEXT,
    requeued INTEGER NOT NULL DEFAULT 0,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    loaded_utc TEXT,
    overrides_json TEXT,
    rerun_of TEXT,
    origin_json TEXT,
    save_as TEXT,
    replay_of TEXT,
    replay_json TEXT
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs (status, created_utc);
CREATE INDEX IF NOT EXISTS jobs_request ON jobs (request_sha256);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    request_sha256 TEXT NOT NULL,
    job_id TEXT NOT NULL,
    stored_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memory_holds (
    hold_id TEXT PRIMARY KEY,
    estimate_mib INTEGER NOT NULL,
    state TEXT NOT NULL,
    since_utc TEXT NOT NULL,
    renewed_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    time_utc TEXT NOT NULL,
    job_id TEXT,
    run_id TEXT,
    requester TEXT,
    data_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS webhook_cursor (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    event_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS worker_heartbeat (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS live_runs (
    magic INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL UNIQUE,
    mode TEXT NOT NULL,
    status TEXT NOT NULL,
    config_json TEXT NOT NULL,
    name TEXT NOT NULL,
    requester TEXT NOT NULL,
    warmup_from TEXT NOT NULL,
    login INTEGER NOT NULL,
    server TEXT NOT NULL,
    seed INTEGER NOT NULL,
    created_utc TEXT NOT NULL,
    started_utc TEXT,
    claimed_utc TEXT,
    stop_requested_utc TEXT,
    keep_positions INTEGER NOT NULL DEFAULT 0,
    signals INTEGER NOT NULL DEFAULT 0,
    stop_taken_utc TEXT,
    ended_utc TEXT,
    error TEXT
);
CREATE INDEX IF NOT EXISTS live_runs_status ON live_runs (status);
CREATE TABLE IF NOT EXISTS live_heartbeat (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    utc TEXT NOT NULL
);
"""


def _add_columns(db: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    """The columns (name to definition) a table of an older schema lacks. Another connection may
    migrate at the same time, so they are read again under the write lock before any is added."""

    def missing() -> list[str]:
        have = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        return [c for c in columns if c not in have]

    if not missing():
        return
    db.execute("BEGIN IMMEDIATE")
    try:
        for column in missing():
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {columns[column]}")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def migrate(db: sqlite3.Connection) -> None:
    """Add what schemas 6 to 11 added to tables an older version created: the `jobs` columns
    (B4-launcher AC-19) and the `runs` mode and status, which old rows get as `backtest` and
    `done` (B3-live-runner D-1)."""
    _add_columns(
        db, "jobs", {c: "TEXT" for c in ("overrides_json", "rerun_of", "origin_json", "save_as")}
    )
    _add_columns(
        db,
        "runs",
        {
            "run_mode": "TEXT NOT NULL DEFAULT 'backtest'",
            "run_status": "TEXT NOT NULL DEFAULT 'done'",
            "replay_of": "TEXT",
        },
    )
    _add_columns(db, "jobs", {"replay_of": "TEXT", "replay_json": "TEXT"})
    _add_columns(db, "live_runs", {"signals": "INTEGER NOT NULL DEFAULT 0"})


def connect(path: Path) -> sqlite3.Connection:
    """A connection for the job tables: WAL, a 5 s busy timeout, manual transactions; the schema
    is created when missing. One per thread."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5.0, isolation_level=None)
    db.execute("PRAGMA busy_timeout = 5000")
    db.execute("PRAGMA journal_mode = WAL")
    db.executescript(SCHEMA)
    migrate(db)
    db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return db


class SqliteCatalog:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, timeout=5.0, isolation_level=None)
        self._db.execute("PRAGMA busy_timeout = 5000")
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.executescript(SCHEMA)
        migrate(self._db)
        self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        self._db.close()

    def account_profile(self, login: int, server: str) -> str | None:
        row = self._db.execute(
            "SELECT profile_id FROM mt5_accounts WHERE login = ? AND server = ?", (login, server)
        ).fetchone()
        return None if row is None else row[0]

    def add_account(self, login: int, server: str, profile_id: str, added_utc: datetime) -> None:
        self._db.execute(
            "INSERT OR IGNORE INTO mt5_accounts (login, server, profile_id, added_utc) "
            "VALUES (?, ?, ?, ?)",
            (login, server, profile_id, iso_utc(added_utc)),
        )

    def last_snapshot(self, profile_id: str) -> datetime | None:
        """When the profile's last instrument specs snapshot succeeded (AC-52)."""
        row = self._db.execute(
            "SELECT last_success_utc FROM specs_snapshots WHERE profile_id = ?", (profile_id,)
        ).fetchone()
        return None if row is None else datetime.fromisoformat(row[0]).astimezone(UTC)

    def snapshot_succeeded(self, profile_id: str, utc: datetime) -> None:
        self._db.execute(
            "INSERT INTO specs_snapshots (profile_id, last_success_utc) VALUES (?, ?) "
            "ON CONFLICT (profile_id) "
            "DO UPDATE SET last_success_utc = excluded.last_success_utc",
            (profile_id, iso_utc(utc)),
        )
