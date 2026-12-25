"""The fetch rules of the economic calendar (`A0-calendar` AC-5 to AC-7, AC-11, AC-12). Plain
functions: one source is built, so there is no port for it (spec 3.9)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from assistant.app.ports import Store
from assistant.domain.calendar import SourceWeek

REFRESH_AFTER = timedelta(hours=24)  # AC-5
RETRY_AFTER = timedelta(hours=1)


class CalendarError(Exception):
    """The calendar source could not be read. `detail` is fixed text: never a key or a request
    URL (spec 7.3)."""

    def __init__(
        self,
        kind: Literal["unavailable", "refused", "rate_limited", "unparseable", "empty"],
        detail: str,
    ) -> None:
        super().__init__(kind, detail)
        self.kind = kind
        self.detail = detail


@dataclass(frozen=True)
class FetchSummary:
    """`[start, end)` is the range replaced and `count` its events. The caller logs
    `next_week_error` (AC-7)."""

    start: datetime
    end: datetime
    count: int
    next_week_error: CalendarError | None


def fetch_calendar(
    current: SourceWeek,
    next_week: SourceWeek | CalendarError | None,
    store: Store,
    now: datetime,
) -> FetchSummary:
    """Stores a fetch. `next_week` is `None` when the source has not published it. A next week
    that is missing, failed or empty leaves its stored events as they are. An empty current week
    raises `CalendarError` and stores nothing (AC-12)."""
    if not current.events:
        raise CalendarError("empty", "the source returned no events for the current week")
    weeks, error = [current], None
    if isinstance(next_week, CalendarError):
        error = next_week
    elif next_week is not None:
        if next_week.events:
            weeks.append(next_week)
        else:
            error = CalendarError("empty", "the source returned no events for next week")
    store.replace_calendar(weeks, now)
    return FetchSummary(current.start, weeks[-1].end, sum(len(w.events) for w in weeks), error)


def next_fetch(
    last_success: datetime | None,
    covered_until: datetime | None,
    last_attempt: datetime | None,
    now: datetime,
) -> datetime:
    """When the service tries next, `now` when at once. A fetch is due 24 h after the last
    successful one or when its range ends, whichever is first. A due fetch that was tried and is
    still due (it failed, or the source still serves the ended week) waits 1 h."""
    if last_success is None:
        due = None
    else:
        due = last_success + REFRESH_AFTER
        if covered_until is not None:
            due = min(due, covered_until)
    if last_attempt is not None and (due is None or due <= last_attempt):
        due = last_attempt + RETRY_AFTER
    return now if due is None else max(due, now)
