"""The `worker` service: claims queued jobs and runs each in a child process of its own
(B4-jobs AC-8–AC-16, AC-20, AC-22, AC-23, AC-25, AC-29, AC-42, AC-44, D-1, plan 1.4–1.6,
1.11; B4-api AC-28–AC-30, plan 1.8).

This process holds no run data: it imports no `pyarrow` and no `app.backtest`, since its memory is
outside the memory budget (plan 1.4). `python -m backtester.entrypoints.worker --health` exits 0
only while the loop's heartbeat is under 60 s old.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol

from backtester.adapters.mt5.client import clean
from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.memory_holds import SqliteMemoryBudget
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.adapters.storage.run_rename import RenameFailed, rename_run
from backtester.adapters.storage.ulid import is_run_id, new_run_id
from backtester.domain.jobs.jobs import Job, JobStatus, crash_text, escape_controls, event_json
from backtester.domain.market.broker import iso_utc
from backtester.domain.runs.live_events import SIGNAL_TYPES
from backtester.entrypoints.webhook import WebhookSender, http_post, webhook_url

TICK_S = 0.5
HEARTBEAT_S = 10.0
HEALTHY = timedelta(seconds=60)
PROGRESS_S = 1.0  # AC-9 allows 5 s
DEFAULT_WORKERS = 2
DEFAULT_TIMEOUT_S = 900
STAGING = ".partial"
EVENT_KEEP = timedelta(days=30)  # B4-api AC-29
SIGNAL_KEEP = timedelta(hours=24)  # trade and strategy signals (B3-live-events AC-27, D-3)
PRUNE_S = 3600.0
FEED_BATCH = 200


class SettingsError(Exception):
    """A setting the worker reads is unusable; one line, printed before exit 1."""


def _whole(env: Mapping[str, str], name: str, default: int | None) -> int:
    value = env.get(name) or ""
    if not value:
        if default is None:
            raise SettingsError(f"{name} not set")
        return default
    if not re.fullmatch(r"[1-9][0-9]*", value):
        raise SettingsError(f"bad {name}: {escape_controls(value)}")
    return int(value)


def _web_base_url(value: str) -> str | None:
    """As `bt`'s `WEB_BASE_URL` (B1-minimal-chart AC-8, AC-9)."""
    if not value:
        return None
    bad = not value.startswith(("http://", "https://")) or any(
        ch.isspace() or unicodedata.category(ch).startswith("C") for ch in value
    )
    if bad:
        raise SettingsError(f"bad WEB_BASE_URL: {clean(value)}")
    return value.rstrip("/")


@dataclass(frozen=True)
class Settings:
    memory_mib: int
    workers: int = DEFAULT_WORKERS
    timeout_s: int = DEFAULT_TIMEOUT_S
    web_base_url: str | None = None
    webhook_url: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        """AC-22, AC-38, AC-42, AC-44."""
        memory = _whole(env, "RUN_MEMORY_MIB", None)
        workers = _whole(env, "JOB_WORKERS", DEFAULT_WORKERS)
        timeout = _whole(env, "JOB_TIMEOUT_S", DEFAULT_TIMEOUT_S)
        base = _web_base_url(env.get("WEB_BASE_URL") or "")
        try:
            hook = webhook_url(env.get("AGENTS_WEBHOOK_URL"))
        except ValueError as e:
            raise SettingsError(str(e)) from e
        return cls(memory, workers, timeout, base, hook)


class Child(Protocol):
    """What the worker needs of a child process; `subprocess.Popen` in text mode fits."""

    stdout: Iterable[str] | None

    def poll(self) -> int | None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


def spawn_child(job_id: str, run_id: str) -> Child:
    """The job child of plan 1.4; its stderr goes to the worker's."""
    return subprocess.Popen(
        [sys.executable, "-m", "backtester.entrypoints.job_run", job_id, run_id],
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def json_log(line: dict) -> None:
    stamped = {"time": iso_utc(datetime.now(UTC)), **line}
    print(json.dumps(stamped), file=sys.stderr, flush=True)


@dataclass
class _Try:
    """One child computing one job."""

    job_id: str
    run_id: str
    child: Child
    lines: queue.Queue[str]
    reader: threading.Thread
    loaded_at: float | None = None  # monotonic time the bars were loaded (D-5)
    progress: str | None = None  # the last line not yet written
    written_at: float | None = None
    outcome: dict | None = None
    killed: str | None = None  # "cancelled" or "timeout"


def _read(child: Child, lines: queue.Queue[str]) -> None:
    for line in child.stdout or ():
        lines.put(line)


class EventSink(Protocol):
    """Where the worker hands the feed's events: `WebhookSender` fits."""

    def send(self, event: dict) -> None: ...


class Worker:
    def __init__(
        self,
        store: SqliteJobs,
        budget_store: SqliteMemoryBudget,
        runs_root: Path,
        index_path: Path,
        spawn: Callable[[str, str], Child],
        now: Callable[[], datetime],
        monotonic: Callable[[], float],
        settings: Settings,
        *,
        new_id: Callable[[], str] = new_run_id,
        log: Callable[[dict], None] = json_log,
        sender: EventSink | None = None,
    ) -> None:
        self._store = store
        self._budget = budget_store
        self._runs = runs_root
        self._index_path = index_path
        self._spawn = spawn
        self._now = now
        self._monotonic = monotonic
        self._settings = settings
        self._new_id = new_id
        self._log = log
        self._sender = sender
        self._tries: dict[str, _Try] = {}
        self._beat_at: float | None = None
        self._queued_to: int | None = None  # the highest event ID handed to the sender
        self._head: int | None = None  # the newest event ID the cursor was last set to
        self._pruned_at: float | None = None

    def start(self) -> None:
        """Jobs an earlier worker left `running`: back to `queued` once, then `failed` (AC-15,
        AC-16), with their tries' files and holds removed (plan 1.5, 1.6). Their events are stored
        by the store and pushed by `tick`."""
        for job in self._store.requeue_interrupted(self._now()):
            if job.attempt_run_id is not None:
                self._clean(job.attempt_run_id)
            self._budget.release(job.job_id)
            event = "job_requeued" if job.status == JobStatus.QUEUED else "job_ended"
            self._log(
                {"event": event, "job_id": job.job_id, "run_id": job.attempt_run_id}
                | {"status": str(job.status), "error_code": job.error_code}
            )

    def tick(self) -> None:
        """One turn of the loop: heartbeat, children's lines, kills, ends, then new jobs."""
        mono = self._monotonic()
        if self._beat_at is None or mono - self._beat_at >= HEARTBEAT_S:
            self._store.heartbeat(self._now())
            self._beat_at = mono
        running = {job.job_id: job for job in self._store.running()}
        for t in list(self._tries.values()):
            self._take_lines(t, mono)
            job = running.get(t.job_id)
            if t.killed is None and t.outcome is None:
                if job is not None and job.cancel_requested:  # AC-25
                    self._kill(t, "cancelled")
                elif t.loaded_at is not None and mono - t.loaded_at >= self._settings.timeout_s:
                    self._kill(t, "timeout")  # AC-23
            if t.child.poll() is not None:
                t.reader.join(timeout=5.0)
                self._take_lines(t, mono)
                self._finish(t)
        self._feed(mono)
        while len(self._tries) < self._settings.workers:
            job = self._store.claim_next(self._now(), self._settings.workers)
            if job is None:
                break
            self._begin(job)

    def stop(self) -> None:
        """Kill every child and leave its job `running`, so the next start requeues it."""
        for t in self._tries.values():
            t.child.kill()
            t.child.wait(timeout=5.0)
        self._tries.clear()

    def _begin(self, job: Job) -> None:
        run_id = self._new_id()  # a fresh ID per try (plan 1.6)
        self._store.set_attempt(job.job_id, run_id)
        child = self._spawn(job.job_id, run_id)
        lines: queue.Queue[str] = queue.Queue()
        reader = threading.Thread(target=_read, args=(child, lines), daemon=True)
        reader.start()
        self._tries[job.job_id] = _Try(job.job_id, run_id, child, lines, reader)
        self._log({"event": "job_started", "job_id": job.job_id, "run_id": run_id})

    def _take_lines(self, t: _Try, mono: float) -> None:
        while True:
            try:
                raw = t.lines.get_nowait()
            except queue.Empty:
                break
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(line, dict):
                continue
            if "progress" in line:
                t.progress = str(line["progress"])
            elif line.get("loaded") is True and t.loaded_at is None:
                t.loaded_at = mono
                self._store.set_loaded(t.job_id, self._now())
            elif "done" in line or "failed" in line:
                t.outcome = line
        if t.progress is not None and (t.written_at is None or mono - t.written_at >= PROGRESS_S):
            self._store.set_progress(t.job_id, escape_controls(t.progress))  # AC-9
            t.progress, t.written_at = None, mono

    def _kill(self, t: _Try, why: str) -> None:
        t.killed = why
        t.child.kill()

    def _finish(self, t: _Try) -> None:
        del self._tries[t.job_id]
        if t.progress is not None:
            self._store.set_progress(t.job_id, escape_controls(t.progress))
        status, fields = self._result(t)
        now = self._now()
        stored = status == JobStatus.DONE and not fields["reused"]
        if not stored:  # AC-14; never a reused run's files, which carry another ID
            self._clean(t.run_id)
        self._budget.release(t.job_id)  # AC-18
        finished = self._store.finish(t.job_id, status, now, **fields)
        self._log(
            {"event": "job_ended", "job_id": t.job_id, "run_id": fields.get("run_id", t.run_id)}
            | {"status": str(status), "error_code": fields.get("error_code")}
        )
        if finished and status == JobStatus.DONE:
            self._rename(t.job_id)

    def _rename(self, job_id: str) -> None:
        """Rename a `done` job's run, a reused one too, to the config saved from the job while it
        was `queued` or `running` (run-origin-2026-12-13 AC-17); read after `finish`, so a save
        after that renames the run itself."""
        job = self._store.get(job_id)
        if job is None or job.save_as is None or not is_run_id(job.run_id or ""):
            return
        line = {"job_id": job_id, "run_id": job.run_id, "name": job.save_as}
        try:
            if rename_run(self._runs, self._index_path, job.run_id, job.save_as):
                self._log({"event": "run_renamed"} | line)
        except RenameFailed as e:
            self._log({"event": "run_rename_failed"} | line | {"error": clean(e.reason)})

    def _result(self, t: _Try) -> tuple[JobStatus, dict]:
        if t.killed == "cancelled":
            return JobStatus.CANCELLED, {}
        if t.killed == "timeout":
            error = f"timed out after {self._settings.timeout_s} s of computing"
            return JobStatus.FAILED, {"error_code": "timeout", "error": error}
        out = t.outcome
        if out is not None and isinstance(out.get("done"), str):
            run_id = out["done"]
            base = self._settings.web_base_url
            link = None if base is None else f"{base}/runs/{run_id}"
            fields = {"run_id": run_id, "link": link, "reused": out.get("reused") is True}
            return JobStatus.DONE, fields
        if out is not None and isinstance(out.get("failed"), str):
            day = out.get("available_from")
            return JobStatus.FAILED, {
                "error_code": out["failed"],
                "error": escape_controls(str(out.get("error") or "")),
                "available_from": day if isinstance(day, str) else None,
            }
        code = t.child.poll()
        assert code is not None  # only ended children are finished
        error = crash_text(code)
        return JobStatus.FAILED, {"error_code": "crashed", "error": error}  # AC-13

    def _clean(self, run_id: str) -> None:
        """Remove a try's folders and index row (plan 1.6)."""
        for folder in (self._runs / run_id, self._runs / STAGING / run_id):
            shutil.rmtree(folder, ignore_errors=True)
        index = SqliteRunIndex(self._index_path)
        try:
            index.drop([run_id])
        finally:
            index.close()

    def _feed(self, mono: float) -> None:
        """Hand the sender the events above the highest queued, from the saved cursor (AC-28);
        with no sender the cursor follows the newest event, so a URL set later sends no backlog.
        Once an hour, drop events older than 30 days (AC-29), and signal events older than 24 h
        (B3-live-events AC-27)."""
        if self._pruned_at is None or mono - self._pruned_at >= PRUNE_S:
            now = self._now()
            self._store.delete_events_before(now - EVENT_KEEP)
            self._store.delete_events_before(now - SIGNAL_KEEP, SIGNAL_TYPES)
            self._pruned_at = mono
        if self._sender is None:
            head = self._store.last_event_id()
            if head != self._head:
                self._store.set_webhook_cursor(head)
                self._head = head
            return
        if self._queued_to is None:
            self._queued_to = self._store.webhook_cursor() or 0
        while found := self._store.events(self._queued_to, [], FEED_BATCH):
            for event in found:
                self._sender.send(event_json(event))
            self._queued_to = found[-1]["event_id"]


def _db_path() -> Path:
    return Path(os.environ.get("BT_DB_PATH") or "data/db/backtester.sqlite3")


def _runs_root() -> Path:
    return Path(os.environ.get("BT_RUNS_DIR") or "runs")


def health(db: Path, now: datetime) -> int:
    """0 while the heartbeat is under 60 s old (plan 1.11)."""
    store = SqliteJobs(db)
    try:
        beat = store.last_heartbeat()
    finally:
        store.close()
    return 0 if beat is not None and now - beat < HEALTHY else 1


def main(
    argv: list[str] | None = None,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    spawn: Callable[[str, str], Child] = spawn_child,
    env: Mapping[str, str] | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="worker", description="Runs queued backtest jobs.")
    parser.add_argument("--health", action="store_true", help="exit 0 while the loop is alive")
    args = parser.parse_args(argv)
    if args.health:
        return health(_db_path(), now())
    try:
        settings = Settings.from_env(os.environ if env is None else env)
    except SettingsError as e:
        print(e, file=sys.stderr, flush=True)
        return 1
    stopping = threading.Event()
    signal.signal(signal.SIGTERM, lambda signum, frame: stopping.set())
    db = _db_path()
    store = SqliteJobs(db)
    budget = SqliteMemoryBudget(db, now, sleep)
    saved = threading.local()

    def save_cursor(event_id: int) -> None:
        # Runs on the sender's thread, which needs a connection of its own.
        if not hasattr(saved, "store"):
            saved.store = SqliteJobs(db)
        saved.store.set_webhook_cursor(event_id)

    sender = (
        None
        if settings.webhook_url is None
        else WebhookSender(settings.webhook_url, http_post, sleep, json_log, save_cursor)
    )
    worker = Worker(
        store, budget, _runs_root(), db, spawn, now, monotonic, settings,
        sender=sender,
    )  # fmt: skip
    json_log({"event": "worker_started", "workers": settings.workers})
    try:
        worker.start()
        while not stopping.is_set():
            worker.tick()
            stopping.wait(TICK_S)
    finally:
        worker.stop()
        budget.close()
        store.close()
        json_log({"event": "worker_stopped"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
