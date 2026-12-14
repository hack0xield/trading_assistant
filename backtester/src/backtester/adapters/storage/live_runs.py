"""The live-run state in SQLite: one `live_runs` row per live or signal run, which the `live`
service resumes from after a restart (B3-live-runner D-2, AC-35), and the events of AC-48.

`bt live` and the service act on a run only through its row. `magic` is an autoincrement counter,
so no two runs share the number on their MT5 orders (AC-25). `claim` and `abandon` are conditional
updates on `starting`, so a run `bt live start` gave up on is never claimed (AC-8). WAL mode and a
5 s busy timeout, as `SqliteCatalog`.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from backtester.adapters.storage.catalog import SCHEMA, SCHEMA_VERSION, migrate
from backtester.app.live import StopRequest
from backtester.domain.market.broker import iso_utc

ACTIVE = ("starting", "running")


@dataclass(frozen=True)
class LiveRow:
    """A run as stored. `started_utc` is set when the service claims the run."""

    run_id: str
    magic: int
    mode: str
    status: str
    config: dict
    name: str
    requester: str
    warmup_from: str
    login: int
    server: str
    seed: int
    created_utc: datetime
    started_utc: datetime | None
    stop_requested_utc: datetime | None
    keep_positions: bool
    stop_taken_utc: datetime | None
    error: str | None
    signals: bool = False


_COLUMNS = (
    "run_id, magic, mode, status, config_json, name, requester, warmup_from, login, server, seed, "
    "created_utc, started_utc, stop_requested_utc, keep_positions, stop_taken_utc, error, signals"
)


def _time(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value).astimezone(UTC)


def _row(r: tuple) -> LiveRow:
    return LiveRow(
        r[0], r[1], r[2], r[3], json.loads(r[4]), r[5], r[6], r[7], r[8], r[9], r[10],
        datetime.fromisoformat(r[11]).astimezone(UTC), _time(r[12]), _time(r[13]),
        bool(r[14]), _time(r[15]), r[16], bool(r[17]),
    )  # fmt: skip


class SqliteLiveRuns:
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

    def create(
        self,
        run_id: str,
        *,
        mode: str,
        config: dict,
        name: str,
        requester: str,
        warmup_from: str,
        login: int,
        server: str,
        seed: int,
        now: datetime,
        signals: bool = False,
    ) -> int:
        """A `starting` row; returns the run's magic number."""
        cursor = self._db.execute(
            "INSERT INTO live_runs (run_id, mode, status, config_json, name, requester, "
            "warmup_from, login, server, seed, created_utc, signals) "
            "VALUES (?, ?, 'starting', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id, mode, json.dumps(config, separators=(",", ":")), name, requester,
                warmup_from, login, server, seed, iso_utc(now), int(signals),
            ),
        )  # fmt: skip
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def get(self, run_id: str) -> LiveRow | None:
        found = self._db.execute(
            f"SELECT {_COLUMNS} FROM live_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        return None if found is None else _row(found)

    def active(self) -> list[LiveRow]:
        """The `starting` and `running` runs, oldest first."""
        found = self._db.execute(
            f"SELECT {_COLUMNS} FROM live_runs WHERE status IN ('starting', 'running') "
            "ORDER BY magic"
        ).fetchall()
        return [_row(r) for r in found]

    def all(self) -> list[LiveRow]:
        found = self._db.execute(f"SELECT {_COLUMNS} FROM live_runs ORDER BY magic").fetchall()
        return [_row(r) for r in found]

    def claim(self, run_id: str, now: datetime) -> bool:
        """`starting` to `running`, once; False for an abandoned or already claimed run."""
        cursor = self._db.execute(
            "UPDATE live_runs SET status = 'running', claimed_utc = ?, started_utc = ? "
            "WHERE run_id = ? AND status = 'starting'",
            (iso_utc(now), iso_utc(now), run_id),
        )
        return cursor.rowcount == 1

    def abandon(self, run_id: str, now: datetime) -> bool:
        """`starting` to `abandoned`; False once the service has claimed the run."""
        cursor = self._db.execute(
            "UPDATE live_runs SET status = 'abandoned', ended_utc = ? "
            "WHERE run_id = ? AND status = 'starting'",
            (iso_utc(now), run_id),
        )
        return cursor.rowcount == 1

    def request_stop(self, run_id: str, keep_positions: bool, now: datetime) -> bool:
        """Ask a `running` run to stop; False for any other run or one already asked."""
        cursor = self._db.execute(
            "UPDATE live_runs SET stop_requested_utc = ?, keep_positions = ? "
            "WHERE run_id = ? AND status = 'running' AND stop_requested_utc IS NULL",
            (iso_utc(now), int(keep_positions), run_id),
        )
        return cursor.rowcount == 1

    def stop_request(self, run_id: str) -> StopRequest | None:
        found = self._db.execute(
            "SELECT stop_requested_utc, keep_positions FROM live_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        if found is None or found[0] is None:
            return None
        return StopRequest(keep_positions=bool(found[1]))

    def stop_taken(self, run_id: str, now: datetime) -> None:
        """Note when the run's process took its stop request, the first time only (AC-53)."""
        self._db.execute(
            "UPDATE live_runs SET stop_taken_utc = ? "
            "WHERE run_id = ? AND stop_requested_utc IS NOT NULL AND stop_taken_utc IS NULL",
            (iso_utc(now), run_id),
        )

    def finish(self, run_id: str, status: str, error: str | None, now: datetime) -> bool:
        """`running` or `starting` to `stopped` or `failed`."""
        cursor = self._db.execute(
            "UPDATE live_runs SET status = ?, error = ?, ended_utc = ? "
            "WHERE run_id = ? AND status IN ('starting', 'running')",
            (status, error, iso_utc(now), run_id),
        )
        return cursor.rowcount == 1

    def add(self, event: dict) -> None:
        """Store an event of the feed (the `EventSink` port of the live use case)."""
        self._db.execute(
            "INSERT INTO events (type, time_utc, job_id, run_id, requester, data_json) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                event["type"], event["time_utc"], event["job_id"], event["run_id"],
                event["requester"], json.dumps(event["data"], separators=(",", ":")),
            ),
        )  # fmt: skip

    def heartbeat(self, now: datetime) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO live_heartbeat (id, utc) VALUES (1, ?)", (iso_utc(now),)
        )

    def last_heartbeat(self) -> datetime | None:
        row = self._db.execute("SELECT utc FROM live_heartbeat WHERE id = 1").fetchone()
        return None if row is None else datetime.fromisoformat(row[0])


def stop_requests(db_path: Path, run_ids: list[str]) -> dict[str, str]:
    """The stop request time of each `running` run among `run_ids` that has one, as
    `YYYY-MM-DDTHH:MM:SSZ` (B3-live-launcher AC-32, D-5). Reads through a read-only connection and
    answers `{}` when the file or the table is missing, so the API never creates either."""
    if not run_ids or not db_path.is_file():
        return {}
    marks = ", ".join("?" * len(run_ids))
    try:
        db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
    except sqlite3.Error:
        return {}
    try:
        db.execute("PRAGMA busy_timeout = 5000")
        found = db.execute(
            "SELECT run_id, stop_requested_utc FROM live_runs WHERE status = 'running' "
            f"AND stop_requested_utc IS NOT NULL AND run_id IN ({marks})",
            run_ids,
        ).fetchall()
    except sqlite3.OperationalError:  # no `live_runs` table yet
        return {}
    finally:
        db.close()
    return {run_id: f"{_time(at):%Y-%m-%dT%H:%M:%SZ}" for run_id, at in found}
