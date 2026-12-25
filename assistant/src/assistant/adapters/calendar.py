"""Reads the Forex Factory weekly calendar feed (`A0-calendar` D-1,
`docs/guides/calendar-source.md`): `GET` requests only, no key.

The feed marks no event all-day or tentative, so each keeps the source's time; `source_event`
makes a holiday all-day (AC-25, AC-26)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from assistant.app.calendar import CalendarError
from assistant.domain.calendar import CalendarEvent, SourceWeek, source_event

BASE_URL = "https://nfs.faireconomy.media/"
TIMEOUT_S = 30  # AC-11
# The source's week starts on Sunday 00:00 New York time (spec 6.11)
ZONE = ZoneInfo("America/New_York")
# Over the limit the feed answers an HTML page, with a status that is not documented
DENIED = (b"Request Denied", b"exceeded the limit for Calendar Export")


class ForexFactory:
    """Both reads raise `CalendarError`, of kind `empty` for a week with no event. Use it in a
    `with` block, or `close` it, so its connections close after a fetch."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(base_url=BASE_URL, timeout=TIMEOUT_S, transport=transport)

    def __enter__(self) -> ForexFactory:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def current_week(self) -> SourceWeek:
        return _week(self._get("ff_calendar_thisweek.json"))

    def next_week(self) -> SourceWeek | None:
        """`None` while the source has not published it."""
        response = self._get("ff_calendar_nextweek.json")
        return None if response.status_code == 404 else _week(response)

    def _get(self, name: str) -> httpx.Response:
        try:
            response = self._http.get(name)
        except httpx.TimeoutException:
            raise CalendarError("unavailable", f"no answer within {TIMEOUT_S} s") from None
        except httpx.HTTPError:
            raise CalendarError("unavailable", "the connection failed") from None
        # By the body, whatever the status; a feed that parses may hold these words in a title
        body = response.content
        if not body.lstrip().startswith(b"[") and any(words in body for words in DENIED):
            raise CalendarError("rate_limited", "the limit for calendar exports is exceeded")
        return response


def _week(response: httpx.Response) -> SourceWeek:
    status = response.status_code
    if status != 200:
        kind = {401: "refused", 403: "refused", 429: "rate_limited"}.get(status, "unavailable")
        raise CalendarError(kind, f"HTTP {status}")
    try:
        rows = json.loads(response.content)
        if not isinstance(rows, list):
            raise ValueError("not a list")
        events = [_event(row) for row in rows]
        if not events:
            raise CalendarError("empty", "the source returned no events")
        first = min(e.day for e in events)
        sunday = first - timedelta(days=first.isoweekday() % 7)
        # Every event's day is inside, as the store replaces untimed events by day
        end = max(sunday + timedelta(days=7), max(e.day for e in events) + timedelta(days=1))
        return SourceWeek(_midnight(sunday), _midnight(end), events)
    except (ValueError, OverflowError, RecursionError):
        raise CalendarError("unparseable", "not a list of calendar events") from None


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time(), ZONE).astimezone(UTC)


def _event(row: Any) -> CalendarEvent:
    if not isinstance(row, dict):
        raise ValueError("an event is not an object")
    at = datetime.fromisoformat(_string(row, "date"))
    return source_event(
        day=at.date(),
        at=at,
        mark=None,
        currency=_string(row, "country"),
        impact=_string(row, "impact"),
        title=_string(row, "title"),
        forecast=_optional(row, "forecast"),
        previous=_optional(row, "previous"),
    )


def _string(row: dict[str, Any], key: str) -> str:
    value = row.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key} is not text")
    return value


def _optional(row: dict[str, Any], key: str) -> str | None:
    return None if row.get(key) is None else _string(row, key)
