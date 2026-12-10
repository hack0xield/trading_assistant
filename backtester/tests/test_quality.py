"""The data quality check, hand cases in server time `Europe/Athens` (B1-market-data AC-26–AC-31,
AC-48). In January server time is UTC+2; 2025-01-13 is a Monday."""

from datetime import date, datetime, timedelta
from functools import cache
from zoneinfo import ZoneInfo

import pytest

from backtester.domain.market.broker import Bar, ServerTimeRule, format_time, run_range
from backtester.domain.market.quality import QualityCheck, quality_line

RULE = ServerTimeRule(zone="Europe/Athens")
SUN, MON, TUE, WED = date(2025, 1, 12), date(2025, 1, 13), date(2025, 1, 14), date(2025, 1, 15)
THU, FRI, SAT = date(2025, 1, 16), date(2025, 1, 17), date(2025, 1, 18)
WEEK = [MON, TUE, WED, THU, FRI]
P = 0.00001  # one EURUSD point


def server(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day) + timedelta(hours=hour, minutes=minute)


def row(day: date, status: str, brk: tuple[datetime, datetime] | None = None) -> dict:
    return {
        "symbol": "EURUSD",
        "valid_from": RULE.to_utc(server(day, 0)),
        "status": status,
        "break_start": RULE.to_utc(brk[0]) if brk else None,
        "break_end": RULE.to_utc(brk[1]) if brk else None,
    }


def calendar(open_days: list[date] = WEEK, **status: str) -> list[dict]:
    """Rows from Sunday 2025-01-12 to Sunday 2025-01-19: `open_days` open, others closed;
    `status` maps a weekday name (`mon`…) to another status."""
    names = {MON: "mon", TUE: "tue", WED: "wed", THU: "thu", FRI: "fri", SAT: "sat", SUN: "sun"}
    out = []
    for i in range(8):
        d = SUN + timedelta(days=i)
        s = "open" if d in open_days else "closed"
        out.append(row(d, status.get(names.get(d, ""), s)))
    return out


def bars(start: datetime, end: datetime, *holes: tuple[datetime, datetime]) -> list[Bar]:
    """Flat M1 bars every server minute in `[start, end)`, but the holes (server times)."""
    # One server-to-UTC conversion when the offset holds over the range (no DST change in it).
    fixed = RULE.to_utc(end) - RULE.to_utc(start) == end - start
    first = RULE.to_utc(start)
    out, t = [], start
    while t < end:
        if not any(a <= t < b for a, b in holes):
            utc = first + (t - start) if fixed else RULE.to_utc(t)
            out.append(Bar(utc, 1.1, 1.1, 1.1, 1.1, 1, 0))
        t += timedelta(minutes=1)
    return out


def check(
    m1: list[Bar],
    rows: list[dict] | None = None,
    first: date = MON,
    last: date = FRI,
    last_day: date = SAT,
    chunks: int = 1,
) -> dict:
    start, end = run_range(RULE, first, last)
    q = QualityCheck(RULE, calendar() if rows is None else rows, last_day, start, end)
    size = max(1, -(-len(m1) // chunks))
    for i in range(0, len(m1), size):
        q.add(m1[i : i + size])
    return q.result(None)


@cache
def _whole_week() -> tuple[Bar, ...]:
    return tuple(bars(server(MON, 0), server(SAT, 0)))


def week(*holes: tuple[datetime, datetime]) -> list[Bar]:
    if not holes:
        return list(_whole_week())  # a list per call: tests replace single bars
    return bars(server(MON, 0), server(SAT, 0), *holes)


def gaps(result: dict) -> list[tuple[str, str, int]]:
    return [(g["start_utc"], g["end_utc"], g["minutes"]) for g in result["gaps"]]


# AC-26


def test_a_45_minute_hole_on_an_open_day_is_a_gap() -> None:
    m1 = bars(server(WED, 0), server(THU, 0), (server(WED, 10), server(WED, 10, 45)))
    found = check(m1, first=WED, last=WED)
    assert gaps(found) == [("2025-01-15T08:00:00Z", "2025-01-15T08:45:00Z", 45)]


@pytest.mark.parametrize(("minutes", "is_gap"), [(29, False), (30, True)])
def test_a_gap_is_30_minutes_or_more(minutes: int, is_gap: bool) -> None:
    m1 = bars(server(WED, 0), server(THU, 0), (server(WED, 10), server(WED, 10, minutes)))
    assert bool(check(m1, first=WED, last=WED)["gaps"]) is is_gap


def test_a_hole_inside_the_break_is_no_gap() -> None:
    rows = calendar()
    rows[3] = row(WED, "open", (server(WED, 23), server(THU, 1)))  # XAUUSD-like
    m1 = bars(server(WED, 0), server(FRI, 0), (server(WED, 23), server(THU, 1)))
    assert check(m1, rows, first=WED, last=THU)["gaps"] == []


def test_minutes_inside_the_break_do_not_count() -> None:
    rows = calendar()
    rows[3] = row(WED, "open", (server(WED, 23), server(THU, 1)))
    found = check(week((server(WED, 22, 30), server(THU, 1, 10))), rows)
    # 30 minutes before the break; the 10 after it start no gap.
    assert gaps(found) == [("2025-01-15T20:30:00Z", "2025-01-15T21:00:00Z", 30)]


def test_a_hole_before_a_closed_day_is_no_gap() -> None:
    # Good Friday: Thursday closes early, Friday is closed.
    rows = calendar([MON, TUE, WED, THU])
    found = check(bars(server(MON, 0), server(THU, 22)), rows)
    assert found["gaps"] == []
    assert found["missing_sessions"] == ["2025-01-17"]


def test_a_monday_open_hole_is_no_gap_when_the_range_starts_monday() -> None:
    assert check(bars(server(MON, 1), server(SAT, 0)))["gaps"] == []


def test_a_hole_before_the_friday_close_is_no_gap() -> None:
    assert check(bars(server(MON, 0), server(FRI, 23)))["gaps"] == []


def test_a_gap_crossing_midnight_between_open_days_is_one_gap() -> None:
    found = check(week((server(TUE, 23, 40), server(WED, 0, 20))))
    assert gaps(found) == [("2025-01-14T21:40:00Z", "2025-01-14T22:20:00Z", 40)]


# AC-48


def test_a_range_starting_wednesday_with_its_first_bar_at_1_has_a_60_minute_gap() -> None:
    found = check(bars(server(WED, 1), server(SAT, 0)), first=WED)
    assert gaps(found) == [("2025-01-14T22:00:00Z", "2025-01-14T23:00:00Z", 60)]


@pytest.mark.parametrize(("minutes", "is_gap"), [(29, False), (30, True)])
def test_a_hole_the_range_start_cuts_counts_its_minutes_inside(minutes: int, is_gap: bool) -> None:
    found = check(bars(server(WED, 0, minutes), server(SAT, 0)), first=WED)
    assert bool(found["gaps"]) is is_gap


def test_a_hole_the_range_end_cuts_is_a_gap() -> None:
    found = check(bars(server(MON, 0), server(WED, 23)), last=WED)
    assert gaps(found) == [("2025-01-15T21:00:00Z", "2025-01-15T22:00:00Z", 60)]


# AC-27, AC-28


def test_closed_unknown_and_uncovered_days_hold_no_gap() -> None:
    rows = calendar([MON, TUE], thu="unknown")
    found = check(bars(server(MON, 0), server(WED, 0)), rows, last_day=THU)
    assert found["gaps"] == []
    assert found["days"] == {"open": 2, "closed": 1, "unknown": 1, "after_calendar": 1}
    assert found["missing_sessions"] == ["2025-01-15"]


def test_days_with_no_calendar_row_are_unknown() -> None:
    found = check(week(), calendar()[3:])  # rows from Wednesday
    assert found["days"] == {"open": 3, "closed": 0, "unknown": 2, "after_calendar": 0}
    assert found["gaps"] == []


def test_a_closed_weekday_is_a_missing_session_and_a_closed_saturday_is_not() -> None:
    rows = calendar([MON, TUE, THU, FRI])
    sun = SAT + timedelta(days=1)
    found = check(week((server(WED, 0), server(THU, 0))), rows, last=sun, last_day=sun)
    assert found["missing_sessions"] == ["2025-01-15"]
    assert found["days"]["closed"] == 3


# AC-29


def test_a_bar_with_its_low_above_its_close_is_invalid() -> None:
    m1 = week()
    i = 600
    m1[i] = Bar(m1[i].time_utc, 1.1, 1.2, 1.1, 1.05, 1, 0)
    found = check(m1)
    assert found["outliers"] == [{"time_utc": "2025-01-13T08:00:00Z", "reason": "invalid"}]


@pytest.mark.parametrize("bad", [(0.0, 1.1, 0.0, 1.1), (1.1, 1.05, 1.0, 1.1), (-1, 1, -1, 1)])
def test_zero_prices_and_high_below_open_are_invalid(bad: tuple[float, ...]) -> None:
    m1 = week()
    m1[600] = Bar(m1[600].time_utc, *bad, 1, 0)
    assert [o["reason"] for o in check(m1)["outliers"]] == ["invalid"]


@pytest.mark.parametrize(("points", "flagged"), [(51, True), (50, False)])
def test_a_range_outlier_is_over_25_day_medians(points: int, flagged: bool) -> None:
    base = 1.10000
    m1 = [Bar(b.time_utc, base, base + 2 * P, base, base + P, 1, 0) for b in week()]
    m1[600] = Bar(m1[600].time_utc, base, base + points * P, base, base + P, 1, 0)
    expected = [{"time_utc": "2025-01-13T08:00:00Z", "reason": "range"}] if flagged else []
    assert check(m1)["outliers"] == expected


def test_a_day_of_flat_bars_has_no_range_outlier_but_still_invalid_ones() -> None:
    m1 = week()
    m1[600] = Bar(m1[600].time_utc, 1.1, 1.5, 1.0, 1.2, 1, 0)  # wide, valid
    m1[700] = Bar(m1[700].time_utc, 1.1, 1.0, 1.0, 1.1, 1, 0)  # high below open
    assert check(m1)["outliers"] == [{"time_utc": "2025-01-13T09:40:00Z", "reason": "invalid"}]


# AC-30, streaming (plan 1.5)


def test_the_result_holds_every_part_and_chunks_change_nothing() -> None:
    m1 = week((server(WED, 10), server(WED, 10, 45)), (server(TUE, 23, 40), server(WED, 0, 20)))
    m1[600] = Bar(m1[600].time_utc, 1.1, 1.2, 1.1, 1.05, 1, 0)
    whole = check(m1)
    assert whole == check(m1, chunks=7)
    assert list(whole) == [
        "range",
        "days",
        "gaps",
        "missing_sessions",
        "outliers",
        "short_history",
    ]
    assert whole["range"] == {
        "start_utc": "2025-01-12T22:00:00Z",
        "end_utc": "2025-01-17T22:00:00Z",
    }
    assert whole["short_history"] is None
    assert len(whole["gaps"]) == 2


def test_bars_outside_the_range_are_skipped() -> None:
    m1 = bars(server(SUN, 23), server(SAT, 1))
    assert check(m1) == check(week())


# AC-31

KYIV = ZoneInfo("Europe/Kyiv")


def show(t: datetime) -> str:
    return format_time(t, KYIV, seconds=False)


def test_the_line_names_the_longest_gap() -> None:
    found = check(week((server(WED, 10), server(WED, 10, 45))))
    assert quality_line(found, show) == (
        "warning: data quality: 1 gaps, longest 0.8 h from 2025-01-15 10:00 +02:00; "
        "0 outlier bars; 0 missing sessions; 0 unknown days; 0 days after the calendar; "
        "details in quality.json"
    )


def test_of_equal_gaps_the_earliest_is_named() -> None:
    found = check(
        week((server(TUE, 10), server(TUE, 11)), (server(WED, 10), server(WED, 11))),
    )
    assert "2 gaps, longest 1.0 h from 2025-01-14 10:00 +02:00;" in str(quality_line(found, show))


def test_with_no_gap_the_line_says_0_gaps() -> None:
    m1 = week()
    m1[600] = Bar(m1[600].time_utc, 1.1, 1.2, 1.1, 1.05, 1, 0)
    assert quality_line(check(m1), show) == (
        "warning: data quality: 0 gaps; 1 outlier bars; 0 missing sessions; 0 unknown days; "
        "0 days after the calendar; details in quality.json"
    )


def test_unknown_and_uncovered_days_alone_give_a_line() -> None:
    rows = calendar([MON, TUE], wed="unknown")
    found = check(bars(server(MON, 0), server(WED, 0)), rows, last_day=WED)
    assert quality_line(found, show) == (
        "warning: data quality: 0 gaps; 0 outlier bars; 0 missing sessions; 1 unknown days; "
        "2 days after the calendar; details in quality.json"
    )


def test_no_issue_no_line() -> None:
    assert quality_line(check(week()), show) is None


def test_a_utc_display_zone() -> None:
    found = check(week((server(WED, 10), server(WED, 10, 45))))
    line = quality_line(found, lambda t: format_time(t, None, seconds=False))
    assert "from 2025-01-15 08:00 +00:00;" in str(line)


def test_hours_have_one_decimal() -> None:
    found = check(week((server(WED, 10), server(WED, 12, 5))))
    assert "longest 2.1 h" in str(quality_line(found, show))


def test_hours_round_half_up() -> None:
    # AC-31: one decimal; 75 min is 1.25 h, shown 1.3 h, not rounded to even.
    found = {
        "gaps": [{"start_utc": "2025-01-14T08:00:00Z", "end_utc": "2025-01-14T09:15:00Z",
                  "minutes": 75}],
        "outliers": [], "missing_sessions": [],
        "days": {"open": 1, "closed": 0, "unknown": 0, "after_calendar": 0},
    }  # fmt: skip
    assert "1 gaps, longest 1.3 h from" in str(quality_line(found, str))
