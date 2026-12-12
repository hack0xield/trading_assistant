"""What the `run_backtest` use case needs from outside (B1-walking-skeleton plan 2.4).

Each port has a real adapter and an in-memory fake in `tests/fakes.py`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import pyarrow as pa

from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import EquityPoint
from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.refdata.rows import Row
from backtester.domain.runs.log import LogRow
from backtester.domain.strategy.elements import ElementRow
from backtester.domain.strategy.signals import Signal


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


@dataclass(frozen=True)
class StoredMonth:
    """One stored version of an M1 month (B1-market-data AC-9)."""

    version: int
    bars: list[Bar]


class PriceCache(Protocol):
    """M1 bars of ended UTC months, each version stored whole or not at all and never changed
    (B1-walking-skeleton AC-17, AC-21; B1-market-data AC-6, AC-9, AC-14, AC-15, D-3)."""

    def latest(self, profile_id: str, symbol: str, month: str) -> StoredMonth | None:
        """The month's latest M1 version, or None when it has none (AC-16)."""
        ...

    def version(self, profile_id: str, symbol: str, month: str, version: int) -> StoredMonth | None:
        """The month's stored version `version`, or None when it is not stored (B1-run-store
        AC-19)."""
        ...

    def add(self, profile_id: str, symbol: str, month: str, bars: list[Bar]) -> int:
        """Stores `bars` (not empty) as the month's next M1 version and returns its number; a
        version stored at the same time by another writer keeps its own number (AC-15)."""
        ...

    def profiles(self) -> list[str]:
        """The profile folders, sorted (B2-data-view AC-1)."""
        ...

    def symbols(self, profile_id: str) -> list[str]:
        """The profile's symbols that have an M1 folder, sorted; empty for a name that is not a
        cache path part (B2-data-view AC-2, AC-12)."""
        ...

    def months(self, profile_id: str, symbol: str) -> dict[str, int]:
        """Each cached month `YYYY-MM` with its latest version; empty for a name that is not a
        cache path part (B2-data-view AC-4, AC-12)."""
        ...

    def columns(self, profile_id: str, symbol: str, month: str, version: int) -> pa.Table:
        """The month version's `time`, `open`, `high`, `low`, `close` columns (B2-data-view
        AC-3)."""
        ...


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
        bars: Mapping[Timeframe, Sequence[Bar]],
        elements: list[ElementRow],
        quality: dict,
        orders: list[OrderEvent],
        signals: list[Signal],
        equity: Sequence[EquityPoint] = (),
        log: Sequence[LogRow] = (),
    ) -> str:
        """Writes the run with the bars it ran on, per timeframe lowest first (B1-minimal-chart
        AC-1; B1-strategy-sdk AC-25), its element rows (B1-strategy-sdk AC-38), its data
        quality summary (B1-market-data AC-25, AC-30), and its order events and signals
        (B1-execution AC-34, AC-38), its equity curve (B1-run-store AC-9) and its log rows
        (B2-run-panels AC-9), and returns its folder."""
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

    def datasets(self) -> list[tuple[str, str]]:
        """Every `(name, scope)` holding at least one version, sorted (B2-data-view AC-9)."""
        ...
