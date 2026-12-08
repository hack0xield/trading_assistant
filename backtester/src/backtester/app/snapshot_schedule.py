"""When `refdata` takes its next instrument specs snapshot (B1-reference-data AC-38, AC-39, D-7),
and when it rebuilds the trading calendar (B1-market-data AC-45, AC-46, D-10).

Days are UTC days. The caller passes the time of each attempt as `now` right after it.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from backtester.app.infer_calendar import last_ended_period
from backtester.domain.market.broker import ServerTimeRule
from backtester.domain.market.timeframe import Timeframe, period_bounds
from backtester.domain.refdata.calendar import CalendarDays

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


def calendar_due(last_day: date | None, rule: ServerTimeRule, now: datetime) -> bool:
    """Whether the calendar's last day (`None`: the profile has no version) is before the last
    broker day that ends by the end of the last ended UTC month, the last day
    `bt data infer-calendar` writes (B1-market-data AC-45, plan 1.10, spec 6.19)."""
    if last_day is None:
        return True
    end = period_bounds(Timeframe.M1, last_ended_period(now))[1]
    return last_day < CalendarDays("", rule).last_day(end)


def next_rebuild(last_failure: datetime) -> datetime | None:
    """15 min after a failed rebuild, or None once that UTC day has ended (AC-46)."""
    retry = last_failure + RETRY_AFTER
    return retry if retry.date() == last_failure.date() else None
