"""The `runs` table: one row per run folder, derived from the folders and rebuilt by
`bt runs reindex` (B1-run-store D-1, AC-28, AC-34). Every value is a bound parameter."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from backtester.adapters.storage.catalog import SCHEMA, SCHEMA_VERSION, migrate
from backtester.domain.runs.index import IndexRow

COLUMNS = (
    "run_id, created_utc, type, name, symbol, timeframe, first_day, last_day, requester, "
    "record_sha256, trades, net_usd, run_mode, run_status, replay_of"
)

ORDER = {
    "created": "julianday(created_utc) DESC, run_id DESC",
    "net_usd": "net_usd DESC, julianday(created_utc) DESC, run_id DESC",
}


def _newest_backtest(db: sqlite3.Connection, type_: str, name: str) -> str | None:
    """The run ID of the newest `run_mode = 'backtest'` row by `created_utc`."""
    row = db.execute(
        "SELECT run_id FROM runs WHERE type = ? AND name = ? AND run_mode = 'backtest' "
        "AND replay_of IS NULL "
        "ORDER BY julianday(created_utc) DESC, run_id DESC LIMIT 1",
        (type_, name),
    ).fetchone()
    return None if row is None else row[0]


@dataclass(frozen=True)
class RunFilter:
    """The run list's filters; a field left None does not filter (AC-4). `created_after` is an
    aware time."""

    type: str | None = None
    name: str | None = None
    symbol: str | None = None
    timeframe: str | None = None
    requester: str | None = None
    from_day: str | None = None
    to_day: str | None = None
    created_after: datetime | None = None
    mode: str | None = None
    status: str | None = None
    running: bool | None = None  # False leaves `running` runs out; True keeps only them


class SqliteRunIndex:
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

    @contextmanager
    def held(self) -> Iterator[None]:
        """The index's write lock (`BEGIN IMMEDIATE`) until the block ends, as `rename_run`
        takes it; the block's `add` commits with it, or rolls back on an error (B3-live-events
        6.8)."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def add(self, row: IndexRow) -> None:
        self._db.execute(
            f"INSERT OR REPLACE INTO runs ({COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                row.run_id, row.created_utc, row.type, row.name, row.symbol, row.timeframe,
                row.first_day, row.last_day, row.requester, row.record_sha256, row.trades,
                row.net_usd, row.run_mode, row.run_status, row.replay_of,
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
            "SELECT run_id, created_utc FROM runs "
            f"WHERE run_mode = 'backtest' AND replay_of IS NULL AND record_sha256 IN ({marks})",
            tuple(shas),
        ).fetchall()
        rows.sort(key=lambda r: (datetime.fromisoformat(r[1]), r[0]), reverse=True)
        return [r[0] for r in rows]

    def with_replays(self, run_id: str, shas: Sequence[str]) -> list[str]:
        """Run IDs of replays of `run_id` whose record hash is any of `shas`, newest first as
        `with_records` (B3-drift-check AC-17)."""
        if not shas:
            return []
        marks = ",".join("?" * len(shas))
        rows = self._db.execute(
            "SELECT run_id, created_utc FROM runs "
            f"WHERE replay_of = ? AND record_sha256 IN ({marks})",
            (run_id, *shas),
        ).fetchall()
        rows.sort(key=lambda r: (datetime.fromisoformat(r[1]), r[0]), reverse=True)
        return [r[0] for r in rows]

    def newest_backtest(self, type_: str, name: str) -> str | None:
        """The ID of the newest backtest of that type and name, or None."""
        return _newest_backtest(self._db, type_, name)

    def counts(self) -> dict[tuple[str, str], int]:
        """Distinct `record_sha256` per (type, name) (AC-37)."""
        rows = self._db.execute(
            "SELECT type, name, COUNT(DISTINCT record_sha256) FROM runs "
            "WHERE run_mode = 'backtest' AND replay_of IS NULL GROUP BY type, name"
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
    def _where(f: RunFilter) -> tuple[str, list[str]]:
        """The WHERE clause of a filter; every value is a bound parameter (plan 1.3)."""
        clauses, args = [], []
        for column, value in (
            ("type", f.type), ("name", f.name), ("symbol", f.symbol),
            ("timeframe", f.timeframe), ("requester", f.requester),
            ("run_mode", f.mode), ("run_status", f.status),
        ):  # fmt: skip
            if value is not None:
                clauses.append(f"{column} = ?")
                args.append(value)
        if f.running is not None:
            clauses.append("run_status = 'running'" if f.running else "run_status != 'running'")
        if f.from_day is not None:
            clauses.append("last_day >= ?")
            args.append(f.from_day)
        if f.to_day is not None:
            clauses.append("first_day <= ?")
            args.append(f.to_day)
        if f.created_after is not None:
            clauses.append("julianday(created_utc) > julianday(?)")
            args.append(f.created_after.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
        return (f"WHERE {' AND '.join(clauses)}" if clauses else ""), args

    def find(
        self,
        f: RunFilter | None = None,
        sort: Literal["created", "net_usd"] = "created",
        limit: int = 50,
        offset: int = 0,
    ) -> list[IndexRow]:
        """Rows matching the filter, `limit` of them from `offset`: newest first, or by net profit
        highest first and then newest first (AC-5). Times compare as times (plan 1.2)."""
        where, args = self._where(f or RunFilter())
        rows = self._db.execute(
            f"SELECT {COLUMNS} FROM runs {where} ORDER BY {ORDER[sort]} LIMIT ? OFFSET ?",
            [*args, limit, offset],
        )
        return [IndexRow(*r) for r in rows]

    def total(self, f: RunFilter | None = None) -> int:
        where, args = self._where(f or RunFilter())
        return self._db.execute(f"SELECT COUNT(*) FROM runs {where}", args).fetchone()[0]

    def run_ids(self, type_: str, name: str) -> list[str]:
        """The ID of every indexed run of that type and name, each once, oldest first."""
        rows = self._db.execute(
            "SELECT run_id FROM runs WHERE type = ? AND name = ? ORDER BY run_id", (type_, name)
        )
        return [r[0] for r in rows]

    def newest_backtest(self, type_: str, name: str) -> str | None:
        """The ID of the newest backtest of that type and name, or None."""
        return _newest_backtest(self._db, type_, name)

    def counts(self) -> dict[tuple[str, str], int]:
        """Distinct `record_sha256` per (type, name) (B1-run-store AC-37)."""
        rows = self._db.execute(
            "SELECT type, name, COUNT(DISTINCT record_sha256) FROM runs "
            "WHERE run_mode = 'backtest' AND replay_of IS NULL GROUP BY type, name"
        )
        return {(t, n): c for t, n, c in rows}

    def running_ids(self, type_: str, name: str) -> list[str]:
        """The ID of every `running` run of that type and name, oldest first (B3-live-runner
        AC-47)."""
        rows = self._db.execute(
            "SELECT run_id FROM runs WHERE type = ? AND name = ? AND run_status = 'running' "
            "ORDER BY run_id",
            (type_, name),
        )
        return [r[0] for r in rows]

    def replays(self, run_id: str) -> list[str]:
        """The ID of every indexed replay of `run_id`, newest first (B3-drift-check 6.2)."""
        rows = self._db.execute(
            f"SELECT run_id FROM runs WHERE replay_of = ? ORDER BY {ORDER['created']}", (run_id,)
        )
        return [r[0] for r in rows]

    def type_runs(self) -> dict[str, int]:
        """Indexed rows per type."""
        return dict(self._db.execute("SELECT type, COUNT(*) FROM runs GROUP BY type"))
