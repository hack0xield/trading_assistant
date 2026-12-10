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

SCHEMA_VERSION = 3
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
    net_usd REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_type_name ON runs (type, name);
CREATE INDEX IF NOT EXISTS runs_symbol ON runs (symbol);
CREATE INDEX IF NOT EXISTS runs_requester ON runs (requester);
CREATE INDEX IF NOT EXISTS runs_created ON runs (created_utc);
"""


class SqliteCatalog:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, timeout=5.0, isolation_level=None)
        self._db.execute("PRAGMA busy_timeout = 5000")
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.executescript(SCHEMA)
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
