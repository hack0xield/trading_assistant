"""The `wait_for_jobs` tool, and the record of the marked jobs' ends
(`A1-autonomous-analysis` AC-8, AC-9, AC-11, AC-19)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from assistant.app.ports import Backtester, BacktesterError, Store
from assistant.app.report_backs import FINISHED_KEPT
from assistant.app.tools import Tool, ToolContext, ToolError
from assistant.domain.cards import FINAL, shows_final
from assistant.domain.marks import Mark, MarkJob

log = logging.getLogger("assistant.marks")

DESCRIPTION = (
    "Call this when backtest jobs you need will outlast your reply: name their job IDs and you "
    "are called again in this chat once all of them have ended. The note is what you will read "
    "then: say what you are doing and what to do with the results."
)
INPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "job_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        "note": {"type": "string"},
    },
    "required": ["job_ids", "note"],
    "additionalProperties": False,
}


def marks_tool(port: Backtester, new_id: Callable[[], str]) -> Tool:
    async def run(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
        job_ids = list(dict.fromkeys(args["job_ids"]))
        if not job_ids:
            raise ToolError("name at least one job")
        if context.choice is None:
            raise RuntimeError("a mark needs the reply's model choice")
        returned = context.returned_jobs()
        answers = [await _read_job(port, job_id, context, returned) for job_id in job_ids]
        # No await from here to `add_mark`: an end handled before is in the store, and one
        # handled after finds the mark (AC-11)
        since = context.now - FINISHED_KEPT
        mark = Mark(
            id=new_id(),
            trader_id=context.trader_id,
            chat_id=context.chat_id,
            reply_id=context.reply_id,
            note=args["note"],
            choice=context.choice,
            jobs=tuple(
                _mark_job(job_id, answer, context.store.finished_job(job_id, since))
                for job_id, answer in zip(job_ids, answers, strict=True)
            ),
            state="waiting",
            made_at=context.now,
            ended_at=None,
        )
        if not context.store.add_mark(mark):
            raise ToolError("this chat cannot be marked")
        _log("made", mark)
        if mark.due:
            _log("ended", mark)
        return {"mark_id": mark.id, "waiting": sum(j.status is None for j in mark.jobs)}

    return Tool("wait_for_jobs", DESCRIPTION, INPUT_SCHEMA, run)


async def _read_job(
    port: Backtester, job_id: str, context: ToolContext, returned: set[str]
) -> dict[str, Any]:
    """The job's answer; refuses one that is missing, or another requester's that no call in
    the chat returned (AC-9)."""
    try:
        job = await port.job(job_id)
    except BacktesterError as e:
        if e.status == 404:
            raise ToolError(f"there is no job {job_id}") from e
        raise
    if job.get("requester") != context.trader_id and job_id not in returned:
        raise ToolError(f"job {job_id} is not yours and no call in this chat returned it")
    return job


def _mark_job(job_id: str, answer: dict[str, Any], kept: dict[str, Any] | None) -> MarkJob:
    """Ended when the job's answer is final, or its `job.finished` event was handled."""
    if answer.get("status") in FINAL:
        return _ended(job_id, answer, answer.get("run_id"))
    if kept is not None:
        event = kept["event"]
        return _ended(job_id, event["data"], event.get("run_id"))
    return MarkJob(job_id, None, None, None, None)


def _ended(job_id: str, fields: dict[str, Any], run_id: str | None) -> MarkJob:
    """`fields` are a job answer or an event's `data`."""
    error = fields.get("error") or fields.get("error_code")
    return MarkJob(job_id, fields["status"], run_id, fields.get("link"), error)


def job_ended(store: Store, event: dict[str, Any]) -> None:
    """Records a checked `job.finished` event's final state in each waiting mark of the job
    (AC-19); handling one again changes nothing."""
    job = _ended(event["job_id"], event["data"], event.get("run_id"))
    for mark in store.end_mark_job(job.job_id, job.status, job.run_id, job.link, job.error):
        if mark.due:
            _log("ended", mark)


def awaits_report_back(store: Store, mark: Mark) -> bool:
    """Whether a job of the mark owes its chat a report-back not yet built: a call there
    returned it, its `job.finished` event is not handled yet, and the chat does not show its
    final state. The wake-up waits for that event (AC-14); the job counts as ended all the same
    (AC-11)."""
    messages = None
    for job in mark.jobs:
        kept = store.chat_job(mark.trader_id, mark.chat_id, job.job_id)
        if kept is None or kept.sent or kept.held is not None:
            continue
        if messages is None:
            messages = store.messages(mark.trader_id, mark.chat_id)
        if not any(shows_final(m.parts, job.job_id) for m in messages):
            return True
    return False


def _log(what: str, mark: Mark) -> None:
    """Never the note (spec 7.4)."""
    log.info(
        "mark %s trader=%s chat=%s mark=%s jobs=%s",
        what,
        mark.trader_id,
        mark.chat_id,
        mark.id,
        ",".join(job.job_id for job in mark.jobs),
    )
