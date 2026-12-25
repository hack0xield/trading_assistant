"""When the daily backup runs (A0-skeleton AC-33, D-4). The caller passes the time in."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

KYIV = ZoneInfo("Europe/Kyiv")
BACKUP_AT = time(3, 30)  # off `backtester`'s 03:00 run


def next_backup(after: datetime) -> datetime:
    """The first 03:30 Kyiv time strictly after `after`, in UTC. The day is a calendar day in
    Kyiv: the spring 03:30 does not exist and counts as the offset before the change (01:30 UTC),
    the autumn 03:30 happens twice and counts as the first (00:30 UTC)."""
    if after.tzinfo is None:
        raise ValueError("`after` needs a time zone")
    day = after.astimezone(KYIV).date()
    for _ in range(3):
        at = datetime.combine(day, BACKUP_AT, tzinfo=KYIV).astimezone(UTC)
        if at > after:
            return at
        day += timedelta(days=1)
    raise AssertionError("unreachable")
