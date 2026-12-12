"""In-memory fakes at the `app.ports` ports, for core tests (onion-architecture: Testing)."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterator, Mapping, MutableMapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import pyarrow as pa

from backtester.adapters.mt5 import checks, depth
from backtester.adapters.mt5.client import Mt5, Mt5Error, clean
from backtester.adapters.mt5.profiles import ProfileError, find_profile, load_profiles
from backtester.app.datasets import import_rows
from backtester.app.ports import DatasetStore, StoredMonth, VersionInfo
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.market.broker import Bar, ServerTimeRule, to_ms
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import EquityPoint
from backtester.domain.refdata.definition import parse_definition
from backtester.domain.refdata.rows import Row
from backtester.domain.runs.log import LogRow
from backtester.domain.strategy.elements import ElementRow
from backtester.domain.strategy.signals import Signal
from backtester.entrypoints import cli

if TYPE_CHECKING:
    from bridge import Bridge


@dataclass
class FakeTerminal:
    """Answers like the bridge: `bars` includes both ends. Records every call as (op, args)."""

    login: int = 5012345
    server: str = "MetaQuotes-Demo"
    # symbol -> its `instrument_specs` values but `symbol` and `valid_from`; others are unknown
    specs_by_symbol: dict[str, dict] = field(default_factory=dict)
    series: dict[tuple[str, Timeframe], list[Bar]] = field(default_factory=dict)
    calls: list[tuple] = field(default_factory=list)
    # A range that starts before this returns nothing.
    history_start: datetime | None = None

    def account(self) -> tuple[int, str]:
        self.calls.append(("account",))
        return self.login, self.server

    def specs(self, symbols: list[str]) -> list[dict]:
        self.calls.append(("specs", tuple(symbols)))
        for s in symbols:
            if s not in self.specs_by_symbol:
                raise Mt5Error(f"unknown symbol: {s}")
        return [{"symbol": s, **self.specs_by_symbol[s]} for s in symbols]

    def bars(self, symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Bar]:
        self.calls.append(("bars", symbol, tf, start, end))
        if self.history_start is not None and start < self.history_start:
            return []  # like the terminal before its local history (backtester/INSIGHTS.md)
        return [b for b in self.series.get((symbol, tf), []) if start <= b.time_utc <= end]

    def ops(self) -> list[str]:
        return [c[0] for c in self.calls]


class MonthsView(MutableMapping):
    """`FakeCache.months`: the stored months as a mapping, which is also the port's `months`
    method, called as `cache.months(profile, symbol)`."""

    def __init__(self, cache: FakeCache) -> None:
        self.cache = cache

    def __getitem__(self, key: tuple[str, str, str]) -> list[list[Bar]]:
        return self.cache.stored[key]

    def __setitem__(self, key: tuple[str, str, str], value: list[list[Bar]]) -> None:
        self.cache.stored[key] = value

    def __delitem__(self, key: tuple[str, str, str]) -> None:
        del self.cache.stored[key]

    def __iter__(self) -> Iterator[tuple[str, str, str]]:
        return iter(self.cache.stored)

    def __len__(self) -> int:
        return len(self.cache.stored)

    def __call__(self, profile_id: str, symbol: str) -> dict[str, int]:
        found = {
            m: len(v)
            for (p, s, m), v in self.cache.stored.items()
            if (p, s) == (profile_id, symbol) and v
        }
        return dict(sorted(found.items()))


@dataclass
class FakeCache:
    reads: list[tuple] = field(default_factory=list)
    # (profile, symbol, month) -> its M1 versions, v1 first
    stored: dict[tuple[str, str, str], list[list[Bar]]] = field(default_factory=dict)

    @property
    def months(self) -> MonthsView:
        return MonthsView(self)

    @months.setter
    def months(self, value: Mapping[tuple[str, str, str], list[list[Bar]]]) -> None:
        self.stored = dict(value)

    def profiles(self) -> list[str]:
        return sorted({p for p, _, _ in self.stored})

    def symbols(self, profile_id: str) -> list[str]:
        return sorted({s for p, s, _ in self.stored if p == profile_id})

    def columns(self, profile_id: str, symbol: str, month: str, version: int) -> pa.Table:
        self.reads.append(("columns", profile_id, symbol, month, version))
        bars = self.stored[(profile_id, symbol, month)][version - 1]
        return pa.table(
            {
                "time": pa.array([to_ms(b.time_utc) for b in bars], pa.timestamp("ms", "UTC")),
                **{
                    n: pa.array([getattr(b, n) for b in bars], pa.float64())
                    for n in ("open", "high", "low", "close")
                },
            }
        )

    def latest(self, profile_id: str, symbol: str, month: str) -> StoredMonth | None:
        self.reads.append((profile_id, symbol, month))
        versions = self.stored.get((profile_id, symbol, month))
        return StoredMonth(len(versions), list(versions[-1])) if versions else None

    def version(self, profile_id: str, symbol: str, month: str, version: int) -> StoredMonth | None:
        versions = self.stored.get((profile_id, symbol, month)) or []
        if not 1 <= version <= len(versions):
            return None
        return StoredMonth(version, list(versions[version - 1]))

    def add(self, profile_id: str, symbol: str, month: str, bars: list[Bar]) -> int:
        assert bars, "the cache refuses an empty month"
        versions = self.stored.setdefault((profile_id, symbol, month), [])
        versions.append(list(bars))
        return len(versions)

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

    def account_profile(self, login: int, server: str) -> str | None:
        row = self.accounts.get((login, server))
        return None if row is None else row[0]

    def add_account(self, login: int, server: str, profile_id: str, added_utc: datetime) -> None:
        self.accounts.setdefault((login, server), (profile_id, added_utc))


@dataclass
class StoredRun:
    record: dict
    metrics: dict
    trades: list[Trade]
    bars: list[Bar]  # the lowest timeframe's
    elements: list[ElementRow]
    quality: dict
    by_tf: dict[Timeframe, list[Bar]]  # every timeframe's, in the order given
    orders: list[OrderEvent]
    signals: list[Signal]
    equity: list[EquityPoint]
    log: list[LogRow]


@dataclass
class FakeRunStore:
    runs: dict[str, StoredRun] = field(default_factory=dict)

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
        assert run_id not in self.runs
        by_tf = {tf: list(b) for tf, b in bars.items()}
        lowest = min(by_tf, key=lambda tf: tf.bar)
        self.runs[run_id] = StoredRun(
            record,
            metrics,
            list(trades),
            by_tf[lowest],
            list(elements),
            quality,
            by_tf,
            list(orders),
            list(signals),
            list(equity),
            list(log),
        )
        return f"runs/{run_id}"


@dataclass
class FakeDatasetStore:
    stored: dict[tuple[str, str], list[tuple[VersionInfo, list[Row]]]] = field(default_factory=dict)

    def versions(self, name: str, scope: str) -> list[VersionInfo]:
        return [info for info, _ in reversed(self.stored.get((name, scope), []))]

    def scopes(self, name: str) -> list[str]:
        return sorted(scope for (n, scope), found in self.stored.items() if n == name and found)

    def datasets(self) -> list[tuple[str, str]]:
        return sorted(key for key, found in self.stored.items() if found)

    def rows(self, info: VersionInfo) -> list[Row]:
        found = self.stored[(info.name, info.scope)][info.number - 1]
        return [dict(r) for r in found[1]]

    def add(self, info: VersionInfo, rows: list[Row]) -> VersionInfo:
        found = self.stored.setdefault((info.name, info.scope), [])
        numbered = replace(info, number=len(found) + 1)
        found.append((numbered, [dict(r) for r in rows]))
        return numbered


def spec_values(
    digits: int = 5, contract_size: float = 100_000.0, currency_profit: str = "USD", **more
) -> dict:
    """`instrument_specs` values of a symbol (B1-reference-data AC-32), EURUSD-like."""
    return {
        "digits": digits,
        "contract_size": contract_size,
        "currency_base": "EUR",
        "currency_profit": currency_profit,
        "currency_margin": "EUR",
        "calc_mode": 0,
        "margin_initial": 0.0,
        "margin_maintenance": 0.0,
        "margin_hedged": 50_000.0,
        "tick_size": 0.00001,
        "tick_value": 1.0,
        "swap_mode": 1,
        "swap_long": -7.5,
        "swap_short": 2.1,
        "swap_rollover3days": 3,
        "volume_min": 0.01,
        "volume_step": 0.01,
    } | more


CALENDAR_D = parse_definition(
    json.loads((Path(__file__).parents[1] / "datasets" / "trading_calendar.json").read_text()),
    "trading_calendar.json",
)


def calendar_rows(
    symbols: list[str],
    rule: ServerTimeRule,
    first: date,
    last: date,
    status: Mapping[date, str] | None = None,
) -> list[Row]:
    """`trading_calendar` rows of each symbol for the broker days `first`…`last`: `open` with no
    break unless `status` names the day (B1-market-data plan 1.14)."""
    out: list[Row] = []
    for symbol in symbols:
        day = first
        while day <= last:
            out.append(
                {
                    "symbol": symbol,
                    "valid_from": rule.to_utc(datetime.combine(day, time())),
                    "status": (status or {}).get(day, "open"),
                    "break_start": None,
                    "break_end": None,
                }
            )
            day += timedelta(days=1)
    return out


def store_calendar(store: DatasetStore, profile_id: str, rows: list[Row], now: datetime) -> int:
    """Stores the rows as the profile's next `trading_calendar` version and returns its number."""
    return import_rows(CALENDAR_D, rows, "test", "0" * 64, profile_id, now, store).info.number


class MemoryClient:
    """The `BridgeClient` calls answered by a `Bridge` in this process: the same answers as over
    HTTP (JSON in and out, a `BridgeError` as `Mt5Error`) with no socket."""

    address = "memory"

    def __init__(self, bridge: Bridge) -> None:
        self.bridge = bridge

    def call(self, op: str, args: dict | None = None) -> object:
        from bridge import BridgeError  # not on the path of `golden.py`, which imports this module

        try:
            result = self.bridge.handle(op, json.loads(json.dumps(args or {})))
        except BridgeError as e:
            raise Mt5Error(clean(e.text)) from e
        return json.loads(json.dumps(result))


def run_mt5(
    bridge: Bridge,
    argv: Sequence[str],
    *,
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
) -> int:
    """`bt mt5 <argv>` composed as `cli._mt5` and `cli.main` do, over a `MemoryClient`.
    `BT_BROKERS_DIR` and `BT_TIMEZONE` are read from the environment like the command does."""
    try:
        _, brokers = cli.settings()
        zone = cli.display_zone()
        profiles = load_profiles(brokers)
        client = MemoryClient(bridge)
        profile = find_profile(profiles, str(client.call("account")["server"]))  # type: ignore[index]
        mt5 = Mt5(client, profile)  # type: ignore[arg-type]
        command = argv[0]
        if command == "smoke":
            symbol = argv[argv.index("--symbol") + 1] if "--symbol" in argv else "EURUSD"
            return checks.smoke(mt5, symbol, now, sleep, monotonic, sys.stdout, zone)
        if command == "depth":
            return depth.depth(mt5, profile, now(), sys.stdout, zone)
        return checks.info(mt5, profile, now, sleep, monotonic, sys.stdout, zone)
    except (Mt5Error, ProfileError, cli.SettingsError) as e:
        for line in str(e).splitlines() or [""]:
            print(clean(line), file=sys.stderr)
        return 1
