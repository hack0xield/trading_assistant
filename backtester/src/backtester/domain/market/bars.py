"""Bars of a timeframe built from M1 bars in broker server time (B1-market-data AC-2–AC-4, D-2).

A period runs from server 00:00 in steps of the timeframe; its open time is the period's start
in UTC, so D1 and H4 follow the broker zone's DST. M1 bars are added oldest first, one cache
month at a time, so a period may span two calls.

A bar's close time is the start of its next period in server time, in UTC (B1-strategy-sdk
AC-15, D-13; plan 1.4): the period's end wall time, its first occurrence unless that is not after
the period's last M1 bar, then its second. A period cut short by a DST fall-back (the clock goes
back before its end) closes when the next period starts, at that period's first M1 bar.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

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


@dataclass(frozen=True)
class ClosedBar:
    """A built bar of `tf` and its close time (UTC)."""

    tf: Timeframe
    bar: Bar
    close_utc: datetime


def period_end(tf: Timeframe, key: datetime) -> datetime:
    """The server wall time at which the period starting at `key` ends."""
    return key + (timedelta(days=1) if tf is Timeframe.D1 else tf.bar)


def _second_occurrence(rule: ServerTimeRule, server: datetime) -> datetime:
    wall = server - timedelta(hours=rule.shift_hours)
    return wall.replace(tzinfo=ZoneInfo(rule.zone), fold=1).astimezone(UTC)


def period_close(rule: ServerTimeRule, tf: Timeframe, key: datetime, last_m1: datetime) -> datetime:
    """The close (UTC) of the period starting at server time `key` whose last M1 bar opens at
    `last_m1` (plan 1.4)."""
    end = period_end(tf, key)
    close = rule.to_utc(end)
    if close <= last_m1:
        close = _second_occurrence(rule, end)
    return close


class BarBuilder:
    """Bars of `tf` from M1 bars (AC-2). A period with no M1 bar gives no bar (AC-3)."""

    def __init__(self, tf: Timeframe, rule: ServerTimeRule) -> None:
        self.tf = tf
        self.rule = rule
        self._done: list[Bar] = []
        self._closes: list[datetime] = []  # close (UTC) of each done bar
        self._key: datetime | None = None  # server start of the open period
        self._open: Bar | None = None
        self._last: datetime | None = None  # open time of the open period's last M1 bar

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
                self._last = b.time_utc
                continue
            if cur is not None:
                assert self._key is not None and self._last is not None
                close = period_close(self.rule, self.tf, self._key, self._last)
                self._done.append(cur)
                # At a DST fall-back a sub-hour period repeats, and the rule's close of its first
                # occurrence lands after later bars; no bar closes after the next one opens.
                self._closes.append(min(close, b.time_utc))
            self._key = key
            self._last = b.time_utc
            self._open = Bar(
                self.rule.to_utc(key), b.open, b.high, b.low, b.close, b.tick_volume, b.spread
            )

    def bars(self) -> list[Bar]:
        """The bars built so far, oldest first, the open period included."""
        return self._done + ([self._open] if self._open is not None else [])

    def closed(self) -> list[ClosedBar]:
        """The bars of `bars()` with their close times, oldest first (B1-strategy-sdk AC-15)."""
        if self.tf is Timeframe.M1:
            return [ClosedBar(self.tf, b, b.time_utc + self.tf.bar) for b in self._done]
        out = [ClosedBar(self.tf, b, c) for b, c in zip(self._done, self._closes, strict=True)]
        if self._open is not None:
            assert self._key is not None and self._last is not None
            close = period_close(self.rule, self.tf, self._key, self._last)
            out.append(ClosedBar(self.tf, self._open, close))
        return out
