"""What the `run_backtest` use case needs from outside (B1-walking-skeleton plan 2.4).

Each port has a real adapter and an in-memory fake in `tests/fakes.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from backtester.domain.execution.simulated import Trade
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.refdata.rows import Row
from backtester.domain.strategy.base import Recorded


class Terminal(Protocol):
    """The MT5 terminal, through the bridge, with the account's broker profile."""

    def account(self) -> tuple[int, str]:
        """The login and server the terminal is logged in to."""
        ...

    def specs(self, symbols: list[str]) -> list[dict]:
        """Each symbol's `instrument_specs` values but `valid_from`, named after its columns,
        with `symbol`; an unknown symbol raises (B1-reference-data AC-33, AC-51)."""
        ...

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
    """MT5 accounts with their broker profiles (D-3)."""

    def account_profile(self, login: int, server: str) -> str | None: ...

    def add_account(self, login: int, server: str, profile_id: str, added_utc: datetime) -> None:
        """Stores the account; a second insert keeps the first row (6.6)."""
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


@dataclass(frozen=True)
class VersionInfo:
    """One stored dataset version and what is kept with it (B1-reference-data AC-13).

    `scope` is `global` or the broker profile ID; `definition` is the copy stored with the
    version, which reads it (AC-48). `number` is 0 until the store numbers it.
    """

    name: str
    scope: str
    number: int
    definition: DatasetDefinition
    source: str
    source_sha256: str
    rows_sha256: str
    rows: int
    first_utc: datetime
    last_utc: datetime
    imported_utc: datetime


class DatasetStore(Protocol):
    """Dataset versions, each stored whole and never changed (B1-reference-data D-3, AC-15)."""

    def versions(self, name: str, scope: str) -> list[VersionInfo]:
        """The stored versions of `name` in `scope`, newest first."""
        ...

    def scopes(self, name: str) -> list[str]:
        """The scopes holding at least one version of `name`, sorted."""
        ...

    def rows(self, info: VersionInfo) -> list[Row]:
        """The version's rows in stored (canonical) order, read with its own definition."""
        ...

    def add(self, info: VersionInfo, rows: list[Row]) -> VersionInfo:
        """Stores `rows` as the next version of `info.name` in `info.scope`, ignoring
        `info.number`, and returns it numbered."""
        ...
