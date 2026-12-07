"""The MT5 terminal as `run_backtest` needs it (B1-walking-skeleton AC-13, AC-14, 6.11)."""

from __future__ import annotations

import math
from datetime import datetime

from backtester.adapters.mt5.client import Mt5, Mt5Error, clean
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import Timeframe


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

    def instrument(self, symbol: str) -> Instrument:
        [info] = self.mt5.symbols([symbol])
        if not info["known"]:
            raise Mt5Error(f"unknown symbol: {clean(str(info['name']))}")
        return Instrument(
            symbol,
            int(info["digits"]),
            float(info["contract_size"]),
            clean(str(info["currency_profit"])),
        )

    def bars(self, symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Bar]:
        bars = self.mt5.bars(symbol, str(tf), start, end)
        for b in bars:
            if not all(math.isfinite(p) for p in (b.open, b.high, b.low, b.close)):
                raise BadBar(symbol, tf, b.time_utc)
        return bars
