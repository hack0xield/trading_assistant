"""Job rules (B4-jobs AC-5, AC-13, AC-15, AC-16, AC-27–AC-34)."""

from datetime import UTC, datetime, timedelta

from backtester.domain.jobs.jobs import (
    WEBHOOK_WAITS,
    Create,
    Existing,
    Job,
    JobStatus,
    KeyConflict,
    QueueFull,
    SubmitFacts,
    crash_text,
    decide_submit,
    escape_controls,
    event_json,
    job_finished_event,
    request_sha256,
    requeue_or_fail,
)
from backtester.domain.runs.record import sha256_json

NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
NONE = SubmitFacts(None, None, None, None, 0)


def test_request_hash_is_the_hash_of_the_canonical_json() -> None:
    expected = sha256_json(
        {
            "type": "t",
            "name": "n",
            "config": {"a": 1},
            "from": "2025-01-01",
            "to": "2025-12-31",
            "seed": 0,
            "accept_short_history": False,
        }
    )
    assert request_sha256("t", "n", {"a": 1}, "2025-01-01", "2025-12-31", 0, False) == expected
    assert request_sha256("t", "n", {"a": 2}, "2025-01-01", "2025-12-31", 0, False) != expected
    assert request_sha256("t", "n", {"a": 1}, "2025-01-01", "2025-12-31", 1, False) != expected


def test_create_when_nothing_matches() -> None:
    assert decide_submit(NONE, "h", NOW, False) == Create()


def test_active_twin_is_returned() -> None:
    facts = SubmitFacts(None, None, None, "J1", 3)
    assert decide_submit(facts, "h", NOW, False) == Existing("J1")


def test_queue_full_at_20_but_a_twin_wins() -> None:
    assert decide_submit(SubmitFacts(None, None, None, None, 20), "h", NOW, False) == QueueFull()
    assert decide_submit(SubmitFacts(None, None, None, None, 19), "h", NOW, False) == Create()
    assert decide_submit(SubmitFacts(None, None, None, "J1", 20), "h", NOW, False) == Existing("J1")


def test_key_within_24h() -> None:
    stored = NOW - timedelta(hours=23, minutes=59)
    facts = SubmitFacts("K1", "h", stored, "J2", 20)
    assert decide_submit(facts, "h", NOW, True) == Existing("K1")
    assert decide_submit(facts, "other", NOW, True) == KeyConflict()


def test_key_ignored_without_header_or_after_24h() -> None:
    facts = SubmitFacts("K1", "h", NOW - timedelta(hours=24), None, 0)
    assert decide_submit(facts, "other", NOW, True) == Create()
    fresh = SubmitFacts("K1", "h", NOW - timedelta(hours=1), None, 0)
    assert decide_submit(fresh, "other", NOW, False) == Create()


def test_old_key_then_twin_then_full() -> None:
    old = NOW - timedelta(hours=30)
    assert decide_submit(SubmitFacts("K1", "h", old, "J2", 0), "h", NOW, True) == Existing("J2")
    assert decide_submit(SubmitFacts("K1", "h", old, None, 20), "h", NOW, True) == QueueFull()


def test_requeue_once_then_fail() -> None:
    assert requeue_or_fail(False) == JobStatus.QUEUED
    assert requeue_or_fail(True) == JobStatus.FAILED
    assert requeue_or_fail(False, cancel_requested=True) == JobStatus.CANCELLED
    assert requeue_or_fail(True, cancel_requested=True) == JobStatus.CANCELLED


def test_crash_text() -> None:
    assert crash_text(-9) == "killed (exit 137): out of memory?"
    assert crash_text(137) == "killed (exit 137): out of memory?"
    assert crash_text(-15) == "exited 143"
    assert crash_text(2) == "exited 2"


def test_webhook_waits() -> None:
    assert WEBHOOK_WAITS == (10, 60)


def test_job_finished_event_envelope() -> None:
    job = Job(
        "J1", JobStatus.FAILED, "t", "n", {}, "2025-01-01", "2025-12-31", 0, False, "tg-1", "h",
        "2026-12-12T10:00:00Z", finished_utc="2026-12-12T10:05:00Z", error_code="timeout",
        error="timed out",
    )  # fmt: skip
    assert job_finished_event(job) == {
        "type": "job.finished",
        "time_utc": "2026-12-12T10:05:00Z",
        "job_id": "J1",
        "run_id": None,
        "requester": "tg-1",
        "data": {
            "status": "failed",
            "link": None,
            "reused": False,
            "error_code": "timeout",
            "error": "timed out",
        },
    }


def test_event_json_escapes_the_error_and_keeps_the_rest() -> None:
    event = {"event_id": 3, "type": "job.finished", "data": {"status": "failed", "error": "a\x1bb"}}
    assert event_json(event) == {
        "event_id": 3,
        "type": "job.finished",
        "data": {"status": "failed", "error": "a\\x1bb"},
    }
    assert event["data"]["error"] == "a\x1bb"  # the stored event is not changed


def test_escape_controls() -> None:
    assert escape_controls("a\nb\x00​é") == "a\\x0ab\\x00\\u200bé"
