"""The SQLite job store (B4-jobs AC-5, AC-15, AC-16, AC-24–AC-26, AC-28, AC-30–AC-33)."""

import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.domain.jobs.jobs import (
    Create,
    Existing,
    JobStatus,
    KeyConflict,
    NewJob,
    QueueFull,
)

T0 = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def new(job_id: str, seed: int = 0, at: datetime = T0) -> NewJob:
    return NewJob(job_id, "t", "n", {"a": 1}, "2025-01-01", "2025-12-31", seed, False, "admin", at)


@pytest.fixture
def jobs(tmp_path: Path) -> SqliteJobs:
    return SqliteJobs(tmp_path / "db" / "catalog.sqlite")


def test_submit_stores_a_queued_job(jobs: SqliteJobs) -> None:
    job, decision = jobs.submit(new("J1"), None, T0)
    assert decision == Create()
    assert job is not None
    assert (job.status, job.config, job.seed, job.created_utc) == (
        JobStatus.QUEUED,
        {"a": 1},
        0,
        "2026-12-12T10:00:00Z",
    )
    assert jobs.get("J1") == job
    assert jobs.get("nope") is None


def test_same_request_returns_the_active_job(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1"), None, T0)
    job, decision = jobs.submit(new("J2"), None, T0)
    assert decision == Existing("J1")
    assert job is not None and job.job_id == "J1"
    assert jobs.get("J2") is None


def test_ended_job_is_not_a_twin(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1"), None, T0)
    jobs.cancel("J1", T0)
    _, decision = jobs.submit(new("J2"), None, T0)
    assert decision == Create()


def test_queue_limit(jobs: SqliteJobs) -> None:
    for i in range(3):
        jobs.submit(new(f"J{i}", seed=i), None, T0, max_queued=3)
    job, decision = jobs.submit(new("J9", seed=9), None, T0, max_queued=3)
    assert (job, decision) == (None, QueueFull())
    assert jobs.get("J9") is None


def test_idempotency_key(jobs: SqliteJobs) -> None:
    first, _ = jobs.submit(new("J1"), "k", T0)
    jobs.cancel("J1", T0)
    again, decision = jobs.submit(new("J2"), "k", T0 + timedelta(hours=23))
    assert decision == Existing("J1")  # whatever its status
    assert again == jobs.get("J1") and first is not None
    other, decision = jobs.submit(new("J3", seed=5), "k", T0 + timedelta(hours=23))
    assert (other, decision) == (None, KeyConflict())
    assert jobs.get("J3") is None


def test_old_key_is_replaced(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1"), "k", T0)
    jobs.cancel("J1", T0)
    later = T0 + timedelta(hours=25)
    job, decision = jobs.submit(new("J2", seed=5), "k", later)
    assert decision == Create() and job is not None and job.job_id == "J2"
    again, decision = jobs.submit(new("J3", seed=5), "k", later)
    assert decision == Existing("J2")
    assert again is not None and again.job_id == "J2"


def test_key_stored_with_the_twin_it_answers_with(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1"), None, T0)
    _, decision = jobs.submit(new("J2"), "k", T0)
    assert decision == Existing("J1")
    jobs.cancel("J1", T0)
    job, decision = jobs.submit(new("J3"), "k", T0)
    assert decision == Existing("J1") and job is not None and job.status == JobStatus.CANCELLED


def test_two_connections_at_once_store_one_job(tmp_path: Path) -> None:
    path = tmp_path / "catalog.sqlite"
    SqliteJobs(path).close()  # create the schema once
    barrier = threading.Barrier(2)
    results: list = []

    def go(job_id: str) -> None:
        store = SqliteJobs(path)
        barrier.wait()
        results.append(store.submit(new(job_id), None, T0))

    threads = [threading.Thread(target=go, args=(f"J{i}",)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(type(d).__name__ for _, d in results) == ["Create", "Existing"]
    assert len({j.job_id for j, _ in results if j is not None}) == 1
    reader = SqliteJobs(path)
    stored = [reader.get("J0"), reader.get("J1")]
    assert sum(j is not None for j in stored) == 1


def test_cancel_outcomes(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1"), None, T0)
    jobs.submit(new("J2", seed=2), None, T0)
    job, outcome = jobs.cancel("J1", T0 + timedelta(seconds=1))
    assert outcome == "cancelled" and job is not None
    assert (job.status, job.finished_utc) == (JobStatus.CANCELLED, "2026-12-12T10:00:01Z")
    assert jobs.cancel("J1", T0)[1] == "ended"
    assert jobs.claim_next(T0, 2).job_id == "J2"  # type: ignore[union-attr]
    job, outcome = jobs.cancel("J2", T0)
    assert outcome == "requested" and job is not None
    assert (job.status, job.cancel_requested) == (JobStatus.RUNNING, True)
    assert jobs.cancel("nope", T0) == (None, "missing")


def test_claim_next_oldest_first_and_limit(jobs: SqliteJobs) -> None:
    jobs.submit(new("B", seed=1, at=T0), None, T0)
    jobs.submit(new("A", seed=2, at=T0), None, T0)
    jobs.submit(new("C", seed=3, at=T0 - timedelta(seconds=5)), None, T0)
    first = jobs.claim_next(T0, 2)
    second = jobs.claim_next(T0, 2)
    assert first is not None and second is not None
    assert [first.job_id, second.job_id] == ["C", "A"]  # created_utc, then job_id
    assert first.status == JobStatus.RUNNING and first.started_utc == "2026-12-12T10:00:00Z"
    assert jobs.claim_next(T0, 2) is None  # two running already
    assert [j.job_id for j in jobs.running()] == ["C", "A"]


def test_milliseconds_sort_before_whole_seconds(jobs: SqliteJobs) -> None:
    jobs.submit(new("A", seed=1, at=T0), None, T0)
    jobs.submit(new("B", seed=2, at=T0 + timedelta(milliseconds=5)), None, T0)
    jobs.submit(new("Z", seed=3, at=T0 - timedelta(milliseconds=5)), None, T0)
    assert [jobs.claim_next(T0, 9).job_id for _ in range(3)] == ["Z", "A", "B"]  # type: ignore[union-attr]


def test_progress_loaded_attempt_and_finish(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1"), None, T0)
    jobs.claim_next(T0, 1)
    jobs.set_attempt("J1", "R1")
    jobs.set_progress("J1", "processed 2025-03")
    jobs.set_loaded("J1", T0 + timedelta(seconds=3))
    job = jobs.get("J1")
    assert job is not None
    assert (job.attempt_run_id, job.progress, job.loaded_utc) == (
        "R1",
        "processed 2025-03",
        "2026-12-12T10:00:03Z",
    )
    done = T0 + timedelta(seconds=9)
    assert jobs.finish(
        "J1", JobStatus.DONE, done, run_id="R1", link="http://x/runs/R1", reused=True
    )
    job = jobs.get("J1")
    assert job is not None
    assert (job.status, job.run_id, job.link, job.reused, job.finished_utc) == (
        JobStatus.DONE,
        "R1",
        "http://x/runs/R1",
        True,
        "2026-12-12T10:00:09Z",
    )
    assert not jobs.finish("J1", JobStatus.FAILED, done, error="late")  # only from running
    assert jobs.get("J1").status == JobStatus.DONE  # type: ignore[union-attr]


def test_finish_refuses_unknown_fields(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1"), None, T0)
    jobs.claim_next(T0, 1)
    with pytest.raises(ValueError):
        jobs.finish("J1", JobStatus.FAILED, T0, progress="x = 1; --")


def test_finish_does_not_overwrite_a_cancelled_job(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1"), None, T0)
    jobs.cancel("J1", T0)
    assert not jobs.finish("J1", JobStatus.DONE, T0, run_id="R")


def test_requeue_once_then_fail(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1"), None, T0)
    jobs.claim_next(T0, 1)
    jobs.set_attempt("J1", "R1")
    jobs.set_progress("J1", "processed 2025-01")
    [back] = jobs.requeue_interrupted(T0 + timedelta(seconds=30))
    assert (back.status, back.requeued, back.started_utc, back.progress) == (
        JobStatus.QUEUED,
        True,
        None,
        None,
    )
    assert back.created_utc == "2026-12-12T10:00:00Z" and back.attempt_run_id == "R1"
    assert jobs.requeue_interrupted(T0) == []
    jobs.claim_next(T0, 1)
    [failed] = jobs.requeue_interrupted(T0 + timedelta(seconds=60))
    assert (failed.status, failed.error_code, failed.error, failed.finished_utc) == (
        JobStatus.FAILED,
        "interrupted",
        "interrupted twice by a worker restart",
        "2026-12-12T10:01:00Z",
    )


def test_requeue_ends_a_cancel_requested_job_cancelled(jobs: SqliteJobs) -> None:
    # A cancel answered 202 whose worker died before it acted (AC-25): first or second time.
    for job_id, requeued_before in (("J1", False), ("J2", True)):
        jobs.submit(new(job_id, seed=int(job_id[1:])), None, T0)
        if requeued_before:
            jobs.claim_next(T0, 1)
            jobs.requeue_interrupted(T0)
        jobs.claim_next(T0, 1)
        jobs.set_attempt(job_id, "R" + job_id)
        assert jobs.cancel(job_id, T0)[1] == "requested"
        [ended] = jobs.requeue_interrupted(T0 + timedelta(seconds=30))
        assert (ended.status, ended.finished_utc, ended.error_code, ended.error) == (
            JobStatus.CANCELLED,
            "2026-12-12T10:00:30Z",
            None,
            None,
        )
        assert ended.attempt_run_id == "R" + job_id
        assert ended.started_utc is not None  # so `cancelled_while_queued` leaves it out


def test_cancelled_while_queued_since(jobs: SqliteJobs) -> None:
    for i in range(1, 6):
        jobs.submit(new(f"J{i}", seed=i), None, T0)
    jobs.cancel("J1", T0 + timedelta(seconds=1))
    jobs.cancel("J2", T0 + timedelta(seconds=2, milliseconds=500))
    jobs.claim_next(T0, 1)  # J3 runs; its cancel is the worker's to end
    jobs.cancel("J3", T0)
    jobs.finish("J3", JobStatus.CANCELLED, T0 + timedelta(seconds=3))
    jobs.claim_next(T0, 1)
    jobs.finish("J4", JobStatus.DONE, T0 + timedelta(seconds=3), run_id="R4")

    def ids(since: datetime | None) -> list[str]:
        return [j.job_id for j in jobs.cancelled_while_queued(since)]

    assert ids(None) == ["J1", "J2"]
    assert ids(T0 + timedelta(seconds=1)) == ["J1", "J2"]  # from `since` on, inclusive
    # Compared as times: as text, `…01Z` would sort after `…01.200Z`.
    assert ids(T0 + timedelta(seconds=1, milliseconds=200)) == ["J2"]
    assert ids(T0 + timedelta(seconds=3)) == []


def test_heartbeat(jobs: SqliteJobs) -> None:
    assert jobs.last_heartbeat() is None
    jobs.heartbeat(T0)
    jobs.heartbeat(T0 + timedelta(seconds=10))
    assert jobs.last_heartbeat() == T0 + timedelta(seconds=10)
