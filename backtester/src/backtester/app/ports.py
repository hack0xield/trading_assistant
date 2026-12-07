"""What the `run_backtest` use case needs from outside (B1-walking-skeleton plan 2.4).

Each port has a real adapter and an in-memory fake in `tests/fakes.py`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from backtester.domain.execution.simulated import Trade
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.base import Recorded


class Terminal(Protocol):
    """The MT5 terminal, through the bridge, with the account's broker profile."""

    def account(self) -> tuple[int, str]:
        """The login and server the terminal is logged in to."""
        ...

    def instrument(self, symbol: str) -> Instrument: ...

    def bars(self, symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Bar]:
        """Bars with open times from `start` to `end` (UTC), both included, oldest first."""
        ...


class PriceCache(Protocol):
    """Bars of one ended cache period, stored whole or not at all (AC-17, AC-21, D-7)."""

    def read(self, profile_id: str, symbol: str, tf: Timeframe, period: str) -> list[Bar] | None:
        """The stored bars, or None when the period is not stored."""
        ...

    def write(
        self, profile_id: str, symbol: str, tf: Timeframe, period: str, bars: list[Bar]
    ) -> None: ...


class Catalog(Protocol):
    """MT5 accounts with their broker profiles, and instrument data (D-3, D-4)."""

    def account_profile(self, login: int, server: str) -> str | None: ...

    def add_account(self, login: int, server: str, profile_id: str, added_utc: datetime) -> None:
        """Stores the account; a second insert keeps the first row (6.6)."""
        ...

    def instrument(self, profile_id: str, symbol: str) -> Instrument | None: ...

    def add_instrument(self, profile_id: str, instrument: Instrument, read_utc: datetime) -> None:
        """Stores the instrument; a second insert keeps the first row (6.6)."""
        ...


class RunStore(Protocol):
    """Finished runs, each written whole or not at all (AC-34, AC-38)."""

    def write(
        self,
        run_id: str,
        record: dict,
        metrics: dict,
        trades: list[Trade],
        bars: list[Bar],
        elements: list[Recorded],
    ) -> str:
        """Writes the run with the bars it ran on and its recorded values (B1-minimal-chart AC-1,
        AC-4) and returns its folder."""
        ...
