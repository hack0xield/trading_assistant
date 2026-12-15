"""Jobs: statuses, the request hash, the submit decision, restart and crash rules, the event body
(B4-jobs AC-5, AC-15, AC-16, AC-27–AC-33, B4-api AC-24, plan 1.4). Pure: times come in as
arguments."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from backtester.domain.runs.record import sha256_json

KEY_WINDOW = timedelta(hours=24)
MAX_QUEUED = 20
WEBHOOK_WAITS = (10, 60)


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class NewJob:
    job_id: str
    type: str
    name: str
    config: dict
    from_day: str
    to_day: str
    seed: int
    accept_short_history: bool
    requester: str
    created_utc: datetime
    overrides: dict | None = None
    rerun_of: str | None = None
    origin: dict | None = None
    replay: dict | None = None  # {"run_id", "start_utc", "cutoff_utc"} (B3-drift-check AC-16)

    @property
    def request_sha256(self) -> str:
        return request_sha256(
            self.type, self.name, self.config, self.from_day, self.to_day, self.seed,
            self.accept_short_history, self.replay,
        )  # fmt: skip


@dataclass(frozen=True)
class Job:
    job_id: str
    status: JobStatus
    type: str
    name: str
    config: dict
    from_day: str
    to_day: str
    seed: int
    accept_short_history: bool
    requester: str
    request_sha256: str
    created_utc: str
    started_utc: str | None = None
    finished_utc: str | None = None
    progress: str | None = None
    run_id: str | None = None
    link: str | None = None
    reused: bool = False
    error_code: str | None = None
    error: str | None = None
    available_from: str | None = None
    attempt_run_id: str | None = None
    requeued: bool = False
    cancel_requested: bool = False
    loaded_utc: str | None = None
    overrides: dict | None = None
    rerun_of: str | None = None
    origin: dict | None = None
    save_as: str | None = None
    replay: dict | None = None


def request_sha256(
    type_id: str,
    name: str,
    config: dict,
    from_day: str,
    to_day: str,
    seed: int,
    accept_short_history: bool,
    replay: dict | None = None,
) -> str:
    """The request hash, without `requester` (AC-27, D-4); a replay job's carries its `replay`,
    so a plain job never joins it (B3-drift-check AC-21)."""
    return sha256_json(
        {
            "type": type_id,
            "name": name,
            "config": config,
            "from": from_day,
            "to": to_day,
            "seed": seed,
            "accept_short_history": accept_short_history,
        }
        | ({} if replay is None else {"replay": replay})
    )


@dataclass(frozen=True)
class SubmitFacts:
    key_job_id: str | None
    key_hash: str | None
    key_utc: datetime | None
    active_job_id: str | None
    queued: int


@dataclass(frozen=True)
class Existing:
    job_id: str


@dataclass(frozen=True)
class Create:
    pass


@dataclass(frozen=True)
class QueueFull:
    pass


@dataclass(frozen=True)
class KeyConflict:
    pass


Submit = Existing | Create | QueueFull | KeyConflict


def decide_submit(
    facts: SubmitFacts,
    request_hash: str,
    now: datetime,
    has_key: bool,
    max_queued: int = MAX_QUEUED,
) -> Submit:
    """A live key first (AC-30, AC-31), then a queued or running twin (AC-28), then the queue
    limit (AC-5)."""
    if (
        has_key
        and facts.key_job_id is not None
        and facts.key_utc is not None
        and now - facts.key_utc < KEY_WINDOW
    ):
        if facts.key_hash == request_hash:
            return Existing(facts.key_job_id)
        return KeyConflict()
    if facts.active_job_id is not None:
        return Existing(facts.active_job_id)
    if facts.queued >= max_queued:
        return QueueFull()
    return Create()


def requeue_or_fail(requeued_before: bool, cancel_requested: bool = False) -> JobStatus:
    """What a job found `running` by a new worker becomes (AC-15, AC-16); a job whose
    cancel was already answered 202 ends `cancelled` (AC-25)."""
    if cancel_requested:
        return JobStatus.CANCELLED
    return JobStatus.FAILED if requeued_before else JobStatus.QUEUED


def crash_text(returncode: int) -> str:
    """AC-13; a child ended by signal n has returncode -n and counts as 128 + n."""
    code = 128 - returncode if returncode < 0 else returncode
    if code == 137:
        return "killed (exit 137): out of memory?"
    return f"exited {code}"


def job_finished_event(job: Job) -> dict:
    """The `job.finished` event of B4-api AC-24, without its `event_id`."""
    return {
        "type": "job.finished",
        "time_utc": job.finished_utc,
        "job_id": job.job_id,
        "run_id": job.run_id,
        "requester": job.requester,
        "data": {
            "status": str(job.status),
            "link": job.link,
            "reused": job.reused,
            "error_code": job.error_code,
            "error": job.error,
        },
    }


def event_json(event: dict) -> dict:
    """The stored event as the feed answers it: error texts escaped (B4-api 9.4)."""
    data = dict(event["data"])
    if isinstance(data.get("error"), str):
        data["error"] = escape_controls(data["error"])
    return event | {"data": data}


def escape_controls(text: str) -> str:
    """Every `C*` character as `\\xNN` or `\\uNNNN` (plan 1.8), as `cli._escape` does."""
    return "".join(
        (f"\\x{ord(ch):02x}" if ord(ch) <= 0xFF else f"\\u{ord(ch):04x}")
        if unicodedata.category(ch)[0] == "C"
        else ch
        for ch in text
    )
