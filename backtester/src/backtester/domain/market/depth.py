"""How far back history goes and where it has holes (B0-data-sources AC-3)."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta

GAP_THRESHOLD = timedelta(hours=3)  # AC-3 [P]


@dataclass(frozen=True)
class SeriesDepth:
    """One symbol and timeframe: its oldest and newest bar opens, bar count and gaps."""

    oldest: datetime
    newest: datetime
    count: int
    gaps: int
    longest_gap: timedelta | None


def measure(times: dict[str, list[datetime]], bar: timedelta) -> dict[str, SeriesDepth | None]:
    """Per symbol, its depth, or None when it has no bars (plan 1.5).

    A break is the time between two consecutive opens minus the bar length. It is a gap when
    it is longer than `GAP_THRESHOLD` and another symbol has a bar strictly inside it;
    otherwise all symbols are closed then, and it is a closure.
    """
    ordered = {s: sorted(ts) for s, ts in times.items()}
    result: dict[str, SeriesDepth | None] = {}
    for symbol, own in ordered.items():
        if not own:
            result[symbol] = None
            continue
        others = [ts for s, ts in ordered.items() if s != symbol and ts]
        gaps, longest = 0, None
        for prev, nxt in zip(own, own[1:], strict=False):
            gap = nxt - prev - bar
            if gap <= GAP_THRESHOLD or not _any_inside(others, prev, nxt):
                continue
            gaps += 1
            longest = gap if longest is None else max(longest, gap)
        result[symbol] = SeriesDepth(own[0], own[-1], len(own), gaps, longest)
    return result


def _any_inside(series: list[list[datetime]], start: datetime, end: datetime) -> bool:
    """Whether any series has a time strictly between `start` and `end`."""
    for ts in series:
        i = bisect_right(ts, start)
        if i < len(ts) and ts[i] < end:
            return True
    return False
