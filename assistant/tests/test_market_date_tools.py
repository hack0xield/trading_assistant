"""`get_market_dates` (`A3-reminders` AC-9, AC-10, AC-25), on the real store."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from assistant.adapters.store import Store
from assistant.app.tools import TOOLS, ToolContext, Waits, definitions, run_tool
from assistant.domain.calendar import CalendarEvent, SourceWeek
from assistant.domain.traders import Profile

# 01:30 on 2 January in Kyiv
NOW = datetime(2027, 1, 1, 23, 30, tzinfo=UTC)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    store.set_profile("ann", Profile("en", "soft", "short", "Europe/Kyiv", None), NOW)
    holidays = [
        CalendarEvent(day, None, "all_day", "USD", "holiday", title, None, None)
        for day, title in ((date(2027, 1, 1), "New Year"), (date(2027, 1, 18), "MLK Day"))
    ]
    week = SourceWeek(
        datetime(2026, 12, 27, tzinfo=UTC), datetime(2027, 1, 24, tzinfo=UTC), holidays
    )
    store.replace_calendar([week], NOW)
    return store


def call(store: Store, args: dict[str, Any]) -> tuple[Any, bool]:
    """The tool's result or error, and whether it failed."""
    context = ToolContext("ann", NOW, Waits(lambda: NOW), store)
    status, result = asyncio.run(run_tool(TOOLS, "get_market_dates", args, context))
    return result, status == "failed"


def listed(result: dict[str, Any]) -> list[tuple[str, str]]:
    return [(d["date"], d.get("contract", d["label"])) for d in result["dates"]]


def test_rm_ac9_without_a_range_it_is_today_in_the_profiles_zone_and_30_days_on(
    store: Store,
) -> None:
    result, error = call(store, {})

    assert not error
    # 2 January to 1 February: New Year's Day is past
    assert listed(result) == [
        ("2027-01-08", "EUR options"),
        ("2027-01-08", "GBP options"),
        ("2027-01-18", "MLK Day"),
        ("2027-01-26", "Gold options"),
    ]
    assert result["dates"][2] == {
        "date": "2027-01-18",
        "kind": "holiday",
        "label": "MLK Day",
        "currency": "USD",
    }
    assert result["covered_until"] == "2027-01-24T00:00:00Z"


def test_rm_ac9_both_ends_of_the_range_are_listed(store: Store) -> None:
    result, _ = call(store, {"from": "2027-01-01", "to": "2027-01-08"})

    assert listed(result) == [
        ("2027-01-01", "New Year"),
        ("2027-01-08", "EUR options"),
        ("2027-01-08", "GBP options"),
    ]


@pytest.mark.parametrize(
    ("args", "named"),
    [
        ({"from": "2027-1-05"}, "from"),
        ({"from": "20270105"}, "from"),
        ({"to": "2027-02-30"}, "to"),
        ({"from": "2027-01-05", "to": "2027-01-04"}, "to"),
        ({"from": "2027-01-01", "to": "2027-04-04"}, "to"),  # 93 days
        ({"from": "9999-12-31"}, "from"),
    ],
)
def test_rm_ac10_a_bad_range_gets_an_error_that_names_the_argument(
    store: Store, args: dict[str, str], named: str
) -> None:
    result, error = call(store, args)

    assert error
    assert f"`{named}`" in str(result)
    assert "2027" not in str(result)


def test_rm_ac10_a_span_of_92_days_is_taken(store: Store) -> None:
    result, error = call(store, {"from": "2027-01-01", "to": "2027-04-03"})

    assert not error and result["dates"]


def test_rm_ac25_get_market_dates_is_among_the_tools_of_every_request() -> None:
    offered = definitions(TOOLS, code_execution=True)

    [tool] = [t for t in offered if t["name"] == "get_market_dates"]

    assert "allowed_callers" not in tool
