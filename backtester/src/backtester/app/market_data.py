"""Bars of one cache period, from the price cache or the terminal (B1-walking-skeleton AC-17–AC-21,
D-7; B1-reference-data D-12)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from backtester.app.ports import PriceCache, Terminal
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe, period_bounds

MINUTE = timedelta(minutes=1)


def is_ended(tf: Timeframe, key: str, now: datetime) -> bool:
    """A period is ended one bar after its end, so its last bar is final."""
    return now >= period_bounds(tf, key)[1] + tf.bar


def fetch_period(
    symbol: str, tf: Timeframe, key: str, terminal: Terminal, progress: Callable[[str], None]
) -> list[Bar]:
    """The period's bars from the terminal, only those inside it."""
    start, end = period_bounds(tf, key)
    fetched = [b for b in terminal.bars(symbol, tf, start, end) if start <= b.time_utc < end]
    progress(f"fetched {symbol} {tf} {key}: {len(fetched)} bars")
    return fetched


def ended_period_bars(
    profile_id: str,
    symbol: str,
    tf: Timeframe,
    key: str,
    cache: PriceCache,
    terminal: Callable[[], Terminal],
    progress: Callable[[str], None],
) -> list[Bar]:
    """An ended period's bars: cached, or fetched and then cached unless empty. `terminal` is
    called only on a cache miss, so a fully cached read needs no bridge."""
    cached = cache.read(profile_id, symbol, tf, key)
    if cached is not None:
        return cached
    fetched = fetch_period(symbol, tf, key, terminal(), progress)
    if fetched:
        cache.write(profile_id, symbol, tf, key, fetched)
    return fetched


def first_bars(terminal: Terminal, symbol: str, start: datetime, end: datetime) -> list[Bar]:
    """M1 bars from the symbol's oldest bar in `[start, end)` to `end`, for a range whose request
    returns nothing because it starts before the terminal's history (D-12).

    The start is halved between the last start that gave nothing and the last that gave bars,
    keeping the end, until they are a minute apart: about 16 requests for a month.
    """
    empty, full = start, end
    found: list[Bar] = []
    while full - empty > MINUTE:
        mid = empty + (full - empty) // 2 // MINUTE * MINUTE
        bars = [b for b in terminal.bars(symbol, Timeframe.M1, mid, end) if b.time_utc < end]
        if bars:
            full, found = mid, bars
        else:
            empty = mid
    return found
