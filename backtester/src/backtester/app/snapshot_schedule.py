"""When `refdata` takes its next instrument specs snapshot (B1-reference-data AC-38, AC-39, D-7).

Days are UTC days. The caller passes the time of each attempt as `now` right after it.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

DAILY_AT = time(0, 30)  # AC-38 [P]
RETRY_AFTER = timedelta(minutes=15)  # AC-39 [P]


def next_daily(after: datetime) -> datetime:
    """The first 00:30 UTC strictly after `after`."""
    today = datetime.combine(after.date(), DAILY_AT, tzinfo=after.tzinfo)
    return today if after < today else today + timedelta(days=1)


def next_attempt(
    now: datetime, last_success: datetime | None, last_failure: datetime | None
) -> datetime:
    """`now` when no snapshot succeeded today and none failed yet today (at start); 15 min after a
    failure while no snapshot succeeded that day; otherwise the next 00:30."""
    today = now.date()
    if last_success is not None and last_success.date() == today:
        return next_daily(now)
    if last_failure is None or last_failure.date() != today:
        return now
    retry = last_failure + RETRY_AFTER
    if retry.date() != last_failure.date():
        return next_daily(last_failure)
    return retry
