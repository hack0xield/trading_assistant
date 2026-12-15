"""The SQLite job store (B4-jobs AC-5, AC-15, AC-16, AC-24–AC-26, AC-28, AC-30–AC-33)."""

import threading
from dataclasses import replace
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


def test_heartbeat(jobs: SqliteJobs) -> None:
    assert jobs.last_heartbeat() is None
    jobs.heartbeat(T0)
    jobs.heartbeat(T0 + timedelta(seconds=10))
    assert jobs.last_heartbeat() == T0 + timedelta(seconds=10)


def test_find_and_count_filter_and_order_by_time(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1", 1, T0 + timedelta(seconds=1)), None, T0)
    jobs.submit(new("J2", 2, T0 + timedelta(seconds=1, milliseconds=500)), None, T0)  # B4-api 1.2
    jobs.submit(new("J3", 3, T0 + timedelta(seconds=2)), None, T0)
    jobs.submit(NewJob("J4", "t", "n", {"a": 1}, "2025-01-01", "2025-12-31", 4, False, "bob",
                       T0 + timedelta(seconds=2)), None, T0)  # fmt: skip
    jobs.cancel("J3", T0)
    ids = [j.job_id for j in jobs.find(None, None, 50, 0)]
    assert ids == ["J4", "J3", "J2", "J1"]  # equal times: the larger ID first
    assert [j.job_id for j in jobs.find(None, None, 2, 1)] == ["J3", "J2"]
    assert [j.job_id for j in jobs.find("cancelled", None, 50, 0)] == ["J3"]
    assert [j.job_id for j in jobs.find("queued", "bob", 50, 0)] == ["J4"]
    assert (jobs.count(None, None), jobs.count("queued", None), jobs.count(None, "bob")) == (
        4,
        3,
        1,
    )
    assert jobs.count("done", None) == 0


def test_events_for_each_ending(jobs: SqliteJobs) -> None:
    # AC-24: done, failed and cancelled through finish, the API's queued cancel and requeue.
    for i in range(1, 7):
        jobs.submit(new(f"J{i}", seed=i), None, T0)
    jobs.cancel("J1", T0 + timedelta(seconds=1))  # queued -> cancelled
    jobs.claim_next(T0, 1)  # J2 runs
    jobs.finish("J2", JobStatus.DONE, T0 + timedelta(seconds=2), run_id="R2", link="http://x/R2")
    jobs.claim_next(T0, 1)  # J3 runs
    jobs.finish("J3", JobStatus.FAILED, T0 + timedelta(seconds=3), error_code="e", error="boom")
    assert not jobs.finish("J3", JobStatus.DONE, T0)  # no longer running: no second event
    jobs.claim_next(T0, 1)  # J4 runs twice, then ends failed
    jobs.requeue_interrupted(T0)
    jobs.claim_next(T0, 1)
    jobs.requeue_interrupted(T0 + timedelta(seconds=4))
    jobs.claim_next(T0, 1)  # J5 runs; cancel requested, the worker dies
    jobs.cancel("J5", T0)
    jobs.requeue_interrupted(T0 + timedelta(seconds=5))

    got = jobs.events(0, [], 100)
    assert [(e["event_id"], e["job_id"], e["data"]["status"]) for e in got] == [
        (1, "J1", "cancelled"),
        (2, "J2", "done"),
        (3, "J3", "failed"),
        (4, "J4", "failed"),
        (5, "J5", "cancelled"),
    ]
    assert got[1] == {
        "event_id": 2, "type": "job.finished", "time_utc": "2026-12-12T10:00:02Z",
        "job_id": "J2", "run_id": "R2", "requester": "admin",
        "data": {
            "status": "done", "link": "http://x/R2", "reused": False,
            "error_code": None, "error": None,
        },
    }  # fmt: skip
    assert got[3]["data"]["error_code"] == "interrupted"
    assert jobs.last_event_id() == 5


def test_ac_27_events_before_a_time_are_deleted_only_for_the_given_types(
    jobs: SqliteJobs,
) -> None:
    for i in range(1, 4):
        jobs.submit(new(f"J{i}", seed=i), None, T0)
        jobs.cancel(f"J{i}", T0 + timedelta(seconds=i * 10))
    late = T0 + timedelta(seconds=100)
    assert jobs.delete_events_before(late, ["trade_signal"]) == 0
    assert len(jobs.events(0, [], 10)) == 3
    assert jobs.delete_events_before(late, ["job.finished"]) == 3
    assert jobs.events(0, [], 10) == []


def test_events_paging_types_and_retention(jobs: SqliteJobs) -> None:
    for i in range(1, 4):
        jobs.submit(new(f"J{i}", seed=i), None, T0)
        jobs.cancel(f"J{i}", T0 + timedelta(seconds=i * 10))
    assert [e["event_id"] for e in jobs.events(1, [], 1)] == [2]
    assert jobs.events(0, ["trade_signal"], 10) == []
    assert len(jobs.events(0, ["trade_signal", "job.finished"], 10)) == 3
    # Retention compares times, with and without milliseconds, and an ID is never reused.
    assert jobs.delete_events_before(T0 + timedelta(seconds=20)) == 1
    assert [e["event_id"] for e in jobs.events(0, [], 10)] == [2, 3]
    assert jobs.delete_events_before(T0 + timedelta(seconds=40)) == 2
    assert jobs.last_event_id() == 3
    jobs.submit(new("J4", seed=4), None, T0)
    jobs.cancel("J4", T0)
    assert [e["event_id"] for e in jobs.events(0, [], 10)] == [4]


@pytest.mark.slow
def test_event_ids_never_go_backwards_for_a_reader(tmp_path: Path) -> None:
    # AC-25: two writers on their own connections end jobs while a reader polls from its last ID.
    path = tmp_path / "db" / "catalog.sqlite"
    per_writer = 40
    setup = SqliteJobs(path)
    for w in range(2):
        for i in range(per_writer):
            setup.submit(new(f"W{w}-{i}", seed=w * 1000 + i), None, T0)
    setup.close()
    done = threading.Event()
    seen: list[int] = []
    errors: list[BaseException] = []

    def writer(w: int) -> None:
        store = SqliteJobs(path)
        try:
            for i in range(per_writer):
                job_id = f"W{w}-{i}"
                if i % 2:
                    store.cancel(job_id, T0)
                else:
                    store.claim_next(T0, 1000)
                    # claim_next takes the oldest queued job, whoever's; end whatever it gave.
                    for running in store.running():
                        store.finish(running.job_id, JobStatus.DONE, T0, run_id="R")
        except BaseException as e:  # noqa: BLE001
            errors.append(e)
        finally:
            store.close()

    def reader() -> None:
        store = SqliteJobs(path)
        last = 0
        try:
            while True:
                finished = done.is_set()
                for e in store.events(last, [], 200):
                    seen.append(e["event_id"])
                    last = e["event_id"]
                if finished:
                    return
        except BaseException as e:  # noqa: BLE001
            errors.append(e)
        finally:
            store.close()

    threads = [threading.Thread(target=writer, args=(w,)) for w in range(2)]
    watcher = threading.Thread(target=reader)
    watcher.start()
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    done.set()
    watcher.join(60)
    assert not errors
    assert seen == sorted(set(seen))  # strictly increasing: never at or below one already read
    final = SqliteJobs(path)
    try:
        assert seen == [e["event_id"] for e in final.events(0, [], 1000)]
    finally:
        final.close()


def test_overrides_and_rerun_of_round_trip_and_stay_out_of_the_hash(jobs: SqliteJobs) -> None:
    plain = new("J1")
    asked = NewJob(
        "J2", "t", "n", {"a": 1}, "2025-01-01", "2025-12-31", 0, False, "admin", T0,
        {"x": {"y": 1}}, "RUN1",
    )  # fmt: skip
    assert asked.request_sha256 == plain.request_sha256
    job, _ = jobs.submit(asked, None, T0)
    assert job is not None
    assert (job.overrides, job.rerun_of) == ({"x": {"y": 1}}, "RUN1")
    job, _ = jobs.submit(new("J3", seed=1), None, T0)
    assert job is not None and (job.overrides, job.rerun_of) == (None, None)


def test_old_jobs_table_gets_the_new_columns(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "old.sqlite"
    SqliteJobs(path).close()
    db = sqlite3.connect(path)
    for column in ("overrides_json", "rerun_of"):  # the table as schema 5 made it
        db.execute(f"ALTER TABLE jobs DROP COLUMN {column}")
    db.commit()
    db.close()
    SqliteJobs(path).close()
    db = sqlite3.connect(path)
    columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
    assert {"overrides_json", "rerun_of"} <= columns


def test_old_jobs_table_migrated_by_two_openers_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another opener adds the columns right after this one read the table (code review N2)."""
    import sqlite3

    path = tmp_path / "old.sqlite"
    SqliteJobs(path).close()
    real_connect = sqlite3.connect

    def migrate_elsewhere() -> None:
        other = real_connect(path, isolation_level=None)
        for column in ("overrides_json", "rerun_of"):
            other.execute(f"ALTER TABLE jobs ADD COLUMN {column} TEXT")
        other.close()

    old = real_connect(path)
    for column in ("overrides_json", "rerun_of"):  # the table as schema 5 made it
        old.execute(f"ALTER TABLE jobs DROP COLUMN {column}")
    old.commit()
    old.close()
    raced = []

    class Racing(sqlite3.Connection):
        def execute(self, sql: str, *args: object) -> object:  # type: ignore[override]
            cursor = super().execute(sql, *args)
            if sql.startswith("PRAGMA table_info(jobs)") and not raced:
                rows = cursor.fetchall()
                raced.append(True)
                migrate_elsewhere()
                return iter(rows)
            return cursor

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: real_connect(*a, factory=Racing, **k))
    SqliteJobs(path).close()
    monkeypatch.undo()
    assert raced
    db = sqlite3.connect(path)
    columns = [row[1] for row in db.execute("PRAGMA table_info(jobs)")]
    db.close()
    assert (columns.count("overrides_json"), columns.count("rerun_of")) == (1, 1)


def test_remove_deletes_ended_jobs_and_keeps_their_events(jobs: SqliteJobs) -> None:
    jobs.submit(new("J1"), "key-1", T0)
    jobs.cancel("J1", T0)  # queued -> cancelled, with an event
    jobs.submit(new("J2", seed=1), None, T0)
    jobs.claim_next(T0, 5)
    jobs.finish("J2", JobStatus.FAILED, T0, error_code="run_error", error="x")
    jobs.submit(new("J3", seed=2), None, T0)
    jobs.submit(new("J4", seed=3), None, T0)
    jobs.claim_next(T0, 5)  # J3 running
    jobs.submit(new("J5", seed=4), None, T0)
    events = len(jobs.events(0, [], 100))
    assert jobs.remove("nope") == (None, False)
    for open_id in ("J3", "J4", "J5"):
        job, removed = jobs.remove(open_id)
        assert job is not None and not removed
        assert jobs.get(open_id) is not None
    job, removed = jobs.remove("J1")
    assert removed and job is not None and job.status == JobStatus.CANCELLED
    assert jobs.get("J1") is None
    assert jobs.remove("J2")[1] is True
    assert jobs.get("J2") is None
    assert len(jobs.events(0, [], 100)) == events
    # the key of the removed job is gone: the same key now starts a new job
    again, decision = jobs.submit(new("J6"), "key-1", T0)
    assert decision == Create() and again is not None and again.job_id == "J6"


def test_origin_round_trips_and_stays_out_of_the_request_hash(jobs: SqliteJobs) -> None:
    origin = {"kind": "config", "name": "n", "found": True, "config": {"a": 1}, "set": ["a"],
              "period": None}  # fmt: skip
    first, _ = jobs.submit(replace(new("J1"), origin=origin), None, T0)
    assert first is not None
    assert (first.origin, first.save_as) == (origin, None)
    twin, decision = jobs.submit(replace(new("J2"), origin={**origin, "found": False}), None, T0)
    assert decision == Existing("J1")  # 1.3: a different base is the same request
    assert twin == first
    plain, _ = jobs.submit(new("J3", seed=1), None, T0)
    assert plain is not None and plain.origin is None


# B3-drift-check AC-16, AC-21


REPLAY = {"run_id": "R1", "start_utc": "2026-12-12T08:00:00Z", "cutoff_utc": "2026-12-12T09:00:00Z"}


def test_ac_16_a_replay_job_stores_its_replay_and_answers_the_active_one(jobs: SqliteJobs) -> None:
    first, decision = jobs.submit(replace(new("J1"), replay=REPLAY), None, T0)
    assert decision == Create()
    assert first is not None and first.replay == REPLAY
    assert jobs.get("J1") == first
    # Another cut-off (a later request) for the same run still answers the active job.
    later = REPLAY | {"cutoff_utc": "2026-12-12T09:30:00Z"}
    job, decision = jobs.submit(replace(new("J2", seed=1), replay=later), None, T0)
    assert decision == Existing("J1")
    assert job is not None and job.job_id == "J1" and jobs.get("J2") is None
    _, decision = jobs.submit(replace(new("J3"), replay=REPLAY | {"run_id": "R2"}), None, T0)
    assert decision == Create()
    jobs.cancel("J1", T0)
    _, decision = jobs.submit(replace(new("J4"), replay=REPLAY), None, T0)
    assert decision == Create()


def test_ac_21_a_plain_job_never_joins_a_replay_job(jobs: SqliteJobs) -> None:
    replay = replace(new("J1"), replay=REPLAY)
    assert replay.request_sha256 != new("J1").request_sha256
    jobs.submit(replay, None, T0)
    job, decision = jobs.submit(new("J2"), None, T0)
    assert decision == Create() and job is not None and job.replay is None
