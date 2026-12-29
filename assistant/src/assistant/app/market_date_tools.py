"""What `get_market_dates` answers (`A3-reminders` AC-9, AC-10): the period ends and expirations
of the fixed rules and the stored holidays."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from assistant.app.ports import Store
from assistant.domain.calendar import utc_time
from assistant.domain.market_dates import holiday_dates, market_date_fields, rule_dates

DEFAULT_SPAN = timedelta(days=30)
MAX_SPAN = timedelta(days=92)


class MarketDateArgsError(Exception):
    """A refused argument; `message` is its text, which the model gets."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _date(text: str, name: str) -> date:
    try:
        day = date.fromisoformat(text)
    except ValueError:
        day = None
    # `fromisoformat` also takes other ISO forms
    if day is None or day.isoformat() != text:
        raise MarketDateArgsError(f"`{name}` must be a date YYYY-MM-DD")
    return day


def market_dates(store: Store, args: dict[str, Any], now: datetime, zone: ZoneInfo) -> dict:
    """The market dates from `from` to `to`, both included, oldest first."""
    first = _date(args["from"], "from") if "from" in args else now.astimezone(zone).date()
    if "to" in args:
        last = _date(args["to"], "to")
    else:
        try:
            last = first + DEFAULT_SPAN
        except OverflowError:
            raise MarketDateArgsError("`from` has no 30 days after it") from None
    if last < first:
        raise MarketDateArgsError("`to` is before `from`")
    if last - first > MAX_SPAN:
        raise MarketDateArgsError(f"`to` is more than {MAX_SPAN.days} days after `from`")
    events = store.calendar_events(
        datetime.combine(first, time(), UTC), datetime.combine(last, time.max, UTC)
    )
    found = rule_dates(first, last)
    found += [d for d in holiday_dates(events) if first <= d.day <= last]
    return {
        "dates": [market_date_fields(d) for d in sorted(found, key=lambda d: (d.day, d.kind))],
        "covered_until": utc_time(store.calendar_state().covered_until),
    }
