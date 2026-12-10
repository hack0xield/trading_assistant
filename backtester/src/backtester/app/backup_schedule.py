"""When the daily backup runs (B1-run-store AC-41, D-10). The caller passes the time in."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

KYIV = ZoneInfo("Europe/Kyiv")
BACKUP_AT = time(3, 0)  # AC-41


def next_backup(after: datetime) -> datetime:
    """The first 03:00 Kyiv time strictly after `after`, in UTC. The day is a calendar day in
    Kyiv: the spring 03:00 does not exist and counts as the offset before the change (01:00 UTC),
    the autumn 03:00 happens twice and counts as the first (00:00 UTC)."""
    if after.tzinfo is None:
        raise ValueError("`after` needs a time zone")
    day = after.astimezone(KYIV).date()
    for _ in range(3):
        at = datetime.combine(day, BACKUP_AT, tzinfo=KYIV).astimezone(UTC)
        if at > after:
            return at
        day += timedelta(days=1)
    raise AssertionError("unreachable")
