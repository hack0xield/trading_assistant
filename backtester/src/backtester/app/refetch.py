"""`refetch`: re-download ended M1 months and store a new version of each that changed
(B1-market-data AC-10, AC-11, D-5).

One `bars` request per month, oldest first. A month is stored only when its bars' SHA-256 differs
from the latest version's; an empty answer stores nothing (AC-11). Versions already stored are
never changed (AC-14).
"""

from __future__ import annotations

from collections.abc import Callable

from backtester.app.market_data import fetch_period
from backtester.app.ports import PriceCache, Terminal
from backtester.domain.market.broker import bars_sha256
from backtester.domain.market.timeframe import Timeframe

M1 = Timeframe.M1


def refetch(
    profile_id: str,
    symbol: str,
    months: list[str],
    terminal: Callable[[], Terminal],
    cache: PriceCache,
    out: Callable[[str], None],
    progress: Callable[[str], None],
) -> None:
    """`months` are ended `YYYY-MM` months, oldest first. `out` gets one line per month."""
    for month in months:
        fetched = fetch_period(symbol, M1, month, terminal(), progress)
        latest = cache.latest(profile_id, symbol, month)
        if not fetched:
            kept = "nothing stored" if latest is None else f"kept v{latest.version}"
            out(f"empty answer for {symbol} M1 {month}; {kept}")
        elif latest is None:
            version = cache.add(profile_id, symbol, month, fetched)
            out(f"new {symbol} M1 {month}: v{version}, {len(fetched)} bars")
        elif bars_sha256(fetched) == bars_sha256(latest.bars):
            out(f"unchanged {symbol} M1 {month}: v{latest.version}")
        else:
            version = cache.add(profile_id, symbol, month, fetched)
            out(
                f"changed {symbol} M1 {month}: v{version}, {len(latest.bars)} → {len(fetched)} bars"
            )
