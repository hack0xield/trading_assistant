"""Steps of a run: one per distinct close time of its bars (B1-strategy-sdk AC-15, AC-17, D-3).

Every bar closing at a step's time comes in that step, lowest timeframe first. A bar that closes
after the run's creation time is still forming and is dropped.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.timeframe import Timeframe


@dataclass(frozen=True)
class Step:
    """One close time (UTC) and the bars closing then, lowest timeframe first."""

    time: datetime
    closed: tuple[ClosedBar, ...]


def lowest_first(tfs: Sequence[Timeframe] | set[Timeframe]) -> list[Timeframe]:
    return sorted(tfs, key=lambda tf: tf.bar)


def steps(
    bars: Mapping[Timeframe, Sequence[ClosedBar]], now: datetime
) -> tuple[dict[Timeframe, list[ClosedBar]], list[Step]]:
    """The bars closed by `now`, per timeframe lowest first, and the run's steps in time order."""
    kept = {tf: [c for c in bars[tf] if c.close_utc <= now] for tf in lowest_first(list(bars))}
    by_time: dict[datetime, list[ClosedBar]] = {}
    for closed in kept.values():  # lowest timeframe first, so each step keeps that order
        for c in closed:
            by_time.setdefault(c.close_utc, []).append(c)
    return kept, [Step(t, tuple(by_time[t])) for t in sorted(by_time)]
