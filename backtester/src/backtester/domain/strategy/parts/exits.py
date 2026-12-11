"""The exit parts: time stop, partial close, break-even and trailing stop (B1-shared-parts
AC-20–AC-28, D-3, plan 1.7).

They act only through the context's `close` and `set_stops`, so a backtest, a live and a signal
run take the same decisions on the same bars. State is kept per position, keyed by the position's
first fill and side, and reset when the position is gone."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from backtester.domain.execution.broker import PositionInfo
from backtester.domain.market.broker import Bar
from backtester.domain.strategy.base import Context

POINT_DIGITS = 1  # the favourable move is compared rounded to 1 decimal (plan 1.4)
VOLUME_DIGITS = 8


class ExitSettings(Protocol):
    trail_points: int
    trail_start_points: int
    breakeven_at_points: int
    breakeven_offset_points: int
    partial_at_points: int
    partial_percent: int
    max_bars: int


@dataclass
class _State:
    key: tuple[datetime, str]
    best: float
    bars: int = 0
    last: datetime | None = None  # open time of the newest bar counted
    partial_done: bool = False
    breakeven_done: bool = False
    trail_signalled: bool = False


class Exits:
    """Call `on_step` first at every step; it returns True when it closed the whole position."""

    def __init__(self, params: ExitSettings) -> None:
        self._p = params
        self._on = any(
            (
                params.trail_points,
                params.breakeven_at_points,
                params.partial_at_points,
                params.max_bars,
            )
        )
        self._state: _State | None = None

    def on_step(self, ctx: Context) -> bool:
        """Acts in the order time stop, partial close, break-even, trailing stop; none after a
        close of the whole position, which returns True (AC-27)."""
        if not self._on:
            return False
        pos = ctx.position
        if pos is None:
            self._state = None
            return False
        tf = ctx.timeframes[0]
        bars = ctx.bars(tf)
        state = self._advance(pos, bars)
        close = bars[-1].close
        move = self._move(ctx, pos, state)
        p = self._p
        if p.max_bars and state.bars >= p.max_bars:
            ctx.close()
            ctx.signal("time stop", close)
            return True
        if p.partial_at_points and not state.partial_done and move >= p.partial_at_points:
            state.partial_done = True
            if self._partial(ctx, pos, close):
                return True
        if p.breakeven_at_points and not state.breakeven_done and move >= p.breakeven_at_points:
            sign = 1 if pos.side == "long" else -1
            level = self._round(
                ctx, pos.avg_price + sign * p.breakeven_offset_points * self._pt(ctx)
            )
            if self._act(ctx, "break-even", level, close, first=True):
                state.breakeven_done = True
        counted = math.isfinite(state.best)  # no best price before a bar is counted (AC-20)
        if (
            p.trail_points
            and counted
            and (not p.trail_start_points or move >= p.trail_start_points)
        ):
            sign = 1 if pos.side == "long" else -1
            level = self._round(ctx, state.best - sign * p.trail_points * self._pt(ctx))
            if self._act(ctx, "trailing stop", level, close, first=not state.trail_signalled):
                state.trail_signalled = True
        return False

    def _advance(self, pos: PositionInfo, bars: Sequence[Bar]) -> _State:
        """Folds the bars closed since the last step that open at or after the position's first
        fill into the best price and the bar count (AC-20)."""
        key = (pos.opened, pos.side)
        state = self._state
        if state is None or state.key != key:
            state = self._state = _State(key, -math.inf if pos.side == "long" else math.inf)
        fresh: list[Bar] = []
        for i in range(len(bars) - 1, -1, -1):
            bar = bars[i]
            if bar.time_utc < pos.opened or (state.last is not None and bar.time_utc <= state.last):
                break
            fresh.append(bar)
        for bar in reversed(fresh):
            state.bars += 1
            state.last = bar.time_utc
            if pos.side == "long":
                state.best = max(state.best, bar.high)
            else:
                state.best = min(state.best, bar.low)
        return state

    @staticmethod
    def _pt(ctx: Context) -> float:
        return ctx.instrument.point

    @staticmethod
    def _round(ctx: Context, price: float) -> float:
        return round(price, ctx.instrument.digits)

    def _move(self, ctx: Context, pos: PositionInfo, state: _State) -> float:
        """The favourable move in points from the average entry to the best price; below 0 until
        a bar is counted."""
        if not math.isfinite(state.best):
            return -math.inf
        gap = state.best - pos.avg_price if pos.side == "long" else pos.avg_price - state.best
        return round(gap / self._pt(ctx), POINT_DIGITS)

    def _partial(self, ctx: Context, pos: PositionInfo, close: float) -> bool:
        """The partial close (AC-22, AC-23); True when it closed the whole position."""
        rules = ctx.volume_rules
        want = pos.volume * self._p.partial_percent / 100
        part = round(math.floor(want / rules.volume_step + 1e-9) * rules.volume_step, VOLUME_DIGITS)
        if part < rules.volume_min:
            return False
        if round(pos.volume - part, VOLUME_DIGITS) < rules.volume_min:
            ctx.close()
            ctx.signal("partial close", close)
            return True
        ctx.close(part)
        ctx.signal("partial close", close)
        return False

    @staticmethod
    def _act(ctx: Context, name: str, level: float, close: float, *, first: bool) -> bool:
        """Sets the stop loss to `level` unless it is not tighter than the current one or at or
        beyond the step's close (AC-26); the signal only when `first` (AC-24, AC-25). True when
        it acted."""
        pos = ctx.position
        assert pos is not None
        long = pos.side == "long"
        if pos.sl is not None and (level <= pos.sl if long else level >= pos.sl):
            return False
        if level >= close if long else level <= close:
            return False
        ctx.set_stops(level, pos.tp)
        if first:
            ctx.signal(name, level)
        return True
