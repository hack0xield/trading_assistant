"""Marks on the jobs whose ends wake the model (`A1-autonomous-analysis` AC-8, AC-9, AC-11,
AC-19), on the fake `backtester` and the real store."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeBacktester

from assistant.adapters.store import Store
from assistant.app.events import EventFeed
from assistant.app.marks import job_ended, marks_tool
from assistant.app.ports import BacktesterError, StoreError
from assistant.app.report_backs import ReportBacks
from assistant.app.tools import ToolContext, Waits, code_callable, definitions, run_tool
from assistant.domain.marks import MarkJob, returned_jobs
from assistant.domain.traders import ModelChoice

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
CHOICE = ModelChoice("claude-sonnet-5-6", "high")
JOB, OTHER = "20261227T120000-abcd", "20261227T120000-ef01"
RUN = "01JR0000000000000000000000"
LINK = f"https://bt.example/runs/{RUN}"
NOTE = "compare the runs, secret-note"


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    store.add_trader("bob", "hash", NOW)
    store.add_chat("ann", "c1", "Search", NOW)
    return store


def job(status: str = "queued", job_id: str = JOB, requester: str = "ann", **more: Any) -> dict:
    return {
        "job_id": job_id,
        "status": status,
        "requester": requester,
        "run_id": None,
        "link": None,
        "error_code": None,
        "error": None,
        **more,
    }


def finished(job_id: str = JOB, status: str = "done", event_id: int = 1) -> dict[str, Any]:
    done = status == "done"
    return {
        "event_id": event_id,
        "type": "job.finished",
        "time_utc": "2026-12-27T12:05:00Z",
        "job_id": job_id,
        "run_id": RUN if done else None,
        "requester": "ann",
        "data": {
            "status": status,
            "link": LINK if done else None,
            "reused": False,
            "error_code": None if done else "timeout",
            "error": None if done else "took too long",
        },
    }


def mark(
    store: Store,
    fake: FakeBacktester,
    job_ids: list[str],
    returned: set[str] | None = None,
    trader: str = "ann",
) -> tuple[str, Any]:
    context = ToolContext(
        trader,
        NOW,
        Waits(lambda: NOW),
        store,
        chat_id="c1",
        reply_id="r1",
        choice=CHOICE,
        returned_jobs=lambda: returned or set(),
    )
    tools = (marks_tool(fake, lambda: "m1"),)
    args = {"job_ids": job_ids, "note": NOTE}
    return asyncio.run(run_tool(tools, "wait_for_jobs", args, context))


def test_aa_ac8_a_mark_is_stored_with_its_jobs_note_and_choice(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, "assistant")
    fake = FakeBacktester(jobs={JOB: job(), OTHER: job("running", OTHER)})

    assert mark(store, fake, [JOB, OTHER, JOB]) == ("done", {"mark_id": "m1", "waiting": 2})

    stored = store.mark("ann", "c1", "m1")
    assert stored is not None
    assert (stored.reply_id, stored.note, stored.choice) == ("r1", NOTE, CHOICE)
    assert (stored.state, stored.made_at, stored.ended_at, stored.due) == (
        "waiting",
        NOW,
        None,
        False,
    )
    assert stored.jobs == (
        MarkJob(JOB, None, None, None, None),
        MarkJob(OTHER, None, None, None, None),
    )
    assert f"mark=m1 jobs={JOB},{OTHER}" in caplog.text
    assert "secret-note" not in caplog.text


def test_aa_ac8_the_marking_tool_is_offered_and_never_callable_from_code() -> None:
    tool = marks_tool(FakeBacktester(), lambda: "m1")

    [offered, _] = definitions((tool,), code_execution=True)

    assert offered["name"] == "wait_for_jobs"
    assert "allowed_callers" not in offered
    assert not code_callable("wait_for_jobs")
    assert offered["input_schema"]["required"] == ["job_ids", "note"]


def test_aa_ac8_a_mark_with_no_job_is_refused(store: Store) -> None:
    status, result = mark(store, FakeBacktester(), [])

    assert status == "failed"
    assert "job" in result["error"]
    assert store.marks("ann", "c1") == []


@pytest.mark.parametrize(
    "answer", [BacktesterError("HTTP 404", 404), job(job_id=OTHER, requester="admin")]
)
def test_aa_ac9_a_missing_or_foreign_job_fails_the_call_and_stores_no_mark(
    store: Store, answer: Any
) -> None:
    fake = FakeBacktester(jobs={JOB: job(), OTHER: answer})

    status, result = mark(store, fake, [JOB, OTHER])

    assert status == "failed"
    assert OTHER in result["error"]
    assert store.marks("ann", "c1") == []


def test_aa_ac9_anothers_job_that_a_call_in_the_chat_returned_is_marked(store: Store) -> None:
    fake = FakeBacktester(jobs={JOB: job(requester="admin")})

    assert mark(store, fake, [JOB], returned={JOB})[0] == "done"


def test_aa_ac9_returned_jobs_are_those_of_done_results_direct_and_from_code() -> None:
    def call(status: str, result: Any) -> dict[str, Any]:
        return {"id": "t", "name": "list_jobs", "args": {}, "status": status, "result": result}

    direct = {"type": "tool", **call("done", {"jobs": [{"job_id": "a"}, {"job_id": "b"}]})}
    failed = {"type": "tool", **call("failed", {"job_id": "no"})}
    code = {"type": "code", "calls": [call("done", {"job_id": "c"}), call("running", None)]}
    card = {"type": "card", "key": "no", "job": {"job_id": "no"}}

    assert returned_jobs([[direct, failed], [code, card]]) == {"a", "b", "c"}


def test_aa_ac11_a_job_already_final_counts_as_ended_at_once(store: Store) -> None:
    ended = job("done", run_id=RUN, link=LINK)
    fake = FakeBacktester(jobs={JOB: ended, OTHER: job("failed", OTHER, error="boom")})

    assert mark(store, fake, [JOB, OTHER]) == ("done", {"mark_id": "m1", "waiting": 0})

    stored = store.mark("ann", "c1", "m1")
    assert stored is not None and stored.due
    assert stored.jobs == (
        MarkJob(JOB, "done", RUN, LINK, None),
        MarkJob(OTHER, "failed", None, None, "boom"),
    )


def test_aa_ac11_a_job_whose_event_was_handled_counts_as_ended(store: Store) -> None:
    store.add_finished_job(JOB, {"event": finished()}, NOW, NOW - timedelta(minutes=10))
    fake = FakeBacktester(jobs={JOB: job("running")})

    assert mark(store, fake, [JOB]) == ("done", {"mark_id": "m1", "waiting": 0})

    stored = store.mark("ann", "c1", "m1")
    assert stored is not None
    assert stored.jobs == (MarkJob(JOB, "done", RUN, LINK, None),)


def test_aa_ac19_a_finished_event_is_recorded_in_each_waiting_mark(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    fake = FakeBacktester(jobs={JOB: job(), OTHER: job(job_id=OTHER)})
    mark(store, fake, [JOB, OTHER])
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()  # of the mark's making, logged when an earlier test left the level at INFO

    job_ended(store, finished(status="failed"))
    reopened = Store.open(store.path)  # a restart keeps the mark
    job_ended(reopened, finished())  # handled again: nothing changes
    assert not reopened.waiting_marks()[0].due
    job_ended(reopened, finished(OTHER))

    [stored] = reopened.waiting_marks("ann")
    assert stored.due
    assert stored.jobs == (
        MarkJob(JOB, "failed", None, None, "took too long"),
        MarkJob(OTHER, "done", RUN, LINK, None),
    )
    assert caplog.text.count("mark ended trader=ann chat=c1 mark=m1") == 1
    assert "secret-note" not in caplog.text


def report_backs(store: Store, marks_ended: Any) -> ReportBacks:
    fake = FakeBacktester(feed=[finished()])
    return ReportBacks(store, fake, lambda: None, lambda: NOW, lambda: "n1", marks_ended)


def test_aa_ac19_the_report_backs_hand_each_finished_event_to_the_marks(store: Store) -> None:
    mark(store, FakeBacktester(jobs={JOB: job()}), [JOB])
    backs = report_backs(store, lambda event: job_ended(store, event))

    asyncio.run(backs.job_finished(finished()))  # no chat job: no report-back

    assert store.waiting_marks()[0].due


def test_aa_ac19_a_store_failure_in_the_marks_leaves_the_cursor_before_the_event(
    store: Store,
) -> None:
    def fail(event: dict[str, Any]) -> None:
        raise StoreError("disk full")

    backs = report_backs(store, fail)
    store.set_event_cursor(0)
    feed = EventFeed(store, backs.backtester, backs.job_finished, lambda: NOW)

    async def scenario() -> None:
        with pytest.raises(StoreError):
            await feed._handle_after(0)

    asyncio.run(scenario())

    assert store.event_cursor() == 0
