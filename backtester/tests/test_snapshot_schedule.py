"""The `refdata` schedule (B1-reference-data AC-38, AC-39; B1-market-data AC-45, AC-46)."""

from datetime import UTC, date, datetime

import pytest

from backtester.app.snapshot_schedule import calendar_due, next_attempt, next_daily, next_rebuild
from backtester.domain.market.broker import ServerTimeRule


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


# B1-market-data AC-45, AC-46, plan 1.10

ATHENS = ServerTimeRule(zone="Europe/Athens")
NEW_YORK = ServerTimeRule(zone="America/New_York")


@pytest.mark.parametrize(
    ("last_day", "due"),
    [
        (None, True),  # no version yet
        (date(2026, 10, 31), True),  # November not covered
        (date(2026, 11, 29), True),
        (date(2026, 11, 30), False),  # covers the last ended month
    ],
)
def test_the_calendar_is_due_until_it_covers_the_last_ended_month(
    last_day: date | None, due: bool
) -> None:
    assert calendar_due(last_day, ATHENS, utc(8, 14)) is due


def test_the_month_counts_as_ended_one_minute_after_its_end() -> None:
    # 2026-12 ends with its last M1 bar complete at 2027-01-01 00:01.
    assert calendar_due(date(2026, 11, 30), ATHENS, datetime(2027, 1, 1, 0, 0, tzinfo=UTC)) is False
    assert calendar_due(date(2026, 11, 30), ATHENS, datetime(2027, 1, 1, 0, 1, tzinfo=UTC)) is True


def test_a_server_behind_utc_is_not_due_every_day() -> None:
    # Spec 6.19: 2026-12-01 00:00 UTC is 2026-11-30 19:00 in New York, so the last broker day
    # that ends by then is 2026-11-29, the last day infer-calendar writes.
    for day in range(1, 31):
        assert calendar_due(date(2026, 11, 29), NEW_YORK, utc(day, 12)) is False
    assert calendar_due(date(2026, 11, 28), NEW_YORK, utc(8, 12)) is True


@pytest.mark.parametrize(
    ("failure", "retry"),
    [
        (utc(8, 14), utc(8, 14, 15)),
        (utc(8, 23, 44), utc(8, 23, 59)),
        (utc(8, 23, 45), None),  # the UTC day has ended
        (utc(8, 23, 59), None),
    ],
)
def test_a_failed_rebuild_is_retried_in_15_min_that_day(
    failure: datetime, retry: datetime | None
) -> None:
    assert next_rebuild(failure) == retry
