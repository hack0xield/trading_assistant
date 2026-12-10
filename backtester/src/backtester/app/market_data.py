"""M1 months from the price cache or the terminal, with their versions (B1-walking-skeleton
AC-17–AC-21, D-7; B1-reference-data D-12; B1-market-data AC-9, AC-16, AC-17, AC-49, D-4)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from backtester.app.ports import PriceCache, Terminal
from backtester.domain.market.broker import Bar, bars_sha256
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


@dataclass(frozen=True)
class MonthRead:
    """The M1 bars of one month as a run read them: a stored version, or bars fetched and not
    stored (the current month, or an ended month the bridge returned empty), with `version`
    None (AC-17, AC-49)."""

    month: str
    version: int | None
    bars: list[Bar]
    stored: bool

    def entry(self) -> dict:
        """The month's `data_snapshot` entry (plan 1.8)."""
        return {
            "month": self.month,
            "version": self.version,
            "sha256": bars_sha256(self.bars),
            "stored": self.stored,
        }


def ended_month(
    profile_id: str,
    symbol: str,
    month: str,
    cache: PriceCache,
    terminal: Callable[[], Terminal],
    progress: Callable[[str], None],
    pin: tuple[int, str] | None = None,
) -> MonthRead:
    """An ended month's M1 bars: the pinned version when it is stored with the pinned hash
    (B1-run-store AC-19, AC-24), else its latest version (AC-16), or fetched and stored as v1
    unless empty (AC-9). `terminal` is called only when the month has no version."""
    if pin is not None:
        number, digest = pin
        stored = cache.version(profile_id, symbol, month, number)
        if stored is None:
            progress(f"warning: {symbol} {month} v{number} missing")
        elif bars_sha256(stored.bars) != digest:
            progress(f"warning: {symbol} {month} v{number} changed")
        else:
            return MonthRead(month, number, stored.bars, True)
    found = cache.latest(profile_id, symbol, month)
    if found is not None:
        return MonthRead(month, found.version, found.bars, True)
    fetched = fetch_period(symbol, Timeframe.M1, month, terminal(), progress)
    if not fetched:
        return MonthRead(month, None, [], False)
    return MonthRead(month, cache.add(profile_id, symbol, month, fetched), fetched, True)


def current_month(
    symbol: str, month: str, terminal: Terminal, progress: Callable[[str], None]
) -> MonthRead:
    """A month that has not ended: fetched on every read, never stored (B1-walking-skeleton D-7)."""
    return MonthRead(
        month, None, fetch_period(symbol, Timeframe.M1, month, terminal, progress), False
    )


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
