"""`next_backup`: the first 03:00 Kyiv time after a moment (B1-run-store AC-41)."""

from datetime import UTC, datetime, timedelta

import pytest

from backtester.app.backup_schedule import KYIV, next_backup


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def test_winter_03_00_kyiv_is_01_00_utc() -> None:
    assert next_backup(utc(2026, 1, 10, 12)) == utc(2026, 1, 11, 1)


def test_summer_03_00_kyiv_is_00_00_utc() -> None:
    assert next_backup(utc(2026, 7, 10, 12)) == utc(2026, 7, 11, 0)


def test_strictly_after() -> None:
    at = utc(2026, 1, 11, 1)
    assert next_backup(at) == utc(2026, 1, 12, 1)
    assert next_backup(at - timedelta(seconds=1)) == at


def test_spring_day_gives_01_00_utc() -> None:
    # 2026-03-29: Kyiv clocks go 03:00 -> 04:00; the missing 03:00 counts as 01:00 UTC.
    assert next_backup(utc(2026, 3, 28, 12)) == utc(2026, 3, 29, 1)
    assert next_backup(utc(2026, 3, 29, 1)) == utc(2026, 3, 30, 0)


def test_autumn_day_gives_the_first_03_00() -> None:
    # 2026-10-25: Kyiv clocks go 04:00 -> 03:00; the first 03:00 is 00:00 UTC.
    assert next_backup(utc(2026, 10, 24, 12)) == utc(2026, 10, 25, 0)
    assert next_backup(utc(2026, 10, 25, 0)) == utc(2026, 10, 26, 1)


@pytest.mark.parametrize("start", [utc(2026, 3, 20), utc(2026, 10, 20)])
def test_once_a_day_across_a_dst_change(start: datetime) -> None:
    times = []
    at = start
    for _ in range(20):
        at = next_backup(at)
        times.append(at)
    days = [t.astimezone(KYIV).date() for t in times]
    assert len(set(days)) == 20
    assert all(b > a for a, b in zip(times, times[1:], strict=False))


def test_naive_time_is_refused() -> None:
    with pytest.raises(ValueError):
        next_backup(datetime(2026, 1, 1))
