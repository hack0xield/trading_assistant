"""In-memory fakes at the `app.ports` ports, for core tests (onion-architecture: Testing)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from backtester.domain.execution.simulated import Trade
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.base import Recorded


@dataclass
class FakeTerminal:
    """Answers like the bridge: `bars` includes both ends. Records every call as (op, args)."""

    login: int = 5012345
    server: str = "MetaQuotes-Demo"
    instruments: dict[str, Instrument] = field(default_factory=dict)
    series: dict[tuple[str, Timeframe], list[Bar]] = field(default_factory=dict)
    calls: list[tuple] = field(default_factory=list)

    def account(self) -> tuple[int, str]:
        self.calls.append(("account",))
        return self.login, self.server

    def instrument(self, symbol: str) -> Instrument:
        self.calls.append(("instrument", symbol))
        return self.instruments[symbol]

    def bars(self, symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Bar]:
        self.calls.append(("bars", symbol, tf, start, end))
        return [b for b in self.series.get((symbol, tf), []) if start <= b.time_utc <= end]

    def ops(self) -> list[str]:
        return [c[0] for c in self.calls]


@dataclass
class FakeCache:
    files: dict[tuple[str, str, Timeframe, str], list[Bar]] = field(default_factory=dict)
    reads: list[tuple] = field(default_factory=list)

    def read(self, profile_id: str, symbol: str, tf: Timeframe, period: str) -> list[Bar] | None:
        self.reads.append((profile_id, symbol, tf, period))
        found = self.files.get((profile_id, symbol, tf, period))
        return None if found is None else list(found)

    def write(
        self, profile_id: str, symbol: str, tf: Timeframe, period: str, bars: list[Bar]
    ) -> None:
        assert bars, "the cache refuses an empty period"
        self.files[(profile_id, symbol, tf, period)] = list(bars)


@dataclass
class FakeCatalog:
    accounts: dict[tuple[int, str], tuple[str, datetime]] = field(default_factory=dict)
    instruments: dict[tuple[str, str], tuple[Instrument, datetime]] = field(default_factory=dict)

    def account_profile(self, login: int, server: str) -> str | None:
        row = self.accounts.get((login, server))
        return None if row is None else row[0]

    def add_account(self, login: int, server: str, profile_id: str, added_utc: datetime) -> None:
        self.accounts.setdefault((login, server), (profile_id, added_utc))

    def instrument(self, profile_id: str, symbol: str) -> Instrument | None:
        row = self.instruments.get((profile_id, symbol))
        return None if row is None else row[0]

    def add_instrument(self, profile_id: str, instrument: Instrument, read_utc: datetime) -> None:
        self.instruments.setdefault((profile_id, instrument.symbol), (instrument, read_utc))


@dataclass
class StoredRun:
    record: dict
    metrics: dict
    trades: list[Trade]
    bars: list[Bar]
    elements: list[Recorded]


@dataclass
class FakeRunStore:
    runs: dict[str, StoredRun] = field(default_factory=dict)

    def write(
        self,
        run_id: str,
        record: dict,
        metrics: dict,
        trades: list[Trade],
        bars: list[Bar],
        elements: list[Recorded],
    ) -> str:
        assert run_id not in self.runs
        self.runs[run_id] = StoredRun(record, metrics, list(trades), list(bars), list(elements))
        return f"runs/{run_id}"
