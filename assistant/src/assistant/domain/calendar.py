"""The economic calendar as the store holds it (`A0-calendar` AC-8, AC-9, AC-25, spec 9.1)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal

from assistant.domain.accounts import clean

Impact = Literal["high", "medium", "low", "holiday", "unknown"]
Mark = Literal["all_day", "tentative"]

IMPACTS: dict[str, Impact] = {
    "high": "high",
    "medium": "medium",
    "low": "low",
    "holiday": "holiday",
}


@dataclass(frozen=True)
class CalendarEvent:
    """`day` is the event's date as the source gives it. `at` is in UTC, `None` exactly when
    `mark` is set. `currency` is `None` when the source gives no 3-letter code."""

    day: date
    at: datetime | None
    mark: Mark | None
    currency: str | None
    impact: Impact
    title: str
    forecast: str | None
    previous: str | None


@dataclass(frozen=True)
class SourceWeek:
    """What the source holds for `[start, end)`, both in UTC. An event without a time belongs
    to the week by its `day`: from `start`'s date to the day before `end`'s."""

    start: datetime
    end: datetime
    events: list[CalendarEvent]


def _text(raw: str) -> str:
    return clean(raw).strip()


def impact_of(raw: str) -> Impact:
    return IMPACTS.get(_text(raw).lower(), "unknown")


def currency_of(raw: str) -> str | None:
    """As the source writes it: Forex Factory's `All` is not the currency ALL."""
    code = _text(raw)
    return code if len(code) == 3 and code.isascii() and code.isalpha() else None


def source_event(
    *,
    day: date,
    at: datetime | None,
    mark: Mark | None,
    currency: str,
    impact: str,
    title: str,
    forecast: str | None,
    previous: str | None,
) -> CalendarEvent:
    """An event from the source's fields. `at` is aware. A holiday is all-day, and a marked
    event has no time, whatever `at` says. `ValueError` when there is neither."""
    level = impact_of(impact)
    if level == "holiday":
        mark = "all_day"
    if mark is not None:
        at = None
    elif at is None or at.utcoffset() is None:
        raise ValueError("an event without a mark needs a time with its offset")
    return CalendarEvent(
        day=day,
        at=None if at is None else at.astimezone(UTC),
        mark=mark,
        currency=currency_of(currency),
        impact=level,
        title=_text(title),
        forecast=_text(forecast or "") or None,
        previous=_text(previous or "") or None,
    )
