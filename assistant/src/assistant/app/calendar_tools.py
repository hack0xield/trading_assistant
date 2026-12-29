"""What `get_calendar` answers (`A3-morning-brief` AC-25, AC-26), from the stored calendar."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from assistant.app.ports import Store
from assistant.domain.calendar import IMPACT_LEVELS, event_fields, utc_time

DEFAULT_SPAN = timedelta(hours=24)
MAX_SPAN = timedelta(days=14)


class CalendarArgsError(Exception):
    """A refused argument; `message` is its text, which the model gets."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _time(text: str, name: str) -> datetime:
    try:
        at = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        at = None
    # `strptime` also takes one-digit fields
    if at is None or utc_time(at) != text:
        raise CalendarArgsError(f"`{name}` must be a UTC time YYYY-MM-DDTHH:MM:SSZ")
    return at


def calendar(store: Store, args: dict[str, Any], now: datetime) -> dict[str, Any]:
    """The events of `[from, to)` as `asst calendar list` reads a range (`A0-calendar` AC-9)."""
    since = _time(args["from"], "from") if "from" in args else now.astimezone(UTC)
    if "to" in args:
        until = _time(args["to"], "to")
    else:
        try:
            until = since + DEFAULT_SPAN
        except OverflowError:
            raise CalendarArgsError("`from` has no 24 hours after it") from None
    if until < since:
        raise CalendarArgsError("`to` is before `from`")
    if until - since > MAX_SPAN:
        raise CalendarArgsError(f"`to` is more than {MAX_SPAN.days} days after `from`")
    impacts = set(args.get("impacts") or ())
    if not impacts <= set(IMPACT_LEVELS):
        raise CalendarArgsError(f"`impacts` takes only {', '.join(IMPACT_LEVELS)}")
    currencies = args.get("currencies") or ()
    if not all(len(c) == 3 and c.isascii() and c.isalpha() for c in currencies):
        raise CalendarArgsError("`currencies` takes only 3-letter currency codes")
    wanted = {c.upper() for c in currencies}
    events = [
        event_fields(e)
        for e in store.calendar_events(since, until)
        if (not impacts or e.impact in impacts)
        and (not wanted or (e.currency or "").upper() in wanted)
    ]
    state = store.calendar_state()
    return {
        "events": events,
        "last_fetch": utc_time(state.fetched),
        "covered_from": utc_time(state.covered_from),
        "covered_until": utc_time(state.covered_until),
    }
