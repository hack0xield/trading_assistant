"""The calendar types and fetch rules (A0-calendar AC-5 to AC-9, AC-11, AC-12, AC-25)."""

import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from assistant.adapters.store import Store
from assistant.app.calendar import CalendarError, fetch_calendar, next_fetch
from assistant.app.ports import CalendarState
from assistant.domain.calendar import CalendarEvent, SourceWeek, source_event

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
START = datetime(2026, 12, 20, 5, 0, tzinfo=UTC)  # Sunday 00:00 New York
END = START + timedelta(days=7)
HOUR = timedelta(hours=1)
NEW_YORK = timezone(timedelta(hours=-5))


def event(**given) -> CalendarEvent:
    fields = {
        "day": date(2026, 12, 23),
        "at": datetime(2026, 12, 23, 8, 30, tzinfo=NEW_YORK),
        "mark": None,
        "currency": "USD",
        "impact": "High",
        "title": "CPI",
        "forecast": "0.3%",
        "previous": "0.2%",
    }
    return source_event(**fields | given)


def week(*events: CalendarEvent, start: datetime = START) -> SourceWeek:
    return SourceWeek(start, start + timedelta(days=7), list(events))


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store.open(tmp_path / "assistant.sqlite3")


def stored(store: Store) -> list[str]:
    return [e.title for e in store.calendar_events(START - 30 * 24 * HOUR, END + 30 * 24 * HOUR)]


def test_an_event_keeps_its_fields_with_its_time_in_utc() -> None:
    assert event() == CalendarEvent(
        day=date(2026, 12, 23),
        at=datetime(2026, 12, 23, 13, 30, tzinfo=UTC),
        mark=None,
        currency="USD",
        impact="high",
        title="CPI",
        forecast="0.3%",
        previous="0.2%",
    )
    assert event().at.utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    ("raw", "impact"),
    [
        ("High", "high"),
        ("Medium", "medium"),
        ("Low", "low"),
        ("Holiday", "holiday"),
        ("Non-Economic", "unknown"),
        ("", "unknown"),
    ],
)
def test_a_source_impact_without_a_plain_match_is_unknown(raw: str, impact: str) -> None:
    assert event(impact=raw).impact == impact


def test_source_texts_lose_control_characters_and_a_bad_currency_is_unknown() -> None:
    got = event(currency="US\x00", title="C\x1b[2JPI\n", forecast="", previous=None)

    assert (got.currency, got.title, got.forecast, got.previous) == (None, "C[2JPI", None, None)
    assert event(currency="U$D").currency is None


@pytest.mark.parametrize(
    ("given", "mark"),
    [
        ({"mark": "all_day"}, "all_day"),
        ({"mark": "tentative"}, "tentative"),
        ({"impact": "Holiday"}, "all_day"),  # at a placeholder time (6.9)
        ({"impact": "Holiday", "mark": "tentative", "at": None}, "all_day"),
    ],
)
def test_a_marked_event_or_a_holiday_has_its_date_and_no_time(given: dict, mark: str) -> None:
    got = event(**given)

    assert (got.day, got.at, got.mark) == (date(2026, 12, 23), None, mark)


def test_an_event_with_neither_a_time_nor_a_mark_is_refused() -> None:
    with pytest.raises(ValueError):
        event(at=None)


def test_mb_ac25_a_state_made_before_the_range_start_was_kept_has_none(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE calendar_state (id INTEGER PRIMARY KEY, fetched_at TEXT NOT NULL, "
            "covered_until TEXT NOT NULL)"
        )
        db.execute("INSERT INTO calendar_state VALUES (1, ?, ?)", (NOW.isoformat(),) * 2)

    store = Store.open(path)

    assert store.calendar_state() == CalendarState(NOW, NOW, None)
    fetch_calendar(week(event()), None, store, NOW + HOUR)
    assert store.calendar_state() == CalendarState(NOW + HOUR, END, START)


def test_a_fetch_stores_both_weeks_and_records_its_time_and_range(store: Store) -> None:
    later = event(day=date(2026, 12, 30), at=datetime(2026, 12, 30, 15, tzinfo=UTC), title="GDP")

    summary = fetch_calendar(week(event()), week(later, start=END), store, NOW)

    assert (summary.start, summary.end, summary.count) == (START, END + timedelta(days=7), 2)
    assert summary.next_week_error is None
    assert stored(store) == ["CPI", "GDP"]
    state = store.calendar_state()
    assert (state.fetched, state.covered_until) == (NOW, END + timedelta(days=7))
    assert state.covered_from == START


@pytest.mark.parametrize(
    ("next_week", "kind"),
    [
        (None, None),  # not published
        (CalendarError("unavailable", "no answer"), "unavailable"),
        (week(start=END), "empty"),
    ],
)
def test_a_missing_next_week_keeps_its_stored_events(store: Store, next_week, kind) -> None:
    later = event(day=date(2026, 12, 30), at=datetime(2026, 12, 30, 15, tzinfo=UTC), title="GDP")
    fetch_calendar(week(event()), week(later, start=END), store, NOW)

    summary = fetch_calendar(week(event(title="PPI")), next_week, store, NOW + HOUR)

    assert stored(store) == ["PPI", "GDP"]
    assert (summary.end, summary.count) == (END, 1)
    assert (summary.next_week_error and summary.next_week_error.kind) == kind
    assert store.calendar_state().covered_until == END


def test_an_empty_current_week_fails_and_changes_nothing(store: Store) -> None:
    fetch_calendar(week(event()), None, store, NOW)

    with pytest.raises(CalendarError) as failed:
        fetch_calendar(week(), week(event(title="GDP"), start=END), store, NOW + HOUR)

    assert failed.value.kind == "empty"
    assert stored(store) == ["CPI"]
    assert store.calendar_state().fetched == NOW


DAY = 24 * HOUR
LATER = NOW + 3 * DAY  # a covered range that has not ended


@pytest.mark.parametrize(
    ("success", "covered", "attempt", "expected"),
    [
        (None, None, None, NOW),
        (None, None, NOW - HOUR / 4, NOW + HOUR * 3 / 4),  # retry after a failure
        (NOW - HOUR, LATER, None, NOW + 23 * HOUR),  # a fetch by the CLI counts
        (NOW - HOUR, LATER, NOW - 2 * DAY, NOW + 23 * HOUR),
        (NOW - 25 * HOUR, LATER, None, NOW),
        (NOW - 25 * HOUR, LATER, NOW - HOUR / 4, NOW + HOUR * 3 / 4),
        (NOW - HOUR, NOW + HOUR / 2, NOW - HOUR, NOW + HOUR / 2),  # the week ends (6.11)
        (NOW - DAY / 2, NOW - HOUR, NOW - DAY / 2, NOW),
        (NOW - HOUR / 4, NOW - HOUR, NOW - HOUR / 4, NOW + HOUR * 3 / 4),  # still the old week
    ],
)
def test_the_next_fetch_time(success, covered, attempt, expected) -> None:
    assert next_fetch(success, covered, attempt, NOW) == expected
