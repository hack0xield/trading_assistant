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


def _m1_only(tf: Timeframe) -> None:
    """Only M1 is cached; every other timeframe is built from it (B1-market-data D-3)."""
    if tf is not Timeframe.M1:
        raise ValueError(f"only M1 is cached, not {tf}")


def cache_period(tf: Timeframe, t: datetime) -> str:
    """The M1 cache month holding the UTC time `t` (B1-walking-skeleton AC-17)."""
    _m1_only(tf)
    u = t.astimezone(UTC)
    return f"{u.year:04d}-{u.month:02d}"


def period_bounds(tf: Timeframe, key: str) -> tuple[datetime, datetime]:
    """The UTC range `[start, end)` of an M1 cache month."""
    _m1_only(tf)
    try:
        if len(key) != 7:
            raise ValueError
        year, month = (int(part) for part in key.split("-"))
        start = datetime(year, month, 1, tzinfo=UTC)
        end = datetime(year + month // 12, month % 12 + 1, 1, tzinfo=UTC)
    except ValueError:
        raise ValueError(f"not a {tf} cache period: {key!r}") from None
    return start, end


def touched_periods(tf: Timeframe, start: datetime, end: datetime) -> list[str]:
    """The cache months that overlap the UTC range `[start, end)`, oldest first."""
    keys: list[str] = []
    t = start
    while t < end:
        key = cache_period(tf, t)
        keys.append(key)
        t = period_bounds(tf, key)[1]
    return keys
