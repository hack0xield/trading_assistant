"""The `refdata` schedule (B1-reference-data AC-38, AC-39)."""

from datetime import UTC, datetime

import pytest

from backtester.app.snapshot_schedule import next_attempt, next_daily


def utc(d: int, h: int, m: int = 0, month: int = 12) -> datetime:
    return datetime(2026, month, d, h, m, tzinfo=UTC)


# AC-38


def test_at_start_without_a_success_today_it_snapshots_now() -> None:
    assert next_attempt(utc(8, 14), None, None) == utc(8, 14)
    assert next_attempt(utc(8, 14), utc(7, 0, 30), None) == utc(8, 14)
    assert next_attempt(utc(8, 0, 5), utc(7, 23, 59), None) == utc(8, 0, 5)


def test_after_a_success_today_the_next_is_00_30_tomorrow() -> None:
    assert next_attempt(utc(8, 14), utc(8, 0, 30), None) == utc(9, 0, 30)
    assert next_attempt(utc(8, 0, 30), utc(8, 0, 30), None) == utc(9, 0, 30)


def test_success_before_00_30_still_waits_for_today_00_30() -> None:
    assert next_attempt(utc(8, 0, 10), utc(8, 0, 10), None) == utc(8, 0, 30)


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        (utc(8, 0, 29), utc(8, 0, 30)),
        (utc(8, 0, 30), utc(9, 0, 30)),
        (utc(31, 23), utc(1, 0, 30, 1)),
    ],
)
def test_next_daily(after: datetime, expected: datetime) -> None:
    if expected.month == 1:
        expected = expected.replace(year=2027)
    assert next_daily(after) == expected


# AC-39


def test_a_failure_retries_every_15_minutes() -> None:
    assert next_attempt(utc(8, 0, 30), None, utc(8, 0, 30)) == utc(8, 0, 45)
    assert next_attempt(utc(8, 0, 45), utc(7, 0, 30), utc(8, 0, 45)) == utc(8, 1)


def test_retries_stop_at_the_end_of_the_utc_day() -> None:
    assert next_attempt(utc(8, 23, 50), None, utc(8, 23, 50)) == utc(9, 0, 30)


def test_a_failure_on_another_day_does_not_delay() -> None:
    assert next_attempt(utc(9, 0, 30), utc(7, 0, 30), utc(8, 23, 50)) == utc(9, 0, 30)
