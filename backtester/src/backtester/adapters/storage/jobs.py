"""The `jobs` and `idempotency_keys` tables (B4-jobs plan 1.2). Submit, claim, cancel and requeue
each run in one `BEGIN IMMEDIATE` transaction, and a status change is a conditional `UPDATE`, so
the API and the worker never both win a job. Every value is a bound parameter."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from backtester.adapters.storage.catalog import connect
from backtester.domain.jobs.jobs import (
    KEY_WINDOW,
    MAX_QUEUED,
    Create,
    Existing,
    Job,
    JobStatus,
    NewJob,
    Submit,
    SubmitFacts,
    decide_submit,
    job_finished_event,
    requeue_or_fail,
)
from backtester.domain.market.broker import iso_utc

COLUMNS = (
    "job_id, status, type, name, config_json, from_day, to_day, seed, accept_short_history, "
    "requester, request_sha256, created_utc, started_utc, finished_utc, progress, run_id, link, "
    "reused, error_code, error, available_from, attempt_run_id, requeued, cancel_requested, "
    "loaded_utc, overrides_json, rerun_of, origin_json, save_as, replay_json, replay_of"
)
FINISH_FIELDS = ("run_id", "link", "reused", "error_code", "error", "available_from")
# A stored time may or may not carry milliseconds; without the `Z` the shorter one sorts first.
ORDER = "replace(created_utc, 'Z', ''), job_id"


def _job(row: tuple) -> Job:
    return Job(
        job_id=row[0], status=JobStatus(row[1]), type=row[2], name=row[3],
        config=json.loads(row[4]), from_day=row[5], to_day=row[6], seed=row[7],
        accept_short_history=bool(row[8]), requester=row[9], request_sha256=row[10],
        created_utc=row[11], started_utc=row[12], finished_utc=row[13], progress=row[14],
        run_id=row[15], link=row[16], reused=bool(row[17]), error_code=row[18], error=row[19],
        available_from=row[20], attempt_run_id=row[21], requeued=bool(row[22]),
        cancel_requested=bool(row[23]), loaded_utc=row[24],
        overrides=None if row[25] is None else json.loads(row[25]), rerun_of=row[26],
        origin=None if row[27] is None else json.loads(row[27]), save_as=row[28],
        replay=None if row[29] is None else json.loads(row[29]),
    )  # fmt: skip


class SqliteJobs:
    def __init__(self, path: Path) -> None:
        self._db = connect(path)

    def close(self) -> None:
        self._db.close()

    def _get(self, job_id: str) -> Job | None:
        row = self._db.execute(f"SELECT {COLUMNS} FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return None if row is None else _job(row)

    def find(self, status: str | None, requester: str | None, limit: int, offset: int) -> list[Job]:
        """Jobs newest first, by created time then ID (B4-api AC-22)."""
        where, args = self._where(status, requester)
        rows = self._db.execute(
            f"SELECT {COLUMNS} FROM jobs{where} ORDER BY julianday(created_utc) DESC, "
            "job_id DESC LIMIT ? OFFSET ?",
            (*args, limit, offset),
        ).fetchall()
        return [_job(r) for r in rows]

    def count(self, status: str | None, requester: str | None) -> int:
        where, args = self._where(status, requester)
        return self._db.execute(f"SELECT count(*) FROM jobs{where}", args).fetchone()[0]

    @staticmethod
    def _where(status: str | None, requester: str | None) -> tuple[str, tuple]:
        parts, args = [], []
        for column, value in (("status", status), ("requester", requester)):
            if value is not None:
                parts.append(f"{column} = ?")
                args.append(value)
        return (" WHERE " + " AND ".join(parts) if parts else ""), tuple(args)

    def get(self, job_id: str) -> Job | None:
        return self._get(job_id)

    def _transaction(self) -> _Transaction:
        return _Transaction(self._db)

    def submit(
        self, new: NewJob, key: str | None, now: datetime, max_queued: int = MAX_QUEUED
    ) -> tuple[Job | None, Submit]:
        """Decide and write in one transaction (AC-5, AC-28, AC-30–AC-33). The job is None for
        `queue_full` and `key_conflict`."""
        request_hash = new.request_sha256
        with self._transaction():
            key_row = (
                None
                if key is None
                else self._db.execute(
                    "SELECT job_id, request_sha256, stored_utc FROM idempotency_keys WHERE key = ?",
                    (key,),
                ).fetchone()
            )
            twin, twin_arg = (
                ("request_sha256", request_hash)
                if new.replay is None
                else ("replay_of", new.replay["run_id"])  # one live replay job per run (AC-16)
            )
            active = self._db.execute(
                f"SELECT job_id FROM jobs WHERE {twin} = ? "
                "AND status IN ('queued', 'running') ORDER BY " + ORDER + " LIMIT 1",
                (twin_arg,),
            ).fetchone()
            queued = self._db.execute("SELECT count(*) FROM jobs WHERE status = 'queued'")
            facts = SubmitFacts(
                key_job_id=None if key_row is None else key_row[0],
                key_hash=None if key_row is None else key_row[1],
                key_utc=None if key_row is None else datetime.fromisoformat(key_row[2]),
                active_job_id=None if active is None else active[0],
                queued=queued.fetchone()[0],
            )
            decision = decide_submit(facts, request_hash, now, key is not None, max_queued)
            if isinstance(decision, Create):
                self._insert(new, now)
                job_id = new.job_id
            elif isinstance(decision, Existing):
                job_id = decision.job_id
            else:
                return None, decision
            live_key = facts.key_utc is not None and now - facts.key_utc < KEY_WINDOW
            if key is not None and not live_key:
                self._db.execute(
                    "INSERT OR REPLACE INTO idempotency_keys "
                    "(key, request_sha256, job_id, stored_utc) VALUES (?, ?, ?, ?)",
                    (key, request_hash, job_id, iso_utc(now)),
                )
            job = self._get(job_id)
        return job, decision

    def _insert(self, new: NewJob, now: datetime) -> None:
        self._db.execute(
            f"INSERT INTO jobs ({COLUMNS}) VALUES "
            "(?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL, NULL, NULL, 0, "
            "NULL, NULL, NULL, NULL, 0, 0, NULL, ?, ?, ?, NULL, ?, ?)",
            (
                new.job_id, new.type, new.name,
                json.dumps(new.config, sort_keys=True, separators=(",", ":")),
                new.from_day, new.to_day, new.seed, int(new.accept_short_history),
                new.requester, new.request_sha256, iso_utc(new.created_utc),
                None if new.overrides is None
                else json.dumps(new.overrides, sort_keys=True, separators=(",", ":")),
                new.rerun_of,
                None if new.origin is None
                else json.dumps(new.origin, sort_keys=True, separators=(",", ":")),
                None if new.replay is None
                else json.dumps(new.replay, sort_keys=True, separators=(",", ":")),
                None if new.replay is None else new.replay["run_id"],
            ),
        )  # fmt: skip

    def cancel(self, job_id: str, now: datetime) -> tuple[Job | None, str]:
        """`cancelled` for a queued job, `requested` for a running one, `ended` for a job that
        is over; `missing` with no job (AC-24–AC-26)."""
        with self._transaction():
            job = self._get(job_id)
            if job is None:
                return None, "missing"
            if job.status == JobStatus.QUEUED:
                self._db.execute(
                    "UPDATE jobs SET status = 'cancelled', finished_utc = ? "
                    "WHERE job_id = ? AND status = 'queued'",
                    (iso_utc(now), job_id),
                )
                self._insert_event(self._get(job_id))
                outcome = "cancelled"
            elif job.status == JobStatus.RUNNING:
                self._db.execute(
                    "UPDATE jobs SET cancel_requested = 1 WHERE job_id = ? AND status = 'running'",
                    (job_id,),
                )
                outcome = "requested"
            else:
                return job, "ended"
            return self._get(job_id), outcome

    def remove(self, job_id: str) -> tuple[Job | None, bool]:
        """Delete a `failed` or `cancelled` job and its idempotency keys, and keep its events
        (B4-launcher AC-44). The job is None with no such job; the flag is false for a job in any
        other status (AC-45), which stays."""
        with self._transaction():
            job = self._get(job_id)
            if job is None or job.status not in (JobStatus.FAILED, JobStatus.CANCELLED):
                return job, False
            self._db.execute("DELETE FROM idempotency_keys WHERE job_id = ?", (job_id,))
            self._db.execute("DELETE FROM jobs WHERE job_id = ?", (job_id,))
            return job, True

    def set_save_as(self, job_id: str, name: str) -> Job | None:
        """Name the config the job's run is renamed to when the job ends `done`
        (run-origin-2026-12-13 AC-17): set only while the job is `queued` or `running`, in the
        transaction that reads it back. The job as it is then; None with no such job."""
        with self._transaction():
            self._db.execute(
                "UPDATE jobs SET save_as = ? WHERE job_id = ? AND status IN ('queued', 'running')",
                (name, job_id),
            )
            return self._get(job_id)

    def claim_next(self, now: datetime, limit: int) -> Job | None:
        """The oldest queued job, set running, while fewer than `limit` run (AC-8)."""
        with self._transaction():
            running = self._db.execute("SELECT count(*) FROM jobs WHERE status = 'running'")
            if running.fetchone()[0] >= limit:
                return None
            row = self._db.execute(
                f"SELECT job_id FROM jobs WHERE status = 'queued' ORDER BY {ORDER} LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            self._db.execute(
                "UPDATE jobs SET status = 'running', started_utc = ?, loaded_utc = NULL "
                "WHERE job_id = ? AND status = 'queued'",
                (iso_utc(now), row[0]),
            )
            return self._get(row[0])

    def running(self) -> list[Job]:
        rows = self._db.execute(
            f"SELECT {COLUMNS} FROM jobs WHERE status = 'running' ORDER BY {ORDER}"
        )
        return [_job(r) for r in rows]

    def set_attempt(self, job_id: str, run_id: str) -> None:
        self._db.execute("UPDATE jobs SET attempt_run_id = ? WHERE job_id = ?", (run_id, job_id))

    def set_progress(self, job_id: str, line: str) -> None:
        self._db.execute(
            "UPDATE jobs SET progress = ? WHERE job_id = ? AND status = 'running'",
            (line, job_id),
        )

    def set_loaded(self, job_id: str, now: datetime) -> None:
        self._db.execute(
            "UPDATE jobs SET loaded_utc = ? WHERE job_id = ? AND status = 'running'",
            (iso_utc(now), job_id),
        )

    def finish(self, job_id: str, status: JobStatus, now: datetime, **fields: object) -> bool:
        """End a running job; false when it was no longer running (6.11)."""
        unknown = set(fields) - set(FINISH_FIELDS)
        if unknown:
            raise ValueError(f"unknown job fields: {sorted(unknown)}")
        sets = ["status = ?", "finished_utc = ?"]
        args: list[object] = [str(status), iso_utc(now)]
        for name, value in fields.items():
            sets.append(f"{name} = ?")
            args.append(int(value) if isinstance(value, bool) else value)
        with self._transaction():
            cursor = self._db.execute(
                f"UPDATE jobs SET {', '.join(sets)} WHERE job_id = ? AND status = 'running'",
                [*args, job_id],
            )
            if cursor.rowcount != 1:
                return False
            self._insert_event(self._get(job_id))
        return True

    def _insert_event(self, job: Job | None) -> None:
        """The `job.finished` event of an ended job; runs inside the status change's
        transaction (B4-api plan 1.8)."""
        if job is None:
            return
        event = job_finished_event(job)
        self._db.execute(
            "INSERT INTO events (type, time_utc, job_id, run_id, requester, data_json) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                event["type"], event["time_utc"], event["job_id"], event["run_id"],
                event["requester"], json.dumps(event["data"], separators=(",", ":")),
            ),
        )  # fmt: skip

    def events(self, after: int, types: Sequence[str], limit: int) -> list[dict]:
        """Events with an ID above `after`, of these types (any with none), oldest first."""
        where, args = "event_id > ?", [after]
        if types:
            where += f" AND type IN ({', '.join('?' * len(types))})"
            args.extend(types)
        rows = self._db.execute(
            "SELECT event_id, type, time_utc, job_id, run_id, requester, data_json FROM events "
            f"WHERE {where} ORDER BY event_id LIMIT ?",
            (*args, limit),
        ).fetchall()
        return [
            {
                "event_id": r[0], "type": r[1], "time_utc": r[2], "job_id": r[3],
                "run_id": r[4], "requester": r[5], "data": json.loads(r[6]),
            }
            for r in rows
        ]  # fmt: skip

    def delete_events_before(self, utc: datetime, types: Sequence[str] = ()) -> int:
        """Delete events whose time is before `utc`, only those of `types` when given; times
        compare as times (plan 1.2)."""
        marks = ", ".join("?" for _ in types)
        cursor = self._db.execute(
            "DELETE FROM events WHERE julianday(time_utc) < julianday(?)"
            + (f" AND type IN ({marks})" if types else ""),
            (iso_utc(utc), *types),
        )
        return cursor.rowcount

    def webhook_cursor(self) -> int | None:
        """The last event ID the webhook sender finished with; None before any."""
        row = self._db.execute("SELECT event_id FROM webhook_cursor WHERE id = 1").fetchone()
        return None if row is None else row[0]

    def set_webhook_cursor(self, event_id: int) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO webhook_cursor (id, event_id) VALUES (1, ?)", (event_id,)
        )

    def last_event_id(self) -> int:
        """The highest event ID ever issued; 0 with none."""
        row = self._db.execute("SELECT seq FROM sqlite_sequence WHERE name = 'events'").fetchone()
        return 0 if row is None else row[0]

    def requeue_interrupted(self, now: datetime) -> list[Job]:
        """Jobs a dead worker left `running`: back to `queued` once, then `failed` (AC-15,
        AC-16). A job whose cancel was already answered 202 ends `cancelled` instead (AC-25).
        Returns them as updated; `attempt_run_id` still names the lost try."""
        out: list[Job] = []
        with self._transaction():
            for job in self.running():
                becomes = requeue_or_fail(job.requeued, job.cancel_requested)
                if becomes == JobStatus.CANCELLED:
                    self._db.execute(
                        "UPDATE jobs SET status = 'cancelled', finished_utc = ? "
                        "WHERE job_id = ? AND status = 'running'",
                        (iso_utc(now), job.job_id),
                    )
                    self._insert_event(self._get(job.job_id))
                elif becomes == JobStatus.QUEUED:
                    self._db.execute(
                        "UPDATE jobs SET status = 'queued', requeued = 1, started_utc = NULL, "
                        "progress = NULL, loaded_utc = NULL WHERE job_id = ? "
                        "AND status = 'running'",
                        (job.job_id,),
                    )
                else:
                    self._db.execute(
                        "UPDATE jobs SET status = 'failed', finished_utc = ?, "
                        "error_code = 'interrupted', "
                        "error = 'interrupted twice by a worker restart' "
                        "WHERE job_id = ? AND status = 'running'",
                        (iso_utc(now), job.job_id),
                    )
                    self._insert_event(self._get(job.job_id))
                updated = self._get(job.job_id)
                if updated is not None:
                    out.append(updated)
        return out

    def heartbeat(self, now: datetime) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO worker_heartbeat (id, utc) VALUES (1, ?)", (iso_utc(now),)
        )

    def last_heartbeat(self) -> datetime | None:
        row = self._db.execute("SELECT utc FROM worker_heartbeat WHERE id = 1").fetchone()
        return None if row is None else datetime.fromisoformat(row[0])


class _Transaction:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def __enter__(self) -> None:
        self._db.execute("BEGIN IMMEDIATE")

    def __exit__(self, exc_type: object, *_: object) -> None:
        self._db.execute("ROLLBACK" if exc_type else "COMMIT")
