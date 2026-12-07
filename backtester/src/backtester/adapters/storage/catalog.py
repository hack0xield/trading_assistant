"""SQLite: MT5 accounts with their broker profiles, and instrument data (D-3, D-4).

WAL mode, a 5 s busy timeout, and `INSERT OR IGNORE`, so two runs at once keep the first row
(6.6, `backtester/main-spec` 4.2.3).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from backtester.domain.market.broker import iso_utc
from backtester.domain.market.instrument import Instrument

SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS mt5_accounts (
    login INTEGER NOT NULL,
    server TEXT NOT NULL,
    profile_id TEXT NOT NULL,
    added_utc TEXT NOT NULL,
    PRIMARY KEY (login, server)
);
CREATE TABLE IF NOT EXISTS instruments (
    profile_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    digits INTEGER NOT NULL,
    contract_size REAL NOT NULL,
    currency_profit TEXT NOT NULL,
    read_utc TEXT NOT NULL,
    PRIMARY KEY (profile_id, symbol)
);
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

    def instrument(self, profile_id: str, symbol: str) -> Instrument | None:
        row = self._db.execute(
            "SELECT digits, contract_size, currency_profit FROM instruments "
            "WHERE profile_id = ? AND symbol = ?",
            (profile_id, symbol),
        ).fetchone()
        return None if row is None else Instrument(symbol, row[0], row[1], row[2])

    def add_instrument(self, profile_id: str, instrument: Instrument, read_utc: datetime) -> None:
        self._db.execute(
            "INSERT OR IGNORE INTO instruments "
            "(profile_id, symbol, digits, contract_size, currency_profit, read_utc) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                profile_id,
                instrument.symbol,
                instrument.digits,
                instrument.contract_size,
                instrument.currency_profit,
                iso_utc(read_utc),
            ),
        )
