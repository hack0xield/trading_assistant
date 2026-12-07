"""Cache periods, run ranges in broker days, and the bar hash (B1-walking-skeleton AC-17, AC-42)."""

import hashlib
import struct
from datetime import UTC, date, datetime, timedelta

import pytest

from backtester.domain.market.broker import Bar, ServerTimeRule, bars_sha256, run_range
from backtester.domain.market.timeframe import (
    Timeframe,
    cache_period,
    period_bounds,
    touched_periods,
)

ATHENS = ServerTimeRule(zone="Europe/Athens")


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


# AC-17: a calendar month in UTC for M1, a calendar year for other timeframes


@pytest.mark.parametrize("tf", [tf for tf in Timeframe if tf is not Timeframe.M1])
def test_year_periods(tf: Timeframe) -> None:
    assert cache_period(tf, utc(2024, 12, 31, 22)) == "2024"
    assert period_bounds(tf, "2025") == (utc(2025, 1, 1), utc(2026, 1, 1))


def test_month_periods_for_m1() -> None:
    m1 = Timeframe.M1
    assert cache_period(m1, utc(2025, 2, 28, 23, 59)) == "2025-02"
    assert period_bounds(m1, "2025-02") == (utc(2025, 2, 1), utc(2025, 3, 1))
    assert period_bounds(m1, "2025-12") == (utc(2025, 12, 1), utc(2026, 1, 1))


def test_period_of_a_time_in_another_zone_is_its_utc_period() -> None:
    kyiv_new_year = datetime(2025, 1, 1, 1, tzinfo=ATHENS._tz)  # 2024-12-31 23:00 UTC
    assert cache_period(Timeframe.H1, kyiv_new_year) == "2024"


@pytest.mark.parametrize(
    ("tf", "key"),
    [
        (Timeframe.H1, "25"),
        (Timeframe.H1, "2025-01"),
        (Timeframe.M1, "2025"),
        (Timeframe.M1, "2025-13"),
        (Timeframe.M1, "2025-1"),
    ],
)
def test_bad_period_keys(tf: Timeframe, key: str) -> None:
    with pytest.raises(ValueError):
        period_bounds(tf, key)


def test_touched_periods() -> None:
    h1, m1 = Timeframe.H1, Timeframe.M1
    assert touched_periods(h1, utc(2024, 12, 31, 22), utc(2025, 12, 31, 22)) == ["2024", "2025"]
    assert touched_periods(h1, utc(2025, 3, 1), utc(2026, 1, 1)) == ["2025"]
    assert touched_periods(h1, utc(2025, 3, 1), utc(2026, 1, 1, 0, 1)) == ["2025", "2026"]
    assert touched_periods(m1, utc(2025, 1, 31, 23), utc(2025, 3, 1)) == ["2025-01", "2025-02"]
    assert touched_periods(h1, utc(2025, 3, 1), utc(2025, 3, 1)) == []


# AC-42, D-2


def test_run_range_is_broker_days_in_utc() -> None:
    # 2025-01-01 00:00 server (EET, +2) .. 2026-01-01 00:00 server.
    assert run_range(ATHENS, date(2025, 1, 1), date(2025, 12, 31)) == (
        utc(2024, 12, 31, 22),
        utc(2025, 12, 31, 22),
    )


def test_run_range_across_a_dst_change() -> None:
    # 6.5: EU summer time starts 2025-03-30; that broker day has 23 hours.
    start, end = run_range(ATHENS, date(2025, 3, 30), date(2025, 3, 30))
    assert (start, end) == (utc(2025, 3, 29, 22), utc(2025, 3, 30, 21))
    assert end - start == timedelta(hours=23)


def test_run_range_with_a_shifted_server() -> None:
    ny7 = ServerTimeRule(zone="America/New_York", shift_hours=7)
    # 2025-07-01 00:00 server = 2025-06-30 17:00 EDT = 21:00 UTC.
    assert run_range(ny7, date(2025, 7, 1), date(2025, 7, 1))[0] == utc(2025, 6, 30, 21)


# AC-35


def test_bars_sha256() -> None:
    bar = Bar(utc(2025, 1, 2), 1.1, 1.2, 1.0, 1.15, 7, 3)
    packed = struct.pack("<qddddqq", 1735776000000, 1.1, 1.2, 1.0, 1.15, 7, 3)
    assert bars_sha256([bar]) == hashlib.sha256(packed).hexdigest()
    assert bars_sha256([]) == hashlib.sha256(b"").hexdigest()
    other = Bar(utc(2025, 1, 2), 1.1, 1.2, 1.0, 1.15, 7, 4)
    assert bars_sha256([bar]) != bars_sha256([other])
