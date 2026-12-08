"""The MT5 terminal as `run_backtest` needs it (B1-walking-skeleton AC-13, AC-14, 6.11)."""

from __future__ import annotations

import math
from datetime import datetime

from backtester.adapters.mt5.client import Mt5, Mt5Error, clean
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe

SPEC_KEYS = (
    "digits",
    "contract_size",
    "currency_base",
    "currency_profit",
    "currency_margin",
    "calc_mode",
    "margin_initial",
    "margin_maintenance",
    "margin_hedged",
    "tick_size",
    "tick_value",
    "swap_mode",
    "swap_long",
    "swap_short",
    "swap_rollover3days",
    "volume_min",
    "volume_step",
)
TEXT_KEYS = ("currency_base", "currency_profit", "currency_margin")


class BadBar(Exception):
    """A bar from the bridge with a non-finite price (6.11). The caller formats the time."""

    def __init__(self, symbol: str, tf: Timeframe, time_utc: datetime) -> None:
        super().__init__(f"bad bar from MT5: {symbol} {tf} {time_utc.isoformat()}")
        self.symbol = symbol
        self.tf = tf
        self.time_utc = time_utc


class Mt5Terminal:
    """Satisfies `app.ports.Terminal` over `Mt5`, which already maps symbols and times."""

    def __init__(self, mt5: Mt5) -> None:
        self.mt5 = mt5

    def account(self) -> tuple[int, str]:
        account = self.mt5.account()
        return int(account["login"]), clean(str(account["server"]))

    def specs(self, symbols: list[str]) -> list[dict]:
        """The AC-32 properties of each plain symbol, in one `symbols` request; an unknown symbol
        or an answer missing a field raises before anything is returned (B1-reference-data
        AC-33, AC-51, AC-54)."""
        answer = self.mt5.symbols(symbols)
        out = []
        for info in answer:
            if not {"name", "known"} <= info.keys() or (
                info["known"] and not set(SPEC_KEYS) <= info.keys()
            ):  # a bridge older than the app (AC-54)
                raise Mt5Error("MT5 bridge sent an unexpected answer: symbols")
            if not info["known"]:
                raise Mt5Error(f"unknown symbol: {clean(str(info['name']))}")
            values = {k: info[k] for k in SPEC_KEYS}
            for k in TEXT_KEYS:
                values[k] = clean(str(values[k]))
            out.append({"symbol": info["symbol"], **values})
        return out

    def bars(self, symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Bar]:
        bars = self.mt5.bars(symbol, str(tf), start, end)
        for b in bars:
            if not all(math.isfinite(p) for p in (b.open, b.high, b.low, b.close)):
                raise BadBar(symbol, tf, b.time_utc)
        return bars
