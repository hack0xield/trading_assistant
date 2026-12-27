"""The report-back of a finished job to each chat that started it (`A1-backtests-in-chat`
AC-23, AC-24, AC-26, AC-35), with no model call, and the reading of a run's figures for a result
card (AC-15, AC-16).

A report-back is built when the job's event is handled and held in the store until it is added,
so a reply being written and a restart only delay it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from assistant.app.ports import Backtester, BacktesterError, ChatJob, Store
from assistant.app.profiles import read_profile
from assistant.domain.cards import FINAL, report_line, shows_final, with_lang_links
from assistant.domain.chats import CardPart, Message, Part, SummaryError

log = logging.getLogger("assistant.report_backs")

# What the event's `data` says of the job
EVENT_FIELDS = ("status", "link", "reused", "error_code", "error")
# How long a finished job's event waits for the `run_backtest` call that returns the job (AC-23):
# far beyond a tool call's 30 s
FINISHED_KEPT = timedelta(minutes=10)


async def read_summary(
    backtester: Backtester | None, run_id: str
) -> tuple[dict[str, Any] | None, SummaryError | None]:
    """The run's summary, or why it cannot be read. It starts no model call."""
    if backtester is None:
        return None, SummaryError(reason="unreachable", status=None)
    try:
        return await backtester.run_summary(run_id), None
    except BacktesterError as e:
        log.warning("run summary not read run=%s: %s", run_id, e.reason)
        return None, SummaryError(reason=e.reason, status=e.status)


def iso_utc(t: datetime) -> str:
    """A card's `read_at`."""
    return t.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _shown(store: Store, job: ChatJob) -> bool:
    return any(shows_final(m.parts, job.job_id) for m in store.messages(job.trader_id, job.chat_id))


def deliver(store: Store, held: list[ChatJob], now: datetime, new_id: Callable[[], str]) -> None:
    """Adds each held report-back whose chat has no reply being written (AC-26), unless the chat
    shows the job's final state by now (AC-35). The caller announces the notices."""
    for job in held:
        chat = store.chat(job.trader_id, job.chat_id)
        if chat is None or chat.writing or job.held is None:
            continue
        if _shown(store, job):
            store.close_report_back(job.trader_id, job.chat_id, job.job_id)
            continue
        notice = Message(new_id(), job.chat_id, "notice", job.held, "complete", now)
        store.send_report_back(job.trader_id, job.job_id, notice)
        log.info(
            "report-back added trader=%s chat=%s job=%s", job.trader_id, job.chat_id, job.job_id
        )


class ReportBacks:
    """`announce` tells the traders' open event streams of the notices added; `marks_ended`
    takes each finished job's event after its report-backs (`A1-autonomous-analysis` AC-14)."""

    def __init__(
        self,
        store: Store,
        backtester: Backtester,
        announce: Callable[[], None],
        clock: Callable[[], datetime],
        new_id: Callable[[], str],
        marks_ended: Callable[[dict[str, Any]], None] = lambda _: None,
    ) -> None:
        self.store = store
        self.backtester = backtester
        self.announce = announce
        self.clock = clock
        self.new_id = new_id
        self.marks_ended = marks_ended

    async def job_finished(self, event: dict[str, Any]) -> None:
        """Takes a `job.finished` event in the v1 envelope; `StoreError` when nothing of it could
        be kept. Handling one again adds nothing."""
        job_id, data = event.get("job_id"), event.get("data")
        if not isinstance(job_id, str) or not isinstance(data, dict):
            log.warning("job.finished event ignored: no job id or data")
            return
        if data.get("status") not in FINAL:
            log.warning("job.finished event ignored: job=%s has no final status", job_id)
            return
        # Read before anything is kept: a cut read leaves the event to be handled again
        kept = await read_finished(self.backtester, event, self.clock)
        now = self.clock()
        # Kept for a `run_backtest` call still returning this job (AC-23)
        self.store.add_finished_job(job_id, kept, now, now - FINISHED_KEPT)
        self._report(job_id, kept)
        self.marks_ended(event)

    def _report(self, job_id: str, kept: dict[str, Any]) -> None:
        """Holds the job's report-back in each chat that started it, and adds what can be."""
        owed = False
        for job in self.store.chat_jobs(job_id):  # none for a job no chat started (AC-24)
            if job.sent:
                continue
            lang = read_profile(self.store, job.trader_id).language
            parts = report_back(job.job, kept, lang)
            if _shown(self.store, job):
                self.store.close_report_back(job.trader_id, job.chat_id, job_id, parts)
            else:
                self.store.hold_report_back(job.trader_id, job.chat_id, job_id, parts)
                owed = True
        if not owed:
            return
        held = [j for j in self.store.held_jobs() if j.job_id == job_id]
        deliver(self.store, held, self.clock(), self.new_id)
        self.announce()


async def read_finished(
    backtester: Backtester | None, event: dict[str, Any], clock: Callable[[], datetime]
) -> dict[str, Any]:
    """What a checked `job.finished` event brings to its report-backs: the event and, for a
    `done` job, its run's figures or why they could not be read, read once (AC-15, AC-16)."""
    summary: dict[str, Any] | None = None
    error: SummaryError | None = None
    run_id = event.get("run_id")
    if event["data"]["status"] == "done" and isinstance(run_id, str):
        summary, error = await read_summary(backtester, run_id)
    return {"event": event, "summary": summary, "summary_error": error, "read_at": iso_utc(clock())}


def report_back(job: dict[str, Any], kept: dict[str, Any], lang: str) -> list[Part]:
    """The report-back's parts for a chat that got the `job` answer, from what the job's event
    brought (`read_finished`): the final card and its line (AC-23). `lang` is the chat's
    trader's language now, for the card's links (`A1-settings` AC-15, spec 6.6, 6.10)."""
    event = kept["event"]
    final = {
        **job,
        **{name: event["data"].get(name) for name in EVENT_FIELDS},
        "run_id": event.get("run_id"),
        "finished_utc": event.get("time_utc"),
    }
    card = CardPart(
        type="card",
        key=event["job_id"],
        job=with_lang_links(final, lang),
        summary=with_lang_links(kept["summary"], lang),
        summary_error=kept["summary_error"],
        read_at=kept["read_at"],
    )
    return [card, {"type": "text", "text": report_line(final)}]


def keep_job(
    store: Store,
    trader_id: str,
    chat_id: str,
    job: dict[str, Any],
    clock: Callable[[], datetime],
) -> None:
    """Keeps a job a `run_backtest` call in the chat returned (AC-23, AC-39). When the job's
    event was handled before the call returned, its report-back is held in the same write, so
    neither a stop nor a restart can lose it; it is added when the chat's reply ends, unless the
    chat shows the final state by then (AC-35)."""
    kept = store.finished_job(job["job_id"], clock() - FINISHED_KEPT)
    held = None
    if kept is not None:
        held = report_back(job, kept, read_profile(store, trader_id).language)
    store.add_chat_job(trader_id, chat_id, job["job_id"], job, held)


def reopened(store: Store, trader_id: str, chat_id: str, removed: Message) -> list[str]:
    """The jobs whose report-back a retry that removes the reply `removed` owes again (AC-39):
    each its card showed final, when no other message of the chat shows that (AC-35). The
    store reopens only a report-back closed, not one added."""
    others = [m for m in store.messages(trader_id, chat_id) if m.id != removed.id]
    return [
        part["key"]
        for part in removed.parts
        if part["type"] == "card"
        and shows_final([part], part["key"])
        and not any(shows_final(m.parts, part["key"]) for m in others)
    ]
