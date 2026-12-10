"""Run memory estimate and warning (B1-run-memory-warning AC-6–AC-9)."""

from __future__ import annotations

from datetime import UTC, date, datetime

from backtester.domain.market.broker import ServerTimeRule
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.memory import MemoryModel, estimate_mib, m1_bar_count, memory_warning

UTC_RULE = ServerTimeRule(zone="UTC")
NOW = datetime(2025, 6, 1, tzinfo=UTC)
MODEL = MemoryModel(base_mib=100, m1_mib_per_bar=0.001, other_mib_per_bar=0.00001)


def row(day: date, status: str, brk: tuple[int, int, int, int] | None = None, rule=UTC_RULE):
    start = end = None
    if brk:
        start = datetime(day.year, day.month, day.day, brk[0], brk[1], tzinfo=UTC)
        end = datetime(day.year, day.month, day.day, brk[2], brk[3], tzinfo=UTC)
    valid = rule.to_utc(datetime(day.year, day.month, day.day))
    return {"valid_from": valid, "status": status, "break_start": start, "break_end": end}


def count(rows, first, last, calendar_last=date(2025, 5, 31), now=NOW, rule=UTC_RULE):
    return m1_bar_count(rows, rule, first, last, calendar_last, now)


def test_open_day_with_break_counts_minutes_outside_it() -> None:
    d = date(2025, 1, 7)
    assert count([row(d, "open", (22, 54, 23, 1))], d, d) == 1433


def test_open_day_without_break_counts_full_day() -> None:
    d = date(2025, 1, 7)
    assert count([row(d, "open")], d, d) == 1440


def test_closed_day_counts_zero() -> None:
    d = date(2025, 1, 5)
    assert count([row(d, "closed")], d, d) == 0


def test_unknown_day_and_missing_row_count_full_day() -> None:
    d = date(2025, 1, 5)
    assert count([row(d, "unknown")], d, d) == 1440
    assert count([], d, d) == 1440


def test_day_after_calendar_last_counts_full_day_despite_row() -> None:
    d = date(2025, 1, 7)
    assert count([row(d, "closed")], d, d, calendar_last=date(2025, 1, 6)) == 1440


def test_day_starting_after_now_counts_zero() -> None:
    d = date(2025, 6, 2)
    assert count([row(d, "open")], d, d, calendar_last=date(2025, 6, 30)) == 0
    assert count([], d, d) == 0


def test_dst_change_day_is_still_1440() -> None:
    rule = ServerTimeRule(zone="Europe/Athens")
    d = date(2025, 3, 30)  # clocks go forward at 03:00
    assert count([row(d, "open", rule=rule)], d, d, rule=rule) == 1440


def test_period_not_started_is_zero_so_estimate_is_base() -> None:
    n = count([], date(2026, 1, 1), date(2026, 1, 31))
    assert n == 0
    assert estimate_mib(n, Timeframe.M1, MODEL) == 100


def test_days_add_up() -> None:
    rows = [row(date(2025, 1, 3), "open"), row(date(2025, 1, 4), "closed")]
    assert count(rows, date(2025, 1, 3), date(2025, 1, 5)) == 1440 + 0 + 1440


def test_estimate_m1_against_other_timeframes() -> None:
    assert estimate_mib(100_000, Timeframe.M1, MODEL) == 200
    assert estimate_mib(100_000, Timeframe.H1, MODEL) == 101  # 100 + 1 rounded up
    assert estimate_mib(100_000, Timeframe.D1, MODEL) == 101


def test_estimate_rounds_up_only_when_needed() -> None:
    assert estimate_mib(50_000, Timeframe.M1, MODEL) == 150
    assert estimate_mib(50_001, Timeframe.M1, MODEL) == 151


def test_warning_text_and_limit() -> None:
    text = memory_warning(200, 100_000, 199)
    assert text == (
        "warning: this run may need about 200 MiB for 100000 M1 bars; "
        "RUN_MEMORY_MIB on this target is 199 MiB, so it may run out of memory"
    )
    assert memory_warning(200, 100_000, 200) is None
    assert memory_warning(200, 100_000, 300) is None
