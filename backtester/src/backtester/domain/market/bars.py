"""Bars of a timeframe built from M1 bars in broker server time (B1-market-data AC-2–AC-4, D-2).

A period runs from server 00:00 in steps of the timeframe; its open time is the period's start
in UTC, so D1 and H4 follow the broker zone's DST. M1 bars are added oldest first, one cache
month at a time, so a period may span two calls.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.timeframe import Timeframe


def period_start(tf: Timeframe, server: datetime) -> datetime:
    """The server time `server` floored to `tf`, counted from server 00:00."""
    day = server.replace(hour=0, minute=0, second=0, microsecond=0)
    if tf is Timeframe.D1:
        return day
    step = int(tf.bar.total_seconds() // 60)
    minutes = server.hour * 60 + server.minute
    return day.replace(hour=minutes // step * step // 60, minute=minutes // step * step % 60)


class BarBuilder:
    """Bars of `tf` from M1 bars (AC-2). A period with no M1 bar gives no bar (AC-3)."""

    def __init__(self, tf: Timeframe, rule: ServerTimeRule) -> None:
        self.tf = tf
        self.rule = rule
        self._done: list[Bar] = []
        self._key: datetime | None = None  # server start of the open period
        self._open: Bar | None = None

    def add(self, m1: Iterable[Bar]) -> None:
        """M1 bars, oldest first across calls."""
        if self.tf is Timeframe.M1:
            self._done.extend(m1)
            return
        for b in m1:
            key = period_start(self.tf, self.rule.to_server(b.time_utc))
            cur = self._open
            if cur is not None and key == self._key:
                self._open = Bar(
                    cur.time_utc,
                    cur.open,
                    max(cur.high, b.high),
                    min(cur.low, b.low),
                    b.close,
                    cur.tick_volume + b.tick_volume,
                    min(cur.spread, b.spread),
                )
                continue
            if cur is not None:
                self._done.append(cur)
            self._key = key
            self._open = Bar(
                self.rule.to_utc(key), b.open, b.high, b.low, b.close, b.tick_volume, b.spread
            )

    def bars(self) -> list[Bar]:
        """The bars built so far, oldest first, the open period included."""
        return self._done + ([self._open] if self._open is not None else [])
