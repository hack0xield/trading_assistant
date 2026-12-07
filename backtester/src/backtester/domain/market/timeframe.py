"""Bar timeframes a run can use (B1-walking-skeleton AC-2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum


class Timeframe(StrEnum):
    M1 = "M1"
    M5 = "M5"
    M15 = "M15"
    M30 = "M30"
    H1 = "H1"
    H4 = "H4"
    D1 = "D1"

    @property
    def bar(self) -> timedelta:
        """The length of one bar."""
        return _BAR[self]


_BAR = {
    Timeframe.M1: timedelta(minutes=1),
    Timeframe.M5: timedelta(minutes=5),
    Timeframe.M15: timedelta(minutes=15),
    Timeframe.M30: timedelta(minutes=30),
    Timeframe.H1: timedelta(hours=1),
    Timeframe.H4: timedelta(hours=4),
    Timeframe.D1: timedelta(days=1),
}


def cache_period(tf: Timeframe, t: datetime) -> str:
    """The cache period holding the UTC time `t`: a month for M1, a year otherwise (AC-17)."""
    u = t.astimezone(UTC)
    return f"{u.year:04d}-{u.month:02d}" if tf is Timeframe.M1 else f"{u.year:04d}"


def period_bounds(tf: Timeframe, key: str) -> tuple[datetime, datetime]:
    """The UTC range `[start, end)` of a cache period."""
    try:
        if tf is Timeframe.M1:
            year, month = (int(part) for part in key.split("-"))
            if len(key) != 7:
                raise ValueError
            start = datetime(year, month, 1, tzinfo=UTC)
            end = datetime(year + month // 12, month % 12 + 1, 1, tzinfo=UTC)
        else:
            if len(key) != 4:
                raise ValueError
            start = datetime(int(key), 1, 1, tzinfo=UTC)
            end = datetime(int(key) + 1, 1, 1, tzinfo=UTC)
    except ValueError:
        raise ValueError(f"not a {tf} cache period: {key!r}") from None
    return start, end


def touched_periods(tf: Timeframe, start: datetime, end: datetime) -> list[str]:
    """The cache periods that overlap the UTC range `[start, end)`, oldest first."""
    keys: list[str] = []
    t = start
    while t < end:
        key = cache_period(tf, t)
        keys.append(key)
        t = period_bounds(tf, key)[1]
    return keys
