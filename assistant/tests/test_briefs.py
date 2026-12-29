"""When a brief is due, its fact bundle and its fallback text (`A3-morning-brief` AC-5 to AC-12,
AC-15, AC-16, AC-20)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from assistant.domain.briefs import (
    BriefRun,
    Due,
    OpenPositions,
    RunFigures,
    RunPosition,
    RunsPart,
    Skip,
    brief_bundle,
    brief_failed_text,
    brief_moment,
    due_brief,
    since_time,
)
from assistant.domain.calendar import CalendarEvent, CalendarState, Impact, Mark

KYIV = ZoneInfo("Europe/Kyiv")  # UTC+2 in December
TUESDAY = date(2026, 12, 29)
AT_8 = datetime(2026, 12, 29, 6, 0, tzinfo=UTC)  # 08:00 in Kyiv
MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
LONG_AGO = datetime(2026, 1, 1, tzinfo=UTC)  # a trader added before every date of a test


def due(now: datetime, **given: Any) -> Due | Skip | None:
    # Unless given, the trader was added 4 h before `now`: only the dates of `now` and 3 h before
    created = now - 4 * HOUR
    args = {"brief_time": "08:00", "zone": KYIV, "created": created, "set_at": None, "done": set()}
    return due_brief(now=now, **(args | given))


def test_mb_ac5_a_brief_is_due_when_its_time_arrives_in_the_profiles_zone() -> None:
    assert due(AT_8) == Due(TUESDAY, AT_8)
    # Yesterday's (Monday's) is long past by then
    assert due(AT_8 - MINUTE, done={date(2026, 12, 28)}) is None
    assert due(AT_8, brief_time="off") is None


@pytest.mark.parametrize("day", [date(2027, 1, 2), date(2027, 1, 3)])  # Saturday, Sunday
def test_mb_ac5_no_brief_on_a_weekend(day: date) -> None:
    assert due(datetime.combine(day, time(6), UTC)) is None


def test_mb_ac5_the_weekday_is_that_of_the_profiles_zone() -> None:
    # Friday 22:30 UTC is Saturday 00:30 in Kyiv; Friday's own brief is done
    saturday = datetime(2027, 1, 1, 22, 30, tzinfo=UTC)
    assert due(saturday, brief_time="00:30", done={date(2027, 1, 1)}) is None
    # Sunday 22:30 UTC is Monday 00:30 there
    at = datetime(2027, 1, 3, 22, 30, tzinfo=UTC)
    assert due(at, brief_time="00:30") == Due(date(2027, 1, 4), at)


def test_mb_ac5_a_time_the_clocks_skip_is_the_first_time_after_it() -> None:
    # 28 March 2027: Kyiv goes from 03:00 (UTC+2) to 04:00 (UTC+3), so 03:30 is 04:00
    got = brief_moment(date(2027, 3, 28), time(3, 30), KYIV)

    assert got == datetime(2027, 3, 28, 1, 0, tzinfo=UTC)


def test_mb_ac6_a_time_that_occurs_twice_is_its_first_occurrence() -> None:
    # 31 October 2027: Kyiv goes from 04:00 (UTC+3) back to 03:00, so 03:30 comes first at 00:30
    got = brief_moment(date(2027, 10, 31), time(3, 30), KYIV)

    assert got == datetime(2027, 10, 31, 0, 30, tzinfo=UTC)


def test_mb_ac6_a_date_that_is_done_gets_no_second_brief() -> None:
    assert due(AT_8 + MINUTE, done={TUESDAY}) is None
    # Moved later on the same date, after that date's brief (6.9)
    assert due(AT_8 + 2 * HOUR, brief_time="10:00", done={TUESDAY}) is None


def test_mb_ac7_a_brief_is_sent_up_to_3_hours_late() -> None:
    assert due(AT_8 + 3 * HOUR) == Due(TUESDAY, AT_8)


def test_mb_ac7_the_day_before_is_still_due_after_midnight() -> None:
    # Monday 23:00 in Kyiv is 21:00 UTC; at 00:30 on Tuesday there it is 1 h 30 late
    now = datetime(2026, 12, 28, 22, 30, tzinfo=UTC)

    assert due(now, brief_time="23:00") == Due(
        date(2026, 12, 28), datetime(2026, 12, 28, 21, 0, tzinfo=UTC)
    )


def test_mb_ac8_more_than_3_hours_late_is_skipped() -> None:
    assert due(AT_8 + 3 * HOUR + MINUTE) == Skip(TUESDAY, AT_8)
    assert due(AT_8 + 3 * HOUR + MINUTE, done={TUESDAY}) is None


def test_mb_ac8_each_weekday_missed_while_down_for_days_is_skipped() -> None:
    # Brief 08:00 UTC, last done Friday 25th, down from Monday 07:00 to Tuesday 07:00: Monday 28th
    # is past 3 h; Saturday and Sunday get none; Tuesday 08:00 has not arrived yet
    now = datetime(2026, 12, 29, 7, 0, tzinfo=UTC)
    monday = date(2026, 12, 28)
    friday = {date(2026, 12, 25)}
    old = {"zone": UTC, "created": LONG_AGO}

    assert due(now, **old, done=friday) == Skip(monday, datetime(2026, 12, 28, 8, tzinfo=UTC))
    assert due(now, **old, done=friday | {monday}) is None
    # Down from Wednesday 23rd: Thursday 24th is skipped first, then Monday 28th
    assert due(now, **old, done={date(2026, 12, 23)}) == Skip(
        date(2026, 12, 24), datetime(2026, 12, 24, 8, tzinfo=UTC)
    )


def test_mb_ac8_with_nothing_done_a_weekday_missed_while_down_is_skipped() -> None:
    # Brief 08:00 UTC, added Friday 25th at 10:00 (after that date's brief), nothing sent or
    # skipped yet, down from Monday 07:00 to Tuesday 07:00: Monday 28th is past 3 h
    now = datetime(2026, 12, 29, 7, 0, tzinfo=UTC)
    monday = date(2026, 12, 28)
    added = datetime(2026, 12, 25, 10, tzinfo=UTC)

    assert due(now, zone=UTC, created=added) == Skip(monday, datetime(2026, 12, 28, 8, tzinfo=UTC))
    assert due(now, zone=UTC, created=added, done={monday}) is None


def test_mb_ac8_with_nothing_done_dates_before_the_trader_or_7_days_back_are_not_skipped() -> None:
    now = datetime(2026, 12, 29, 7, 0, tzinfo=UTC)

    # Added on Monday 28th at 09:00, after that date's 08:00: nothing is owed for it
    assert due(now, zone=UTC, created=datetime(2026, 12, 28, 9, tzinfo=UTC)) is None
    # Added long before: the look-back starts at Tuesday 22nd 07:00 (now - 7 days), so the first
    # skip is Tuesday 22nd's 08:00, not Monday 21st's
    assert due(now, zone=UTC, created=LONG_AGO) == Skip(
        date(2026, 12, 22), datetime(2026, 12, 22, 8, tzinfo=UTC)
    )


def test_mb_ac7_a_trader_added_after_todays_brief_time_gets_none_within_3_hours() -> None:
    # Brief 08:00 in Kyiv, added at 08:30, now 09:00: within 3 h, but before the trader existed
    assert due(AT_8 + HOUR, created=AT_8 + 30 * MINUTE) is None


def test_mb_ac8_a_date_before_the_trader_is_not_skipped_once_a_date_is_done() -> None:
    # Brief 00:30 in Kyiv, added Monday 28th at 23:00 there (21:00 UTC); at Tuesday 00:30 there
    # Tuesday's brief is due, and once it is done, Monday's 00:30, before the trader, is no skip
    now = datetime(2026, 12, 28, 22, 30, tzinfo=UTC)
    added = datetime(2026, 12, 28, 21, 0, tzinfo=UTC)

    assert due(now, brief_time="00:30", created=added) == Due(TUESDAY, now)
    assert due(now, brief_time="00:30", created=added, done={TUESDAY}) is None


def test_mb_ac8_a_time_set_after_a_missed_date_does_not_skip_it() -> None:
    now = datetime(2026, 12, 29, 7, 0, tzinfo=UTC)
    friday = {date(2026, 12, 25)}

    # Set on Monday 28th at 09:00, after that date's 08:00 (AC-9)
    set_at = datetime(2026, 12, 28, 9, tzinfo=UTC)
    assert due(now, zone=UTC, created=LONG_AGO, done=friday, set_at=set_at) is None


@pytest.mark.parametrize("late", [MINUTE, 4 * HOUR])
def test_mb_ac9_a_time_set_after_it_passed_gives_nothing_that_day(late: timedelta) -> None:
    assert due(AT_8 + late, set_at=AT_8 + MINUTE) is None


def test_mb_ac9_a_time_set_before_it_arrives_is_due() -> None:
    assert due(AT_8, set_at=AT_8 - MINUTE) == Due(TUESDAY, AT_8)


def test_mb_ac15_the_since_time_is_the_previous_brief_or_24_hours_before() -> None:
    friday = datetime(2026, 12, 25, 6, 0, tzinfo=UTC)

    assert since_time(friday, AT_8) == friday
    assert since_time(None, AT_8) == datetime(2026, 12, 28, 6, 0, tzinfo=UTC)


def event(
    title: str,
    at: datetime | None,
    *,
    day: date = TUESDAY,
    impact: Impact = "high",
    mark: Mark | None = None,
    currency: str | None = "USD",
) -> CalendarEvent:
    return CalendarEvent(at.date() if at else day, at, mark, currency, impact, title, None, None)


def holiday(title: str, day: date) -> CalendarEvent:
    return event(title, None, day=day, impact="holiday", mark="all_day", currency="GBP")


FETCHED = AT_8 - HOUR
STATE = CalendarState(
    FETCHED, datetime(2027, 1, 3, 5, tzinfo=UTC), datetime(2026, 12, 27, 5, tzinfo=UTC)
)
NO_RUNS = RunsPart(AT_8 - 24 * HOUR, True, ())


def bundle(
    events: list[CalendarEvent] | None = None,
    state: CalendarState = STATE,
    runs: RunsPart = NO_RUNS,
) -> dict[str, Any]:
    return brief_bundle(TUESDAY, AT_8, "Europe/Kyiv", events or [], state, runs)


def test_mb_ac10_the_bundle_holds_date_send_time_zone_calendar_and_runs_only() -> None:
    got = bundle()

    assert set(got) == {"date", "send_time", "time_zone", "calendar", "runs"}
    assert (got["date"], got["send_time"], got["time_zone"]) == (
        "2026-12-29",
        "2026-12-29T06:00:00Z",
        "Europe/Kyiv",
    )
    assert got["calendar"] == {"events": [], "holidays": [], "last_fetch": "2026-12-29T05:00:00Z"}


def test_mb_ac11_high_and_medium_events_of_the_24_hours_and_the_days_holidays() -> None:
    events = [
        holiday("Yesterday's holiday", date(2026, 12, 28)),
        holiday("Bank Holiday", TUESDAY),
        holiday("Tomorrow's holiday", date(2026, 12, 30)),
        event("Tentative", None, day=date(2026, 12, 30), mark="tentative"),
        event("Too far", None, day=date(2026, 12, 31), mark="tentative"),
        event("Earlier", AT_8 - MINUTE),
        event("Now", AT_8),
        event("Low", AT_8 + HOUR, impact="low"),
        event("Unknown", AT_8 + HOUR, impact="unknown"),
        event("Medium", AT_8 + 23 * HOUR, impact="medium"),
        event("Day later", AT_8 + 24 * HOUR),
    ]

    got = bundle(events)["calendar"]

    assert [e["title"] for e in got["events"]] == ["Tentative", "Now", "Medium"]
    assert got["events"][1] == {
        "time": "2026-12-29T06:00:00Z",
        "date": "2026-12-29",
        "currency": "USD",
        "impact": "high",
        "title": "Now",
        "forecast": None,
        "previous": None,
        "mark": None,
    }
    assert [e["title"] for e in got["holidays"]] == ["Bank Holiday"]


@pytest.mark.parametrize(
    "state",
    [
        CalendarState(FETCHED, AT_8 + 24 * HOUR, AT_8),
        # Stored before the range's start was kept: the fetch's own time is inside its range
        CalendarState(FETCHED, AT_8 + 24 * HOUR, None),
    ],
)
def test_mb_ac12_a_range_that_holds_the_24_hours_covers_the_window(state: CalendarState) -> None:
    assert "not_covered" not in bundle(state=state)["calendar"]


@pytest.mark.parametrize(
    ("state", "last_fetch", "until"),
    [
        (CalendarState(None, None), None, None),
        (
            CalendarState(FETCHED, AT_8 + 23 * HOUR, AT_8 - 48 * HOUR),
            "2026-12-29T05:00:00Z",
            "2026-12-30T05:00:00Z",
        ),
        (
            CalendarState(FETCHED, AT_8 + 48 * HOUR, AT_8 + MINUTE),
            "2026-12-29T05:00:00Z",
            "2026-12-31T06:00:00Z",
        ),
    ],
)
def test_mb_ac12_a_window_outside_the_covered_range_is_said_and_keeps_its_events(
    state: CalendarState, last_fetch: str | None, until: str | None
) -> None:
    got = bundle([event("CPI", AT_8 + HOUR)], state)["calendar"]

    assert got["not_covered"] == {"last_fetch": last_fetch, "covered_until": until}
    assert [e["title"] for e in got["events"]] == ["CPI"]


FIGURES = RunFigures(2, 12.5, 3, 1, 0, RunPosition("long", 0.1, 1.085, -3, "2026-12-29T05:45:00Z"))
LIVE = BriefRun(
    "01RUN", "breakout", "EURUSD", "live", "running", "https://bt/runs/01RUN?lang=en", FIGURES
)
HEDGING = BriefRun(
    "02RUN",
    "grid",
    "XAUUSD",
    "signal",
    "stopped",
    None,
    RunFigures(0, -1.005e3, 0, 0, 2, None, OpenPositions(2, 0, "2026-12-29T05:45:00Z")),
)
NO_FIGURES = BriefRun("03RUN", "trend", "GBPUSD", "live", "failed", None, None)
RUNS = RunsPart(AT_8 - 24 * HOUR, True, (LIVE, HEDGING, NO_FIGURES))


def test_mb_ac16_the_runs_part_says_the_runs_are_the_platforms() -> None:
    got = bundle(runs=RUNS)["runs"]

    assert got["statement"] == (
        "These are the platform's live and signal runs on our demo account, not the trader's "
        "accounts or trades."
    )
    assert (got["since"], got["available"]) == ("2026-12-28T06:00:00Z", True)
    live, hedging, failed = got["runs"]
    assert live == {
        "run_id": "01RUN",
        "strategy": "breakout",
        "symbol": "EURUSD",
        "mode": "live",
        "status": "running",
        "link": "https://bt/runs/01RUN?lang=en",
        "figures": {
            "trades": 2,
            "net_usd": "+12.50",
            "signals": 3,
            "orders_rejected": 1,
            "outages": 0,
            "position": {
                "side": "long",
                "volume": 0.1,
                "price": 1.085,
                "floating_usd": "-3.00",
                "as_of": "2026-12-29T05:45:00Z",
            },
            "open_positions": None,
        },
    }
    assert hedging["figures"]["net_usd"] == "-1005.00"
    assert hedging["figures"]["open_positions"] == {
        "count": 2,
        "floating_usd": "0.00",
        "as_of": "2026-12-29T05:45:00Z",
    }
    assert failed["figures"] is None and failed["unavailable"] is True
    assert "unavailable" not in live


def test_mb_ac20_the_notice_lists_events_holidays_and_runs_in_the_profiles_zone() -> None:
    events = [
        holiday("Bank Holiday", TUESDAY),
        event("Speech <x>", None, mark="tentative", impact="medium", currency=None),
        event("CPI", AT_8 + HOUR),
    ]

    got = brief_failed_text(bundle(events, runs=RUNS), "en", KYIV)

    assert got.splitlines() == [
        "The morning brief for 2026-12-29 could not be written. Here are its facts.",
        "Holidays:",
        "- GBP: Bank Holiday",
        "High- and medium-impact events of the next 24 hours:",
        "- 2026-12-29, tentative: medium impact, Speech \u2039x\u203a",
        "- 2026-12-29 09:00 (UTC+02:00): USD, high impact, CPI",
        "The platform's live and signal runs on our demo account (not your accounts or trades) "
        "since 2026-12-28 08:00 (UTC+02:00):",
        "- breakout EURUSD (live, running): trades 2, net +12.50 USD, signals 3, rejected orders "
        "1, outages 0, long 0.1 lots, floating -3.00 USD. https://bt/runs/01RUN?lang=en",
        "- grid XAUUSD (signal, stopped): trades 0, net -1005.00 USD, signals 0, rejected orders "
        "0, outages 2, open positions 2, floating 0.00 USD.",
        "- trend GBPUSD (live, failed): figures unavailable.",
    ]


def test_mb_ac20_the_notice_says_in_russian_what_is_unavailable() -> None:
    runs = RunsPart(AT_8 - 24 * HOUR, False, ())

    got = brief_failed_text(bundle(state=CalendarState(None, None), runs=runs), "ru", KYIV)

    assert got.splitlines() == [
        "Не удалось написать утренний брифинг за 2026-12-29. Вот его данные.",
        "Календарь не покрывает ближайшие 24 часа. Последняя успешная загрузка: не было; "
        "данные до: нет.",
        "Сохранённых событий высокой и средней важности на ближайшие 24 часа нет.",
        "Живые и сигнальные запуски платформы на нашем демо-счёте (не ваши счета и сделки) с "
        "2026-12-28 08:00 (UTC+02:00):",
        "Данные о запусках недоступны.",
    ]


def test_mb_ac20_the_notice_says_when_no_run_ran() -> None:
    got = brief_failed_text(bundle(), "en", KYIV)

    assert got.splitlines()[-1] == "No run is running or has ended since then."
