"""`asst calendar fetch` and `asst calendar list` (`A0-calendar` AC-13 to AC-18), the service's
daily fetch (AC-5) and the one fetch they share."""

from __future__ import annotations

import argparse
import asyncio
import logging
import re
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from pathlib import Path
from typing import TYPE_CHECKING, TextIO
from zoneinfo import ZoneInfo

from assistant.adapters.store import Store
from assistant.app.calendar import CalendarError, FetchSummary, fetch_calendar, next_fetch
from assistant.app.ports import Store as StorePort
from assistant.app.ports import StoreError
from assistant.domain.calendar import CalendarEvent, SourceWeek
from assistant.entrypoints.settings import Settings

if TYPE_CHECKING:
    from assistant.adapters.calendar import ForexFactory

SOURCE = "Forex Factory"
DAYS = timedelta(days=6)  # AC-15: the first day and the next 6
# The service sleeps at most this long, so a fetch made by `asst` counts and a clock jump is met.
MAX_SLEEP = timedelta(minutes=5)
FAILURES = {
    "unavailable": "is unavailable",
    "refused": "refused the request",
    "rate_limited": "rate-limited the request",
    "unparseable": "answered with unparseable data",
    "empty": "returned an empty week",
}

logger = logging.getLogger(__name__)

# Builds the source's client from the settings; tests pass a fake.
MakeSource = Callable[[Settings], "ForexFactory"]


def build_source(settings: Settings) -> ForexFactory:
    """Imported here: only a calendar fetch needs the client."""
    from assistant.adapters.calendar import ForexFactory

    return ForexFactory()


def failure(error: CalendarError) -> str:
    """Names the source and what went wrong (AC-11, AC-14)."""
    return f"{SOURCE} {FAILURES[error.kind]}: {error.detail}"


def fetch_now(source: ForexFactory, store: StorePort, now: datetime) -> FetchSummary:
    """Fetches and stores, and logs the result (spec 7.4). Raises `CalendarError` or
    `StoreError` with the stored events unchanged; the caller reports it."""
    current = source.current_week()
    next_week: SourceWeek | CalendarError | None
    try:
        next_week = source.next_week()
    except CalendarError as e:
        next_week = e
    done = fetch_calendar(current, next_week, store, now)
    logger.info(
        "calendar fetched from %s: %s to %s, %d events",
        SOURCE,
        done.start.isoformat(),
        done.end.isoformat(),
        done.count,
    )
    if done.next_week_error is not None:
        logger.warning("calendar next week not fetched: %s", failure(done.next_week_error))
    return done


async def fetch_daily(
    store: StorePort,
    make_source: MakeSource,
    settings: Settings,
    now: Callable[[], datetime],
    sleep: Callable[[float], Awaitable[None]],
) -> None:
    """Fetches the calendar whenever `next_fetch` says it is due (AC-5), until cancelled. A
    failure is logged (AC-11) and never ends the loop."""
    last_attempt = None
    while True:
        wait = MAX_SLEEP
        try:
            at = now()
            state = store.calendar_state()
            due = next_fetch(state.fetched, state.covered_until, last_attempt, at)
            if due <= at:
                last_attempt = at
                with make_source(settings) as source:
                    await asyncio.to_thread(fetch_now, source, store, at)
                continue
            wait = min(due - at, MAX_SLEEP)
        except CalendarError as e:
            logger.error("calendar fetch failed: %s", failure(e))
        except Exception:
            logger.exception("calendar fetch from %s failed", SOURCE)
        await sleep(wait.total_seconds())


def _caller_zone(name: str) -> tzinfo:
    """An unknown or empty `ASST_TIMEZONE` shows UTC; the offset says which it is."""
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        return UTC


def _time(at: datetime, zone: tzinfo) -> str:
    return f"{at.astimezone(zone):%Y-%m-%d %H:%M:%S %:z}"


def _line(event: CalendarEvent, zone: tzinfo) -> str:
    if event.at is None:
        when = f"{event.day} {'all day' if event.mark == 'all_day' else event.mark}"
    else:
        when = _time(event.at, zone)
    return "  ".join(
        [
            when,
            event.currency or "unknown",
            event.impact,
            event.title,
            f"forecast {event.forecast or 'none'}",
            f"previous {event.previous or 'none'}",
        ]
    )


def _day(option: str, raw: str | None) -> date | None:
    """Raises `ValueError` naming the option (spec 6.8)."""
    if raw is None:
        return None
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            raise ValueError
        day = date.fromisoformat(raw)
        # The first and last years overflow once shifted by a zone or a day
        if not 1 < day.year < 9999:
            raise ValueError
    except ValueError:
        raise ValueError(f"{option} is not a date as YYYY-MM-DD: {raw!r}") from None
    return day


def _days(args: argparse.Namespace, today: date) -> tuple[date, date]:
    """A missing end of the range is 6 days from the given one."""
    first, last = _day("--from", args.first_day), _day("--to", args.last_day)
    if first is None:
        first = today if last is None else last - DAYS
    if last is None:
        last = first + DAYS
    if last < first:
        raise ValueError("--to is before --from")
    return first, last


def _list_lines(
    args: argparse.Namespace, store: StorePort, days: tuple[date, date], zone: tzinfo
) -> list[str]:
    first, last = days
    since = datetime.combine(first, time(), zone)
    until = datetime.combine(last + timedelta(days=1), time(), zone)
    events = store.calendar_events(since, until)
    if args.impact is not None:
        events = [e for e in events if e.impact == args.impact]
    if events:
        return [_line(e, zone) for e in events]
    fetched = store.calendar_state().fetched
    when = "none" if fetched is None else _time(fetched, zone)
    what = "event" if args.impact is None else f"{args.impact}-impact event"
    return [f"no {what} stored from {first} to {last}; last successful fetch: {when}"]


def _fail(message: str) -> int:
    print(f"asst: {message}", file=sys.stderr)
    return 1


def run(
    args: argparse.Namespace,
    settings: Settings,
    make_source: MakeSource,
    store_path: Path,
    now: datetime,
    out: TextIO,
) -> int:
    """`args.action` is `fetch` or `list`. Only `fetch` reaches the source (AC-18)."""
    zone = _caller_zone(settings.display_zone)
    try:
        if args.action == "list":
            days = _days(args, now.astimezone(zone).date())
            lines = _list_lines(args, Store.open(store_path), days, zone)
        else:
            with make_source(settings) as source:
                done = fetch_now(source, Store.open(store_path), now)
            lines = [
                f"calendar fetched from {SOURCE}: {_time(done.start, zone)} to "
                f"{_time(done.end, zone)}, {done.count} events stored"
            ]
    except CalendarError as e:
        return _fail(failure(e))
    except (ValueError, StoreError) as e:
        return _fail(str(e))
    print("\n".join(lines), file=out)
    return 0
