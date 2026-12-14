"""In-memory fakes at the `app.ports` ports, for core tests (onion-architecture: Testing)."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterator, Mapping, MutableMapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import pyarrow as pa

from backtester.adapters.mt5 import checks, depth
from backtester.adapters.mt5.client import Mt5, Mt5Error, clean
from backtester.adapters.mt5.profiles import ProfileError, find_profile, load_profiles
from backtester.app.datasets import import_rows
from backtester.app.live import Standing, StoredLive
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
class LiveWrite:
    """One `update` of a running run's folder, as the run gave it."""

    record: dict
    metrics: dict
    trades: list[Trade]
    bars: dict[Timeframe, list[Bar]]
    elements: list[ElementRow]
    orders: list[OrderEvent]
    signals: list[Signal]
    equity: list[EquityPoint]
    log: list[LogRow]


@dataclass
class FakeLiveRunStore:
    """`LiveRunStore` in memory: the record at `create`, every `update`, and the record at `seal`,
    after which any write fails the test (B3-live-runner D-1, AC-33)."""

    created: dict[str, dict] = field(default_factory=dict)
    writes: dict[str, list[LiveWrite]] = field(default_factory=dict)
    sealed: dict[str, dict] = field(default_factory=dict)
    sealed_log: dict[str, list[LogRow]] = field(default_factory=dict)
    log_writes: dict[str, list[list[LogRow]]] = field(default_factory=dict)  # `write_log` calls

    def create(self, run_id: str, record: dict) -> str:
        assert run_id not in self.created, f"run {run_id} created twice"
        self.created[run_id] = json.loads(json.dumps(record))
        self.writes[run_id] = []
        return f"runs/{run_id}"

    def update(
        self,
        run_id: str,
        *,
        record: dict,
        metrics: dict,
        trades: list[Trade],
        bars: Mapping[Timeframe, Sequence[Bar]],
        elements: list[ElementRow],
        orders: list[OrderEvent],
        signals: list[Signal],
        equity: Sequence[EquityPoint],
        log: Sequence[LogRow],
    ) -> None:
        assert run_id in self.created and run_id not in self.sealed, f"run {run_id} not writable"
        self.writes[run_id].append(
            LiveWrite(
                json.loads(json.dumps(record)),
                dict(metrics),
                list(trades),
                {tf: list(b) for tf, b in bars.items()},
                list(elements),
                list(orders),
                list(signals),
                list(equity),
                list(log),
            )
        )

    def write_log(self, run_id: str, log: Sequence[LogRow]) -> None:
        assert run_id in self.created and run_id not in self.sealed, f"run {run_id} not writable"
        self.log_writes.setdefault(run_id, []).append(list(log))

    def seal(self, run_id: str, record: dict, log: Sequence[LogRow] | None = None) -> None:
        assert run_id in self.created and run_id not in self.sealed, f"run {run_id} not writable"
        self.sealed[run_id] = json.loads(json.dumps(record))
        if log is not None:
            self.sealed_log[run_id] = list(log)

    def last(self, run_id: str) -> LiveWrite:
        return self.writes[run_id][-1]

    def record(self, run_id: str) -> dict:
        """The record as last written, as `record.json` holds it."""
        return self.load(run_id).record

    def load(self, run_id: str) -> StoredLive:
        """The folder as last written, for a resume (B3-live-runner D-5); a sealed folder's
        record is the one `seal` wrote, as on disk."""
        assert run_id in self.created, f"run {run_id} not created"
        if not self.writes[run_id]:
            record = self.sealed.get(run_id, self.created[run_id])
            return StoredLive(json.loads(json.dumps(record)), [], {}, [], [], [])
        w = self.last(run_id)
        return StoredLive(
            json.loads(json.dumps(self.sealed.get(run_id, w.record))),
            list(w.trades),
            {tf: list(b) for tf, b in w.bars.items()},
            list(w.elements),
            list(w.orders),
            list(w.signals),
            dict(w.metrics),
            list(w.log),
        )


@dataclass
class FakeRunIndex:
    """The run index's rows by run ID, a new row replacing the old one."""

    rows: dict[str, object] = field(default_factory=dict)
    holds: int = 0  # blocks held so far

    def add(self, row: object) -> None:
        self.rows[row.run_id] = row  # type: ignore[attr-defined]

    @contextmanager
    def held(self) -> Iterator[None]:
        self.holds += 1
        yield


@dataclass
class FakeEvents:
    """The event feed, in the order stored."""

    stored: list[dict] = field(default_factory=list)

    def add(self, event: dict) -> None:
        self.stored.append(event)


@dataclass
class FakeStrategyRuns:
    """`StrategyRuns`: each (type, name) has the standing set in `by_name`, else `untested` with
    no backtest; `asked` notes every query, in order."""

    by_name: dict[tuple[str, str], Standing] = field(default_factory=dict)
    asked: list[tuple[str, str]] = field(default_factory=list)

    def standing(self, type_: str, name: str) -> Standing:
        self.asked.append((type_, name))
        return self.by_name.get((type_, name), Standing("untested", None, None))


@dataclass
class Clock:
    """A fake clock: `sleep` moves `now` on (backtester/INSIGHTS.md: a fake sleep must advance
    the clock)."""

    t: datetime

    def now(self) -> datetime:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += timedelta(seconds=seconds)


@dataclass
class Outage:
    """Wraps a fake terminal: while `error` is set, each of its methods raises it, as a bridge or
    terminal that does not answer (B3-live-runner AC-38). Other attributes pass through."""

    inner: object
    error: Exception | None = None

    def __getattr__(self, name: str) -> object:
        found = getattr(self.inner, name)
        if not callable(found):
            return found

        def call(*args: object, **kw: object) -> object:
            if self.error is not None:
                raise self.error
            return found(*args, **kw)

        return call


@dataclass
class LiveTerminal(FakeTerminal):
    """`FakeTerminal` serving only the bars that have opened by `clock`'s time, as MT5 does; a
    bar whose period has not ended yet is forming: it comes with high, low and close at its
    open."""

    clock: Clock | None = None

    def bars(self, symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Bar]:
        found = super().bars(symbol, tf, start, end)
        if self.clock is None:
            return found
        now = self.clock.t
        return [
            b if b.time_utc + tf.bar <= now else replace(b, high=b.open, low=b.open, close=b.open)
            for b in found
            if b.time_utc <= now
        ]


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


DONE = 10009  # TRADE_RETCODE_DONE
DEAL_REASON_CLIENT, DEAL_REASON_EXPERT, DEAL_REASON_SL, DEAL_REASON_TP = 0, 3, 4, 5


@dataclass
class FakeOrderTerminal:
    """A hedging demo account at the `OrderTerminal` port, answering as `Mt5` does: plain symbols,
    UTC times, 0 for no stop. Market orders fill at `bid` or `ask` at `time`; a pending order waits
    for `fill`, a stop for `hit`. A position's ticket is its order's plus `position_offset`, so a
    test can tell them apart. `refuse` answers an operation's next call with (retcode, comment),
    `refuse_all` every call while it holds the operation, `refuse_seq` its next calls with its
    refusals in turn, `refuse_ticket` every call on that order or position ticket while it holds
    it, `fail` raises at it, `fail_ticket` at the next call on that ticket. Records every call as
    (op, args)."""

    bid: float = 1.1
    ask: float = 1.1002
    time: datetime = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)
    contract_size: float = 100_000.0
    commission_per_lot: float = -3.0  # per deal, as MT5 reports it
    position_offset: int = 0
    info: dict = field(
        default_factory=lambda: {
            "login": 5012345,
            "server": "MetaQuotes-Demo",
            "trade_mode": 0,
            "margin_mode": 2,
            "leverage": 100,
            "currency": "USD",
            "balance": 10_000.0,
            "equity": 10_050.5,
        }
    )
    open_positions: list[dict] = field(default_factory=list)
    pending_orders: list[dict] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    refuse: dict[str, tuple[int, str]] = field(default_factory=dict)
    refuse_all: dict[str, tuple[int, str]] = field(default_factory=dict)
    refuse_seq: dict[str, list[tuple[int, str]]] = field(default_factory=dict)
    refuse_ticket: dict[int, tuple[int, str]] = field(default_factory=dict)
    fail: dict[str, Exception] = field(default_factory=dict)
    fail_ticket: dict[int, Exception] = field(default_factory=dict)
    calls: list[tuple] = field(default_factory=list)
    next_ticket: int = 5001

    def ops(self) -> list[str]:
        return [c[0] for c in self.calls]

    def writes(self) -> list[tuple]:
        return [c for c in self.calls if c[0] not in ("account", "positions", "orders", "deals")]

    def _ticket(self) -> int:
        ticket, self.next_ticket = self.next_ticket, self.next_ticket + 1
        return ticket

    def _call(self, op: str, *args: object) -> dict | None:
        """The refusal of the call, or None; raises what `fail` holds for `op`."""
        self.calls.append((op, *args))
        if op in self.fail:
            raise self.fail.pop(op)
        if args and isinstance(args[0], int) and args[0] in self.fail_ticket:
            raise self.fail_ticket.pop(args[0])
        if self.refuse_seq.get(op):
            retcode, comment = self.refuse_seq[op].pop(0)
            return {"retcode": retcode, "comment": comment, "order": 0}
        if op in self.refuse or op in self.refuse_all:
            retcode, comment = self.refuse.pop(op, None) or self.refuse_all[op]
            return {"retcode": retcode, "comment": comment, "order": 0}
        if args and isinstance(args[0], int) and args[0] in self.refuse_ticket:
            retcode, comment = self.refuse_ticket[args[0]]
            return {"retcode": retcode, "comment": comment, "order": 0}
        return None

    @staticmethod
    def _done(order: int) -> dict:
        return {"retcode": DONE, "comment": "Request executed", "order": order}

    def _deal(
        self,
        order: int,
        p: dict,
        side: str,
        entry: str,
        volume: float,
        price: float,
        reason: int,
        magic: int,
        swap: float = 0.0,
    ) -> None:
        profit = 0.0
        if entry == "out":
            d = 1 if p["side"] == "buy" else -1
            profit = round((price - p["price_open"]) * d * self.contract_size * volume, 2)
        self.history.append(
            {
                "ticket": self._ticket(),
                "order": order,
                "position": p["ticket"],
                "time_utc": self.time,
                "side": side,
                "entry": entry,
                "volume": volume,
                "price": price,
                "commission": round(self.commission_per_lot * volume, 2),
                "swap": swap,
                "profit": profit,
                "reason": reason,
                "magic": magic,
            }
        )

    def _new_position(
        self,
        order: int,
        symbol: str,
        side: str,
        volume: float,
        price: float,
        sl: float,
        tp: float,
        magic: int,
        comment: str,
        reason: int,
    ) -> dict:
        p = {
            "ticket": order + self.position_offset,
            "symbol": symbol,
            "side": side,
            "volume": volume,
            "price_open": price,
            "sl": sl,
            "tp": tp,
            "swap": 0.0,
            "time_utc": self.time,
            "magic": magic,
            "comment": comment,
        }
        self.open_positions.append(p)
        self._deal(order, p, side, "in", volume, price, reason, magic)
        return p

    # The port.

    def account(self) -> dict:
        self.calls.append(("account",))
        return dict(self.info)

    def positions(self) -> list[dict]:
        self.calls.append(("positions",))
        out = []
        for p in self.open_positions:
            d = 1 if p["side"] == "buy" else -1
            last = self.bid if d == 1 else self.ask
            profit = round((last - p["price_open"]) * d * self.contract_size * p["volume"], 2)
            out.append(dict(p, profit=profit))
        return out

    def orders(self, magic: int) -> list[dict]:
        self.calls.append(("orders", magic))
        return [dict(o) for o in self.pending_orders if o["magic"] == magic]

    def deals(self, magic: int, start_utc: datetime, end_utc: datetime) -> list[dict]:
        """The deals of the positions and orders with `magic`: a close made by hand has magic 0
        on MT5 and is still the run's deal."""
        self.calls.append(("deals", magic, start_utc, end_utc))
        mine = {d["position"] for d in self.history if d["magic"] == magic and d["entry"] == "in"}
        return [
            dict(d)
            for d in self.history
            if (d["magic"] == magic or d["position"] in mine)
            and start_utc <= d["time_utc"] <= end_utc
        ]

    def open(
        self,
        symbol: str,
        side: str,
        volume: float,
        magic: int,
        comment: str,
        sl: float | None = None,
        tp: float | None = None,
    ) -> dict:
        refused = self._call("open", symbol, side, volume, magic, comment, sl, tp)
        if refused:
            return refused
        order = self._ticket()
        price = self.ask if side == "buy" else self.bid
        self._new_position(
            order,
            symbol,
            side,
            volume,
            price,
            sl or 0.0,
            tp or 0.0,
            magic,
            comment,
            DEAL_REASON_EXPERT,
        )
        return self._done(order)

    def place(
        self,
        symbol: str,
        type: str,
        side: str,
        volume: float,
        price: float,  # noqa: A002
        sl: float | None,
        tp: float | None,
        expires_utc: datetime | None,
        magic: int,
        comment: str,
    ) -> dict:
        refused = self._call(
            "place", symbol, type, side, volume, price, sl, tp, expires_utc, magic, comment
        )
        if refused:
            return refused
        ticket = self._ticket()
        self.pending_orders.append(
            {
                "ticket": ticket,
                "symbol": symbol,
                "type": type,
                "side": side,
                "volume": volume,
                "price": price,
                "sl": sl or 0.0,
                "tp": tp or 0.0,
                "expires_utc": expires_utc,
                "magic": magic,
                "comment": comment,
            }
        )
        return self._done(ticket)

    def _order(self, ticket: int) -> dict:
        found = [o for o in self.pending_orders if o["ticket"] == ticket]
        if not found:
            raise Mt5Error(f"unknown order: {ticket}")
        return found[0]

    def _position(self, ticket: int) -> dict:
        found = [p for p in self.open_positions if p["ticket"] == ticket]
        if not found:
            raise Mt5Error(f"unknown position: {ticket}")
        return found[0]

    def modify(
        self,
        ticket: int,
        price: float,
        sl: float | None,
        tp: float | None,
        expires_utc: datetime | None,
    ) -> dict:
        refused = self._call("modify", ticket, price, sl, tp, expires_utc)
        if refused:
            return refused
        self._order(ticket).update(price=price, sl=sl or 0.0, tp=tp or 0.0, expires_utc=expires_utc)
        return self._done(ticket)

    def cancel(self, ticket: int) -> dict:
        refused = self._call("cancel", ticket)
        if refused:
            return refused
        self.pending_orders.remove(self._order(ticket))
        return self._done(ticket)

    def stops(self, ticket: int, sl: float | None, tp: float | None) -> dict:
        refused = self._call("stops", ticket, sl, tp)
        if refused:
            return refused
        self._position(ticket).update(sl=sl or 0.0, tp=tp or 0.0)
        return self._done(ticket)

    def close(self, ticket: int, volume: float | None = None) -> dict:
        refused = self._call("close", ticket, volume)
        if refused:
            return refused
        p = self._position(ticket)
        order = self._ticket()
        self._out(
            order,
            p,
            p["volume"] if volume is None else volume,
            None,
            DEAL_REASON_EXPERT,
            p["magic"],
        )
        return self._done(order)

    def _out(
        self, order: int, p: dict, volume: float, price: float | None, reason: int, magic: int
    ) -> None:
        if price is None:
            price = self.bid if p["side"] == "buy" else self.ask
        whole = volume >= p["volume"]
        side = "sell" if p["side"] == "buy" else "buy"
        self._deal(order, p, side, "out", volume, price, reason, magic, p["swap"] if whole else 0.0)
        p["volume"] = round(p["volume"] - volume, 8)
        if whole:
            self.open_positions.remove(p)

    # What MT5 does on its own, or a trader by hand.

    def fill(self, ticket: int, price: float | None = None) -> dict:
        """The pending order `ticket` fills, at its price unless `price` is given."""
        o = self._order(ticket)
        self.pending_orders.remove(o)
        return self._new_position(
            ticket,
            o["symbol"],
            o["side"],
            o["volume"],
            o["price"] if price is None else price,
            o["sl"],
            o["tp"],
            o["magic"],
            o["comment"],
            DEAL_REASON_EXPERT,
        )

    def hit(self, ticket: int, level: str) -> None:
        """The position's stop loss (`sl`) or take profit (`tp`) closes it at that level."""
        p = self._position(ticket)
        reason = DEAL_REASON_SL if level == "sl" else DEAL_REASON_TP
        self._out(self._ticket(), p, p["volume"], p[level], reason, p["magic"])

    def close_by_hand(self, ticket: int, price: float | None = None) -> None:
        p = self._position(ticket)
        self._out(self._ticket(), p, p["volume"], price, DEAL_REASON_CLIENT, 0)

    def open_by_hand(
        self, side: str, volume: float, magic: int = 0, symbol: str = "EURUSD"
    ) -> dict:
        price = self.ask if side == "buy" else self.bid
        return self._new_position(
            self._ticket(), symbol, side, volume, price, 0.0, 0.0, magic, "", DEAL_REASON_CLIENT
        )

    def place_by_hand(self, side: str, price: float, magic: int = 0, kind: str = "limit") -> dict:
        self.place("EURUSD", kind, side, 0.1, price, None, None, None, magic, "")
        self.calls.pop()
        return self.pending_orders[-1]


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
