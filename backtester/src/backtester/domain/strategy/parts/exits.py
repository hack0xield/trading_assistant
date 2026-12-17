"""The exit parts: time stop, partial close, break-even and trailing stop (B1-shared-parts
AC-20–AC-28, D-3, plan 1.7).

They act only through the context's `close` and `set_stops`, so a backtest, a live and a signal
run take the same decisions on the same bars. State is kept per position, keyed by the position's
first fill and side, and reset when the position is gone; in `hedging` mode one state per open
position ID, each acting on its own position by name (B1-independent-positions AC-23)."""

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


def _fresh(pos: PositionInfo) -> _State:
    return _State((pos.opened, pos.side), -math.inf if pos.side == "long" else math.inf)


class Exits:
    """Call `on_step` first at every step; it returns True when it closed the whole position, in
    `hedging` mode every open position."""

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
        self._state: _State | None = None  # the netting position's
        self._states: dict[int, _State] = {}  # hedging: by position ID

    def on_step(self, ctx: Context) -> bool:
        """Acts in the order time stop, partial close, break-even, trailing stop; none after a
        close of the whole position, which returns True (AC-27). In `hedging` mode it acts so on
        each open position, oldest first."""
        if not self._on:
            return False
        if ctx.account_mode == "hedging":
            positions = ctx.positions
            ids = {p.id for p in positions}
            self._states = {k: s for k, s in self._states.items() if k in ids}
            if not positions:
                return False
            bars = ctx.bars(ctx.timeframes[0])
            closed = 0
            for pos in positions:
                state = self._states.get(pos.id)
                if state is None:
                    state = self._states[pos.id] = _fresh(pos)
                closed += self._one(ctx, pos, self._advance(pos, bars, state), bars, pos.id)
            return closed == len(positions)
        pos = ctx.position
        if pos is None:
            self._state = None
            return False
        if self._state is None or self._state.key != (pos.opened, pos.side):
            self._state = _fresh(pos)
        bars = ctx.bars(ctx.timeframes[0])
        return self._one(ctx, pos, self._advance(pos, bars, self._state), bars, None)

    def _one(
        self,
        ctx: Context,
        pos: PositionInfo,
        state: _State,
        bars: Sequence[Bar],
        position: int | None,
    ) -> bool:
        """The exits of one position, which `position` names in `hedging` mode (None in
        `netting`); True when they closed it whole."""
        close = bars[-1].close
        move = self._move(ctx, pos, state)
        p = self._p
        if p.max_bars and state.bars >= p.max_bars:
            ctx.close(position=position)
            ctx.signal("time stop", close)
            return True
        if p.partial_at_points and not state.partial_done and move >= p.partial_at_points:
            state.partial_done = True
            if self._partial(ctx, pos, close, position):
                return True
        if p.breakeven_at_points and not state.breakeven_done and move >= p.breakeven_at_points:
            sign = 1 if pos.side == "long" else -1
            level = self._round(
                ctx, pos.avg_price + sign * p.breakeven_offset_points * self._pt(ctx)
            )
            if self._act(ctx, position, "break-even", level, close, first=True):
                state.breakeven_done = True
        counted = math.isfinite(state.best)  # no best price before a bar is counted (AC-20)
        if (
            p.trail_points
            and counted
            and (not p.trail_start_points or move >= p.trail_start_points)
        ):
            sign = 1 if pos.side == "long" else -1
            level = self._round(ctx, state.best - sign * p.trail_points * self._pt(ctx))
            first = not state.trail_signalled
            if self._act(ctx, position, "trailing stop", level, close, first=first):
                state.trail_signalled = True
        return False

    @staticmethod
    def _advance(pos: PositionInfo, bars: Sequence[Bar], state: _State) -> _State:
        """Folds the bars closed since the last step that open at or after the position's first
        fill into `state`'s best price and bar count (AC-20)."""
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

    def _partial(self, ctx: Context, pos: PositionInfo, close: float, position: int | None) -> bool:
        """The partial close (AC-22, AC-23); True when it closed the whole position."""
        rules = ctx.volume_rules
        want = pos.volume * self._p.partial_percent / 100
        part = round(math.floor(want / rules.volume_step + 1e-9) * rules.volume_step, VOLUME_DIGITS)
        if part < rules.volume_min:
            return False
        if round(pos.volume - part, VOLUME_DIGITS) < rules.volume_min:
            ctx.close(position=position)
            ctx.signal("partial close", close)
            return True
        ctx.close(part, position=position)
        ctx.signal("partial close", close)
        return False

    @staticmethod
    def _act(
        ctx: Context, position: int | None, name: str, level: float, close: float, *, first: bool
    ) -> bool:
        """Sets the stop loss of the position (`position` in `hedging` mode) to `level` unless it
        is not tighter than the current one or at or beyond the step's close (AC-26); the signal
        only when `first` (AC-24, AC-25). True when it acted."""
        if position is None:
            pos = ctx.position
        else:  # read again: a break-even earlier in the step may have moved its stop
            [pos] = [p for p in ctx.positions if p.id == position]
        assert pos is not None
        long = pos.side == "long"
        if pos.sl is not None and (level <= pos.sl if long else level >= pos.sl):
            return False
        if level >= close if long else level <= close:
            return False
        ctx.set_stops(level, pos.tp, position=position)
        if first:
            ctx.signal(name, level)
        return True
