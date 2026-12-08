"""`trading_calendar` from cached M1 bars (B1-reference-data AC-41–AC-43, AC-53, D-8, D-12).

Per profile symbol: find the first M1 cache period, then read the periods oldest first, one at a
time, through the price cache, so only missing ended periods reach the terminal (ARCH-3.6) and
memory holds one period (spec 7.3).
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import datetime

from backtester.app.datasets import ImportOutcome, import_rows, latest
from backtester.app.market_data import ended_period_bars, first_bars, is_ended
from backtester.app.ports import DatasetStore, PriceCache, Terminal
from backtester.domain.market.broker import BrokerProfile, bars_sha256
from backtester.domain.market.timeframe import Timeframe, cache_period, period_bounds
from backtester.domain.refdata.calendar import CalendarDays
from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.refdata.rows import Row, check_rows

M1 = Timeframe.M1
CALENDAR = "trading_calendar"
SOURCE = "price cache M1"


def previous_period(key: str) -> str:
    return cache_period(M1, period_bounds(M1, key)[0] - M1.bar)


def next_period(key: str) -> str:
    return cache_period(M1, period_bounds(M1, key)[1])


def last_ended_period(now: datetime) -> str:
    key = cache_period(M1, now)
    while not is_ended(M1, key, now):
        key = previous_period(key)
    return key


def _first_period(
    profile_id: str,
    symbol: str,
    newest: str,
    cache: PriceCache,
    terminal: Callable[[], Terminal],
    progress: Callable[[str], None],
    show_time: Callable[[datetime], str],
) -> str | None:
    """The oldest period with bars: periods from the newest back to the first without bars,
    whose oldest bar is then found by halving (AC-53). Its bars are cached, since a request for
    the whole period returns nothing. None when the newest period has no bars."""
    key = newest
    later: str | None = None
    while ended_period_bars(profile_id, symbol, M1, key, cache, terminal, progress):
        later, key = key, previous_period(key)
    start, end = period_bounds(M1, key)
    found = first_bars(terminal(), symbol, start, end)
    if not found:
        return later
    progress(f"first {symbol} M1 bar: {show_time(found[0].time_utc)}")
    cache.write(profile_id, symbol, M1, key, found)
    return key


def infer_calendar(
    profile: BrokerProfile,
    terminal: Callable[[], Terminal],
    cache: PriceCache,
    store: DatasetStore,
    d: DatasetDefinition,
    now: datetime,
    progress: Callable[[str], None],
    show_time: Callable[[datetime], str],
) -> ImportOutcome | None:
    """Stores the profile's calendar as the next version, unless it equals the latest (AC-11).
    `terminal` gives the account-checked terminal on first need. None when no symbol has bars."""
    newest = last_ended_period(now)
    end_utc = period_bounds(M1, newest)[1]
    previous = latest(store, d.name, profile.id)
    first_rows: dict[str, datetime] = {}
    if previous is not None:
        for r in store.rows(previous):
            t = r[d.time_column]
            symbol = str(r["symbol"])
            if symbol not in first_rows or t < first_rows[symbol]:  # type: ignore[operator]
                first_rows[symbol] = t  # type: ignore[assignment]
    rows: list[Row] = []
    digest = hashlib.sha256()
    for symbol in sorted(profile.symbols):
        if symbol in first_rows:  # AC-53: no period before the one holding its first row
            first: str | None = cache_period(M1, first_rows[symbol])
        else:
            first = _first_period(profile.id, symbol, newest, cache, terminal, progress, show_time)
        if first is None:
            continue
        days = CalendarDays(symbol, profile.server_time)
        key = first
        while True:
            bars = ended_period_bars(profile.id, symbol, M1, key, cache, terminal, progress)
            digest.update(f"{symbol} {key} {bars_sha256(bars)}\n".encode())
            days.add(b.time_utc for b in bars)
            if key == newest:
                break
            key = next_period(key)
        rows += days.rows(days.last_day(end_utc))
    if not rows:
        return None
    checked = check_rows(list(d.columns), rows, d, SOURCE)
    return import_rows(d, checked, SOURCE, digest.hexdigest(), profile.id, now, store)
