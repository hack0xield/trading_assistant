"""Steps of a live or signal run from M1 bars as they come (B3-live-runner AC-11, D-5;
`backtester/main-spec` 4.5.5).

A bar closes when MT5 shows an M1 bar at or after its close: `add` gives the steps closed by the
newest M1 bar's open time, the same steps, with the same bars, that `steps()` gives over the bars
built from all the M1 bars so far. Each timeframe keeps only the M1 bars of its open period, and
rebuilds that period with each `add`, so an `add` costs the size of a period, not of the history.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from backtester.domain.market.bars import BarBuilder, ClosedBar, period_start
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.steps import Step, lowest_first
from backtester.domain.market.timeframe import Timeframe


class LiveSteps:
    """The steps of timeframes `tfs` in broker server time `rule`, from M1 bars added oldest
    first."""

    def __init__(self, tfs: Sequence[Timeframe], rule: ServerTimeRule) -> None:
        self._rule = rule
        self._tfs = lowest_first(list(tfs))
        self._open: dict[Timeframe, list[Bar]] = {tf: [] for tf in self._tfs}
        self._newest: datetime | None = None  # open time of the newest M1 bar added

    def add(self, m1: list[Bar]) -> list[Step]:
        """The steps in (the previous newest M1 open time, the newest one], oldest first, each
        with its bars lowest timeframe first. Bars at or before the previous newest are skipped,
        so overlapping reads are safe."""
        if self._newest is not None:
            m1 = [b for b in m1 if b.time_utc > self._newest]
        if not m1:
            return []
        before, newest = self._newest, m1[-1].time_utc
        self._newest = newest
        by_time: dict[datetime, list[ClosedBar]] = {}
        for tf in self._tfs:  # lowest timeframe first, so each step keeps that order
            for c in self._closed(tf, m1, newest):
                if before is None or c.close_utc > before:
                    by_time.setdefault(c.close_utc, []).append(c)
        return [Step(t, tuple(by_time[t])) for t in sorted(by_time)]

    def _closed(self, tf: Timeframe, m1: list[Bar], newest: datetime) -> list[ClosedBar]:
        """The bars of `tf` closed by `newest`; keeps the M1 bars of the bar still open."""
        bars = self._open[tf] + m1
        builder = BarBuilder(tf, self._rule)
        builder.add(bars)
        closed = [c for c in builder.closed() if c.close_utc <= newest]
        if tf is Timeframe.M1:
            self._open[tf] = bars[len(closed) :]
            return closed
        # the open period: the trailing run of M1 bars in the newest bar's period, as the
        # builder groups them
        key = self._key(tf, bars[-1])
        start = len(bars) - 1
        while start > 0 and self._key(tf, bars[start - 1]) == key:
            start -= 1
        self._open[tf] = bars[start:]
        return closed

    def _key(self, tf: Timeframe, bar: Bar) -> datetime:
        return period_start(tf, self._rule.to_server(bar.time_utc))
