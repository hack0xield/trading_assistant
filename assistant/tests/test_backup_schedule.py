"""`next_backup`: the first 03:30 Kyiv time after a moment (A0-skeleton AC-33, D-4)."""

from datetime import UTC, datetime

import pytest

from assistant.app.backup_schedule import next_backup


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


@pytest.mark.parametrize(
    ("after", "due"),
    [
        (utc(2026, 1, 10, 12), utc(2026, 1, 11, 1, 30)),  # winter
        (utc(2026, 7, 10, 12), utc(2026, 7, 11, 0, 30)),  # summer
        (utc(2026, 1, 11, 1, 30), utc(2026, 1, 12, 1, 30)),  # strictly after
        (utc(2026, 1, 11, 1, 29, 59), utc(2026, 1, 11, 1, 30)),
        # 2026-03-29, 03:00 -> 04:00: the missing 03:30 counts as the offset before the change.
        (utc(2026, 3, 28, 12), utc(2026, 3, 29, 1, 30)),
        (utc(2026, 3, 29, 1, 30), utc(2026, 3, 30, 0, 30)),
        # 2026-10-25, 04:00 -> 03:00: the first of the two 03:30.
        (utc(2026, 10, 24, 12), utc(2026, 10, 25, 0, 30)),
        (utc(2026, 10, 25, 0, 30), utc(2026, 10, 26, 1, 30)),
    ],
)
def test_next_backup(after: datetime, due: datetime) -> None:
    assert next_backup(after) == due


def test_naive_time_is_refused() -> None:
    with pytest.raises(ValueError):
        next_backup(datetime(2026, 1, 1))
