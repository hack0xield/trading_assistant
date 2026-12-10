"""The `runs` table: one row per run folder, derived from the folders and rebuilt by
`bt runs reindex` (B1-run-store D-1, AC-28, AC-34). Every value is a bound parameter."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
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

    def counts(self) -> dict[tuple[str, str], int]:
        """Distinct `record_sha256` per (type, name) (AC-37)."""
        rows = self._db.execute(
            "SELECT type, name, COUNT(DISTINCT record_sha256) FROM runs GROUP BY type, name"
        )
        return {(t, n): c for t, n, c in rows}
