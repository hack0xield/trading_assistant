"""The broker's daily close (B1-mz-e50-core AC-8 to AC-10, 6.1, 6.2, 6.6, 6.13).

Server time is `Europe/Athens`, the rollover 17:00 `America/New_York`. 2026-01-14 is a Wednesday;
EET (UTC+2) holds from 2026-10-25 and EST (UTC-5) from 2026-11-01, so 2026-10-26..30 is a gap
week: 17:00 EDT is 23:00 server instead of 00:00 the next day.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import pytest

from backtester.domain.market.broker import Bar, DailyClose, ServerTimeRule
from backtester.domain.market.daily_close import Close, DailyCloses, t_roll

RULE = ServerTimeRule(zone="Europe/Athens")
NY = DailyClose(zone="America/New_York", time="17:00")
BASE = datetime(2026, 1, 1)
MINUTE = timedelta(minutes=1)


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def server(day: date, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute)


def price_of(open_server: datetime) -> float:
    """A bar's close, unique per M1 bar: the minutes from 2026-01-01 00:00 to its open."""
    return (open_server - BASE) / MINUTE


def bar(open_server: datetime) -> Bar:
    p = price_of(open_server)
    return Bar(RULE.to_utc(open_server), p, p, p, p, 1, 1)


def run(
    spans: list[tuple[datetime, datetime]],
    status: Callable[[date], str | None] = lambda day: "open",
) -> list[Close]:
    """Every step of M1 bars opening in each server span `[a, b)`, in order."""
    dc = DailyCloses(RULE, NY)
    out: list[Close] = []
    for a, b in spans:
        t = a
        while t < b:
            b1 = bar(t)
            step = b1.time_utc + MINUTE
            out += dc.step(step, [b1], status(RULE.to_server(step).date()))
            t += MINUTE
    return out


def day_span(day: date, first: tuple[int, int] = (0, 0), last: tuple[int, int] = (24, 0)):
    return server(day, *first), server(day) + timedelta(hours=last[0], minutes=last[1])


@pytest.mark.parametrize(
    ("day", "roll"),
    [
        (date(2026, 1, 14), utc(2026, 1, 14, 22)),  # 17:00 EST = 00:00 server the next day
        (date(2026, 7, 14), utc(2026, 7, 14, 21)),  # 17:00 EDT = 00:00 EEST the next day
        (date(2026, 10, 27), utc(2026, 10, 27, 21)),  # gap week: 17:00 EDT = 23:00 EET
        (date(2026, 11, 1), utc(2026, 11, 1, 22)),  # the first day after New York's fall-back
    ],
)
def test_t_roll_is_the_instant_inside_the_server_day(day: date, roll: datetime) -> None:
    assert t_roll(RULE, NY, day) == roll


def test_the_fall_back_day_has_one_roll_and_every_day_has_one() -> None:
    friday, sunday = date(2026, 10, 30), date(2026, 11, 1)

    assert t_roll(RULE, NY, sunday) - t_roll(RULE, NY, friday) == timedelta(hours=49)
    day = date(2026, 1, 1)
    previous = t_roll(RULE, NY, day - timedelta(days=1))
    for _ in range(365):
        roll = t_roll(RULE, NY, day)
        start, end = server(day), server(day + timedelta(days=1))
        assert start < RULE.to_server(roll) <= end
        assert timedelta(hours=23) <= roll - previous <= timedelta(hours=25)
        previous, day = roll, day + timedelta(days=1)


def test_a_normal_day_closes_at_the_last_bar_before_midnight() -> None:
    wed = date(2026, 1, 14)

    closes = run([day_span(wed), day_span(wed + timedelta(days=1), last=(0, 5))])

    assert closes == [
        Close(
            wed, RULE.to_utc(server(date(2026, 1, 15))), price_of(server(wed, 23, 59)), True, False
        )
    ]


def test_a_gap_week_day_closes_at_23_00_server() -> None:
    tue = date(2026, 10, 27)

    closes = run([day_span(tue, last=(23, 5))])

    assert closes == [
        Close(tue, RULE.to_utc(server(tue, 23)), price_of(server(tue, 22, 59)), True, False)
    ]


def test_new_york_fall_back_keeps_one_close_per_day() -> None:
    fri, sunday = date(2026, 10, 30), date(2026, 11, 1)

    closes = run([day_span(fri), day_span(sunday), day_span(date(2026, 11, 2), last=(0, 5))])

    assert [(c.day, RULE.to_server(c.known)) for c in closes] == [
        (fri, server(fri, 23)),  # 17:00 EDT
        (sunday, server(date(2026, 11, 2))),  # 17:00 EST
    ]


def test_an_xauusd_break_over_the_roll_moves_the_known_time_to_the_first_step_after_it() -> None:
    wed, thu = date(2026, 1, 14), date(2026, 1, 15)

    closes = run([day_span(wed, last=(23, 0)), day_span(thu, first=(1, 0), last=(1, 5))])

    assert closes == [
        Close(wed, RULE.to_utc(server(thu, 1, 1)), price_of(server(wed, 22, 59)), True, False)
    ]


@pytest.mark.parametrize(("minutes_before", "valid"), [(120, True), (121, False)])
def test_the_last_bar_may_open_at_most_120_minutes_before_the_roll(
    minutes_before: int, valid: bool
) -> None:
    wed, thu = date(2026, 1, 14), date(2026, 1, 15)
    last_open = server(thu) - timedelta(minutes=minutes_before)

    closes = run([(server(wed), last_open + MINUTE), (server(thu, 1), server(thu, 1, 5))])

    assert [(c.day, c.valid, c.price) for c in closes] == [(wed, valid, price_of(last_open))]


def test_a_day_with_no_bar_before_the_roll_is_invalid() -> None:
    tue = date(2026, 10, 27)  # gap week: the roll is 23:00 server, and bars start at 23:00

    closes = run([(server(tue, 23), server(tue, 23, 5))])

    assert closes == [Close(tue, RULE.to_utc(server(tue, 23, 1)), None, False, False)]


@pytest.mark.parametrize("calendar", ["closed", "unknown", None])
def test_a_day_the_calendar_does_not_mark_open_is_invalid(calendar: str | None) -> None:
    wed = date(2026, 1, 14)

    closes = run([day_span(wed), day_span(date(2026, 1, 15), last=(0, 5))], lambda day: calendar)

    assert [(c.day, c.valid) for c in closes] == [(wed, False)]
    assert closes[0].price == price_of(server(wed, 23, 59))


def test_friday_and_monday_are_consecutive() -> None:
    thu, fri, mon = date(2026, 1, 15), date(2026, 1, 16), date(2026, 1, 19)

    closes = run(
        [
            day_span(thu),
            day_span(fri),
            day_span(mon, first=(0, 1)),
            day_span(date(2026, 1, 20), last=(0, 5)),
        ]
    )

    assert [(c.day, c.valid, c.consecutive) for c in closes] == [
        (thu, True, False),
        (fri, True, True),
        (mon, True, True),
    ]
    assert RULE.to_server(closes[1].known) == server(date(2026, 1, 17))


def test_an_open_day_with_an_invalid_close_breaks_the_chain() -> None:
    days = [date(2026, 1, 12) + timedelta(days=i) for i in range(5)]  # Monday to Friday
    # Wednesday's bars stop at 19:59, over 120 minutes before the roll: an invalid close.
    spans = [
        day_span(days[0]),
        day_span(days[1]),
        day_span(days[2], last=(20, 0)),
        day_span(days[3]),
        day_span(days[4]),
        day_span(date(2026, 1, 17), last=(0, 5)),
    ]

    closes = run(spans)

    assert [(c.day.day, c.valid, c.consecutive) for c in closes] == [
        (12, True, False),
        (13, True, True),
        (14, False, False),
        (15, True, False),
        (16, True, True),
    ]
