"""The entry filters: the session and the volatility (B1-shared-parts AC-8–AC-11, D-4, plan 1.5).

A filter refuses only a new entry, never an exit; it records the signal `entry blocked` only when
a type asks to enter and it refuses, so a quiet market writes nothing (6.16)."""

from __future__ import annotations

from datetime import datetime, time
from typing import Protocol
from zoneinfo import ZoneInfo

from backtester.domain.indicators.atr import Atr
from backtester.domain.strategy.base import Context

# session -> (zone, start, end): start included, end excluded, in the zone's own local time.
WINDOWS: dict[str, list[tuple[str, time, time]]] = {
    "asia": [("Asia/Tokyo", time(9), time(18))],
    "london": [("Europe/London", time(8), time(17))],
    "new_york": [("America/New_York", time(8), time(17))],
    "london_new_york": [
        ("Europe/London", time(8), time(17)),
        ("America/New_York", time(8), time(17)),
    ],
}
BLOCKED = "entry blocked"
ATR_DIGITS = 1  # points are compared rounded to 1 decimal (plan 1.4)


class FilterParams(Protocol):
    session: str
    atr_bars: int
    min_atr_points: int
    max_atr_points: int


def in_session(session: str, now: datetime) -> bool:
    """Whether the UTC time `now` falls in `session`; `all` always does."""
    windows = WINDOWS.get(session)
    if windows is None:
        return True
    for zone, start, end in windows:
        local = now.astimezone(ZoneInfo(zone)).time()
        if not start <= local < end:
            return False
    return True


class EntryFilters:
    """Asks `allows` before an entry; `on_step` first at every step, so the ATR sees each bar."""

    def __init__(self, params: FilterParams) -> None:
        self._session = params.session
        self._min = params.min_atr_points
        self._max = params.max_atr_points
        self._volatility = self._min > 0 or self._max > 0
        self._atr = Atr(params.atr_bars)
        self._last_bar: datetime | None = None

    def on_step(self, ctx: Context) -> None:
        """Feeds the ATR the newest bar of the lowest timeframe, once, and only when it is on."""
        if not self._volatility:
            return
        bars = ctx.bars(ctx.timeframes[0])
        if not len(bars):
            return
        bar = bars[-1]
        if bar.time_utc == self._last_bar:
            return
        self._last_bar = bar.time_utc
        self._atr.update(bar.high, bar.low, bar.close)

    def allows(self, ctx: Context, price: float) -> bool:
        """Whether a new position may open now; else records `entry blocked` at `price`, with the
        text `session` or `volatility`, session first (plan 1.5)."""
        if self._session != "all" and not in_session(self._session, ctx.time):  # type: ignore[arg-type]
            ctx.signal(BLOCKED, price, "session")
            return False
        if self._volatility and not self._volatility_ok(ctx):
            ctx.signal(BLOCKED, price, "volatility")
            return False
        return True

    def _volatility_ok(self, ctx: Context) -> bool:
        atr = self._atr.value
        if atr is None:
            return False
        points = round(atr / ctx.instrument.point, ATR_DIGITS)
        if self._min > 0 and points < self._min:
            return False
        return not (self._max > 0 and points > self._max)
