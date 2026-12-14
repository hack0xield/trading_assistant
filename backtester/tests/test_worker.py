"""The worker loop on a fake child and a fake clock (B4-jobs AC-8–AC-10, AC-13–AC-16, AC-18,
AC-20, AC-22, AC-23, AC-25, AC-29, AC-34, AC-36, AC-42, AC-44, plan 1.4–1.6, 1.11)."""

import json
import os
import queue
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.memory_holds import SqliteMemoryBudget
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.jobs.jobs import Job, JobStatus, NewJob
from backtester.domain.market.broker import iso_utc
from backtester.domain.runs.index import IndexRow, index_row
from backtester.entrypoints import worker as worker_mod
from backtester.entrypoints.webhook import WebhookSender
from backtester.entrypoints.worker import EventSink, Settings, SettingsError, Worker

T0 = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
BASE = "http://localhost:8000"


class FakeChild:
    """A child whose stdout lines and exit the test plays."""

    def __init__(self) -> None:
        self._lines: queue.Queue[str | None] = queue.Queue()
        self.returncode: int | None = None
        self.killed = False

    @property
    def stdout(self) -> Iterator[str]:
        while (line := self._lines.get()) is not None:
            yield line

    def say(self, **line: object) -> None:
        self._lines.put(json.dumps(line) + "\n")

    def raw(self, text: str) -> None:
        self._lines.put(text)

    def exit(self, code: int) -> None:
        self.returncode = code
        self._lines.put(None)

    def poll(self) -> int | None:
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        if self.returncode is None:
            self.exit(-9)

    def wait(self, timeout: float | None = None) -> int:
        assert self.returncode is not None
        return self.returncode


class Clock:
    def __init__(self) -> None:
        self.mono = 1000.0
        self.utc = T0

    def now(self) -> datetime:
        return self.utc

    def monotonic(self) -> float:
        return self.mono

    def advance(self, seconds: float) -> None:
        self.mono += seconds
        self.utc += timedelta(seconds=seconds)


class Sink:
    """A fake event sender: keeps what the worker hands it."""

    def __init__(self, sent: list[dict]) -> None:
        self.sent = sent

    def send(self, event: dict) -> None:
        self.sent.append(event)


def ended(sent: list[dict]) -> list[tuple[str, str]]:
    return [(e["job_id"], e["data"]["status"]) for e in sent]


class Rig:
    def __init__(self, root: Path, settings: Settings) -> None:
        self.db = root / "db" / "backtester.sqlite3"
        self.runs = root / "runs"
        self.clock = Clock()
        self.store = SqliteJobs(self.db)
        self.budget = SqliteMemoryBudget(self.db, self.clock.now, lambda s: None)
        self.children: dict[str, FakeChild] = {}
        self.spawned: list[tuple[str, str]] = []
        self.logs: list[dict] = []
        self.sent: list[dict] = []
        self._ids = iter(f"01JRUN{i:020d}" for i in range(1, 1000))
        self.settings = settings
        self.worker = self.make(Sink(self.sent))

    def make(self, sender: EventSink | None) -> Worker:
        return Worker(
            self.store, self.budget, self.runs, self.db, self.spawn, self.clock.now,
            self.clock.monotonic, self.settings, new_id=lambda: next(self._ids),
            log=self.logs.append, sender=sender,
        )  # fmt: skip

    def spawn(self, job_id: str, run_id: str) -> FakeChild:
        child = FakeChild()
        self.children[job_id] = child
        self.spawned.append((job_id, run_id))
        return child

    def submit(self, job_id: str) -> None:
        """A job with a request of its own: the seed is the job's number."""
        new = NewJob(
            job_id, "sample_ma_cross", "eurusd_h1", {"a": 1}, "2025-01-01", "2025-12-31",
            int(job_id[1:]),
            False, "admin", self.clock.now(),
        )  # fmt: skip
        self.clock.advance(0.001)
        self.store.submit(new, None, self.clock.now())

    def job(self, job_id: str) -> Job:
        job = self.store.get(job_id)
        assert job is not None
        return job

    def until(self, done: Callable[[], bool]) -> None:
        """Tick until `done`; the child's lines reach the worker on a thread."""
        deadline = time.monotonic() + 2.0
        while True:
            self.worker.tick()
            if done():
                return
            assert time.monotonic() < deadline, "condition not reached"
            time.sleep(0.001)

    def end(self, job_id: str, code: int = 0, **outcome: object) -> None:
        child = self.children[job_id]
        if outcome:
            child.say(**outcome)
        child.exit(code)
        self.until(lambda: self.job(job_id).status != JobStatus.RUNNING)

    def attempt(self, job_id: str) -> str:
        run_id = self.job(job_id).attempt_run_id
        assert run_id is not None
        return run_id

    def leave_files(self, run_id: str) -> None:
        """A try's folders and index row, as a run stopped while storing leaves them."""
        (self.runs / run_id).mkdir(parents=True)
        (self.runs / ".partial" / run_id).mkdir(parents=True)
        index = SqliteRunIndex(self.db)
        index.add(IndexRow(run_id, "2026-12-12T10:00:00Z", "t", "n", "EURUSD", "H1",
                           "2025-01-01", "2025-12-31", "admin", "0" * 64, 0, 0.0))  # fmt: skip
        index.close()

    def files_of(self, run_id: str) -> list[str]:
        index = SqliteRunIndex(self.db)
        indexed = run_id in index.ids()
        index.close()
        return [
            *(["folder"] if (self.runs / run_id).exists() else []),
            *(["partial"] if (self.runs / ".partial" / run_id).exists() else []),
            *(["index"] if indexed else []),
        ]

    def hold(self, hold_id: str) -> None:
        self.budget._db.execute(
            "INSERT INTO memory_holds VALUES (?, 100, 'held', ?, ?)",
            (hold_id, "2026-12-12T10:00:00Z", "2026-12-12T10:00:00Z"),
        )

    def hold_ids(self) -> list[str]:
        return [h.hold_id for h in self.budget.holds()]


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    r = Rig(tmp_path, Settings(memory_mib=2300, workers=2, timeout_s=900, web_base_url=BASE))
    yield r
    for child in r.children.values():
        if child.returncode is None:
            child.exit(0)


# AC-8


def test_claims_the_oldest_jobs_up_to_the_worker_count(rig: Rig) -> None:
    for job_id in ("J1", "J2", "J3"):
        rig.submit(job_id)
    rig.worker.tick()
    assert [s[0] for s in rig.spawned] == ["J1", "J2"]
    assert [rig.job(j).status for j in ("J1", "J2", "J3")] == ["running", "running", "queued"]
    assert rig.job("J1").started_utc is not None
    assert rig.job("J1").attempt_run_id == rig.spawned[0][1]
    rig.end("J1", done=rig.spawned[0][1], reused=False)
    rig.worker.tick()
    assert [s[0] for s in rig.spawned] == ["J1", "J2", "J3"]


def test_logs_start_and_end_with_job_and_run_ids(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    run_id = rig.attempt("J1")
    rig.end("J1", done=run_id, reused=False)
    events = [(e["event"], e["job_id"], e["run_id"]) for e in rig.logs]
    assert events == [("job_started", "J1", run_id), ("job_ended", "J1", run_id)]


def test_heartbeat_every_10_s(rig: Rig) -> None:
    rig.worker.tick()
    assert rig.store.last_heartbeat() == T0
    rig.clock.advance(9)
    rig.worker.tick()
    assert rig.store.last_heartbeat() == T0
    rig.clock.advance(1)
    rig.worker.tick()
    assert rig.store.last_heartbeat() == T0 + timedelta(seconds=10)


# AC-9


def test_progress_is_written_at_most_once_a_second_escaped(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    child = rig.children["J1"]
    child.say(progress="processed 2025-01")
    rig.until(lambda: rig.job("J1").progress == "processed 2025-01")
    child.say(progress="processed 2025-02")
    child.say(progress="bridge said \x1b[31mno")
    time.sleep(0.02)
    rig.worker.tick()
    assert rig.job("J1").progress == "processed 2025-01"
    rig.clock.advance(1)
    rig.worker.tick()
    assert rig.job("J1").progress == "bridge said \\x1b[31mno"


def test_a_line_that_is_not_json_is_ignored(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    rig.children["J1"].raw("Traceback (most recent call last):\n")
    rig.end("J1", 1)
    assert rig.job("J1").error == "exited 1"


# AC-10, AC-29


def test_a_stored_run_ends_done_with_its_link(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    run_id = rig.attempt("J1")
    rig.leave_files(run_id)  # the child stored and indexed it
    rig.end("J1", done=run_id, reused=False)
    job = rig.job("J1")
    assert (job.status, job.run_id, job.link, job.reused, job.finished_utc is not None) == (
        "done", run_id, f"{BASE}/runs/{run_id}", False, True,
    )  # fmt: skip
    assert rig.files_of(run_id) == ["folder", "partial", "index"]


def test_a_reused_run_ends_done_with_that_run(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    rig.leave_files("01JOLDRUN00000000000000000")
    rig.end("J1", done="01JOLDRUN00000000000000000", reused=True)
    job = rig.job("J1")
    assert (job.status, job.run_id, job.reused) == ("done", "01JOLDRUN00000000000000000", True)
    assert job.link == f"{BASE}/runs/01JOLDRUN00000000000000000"
    assert rig.files_of("01JOLDRUN00000000000000000") == ["folder", "partial", "index"]


def test_no_web_base_url_gives_no_link(tmp_path: Path) -> None:
    rig = Rig(tmp_path, Settings(memory_mib=2300))
    rig.submit("J1")
    rig.worker.tick()
    rig.end("J1", done=rig.attempt("J1"), reused=False)
    assert (rig.job("J1").status, rig.job("J1").link) == ("done", None)


# run-origin-2026-12-13 AC-17: a run saved from a queued or running job is renamed when it ends done

NEW_RUN = "01JFZ0000000000000000005AB"
OLD_RUN = "01JFZ0000000000000000005CD"


def stored_run(rig: Rig, run_id: str) -> None:
    """A run folder with the record and metrics the index reads, indexed under `eurusd_h1`."""
    record = {
        "run_id": run_id,
        "created_utc": "2026-12-12T10:00:00Z",
        "strategy": {"type": "sample_ma_cross", "version": 1, "name": "eurusd_h1"},
        "instrument": {"symbol": "EURUSD"},
        "timeframe": "H1",
        "period": {"from": "2025-01-01", "to": "2025-12-31"},
        "config": {"type": "sample_ma_cross"},
    }
    metrics = {"trades": 1, "net_usd": 2.0}
    (rig.runs / run_id).mkdir(parents=True)
    (rig.runs / run_id / "record.json").write_text(json.dumps(record))
    (rig.runs / run_id / "metrics.json").write_text(json.dumps(metrics))
    index = SqliteRunIndex(rig.db)
    index.add(index_row(run_id, record, metrics))
    index.close()


def name_of(rig: Rig, run_id: str) -> tuple[str, str]:
    """The run's name in its record and in its index row."""
    record = json.loads((rig.runs / run_id / "record.json").read_text())
    index = SqliteRunIndex(rig.db)
    [row] = [r for r in index.find(limit=100) if r.run_id == run_id]
    index.close()
    return record["strategy"]["name"], row.name


def test_a_done_job_saved_as_a_config_gets_its_run_renamed_reused_too(rig: Rig) -> None:
    rig._ids = iter([NEW_RUN, "01JFZ0000000000000000005EF", "01JFZ0000000000000000005GH"])
    for job_id in ("J1", "J2", "J3"):
        rig.submit(job_id)
    rig.worker.tick()  # J1 and J2 run
    assert rig.store.set_save_as("J1", "test1") is not None
    assert rig.store.set_save_as("J2", "test2") is not None
    assert rig.store.set_save_as("J3", "test3") is not None  # still queued
    stored_run(rig, NEW_RUN)
    stored_run(rig, OLD_RUN)
    rig.end("J1", done=NEW_RUN, reused=False)
    rig.end("J2", done=OLD_RUN, reused=True)
    assert name_of(rig, NEW_RUN) == ("test1", "test1")
    assert name_of(rig, OLD_RUN) == ("test2", "test2")
    renamed = [e for e in rig.logs if e["event"] == "run_renamed"]
    assert [(e["job_id"], e["run_id"], e["name"]) for e in renamed] == [
        ("J1", NEW_RUN, "test1"),
        ("J2", OLD_RUN, "test2"),
    ]
    rig.end("J3", failed="run_error", error="x")  # J3 ran after J1 and failed: no rename
    assert rig.job("J3").status == "failed"
    assert len([e for e in rig.logs if e["event"] == "run_renamed"]) == 2


def test_a_job_without_a_saved_name_keeps_its_runs_name(rig: Rig) -> None:
    rig._ids = iter([NEW_RUN])
    rig.submit("J1")
    rig.worker.tick()
    stored_run(rig, NEW_RUN)
    rig.end("J1", done=NEW_RUN, reused=False)
    assert name_of(rig, NEW_RUN) == ("eurusd_h1", "eurusd_h1")


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
def test_a_rename_that_fails_is_logged_and_the_job_stays_done(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    rig.store.set_save_as("J1", "test1")
    stored_run(rig, OLD_RUN)
    (rig.runs / OLD_RUN).chmod(0o555)
    try:
        rig.end("J1", done=OLD_RUN, reused=True)
    finally:
        (rig.runs / OLD_RUN).chmod(0o755)
    assert rig.job("J1").status == "done"
    assert name_of(rig, OLD_RUN) == ("eurusd_h1", "eurusd_h1")
    [failed] = [e for e in rig.logs if e["event"] == "run_rename_failed"]
    assert (failed["job_id"], failed["run_id"], failed["name"]) == ("J1", OLD_RUN, "test1")
    assert "Permission denied" in failed["error"]


# AC-11, AC-12, AC-20


@pytest.mark.parametrize(
    ("code", "error", "day"),
    [
        ("short_history", "short history: EURUSD H1 starts 1999-01-04", "1999-01-04"),
        ("run_error", "MT5 bridge unavailable at 127.0.0.1:9", None),
        ("too_large", "this run needs about 3620 MiB for 2000000 M1 bars; RUN_MEMORY_MIB on "
         "this target is 2300 MiB", None),
    ],
)  # fmt: skip
def test_a_failed_run_keeps_its_code_and_text(
    rig: Rig, code: str, error: str, day: str | None
) -> None:
    rig.submit("J1")
    rig.worker.tick()
    run_id = rig.attempt("J1")
    rig.leave_files(run_id)
    rig.end("J1", failed=code, error=error, available_from=day)
    job = rig.job("J1")
    assert (job.status, job.error_code, job.error, job.available_from) == (
        "failed", code, error, day,
    )  # fmt: skip
    assert (job.run_id, job.link) == (None, None)
    assert rig.files_of(run_id) == []  # AC-14


def test_control_characters_in_an_error_are_escaped(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    rig.end("J1", failed="run_error", error="MT5 said \x07bad", available_from=None)
    assert rig.job("J1").error == "MT5 said \\x07bad"


# AC-13, AC-14


@pytest.mark.parametrize(
    ("code", "error"),
    [(137, "killed (exit 137): out of memory?"), (-9, "killed (exit 137): out of memory?"),
     (1, "exited 1"), (0, "exited 0")],
)  # fmt: skip
def test_a_child_without_an_outcome_crashed(rig: Rig, code: int, error: str) -> None:
    rig.submit("J1")
    rig.worker.tick()
    run_id = rig.attempt("J1")
    rig.leave_files(run_id)
    rig.end("J1", code)
    job = rig.job("J1")
    assert (job.status, job.error_code, job.error) == ("failed", "crashed", error)
    assert rig.files_of(run_id) == []


# AC-18


def test_the_hold_is_deleted_when_the_job_ends(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    rig.hold("J1")  # a child killed by the kernel can't release it
    rig.hold("bt-other")
    rig.end("J1", 137)
    assert rig.hold_ids() == ["bt-other"]


# AC-23


def test_timeout_counts_only_after_the_bars_are_loaded(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    child = rig.children["J1"]
    rig.clock.advance(5000)  # fetching and waiting for memory don't count (D-5)
    rig.worker.tick()
    child.say(loaded=True)
    rig.until(lambda: rig.job("J1").loaded_utc is not None)
    run_id = rig.attempt("J1")
    rig.leave_files(run_id)
    rig.clock.advance(899)
    rig.worker.tick()
    assert not child.killed
    rig.clock.advance(1)
    rig.until(lambda: rig.job("J1").status != JobStatus.RUNNING)
    job = rig.job("J1")
    assert child.killed
    assert (job.status, job.error_code, job.error) == (
        "failed", "timeout", "timed out after 900 s of computing",
    )  # fmt: skip
    assert rig.files_of(run_id) == []


# AC-25


def test_cancel_kills_the_child_and_ends_cancelled(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    run_id = rig.attempt("J1")
    rig.leave_files(run_id)
    rig.hold("J1")
    _, outcome = rig.store.cancel("J1", rig.clock.now())
    assert outcome == "requested"
    rig.until(lambda: rig.job("J1").status != JobStatus.RUNNING)
    assert rig.children["J1"].killed
    assert rig.job("J1").status == "cancelled"
    assert rig.files_of(run_id) == []
    assert rig.hold_ids() == []


def test_an_outcome_read_before_the_cancel_wins(rig: Rig) -> None:
    # Edge case 6.11: whichever came first.
    rig.submit("J1")
    rig.worker.tick()
    run_id = rig.attempt("J1")
    child = rig.children["J1"]
    child.say(done=run_id, reused=False)
    rig.until(lambda: rig.worker._tries["J1"].outcome is not None)
    rig.store.cancel("J1", rig.clock.now())
    rig.worker.tick()
    assert not child.killed
    rig.end("J1", 0)
    assert rig.job("J1").status == "done"


# AC-15, AC-16


def test_start_requeues_once_then_fails(rig: Rig) -> None:
    rig.submit("J1")
    rig.worker.tick()
    first = rig.attempt("J1")
    rig.leave_files(first)
    rig.hold("J1")

    again = rig.make(Sink(rig.sent))
    again.start()  # a new worker finds J1 running
    job = rig.job("J1")
    assert (job.status, job.created_utc, job.started_utc) == ("queued", "2026-12-12T10:00:00Z",
                                                              None)  # fmt: skip
    assert rig.files_of(first) == []
    assert rig.hold_ids() == []
    assert rig.logs[-1] | {"time": None} == {
        "event": "job_requeued", "job_id": "J1", "run_id": first, "status": "queued",
        "error_code": None,
    } | {"time": None}  # fmt: skip
    again.tick()
    assert rig.sent == []  # requeued, not ended

    second = rig.attempt("J1")
    assert second != first
    rig.leave_files(second)
    last = rig.make(Sink(rig.sent))
    last.start()
    last.tick()
    job = rig.job("J1")
    assert (job.status, job.error_code, job.error) == (
        "failed", "interrupted", "interrupted twice by a worker restart",
    )  # fmt: skip
    assert rig.files_of(second) == []
    assert [(e["job_id"], e["data"]["status"], e["data"]["error_code"]) for e in rig.sent] == [
        ("J1", "failed", "interrupted")
    ]


def test_start_ends_a_job_whose_cancel_was_answered_cancelled(rig: Rig) -> None:
    # AC-25: the API answered 202, then the worker died before it killed the child.
    rig.submit("J1")
    rig.worker.tick()
    first = rig.attempt("J1")
    rig.leave_files(first)
    rig.hold("J1")
    assert rig.store.cancel("J1", rig.clock.now())[1] == "requested"

    again = rig.make(Sink(rig.sent))
    rig.clock.advance(30)
    again.start()
    job = rig.job("J1")
    assert (job.status, job.finished_utc, job.error_code) == (
        "cancelled", "2026-12-12T10:00:30.001Z", None,
    )  # fmt: skip
    assert rig.files_of(first) == []
    assert rig.hold_ids() == []
    assert rig.logs[-1] | {"time": None} == {
        "event": "job_ended", "job_id": "J1", "run_id": first, "status": "cancelled",
        "error_code": None,
    } | {"time": None}  # fmt: skip
    again.tick()
    assert rig.spawned == [("J1", first)]  # not run again
    assert ended(rig.sent) == [("J1", "cancelled")]


# B4-api AC-28 (the worker's part)


def test_every_end_is_pushed_in_id_order(rig: Rig) -> None:
    for job_id in ("J1", "J2"):
        rig.submit(job_id)
    rig.worker.tick()
    rig.end("J1", done=rig.attempt("J1"), reused=False)
    rig.store.cancel("J2", rig.clock.now())
    rig.until(lambda: rig.job("J2").status != JobStatus.RUNNING)
    rig.submit("J3")
    rig.store.cancel("J3", rig.clock.now())  # queued: the API ends it, the feed carries it
    rig.worker.tick()
    rig.worker.tick()
    assert ended(rig.sent) == [("J1", "done"), ("J2", "cancelled"), ("J3", "cancelled")]
    assert [e["event_id"] for e in rig.sent] == [1, 2, 3]
    assert rig.sent == rig.store.events(0, [], 10)  # the feed's JSON


def test_a_queued_cancel_that_commits_late_is_still_sent_once(rig: Rig) -> None:
    for job_id in ("J1", "J2"):
        rig.submit(job_id)
    rig.worker.tick()
    rig.worker.tick()
    # Stamped 5 s before the worker's last look, committed after it: the ID order still finds it.
    rig.store.cancel("J2", rig.clock.now() - timedelta(seconds=5))
    for _ in range(3):
        rig.worker.tick()
        rig.clock.advance(30)
    assert ended(rig.sent) == [("J2", "cancelled")]


@pytest.mark.parametrize(("cursor", "sent"), [(None, [1, 2]), (1, [2]), (2, [])])
def test_a_restart_resumes_from_the_cursor(rig: Rig, cursor: int | None, sent: list[int]) -> None:
    rig.submit("J1")
    rig.submit("J2")
    rig.store.cancel("J1", T0)
    rig.store.cancel("J2", T0)
    if cursor is not None:
        rig.store.set_webhook_cursor(cursor)
    worker = rig.make(Sink(rig.sent))
    worker.start()
    worker.tick()
    worker.tick()
    assert [e["event_id"] for e in rig.sent] == sent


def test_no_url_sends_nothing_and_the_cursor_follows_the_head(rig: Rig) -> None:
    rig.submit("J1")
    rig.store.cancel("J1", T0)
    worker = rig.make(None)
    worker.tick()
    assert rig.store.webhook_cursor() == 1
    rig.submit("J2")
    rig.store.cancel("J2", T0)
    worker.tick()
    assert rig.store.webhook_cursor() == 2
    # A URL set later starts after the head: no backlog.
    later = rig.make(Sink(rig.sent))
    later.start()
    later.tick()
    assert rig.sent == []
    rig.submit("J3")
    rig.store.cancel("J3", T0)
    later.tick()
    assert ended(rig.sent) == [("J3", "cancelled")]


def test_three_failed_tries_leave_the_event_in_the_feed(rig: Rig) -> None:
    rig.submit("J1")
    rig.store.cancel("J1", T0)
    before = rig.store.events(0, [], 10)
    posts: list[dict] = []

    def post(url: str, body: dict, timeout: float) -> int:
        posts.append(body)
        return 500

    cursors: list[int] = []
    sender = WebhookSender("http://agents:9000/hook", post, lambda s: None, rig.logs.append,
                           cursors.append)  # fmt: skip
    worker = rig.make(sender)
    try:
        worker.tick()
    finally:
        sender.close(timeout=2)
    assert len(posts) == 3 and posts[0] == before[0]
    assert cursors == [1]
    assert rig.store.events(0, [], 10) == before
    failed = [line for line in rig.logs if line["event"] == "webhook_failed"]
    assert [line["event_id"] for line in failed] == [1, 1, 1]
    worker.tick()
    assert len(posts) == 3  # not sent again


def test_old_events_are_deleted_once_an_hour(rig: Rig) -> None:
    for job_id, at in (("J1", -1), ("J2", 1)):
        rig.submit(job_id)
        # 30 days before the first look, plus or minus a second
        rig.store.cancel(job_id, rig.clock.now() - timedelta(days=30) + timedelta(seconds=at))
    rig.worker.tick()
    assert [e["job_id"] for e in rig.store.events(0, [], 10)] == ["J2"]
    rig.submit("J3")
    rig.store.cancel("J3", rig.clock.now() - timedelta(days=31))
    rig.clock.advance(3599)
    rig.worker.tick()
    assert len(rig.store.events(0, [], 10)) == 2  # not yet: the hour is not over
    rig.clock.advance(2)
    rig.worker.tick()
    assert [e["job_id"] for e in rig.store.events(0, [], 10)] == []  # J2 is now over 30 days


def test_events_ac_24_signal_and_problem_events_are_pushed_as_the_feed_holds_them(
    rig: Rig,
) -> None:
    from backtester.adapters.storage.live_runs import SqliteLiveRuns

    live = SqliteLiveRuns(rig.db)
    types = ["strategy_signal", "trade_signal", "live_run.problem"]
    for n, type_ in enumerate(types):
        live.add({
            "type": type_, "time_utc": iso_utc(rig.clock.now()), "job_id": None, "run_id": "R",
            "requester": "a", "data": {"n": n},
        })  # fmt: skip
    rig.worker.tick()
    assert [e["type"] for e in rig.sent] == types
    assert rig.sent == rig.store.events(0, [], 10)  # the feed's JSON, in ID order
    live.close()


def test_events_ac_27_signal_events_older_than_24_h_are_deleted_within_an_hour(rig: Rig) -> None:
    from backtester.adapters.storage.live_runs import SqliteLiveRuns

    live = SqliteLiveRuns(rig.db)

    def add(type_: str, age: timedelta) -> None:
        at = rig.clock.now() - age
        live.add({
            "type": type_, "time_utc": iso_utc(at), "job_id": None, "run_id": "R", "requester": "a",
            "data": {},
        })  # fmt: skip

    for type_ in ("trade_signal", "strategy_signal", "live_run.problem", "live_run.status"):
        add(type_, timedelta(hours=25))
    add("trade_signal", timedelta(hours=23))
    rig.worker.tick()
    kept = [e["type"] for e in rig.store.events(0, [], 10)]
    assert kept == ["live_run.problem", "live_run.status", "trade_signal"]  # others stay 30 days
    live.close()


# AC-36


def test_jobs_go_on_while_the_webhook_receiver_never_answers(rig: Rig) -> None:
    hung = threading.Event()
    release = threading.Event()

    def post(url: str, body: dict, timeout: float) -> int:
        hung.set()
        release.wait(5)
        return 200

    sender = WebhookSender("http://agents:9000/hook", post, lambda s: None, lambda line: None)
    worker = rig.make(sender)
    rig.worker = worker
    try:
        for job_id in ("J1", "J2", "J3"):
            rig.submit(job_id)
        worker.tick()
        rig.end("J1", done=rig.attempt("J1"), reused=False)
        assert hung.wait(2)
        rig.end("J2", done=rig.attempt("J2"), reused=False)
        worker.tick()
        rig.end("J3", 1)
        assert [rig.job(j).status for j in ("J1", "J2", "J3")] == ["done", "done", "failed"]
    finally:
        release.set()
        sender.close(timeout=2)


# Settings: AC-22, AC-38, AC-42, AC-44


def test_settings_defaults() -> None:
    env = {"RUN_MEMORY_MIB": "2300", "JOB_WORKERS": "", "JOB_TIMEOUT_S": ""}
    assert Settings.from_env(env) == Settings(2300, 2, 900, None, None)
    assert Settings.from_env({"RUN_MEMORY_MIB": "2300"}) == Settings(2300, 2, 900, None, None)


def test_settings_read_every_value() -> None:
    env = {
        "RUN_MEMORY_MIB": "2300", "JOB_WORKERS": "4", "JOB_TIMEOUT_S": "60",
        "WEB_BASE_URL": "http://localhost:8000/", "AGENTS_WEBHOOK_URL": "http://agents:9000/hook",
    }  # fmt: skip
    assert Settings.from_env(env) == Settings(
        2300, 4, 60, "http://localhost:8000", "http://agents:9000/hook"
    )


@pytest.mark.parametrize(
    ("env", "error"),
    [
        ({"RUN_MEMORY_MIB": None}, "RUN_MEMORY_MIB not set"),
        ({"RUN_MEMORY_MIB": ""}, "RUN_MEMORY_MIB not set"),
        ({"RUN_MEMORY_MIB": "0"}, "bad RUN_MEMORY_MIB: 0"),
        ({"RUN_MEMORY_MIB": "2300 "}, "bad RUN_MEMORY_MIB: 2300 "),
        ({"RUN_MEMORY_MIB": "1​2"}, "bad RUN_MEMORY_MIB: 1\\u200b2"),
        ({"JOB_WORKERS": "0"}, "bad JOB_WORKERS: 0"),
        ({"JOB_WORKERS": "-1"}, "bad JOB_WORKERS: -1"),
        ({"JOB_WORKERS": "two"}, "bad JOB_WORKERS: two"),
        ({"JOB_WORKERS": "2\x1b"}, "bad JOB_WORKERS: 2\\x1b"),
        ({"JOB_TIMEOUT_S": "1.5"}, "bad JOB_TIMEOUT_S: 1.5"),
        ({"JOB_TIMEOUT_S": "09"}, "bad JOB_TIMEOUT_S: 09"),
        ({"JOB_TIMEOUT_S": "٣"}, "bad JOB_TIMEOUT_S: ٣"),  # an Arabic-Indic 3
        ({"WEB_BASE_URL": "localhost:8000"}, "bad WEB_BASE_URL: localhost:8000"),
        ({"AGENTS_WEBHOOK_URL": "ftp://a"}, "bad AGENTS_WEBHOOK_URL: ftp://a"),
    ],
)
def test_bad_settings(env: dict[str, str | None], error: str) -> None:
    merged = {"RUN_MEMORY_MIB": "2300"} | env
    full = {k: v for k, v in merged.items() if v is not None}
    with pytest.raises(SettingsError) as e:
        Settings.from_env(full)
    assert str(e.value) == error


def test_main_exits_1_on_a_bad_setting_and_starts_no_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BT_DB_PATH", str(tmp_path / "db.sqlite3"))
    spawned: list[str] = []

    def spawn(job_id: str, run_id: str) -> FakeChild:
        spawned.append(job_id)
        return FakeChild()

    code = worker_mod.main([], env={"RUN_MEMORY_MIB": "2300", "JOB_WORKERS": "x"}, spawn=spawn)
    assert code == 1
    assert capsys.readouterr().err == "bad JOB_WORKERS: x\n"
    assert spawned == []
    assert not (tmp_path / "db.sqlite3").exists()


# plan 1.11


@pytest.mark.parametrize(("age", "code"), [(None, 1), (0, 0), (59, 0), (60, 1)])
def test_health_follows_the_heartbeat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, age: int | None, code: int
) -> None:
    db = tmp_path / "db.sqlite3"
    monkeypatch.setenv("BT_DB_PATH", str(db))
    store = SqliteJobs(db)
    if age is not None:
        store.heartbeat(T0)
    store.close()
    now = T0 + timedelta(seconds=age or 0)
    assert worker_mod.main(["--health"], now=lambda: now) == code
