"""Trading calendar rules, hand cases in server time `Europe/Athens` (B1-reference-data AC-42,
AC-43, plan 1.11). 2025-01-06 is a Monday; in January server time is UTC+2."""

from datetime import UTC, date, datetime, timedelta

import pytest

from backtester.domain.market.broker import ServerTimeRule
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.calendar import CalendarDays, history_start

RULE = ServerTimeRule(zone="Europe/Athens")
MON, TUE, WED = date(2025, 1, 6), date(2025, 1, 7), date(2025, 1, 8)


def server(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day) + timedelta(hours=hour, minutes=minute)


def minutes(start: datetime, end: datetime, *holes: tuple[datetime, datetime]) -> list[datetime]:
    """UTC open times of M1 bars every server minute in `[start, end)`, but the holes."""
    out, t = [], start
    while t < end:
        if not any(a <= t < b for a, b in holes):
            out.append(RULE.to_utc(t))
        t += timedelta(minutes=1)
    return out


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def rows(times: list[datetime], last_day: date, chunks: int = 1) -> dict[date, dict]:
    days = CalendarDays("XAUUSD", RULE)
    size = -(-len(times) // chunks)
    for i in range(0, len(times), size):
        days.add(times[i : i + size])
    return {RULE.to_server(r["valid_from"]).date(): r for r in days.rows(last_day)}


def week(*holes: tuple[datetime, datetime]) -> dict[date, dict]:
    """Bars from Monday 00:00 to Wednesday 12:00 server time; Monday and Tuesday in range."""
    return rows(minutes(server(MON, 0), server(WED, 12), *holes), TUE)


def brk(row: dict) -> tuple[datetime | None, datetime | None]:
    return row["break_start"], row["break_end"]


# AC-43


def test_xauusd_break_in_winter() -> None:
    found = week((server(MON, 23), server(TUE, 1)))
    assert brk(found[MON]) == (utc(2025, 1, 6, 21), utc(2025, 1, 6, 23))
    assert found[MON]["status"] == "open"


def test_a_hole_from_before_the_window_starts_at_20() -> None:
    found = week((server(MON, 19, 50), server(MON, 20, 40)))
    assert brk(found[MON]) == (utc(2025, 1, 6, 18), utc(2025, 1, 6, 18, 40))


def test_of_two_equal_holes_the_earlier_wins() -> None:
    found = week(
        (server(MON, 21), server(MON, 21, 40)),
        (server(MON, 23), server(MON, 23, 40)),
    )
    assert brk(found[MON]) == (utc(2025, 1, 6, 19), utc(2025, 1, 6, 19, 40))


def test_the_longest_hole_wins() -> None:
    found = week(
        (server(MON, 21), server(MON, 21, 40)),
        (server(MON, 23), server(TUE, 0)),
    )
    assert brk(found[MON]) == (utc(2025, 1, 6, 21), utc(2025, 1, 6, 22))


def test_fx_rollover_hole_is_no_break() -> None:
    found = week((server(MON, 23, 55), server(TUE, 0)))
    assert brk(found[MON]) == (None, None)


def test_a_29_minute_hole_is_no_break_and_30_is() -> None:
    assert brk(week((server(MON, 21), server(MON, 21, 29)))[MON]) == (None, None)
    assert brk(week((server(MON, 21), server(MON, 21, 30)))[MON])[0] == utc(2025, 1, 6, 19)


def test_break_end_may_fall_after_3() -> None:
    found = week((server(MON, 23), server(TUE, 4)))
    assert brk(found[MON]) == (utc(2025, 1, 6, 21), utc(2025, 1, 7, 2))


def test_break_end_after_3_across_two_adds() -> None:
    times = minutes(server(MON, 0), server(WED, 12), (server(MON, 23), server(TUE, 4)))
    split = times.index(RULE.to_utc(server(TUE, 4)))
    days = CalendarDays("XAUUSD", RULE)
    days.add(times[:split])
    days.add(times[split:])
    found = {RULE.to_server(r["valid_from"]).date(): r for r in days.rows(TUE)}
    assert brk(found[MON]) == (utc(2025, 1, 6, 21), utc(2025, 1, 7, 2))


def test_no_break_when_the_next_day_is_past_the_last_day() -> None:
    found = week((server(TUE, 23), server(WED, 1)))
    assert brk(found[TUE]) == (None, None)
    found = rows(minutes(server(MON, 0), server(WED, 12), (server(TUE, 23), server(WED, 1))), WED)
    assert brk(found[TUE]) == (utc(2025, 1, 7, 21), utc(2025, 1, 7, 23))


def test_friday_has_no_break_and_the_weekend_is_closed() -> None:
    fri, mon = date(2025, 1, 10), date(2025, 1, 13)
    times = minutes(server(date(2025, 1, 9), 0), server(fri, 23)) + minutes(
        server(mon, 0), server(mon, 12)
    )
    found = rows(times, mon)
    assert found[fri]["status"] == "open" and brk(found[fri]) == (None, None)
    assert found[date(2025, 1, 11)]["status"] == "closed"
    assert found[date(2025, 1, 12)]["status"] == "closed"
    assert found[mon]["status"] == "open"
    # Thursday's window has bars to 03:00 and on; Friday is open, so no hole means no break.
    assert brk(found[date(2025, 1, 9)]) == (None, None)


def test_a_day_whose_window_has_no_bar_gets_the_whole_window() -> None:
    found = week((server(MON, 20), server(TUE, 5)))
    assert brk(found[MON]) == (utc(2025, 1, 6, 18), utc(2025, 1, 7, 3))


# AC-42


def test_days_before_the_first_with_60_bars_are_unknown() -> None:
    thu = date(2025, 1, 2)
    times = minutes(server(thu, 10), server(thu, 10, 59)) + minutes(server(MON, 0), server(TUE, 0))
    found = rows(times, MON)
    assert list(found) == [thu + timedelta(days=i) for i in range(5)]
    assert [r["status"] for r in found.values()] == ["unknown"] * 4 + ["open"]
    assert all(brk(r) == (None, None) for r in found.values())


def test_60_bars_make_a_day_known() -> None:
    thu = date(2025, 1, 2)
    times = minutes(server(thu, 10), server(thu, 11)) + minutes(server(MON, 0), server(TUE, 0))
    found = rows(times, MON)
    assert [r["status"] for r in found.values()] == ["open", "closed", "closed", "closed", "open"]


def test_a_day_with_few_bars_after_the_first_known_day_is_open() -> None:
    times = minutes(server(MON, 0), server(TUE, 0)) + minutes(server(TUE, 10), server(TUE, 10, 5))
    assert rows(times, TUE)[TUE]["status"] == "open"


def test_rows_hold_the_broker_day_start_in_utc() -> None:
    found = week()
    assert found[MON]["valid_from"] == utc(2025, 1, 5, 22)
    assert found[MON]["symbol"] == "XAUUSD"
    assert list(found) == [MON, TUE]


def test_rows_end_at_the_last_day_and_split_adds_change_nothing() -> None:
    times = minutes(server(MON, 0), server(WED, 12), (server(MON, 23), server(TUE, 1)))
    assert rows(times, TUE, chunks=7) == rows(times, TUE)


def test_no_bars_no_rows() -> None:
    assert CalendarDays("X", RULE).rows(MON) == []


def test_times_must_increase() -> None:
    days = CalendarDays("X", RULE)
    days.add([utc(2025, 1, 6, 10)])
    with pytest.raises(ValueError):
        days.add([utc(2025, 1, 6, 10)])


# plan 1.11


@pytest.mark.parametrize(
    ("end", "last"),
    [
        (utc(2025, 2, 1), date(2025, 1, 31)),  # 02:00 server on Feb 1
        (utc(2025, 7, 1), date(2025, 6, 30)),  # 03:00 server on Jul 1
        (utc(2025, 1, 31, 22), date(2025, 1, 31)),  # exactly Feb 1 00:00 server
    ],
)
def test_last_day_ends_by_the_period_end(end: datetime, last: date) -> None:
    assert CalendarDays("X", RULE).last_day(end) == last


# B1-market-data AC-21


def _row(day: date, status: str) -> dict:
    return {
        "symbol": "EURUSD",
        "valid_from": RULE.to_utc(server(day, 0)),
        "status": status,
        "break_start": None,
        "break_end": None,
    }


HISTORY = [
    _row(date(1998, 12, 30), "unknown"),
    _row(date(1998, 12, 31), "unknown"),
    _row(date(1999, 1, 1), "closed"),
    _row(date(1999, 1, 4), "open"),
]


def test_d1_history_starts_at_the_first_row() -> None:
    assert history_start(HISTORY, Timeframe.D1) == utc(1998, 12, 29, 22)


@pytest.mark.parametrize("tf", [Timeframe.M1, Timeframe.H1, Timeframe.H4])
def test_intraday_history_starts_at_the_first_known_row(tf: Timeframe) -> None:
    assert history_start(list(reversed(HISTORY)), tf) == utc(1998, 12, 31, 22)


def test_no_known_row_no_intraday_history_start() -> None:
    assert history_start(HISTORY[:2], Timeframe.H1) is None
    assert history_start([], Timeframe.D1) is None
