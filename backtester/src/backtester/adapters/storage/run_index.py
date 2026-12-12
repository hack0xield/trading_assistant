"""The `runs` table: one row per run folder, derived from the folders and rebuilt by
`bt runs reindex` (B1-run-store D-1, AC-28, AC-34). Every value is a bound parameter."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path

from backtester.adapters.storage.catalog import SCHEMA, SCHEMA_VERSION
from backtester.domain.runs.index import IndexRow

COLUMNS = (
    "run_id, created_utc, type, name, symbol, timeframe, first_day, last_day, requester, "
    "record_sha256, trades, net_usd"
)


class SqliteRunIndex:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, timeout=5.0, isolation_level=None)
        self._db.execute("PRAGMA busy_timeout = 5000")
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.executescript(SCHEMA)
        self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        self._db.close()

    def add(self, row: IndexRow) -> None:
        self._db.execute(
            f"INSERT OR REPLACE INTO runs ({COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                row.run_id, row.created_utc, row.type, row.name, row.symbol, row.timeframe,
                row.first_day, row.last_day, row.requester, row.record_sha256, row.trades,
                row.net_usd,
            ),
        )  # fmt: skip

    def ids(self) -> set[str]:
        return {r[0] for r in self._db.execute("SELECT run_id FROM runs")}

    def drop(self, ids: Iterable[str]) -> None:
        self._db.executemany("DELETE FROM runs WHERE run_id = ?", [(i,) for i in ids])

    def find(
        self,
        type: str | None = None,
        name: str | None = None,
        symbol: str | None = None,
        requester: str | None = None,
        from_day: str | None = None,
        to_day: str | None = None,
        limit: int = 50,
    ) -> list[IndexRow]:
        """Rows matching every filter given, newest first; `from_day`..`to_day` match runs whose
        period overlaps them (AC-30)."""
        clauses, args = [], []
        for column, value in (
            ("type", type), ("name", name), ("symbol", symbol), ("requester", requester),
        ):  # fmt: skip
            if value is not None:
                clauses.append(f"{column} = ?")
                args.append(value)
        if from_day is not None:
            clauses.append("last_day >= ?")
            args.append(from_day)
        if to_day is not None:
            clauses.append("first_day <= ?")
            args.append(to_day)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._db.execute(
            f"SELECT {COLUMNS} FROM runs {where} ORDER BY created_utc DESC, run_id DESC LIMIT ?",
            [*args, limit],
        )
        return [IndexRow(*r) for r in rows]

    def with_records(self, shas: Sequence[str]) -> list[str]:
        """Run IDs whose record hash is any of `shas`, newest first by `created_utc` (compared as
        times, not text) then `run_id` (B4-jobs AC-29)."""
        if not shas:
            return []
        marks = ",".join("?" * len(shas))
        rows = self._db.execute(
            f"SELECT run_id, created_utc FROM runs WHERE record_sha256 IN ({marks})", tuple(shas)
        ).fetchall()
        rows.sort(key=lambda r: (datetime.fromisoformat(r[1]), r[0]), reverse=True)
        return [r[0] for r in rows]

    def counts(self) -> dict[tuple[str, str], int]:
        """Distinct `record_sha256` per (type, name) (AC-37)."""
        rows = self._db.execute(
            "SELECT type, name, COUNT(DISTINCT record_sha256) FROM runs GROUP BY type, name"
        )
        return {(t, n): c for t, n, c in rows}


class ReadOnlyRunIndex:
    """The `runs` table through a read-only SQLite connection, for the API (B2-run-viewer D-4,
    plan 1.4). It never creates the file, the schema or the WAL, so a write fails in SQLite."""

    def __init__(self, path: Path) -> None:
        self._db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5.0)
        self._db.execute("PRAGMA busy_timeout = 5000")

    def close(self) -> None:
        self._db.close()

    @staticmethod
    def _where(type: str | None, name: str | None) -> tuple[str, list[str]]:
        clauses, args = [], []
        for column, value in (("type", type), ("name", name)):
            if value is not None:
                clauses.append(f"{column} = ?")
                args.append(value)
        return (f"WHERE {' AND '.join(clauses)}" if clauses else ""), args

    def find(
        self, type: str | None = None, name: str | None = None, limit: int = 50, offset: int = 0
    ) -> list[IndexRow]:
        """Rows matching the filters given, newest first, `limit` of them from `offset`."""
        where, args = self._where(type, name)
        rows = self._db.execute(
            f"SELECT {COLUMNS} FROM runs {where} "
            "ORDER BY created_utc DESC, run_id DESC LIMIT ? OFFSET ?",
            [*args, limit, offset],
        )
        return [IndexRow(*r) for r in rows]

    def total(self, type: str | None = None, name: str | None = None) -> int:
        where, args = self._where(type, name)
        return self._db.execute(f"SELECT COUNT(*) FROM runs {where}", args).fetchone()[0]

    def counts(self) -> dict[tuple[str, str], int]:
        """Distinct `record_sha256` per (type, name) (B1-run-store AC-37)."""
        rows = self._db.execute(
            "SELECT type, name, COUNT(DISTINCT record_sha256) FROM runs GROUP BY type, name"
        )
        return {(t, n): c for t, n, c in rows}

    def type_runs(self) -> dict[str, int]:
        """Indexed rows per type."""
        return dict(self._db.execute("SELECT type, COUNT(*) FROM runs GROUP BY type"))
