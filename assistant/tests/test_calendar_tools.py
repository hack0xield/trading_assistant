"""`get_calendar` (`A3-morning-brief` AC-25 to AC-27), on the real store."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from assistant.adapters.store import Store
from assistant.app.tools import TOOLS, ToolContext, Waits, definitions, run_tool
from assistant.domain.calendar import CalendarEvent, Impact, Mark, SourceWeek

NOW = datetime(2026, 12, 29, 6, 0, tzinfo=UTC)  # a Tuesday
SUNDAY = datetime(2026, 12, 27, 5, 0, tzinfo=UTC)  # Sunday 00:00 New York
WEEK = timedelta(days=7)


def event(
    title: str,
    at: datetime | None,
    *,
    day: date | None = None,
    impact: Impact = "high",
    currency: str | None = "USD",
    mark: Mark | None = None,
) -> CalendarEvent:
    assert at is not None or day is not None
    return CalendarEvent(
        day or at.date(), at, mark, currency, impact, title, "1%" if at else None, None
    )


EVENTS = [
    event("Past", datetime(2026, 12, 29, 5, 59, tzinfo=UTC)),
    event("Low", datetime(2026, 12, 29, 13, 30, tzinfo=UTC), impact="low", currency="EUR"),
    event("CPI", datetime(2026, 12, 29, 15, 0, tzinfo=UTC)),
    event("Holiday", None, day=date(2026, 12, 30), impact="holiday", mark="all_day"),
    event("Later", datetime(2026, 12, 30, 6, 0, tzinfo=UTC), currency="GBP"),
]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.replace_calendar([SourceWeek(SUNDAY, SUNDAY + WEEK, EVENTS)], NOW - timedelta(hours=1))
    return store


def get(store: Store, args: dict[str, Any]) -> tuple[str, Any]:
    context = ToolContext("ann", NOW, Waits(lambda: NOW), store)
    return asyncio.run(run_tool(TOOLS, "get_calendar", args, context))


def titles(store: Store, args: dict[str, Any]) -> list[str]:
    status, result = get(store, args)
    assert status == "done", result
    return [e["title"] for e in result["events"]]


def test_mb_ac25_without_arguments_gives_the_next_24_hours_and_the_fetch(store: Store) -> None:
    status, result = get(store, {})

    assert status == "done"
    # 29th 06:00 to 30th 06:00: the untimed holiday of the 30th is on a date the window touches;
    # "Later", at the window's end, is outside it
    assert [e["title"] for e in result["events"]] == ["Low", "CPI", "Holiday"]
    assert result["events"][1] == {
        "time": "2026-12-29T15:00:00Z",
        "date": "2026-12-29",
        "currency": "USD",
        "impact": "high",
        "title": "CPI",
        "forecast": "1%",
        "previous": None,
        "mark": None,
    }
    assert result["events"][2]["time"] is None
    assert (result["events"][2]["date"], result["events"][2]["mark"]) == ("2026-12-30", "all_day")
    assert result["last_fetch"] == "2026-12-29T05:00:00Z"
    assert result["covered_from"] == "2026-12-27T05:00:00Z"
    assert result["covered_until"] == "2027-01-03T05:00:00Z"


def test_mb_ac25_range_impacts_and_currencies_narrow_the_events(store: Store) -> None:
    wide = {"from": "2026-12-29T00:00:00Z", "to": "2026-12-31T00:00:00Z"}

    assert titles(store, wide) == ["Past", "Low", "CPI", "Holiday", "Later"]
    assert titles(store, wide | {"impacts": ["low", "holiday"]}) == ["Low", "Holiday"]
    assert titles(store, wide | {"currencies": ["gbp", "EUR"]}) == ["Low", "Later"]
    assert titles(store, wide | {"impacts": ["high"], "currencies": ["GBP"]}) == ["Later"]


def test_mb_ac25_before_any_fetch_there_is_no_range(tmp_path: Path) -> None:
    status, result = get(Store.open(tmp_path / "empty.sqlite3"), {})

    assert status == "done"
    assert result == {
        "events": [],
        "last_fetch": None,
        "covered_from": None,
        "covered_until": None,
    }


def test_mb_ac26_a_span_of_14_days_is_answered(store: Store) -> None:
    args = {"from": "2026-12-29T00:00:00Z", "to": "2027-01-12T00:00:00Z"}

    assert get(store, args)[0] == "done"


@pytest.mark.parametrize(
    ("args", "named"),
    [
        ({"from": "2026-12-29"}, "from"),
        ({"from": "2026-12-29T00:00:00+00:00"}, "from"),
        ({"to": "2026-13-01T00:00:00Z"}, "to"),
        ({"to": "2026-12-29T05:00:00Z"}, "to"),  # before the default `from`, now
        ({"from": "2026-12-29T00:00:00Z", "to": "2027-01-12T00:00:01Z"}, "to"),
        ({"from": "9999-12-31T12:00:00Z"}, "from"),  # no 24 h after it
        ({"impacts": ["high", "urgent"]}, "impacts"),
        ({"currencies": ["USDT"]}, "currencies"),
        ({"currencies": ["U1D"]}, "currencies"),
    ],
)
def test_mb_ac26_a_bad_argument_is_named_and_gives_no_events(
    store: Store, args: dict[str, Any], named: str
) -> None:
    status, result = get(store, args)

    assert status == "failed"
    assert list(result) == ["error"]
    assert f"`{named}`" in result["error"]


def test_mb_ac27_get_calendar_is_among_the_tools_of_every_request() -> None:
    # One tuple of tools serves chat, review, warning and brief turns
    [offered] = [t for t in definitions(TOOLS) if t["name"] == "get_calendar"]

    assert set(offered["input_schema"]["properties"]) == {"from", "to", "impacts", "currencies"}
    assert "14 days" in offered["description"]
