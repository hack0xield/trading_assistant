"""The SQLite store: one file in WAL mode (`assistant/main-spec` 4.3.1, D-8).

It holds only the table of the health write probe; later blocks add theirs.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

BUSY_TIMEOUT = 2.0  # seconds a write waits for another writer

PROBE_TABLE = "CREATE TABLE IF NOT EXISTS health_probe (id INTEGER PRIMARY KEY, beats INTEGER)"
PROBE_WRITE = (
    "INSERT INTO health_probe (id, beats) VALUES (1, 1) "
    "ON CONFLICT (id) DO UPDATE SET beats = beats + 1"
)


class StoreError(Exception):
    """The store cannot be opened or written."""


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path

    @classmethod
    def open(cls, path: Path) -> Store:
        """Creates the file when it is missing (never its folder) and proves it takes a write."""
        store = cls(path)
        try:
            with closing(store._connect("rwc")) as db:
                db.execute("PRAGMA journal_mode = WAL")
                with db:
                    db.execute(PROBE_TABLE)
            store._probe()
        except (sqlite3.Error, OSError) as e:
            raise StoreError(f"cannot open the database {path}: {e}") from e
        return store

    def writable(self) -> bool:
        try:
            self._probe()
        except (sqlite3.Error, OSError):
            return False
        return True

    def _probe(self) -> None:
        # A new connection each time, `rw` so a removed file is an error and not a new database.
        with closing(self._connect("rw")) as db, db:
            db.execute(PROBE_WRITE)

    def _connect(self, mode: str) -> sqlite3.Connection:
        uri = f"{self.path.resolve().as_uri()}?mode={mode}"
        return sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT)
