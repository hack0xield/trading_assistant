"""The step loop: `setup` once, then per step the M1 bars closed by the step time through the
broker, the bars closed by the step time and `on_step`; at the end pending orders are cancelled
and an open position closes (B1-strategy-sdk AC-9, AC-11–AC-13, AC-16, AC-21, AC-22, AC-34–AC-38;
B1-walking-skeleton AC-23, AC-32; B1-execution AC-1, AC-2, AC-5, AC-7–AC-9, AC-33, AC-36, AC-56).
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import overload

from backtester.domain.execution.broker import (
    Broker,
    Kind,
    OrderEvent,
    OrderInfo,
    PositionInfo,
    Side,
    Trade,
)
from backtester.domain.execution.costs import AccountInfo, AccountSettings, CostSettings, Terms
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar, DailyClose, ServerTimeRule, from_ms, to_ms
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.m1 import M1Columns
from backtester.domain.market.steps import Step, lowest_first
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.asof import AsOfDataset, DatasetNotListed
from backtester.domain.strategy.base import DatasetView, Rng, Strategy
from backtester.domain.strategy.elements import (
    ChartElement,
    ElementRow,
    Value,
    check_value,
    element_rows,
)
from backtester.domain.strategy.params import StrategyParams
from backtester.domain.strategy.parts.sizing import Size, Sizing, VolumeRules, size
from backtester.domain.strategy.signals import Signal, check_signal

ENGINE_VERSION = "4"
_M1_MS = 60_000
_CHANGEABLE = frozenset({"price", "sl", "tp", "expires"})
_OrderArg = float | datetime | str | None  # `volume`, `sl`, `tp`, `expires` or `oco`


@dataclass(frozen=True)
class EngineResult:
    """The run's closed trades, oldest first, its element rows (AC-38), its order events sorted by
    time, then by the order they happened (B1-execution AC-34), and its signals in the order
    recorded (AC-38)."""

    trades: list[Trade]
    elements: list[ElementRow]
    orders: list[OrderEvent]
    signals: list[Signal]


class StrategyFailed(Exception):
    """The strategy raised in `setup` (`time_utc` None, AC-12) or at a step (AC-13). The step
    time is UTC; the caller formats it."""

    def __init__(self, type_id: str, time_utc: datetime | None, error: str) -> None:
        where = "in setup" if time_utc is None else f"at {time_utc.isoformat()}"
        super().__init__(f"strategy {type_id} failed {where}: {error}")
        self.type_id = type_id
        self.time_utc = time_utc
        self.error = error


class NotInSetup(Exception):
    """The strategy used, during `setup`, what exists only once steps run (AC-12)."""


class BarView(Sequence[Bar]):
    """The first `n` bars of one timeframe; any later bar raises IndexError (AC-16)."""

    def __init__(self, bars: Sequence[ClosedBar]) -> None:
        self._bars = bars
        self._len = 0

    def __len__(self) -> int:
        return self._len

    @overload
    def __getitem__(self, index: int) -> Bar: ...
    @overload
    def __getitem__(self, index: slice) -> Sequence[Bar]: ...
    def __getitem__(self, index: int | slice) -> Bar | Sequence[Bar]:
        if isinstance(index, slice):
            return [self._bars[k].bar for k in range(*index.indices(self._len))]
        k = index + self._len if index < 0 else index
        if not 0 <= k < self._len:
            raise IndexError(f"bar {index} is not closed yet: {self._len} bars are")
        return self._bars[k].bar


class _DatasetView:
    def __init__(self, data: AsOfDataset, ctx: _Context) -> None:
        self._data = data
        self._ctx = ctx

    def row(self, *key: object) -> dict[str, object] | None:
        return self._data.row(key, self._ctx._now())

    def events(self, start: datetime, end: datetime) -> list[dict[str, object]]:
        return self._data.events(start, end, self._ctx._now())


class _Context:
    """The strategy's window on the run; its public names are exactly those of `Context`."""

    def __init__(
        self,
        views: dict[Timeframe, BarView],
        broker: Broker,
        rng: Rng,
        params: StrategyParams,
        instrument: Instrument,
        datasets: Mapping[str, AsOfDataset],
        elements: Sequence[ChartElement],
        step_times: set[datetime],
        rule: ServerTimeRule | None = None,
        daily_close: DailyClose | None = None,
        sizing: Sizing = Sizing(),  # noqa: B008  # frozen
        rules_at: Callable[[datetime], VolumeRules] | None = None,
    ) -> None:
        self._sizing = sizing
        self._rules_at = rules_at
        self._rule = rule
        self._daily_close = daily_close
        self._views = views
        self._broker = broker
        self._rng = rng
        self._params = params
        self._instrument = instrument
        self._tfs = tuple(views)
        self._datasets = {name: _DatasetView(d, self) for name, d in datasets.items()}
        self._kinds = {e.name: e.kind for e in elements}
        self._step_times = step_times
        self._used: dict[tuple[str, datetime], Value] = {}
        self._final: dict[tuple[str, datetime], Value | None] = {}
        self._signals: list[Signal] = []
        self._time: datetime | None = None

    def _start_step(self, time: datetime) -> None:
        self._time = time

    def _now(self, what: str = "") -> datetime:
        if self._time is None:
            raise NotInSetup(f"{what} is not available in setup")
        return self._time

    @property
    def params(self) -> StrategyParams:
        return self._params

    @property
    def instrument(self) -> Instrument:
        return self._instrument

    @property
    def timeframes(self) -> tuple[Timeframe, ...]:
        return self._tfs

    @property
    def time(self) -> datetime | None:
        return self._time

    @property
    def server_time(self) -> ServerTimeRule | None:
        return self._rule

    @property
    def daily_close(self) -> DailyClose | None:
        return self._daily_close

    def bars(self, tf: Timeframe) -> Sequence[Bar]:
        self._now("bars")
        view = self._views.get(tf)
        if view is None:
            raise KeyError(f"{tf} is not a timeframe of this run")
        return view

    @property
    def volume_rules(self) -> VolumeRules:
        time = self._now("volume_rules")
        if self._rules_at is None:
            raise ValueError("this run has no volume rules")
        return self._rules_at(time)

    def size(self, entry: float, stop: float | None) -> Size:
        if self._sizing.mode == "fixed":
            self._now("size")
            return Size(self._sizing.volume)
        rules = self.volume_rules
        return size(self._sizing, rules, self._broker.account.balance, entry, stop)

    @property
    def position(self) -> PositionInfo | None:
        self._now("position")
        return self._broker.position

    @property
    def account(self) -> AccountInfo:
        self._now("account")
        return self._broker.account

    def _place(
        self,
        what: str,
        kind: Kind,
        side: Side,
        price: float | None = None,
        *,
        volume: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        expires: datetime | None = None,
        oco: str | None = None,
    ) -> int:
        time = self._now(what)
        if volume is None and self._sizing.mode != "fixed":
            raise ValueError(f"volume is needed with risk mode {self._sizing.mode}")  # AC-43
        if expires is not None and not (isinstance(expires, datetime) and expires.tzinfo):
            raise ValueError(f"expires must be a UTC time, got {expires!r}")
        if oco is not None and not (isinstance(oco, str) and oco):
            raise ValueError(f"oco must be a text, got {oco!r}")
        return self._broker.place(
            kind, side, time, volume=volume, price=price, sl=sl, tp=tp, expires=expires, oco=oco
        )

    def buy(
        self, *, volume: float | None = None, sl: float | None = None, tp: float | None = None
    ) -> int:
        return self._place("buy", "market", "buy", volume=volume, sl=sl, tp=tp)

    def sell(
        self, *, volume: float | None = None, sl: float | None = None, tp: float | None = None
    ) -> int:
        return self._place("sell", "market", "sell", volume=volume, sl=sl, tp=tp)

    def buy_limit(self, price: float, **kw: _OrderArg) -> int:
        return self._place("buy_limit", "limit", "buy", price, **kw)  # type: ignore[arg-type]

    def sell_limit(self, price: float, **kw: _OrderArg) -> int:
        return self._place("sell_limit", "limit", "sell", price, **kw)  # type: ignore[arg-type]

    def buy_stop(self, price: float, **kw: _OrderArg) -> int:
        return self._place("buy_stop", "stop", "buy", price, **kw)  # type: ignore[arg-type]

    def sell_stop(self, price: float, **kw: _OrderArg) -> int:
        return self._place("sell_stop", "stop", "sell", price, **kw)  # type: ignore[arg-type]

    def close(self, volume: float | None = None) -> int:
        return self._broker.close(self._now("close"), volume)

    def cancel(self, order_id: int) -> None:
        self._broker.cancel(order_id, self._now("cancel"))

    def change(self, order_id: int, **changes: float | datetime | None) -> None:
        time = self._now("change")
        unknown = sorted(set(changes) - _CHANGEABLE)
        if unknown:
            raise ValueError(f"change: unknown {', '.join(unknown)}: price, sl, tp or expires")
        expires = changes.get("expires")
        if expires is not None and not (isinstance(expires, datetime) and expires.tzinfo):
            raise ValueError(f"expires must be a UTC time, got {expires!r}")
        self._broker.change(order_id, time, **changes)  # type: ignore[arg-type]

    def set_stops(self, sl: float | None, tp: float | None) -> None:
        self._broker.set_stops(self._now("set_stops"), sl, tp)

    @property
    def orders(self) -> list[OrderInfo]:
        self._now("orders")
        return self._broker.pending

    @property
    def trades(self) -> list[Trade]:
        self._now("trades")
        return list(self._broker.trades)

    def signal(self, name: str, price: float | None = None, text: str | None = None) -> None:
        time = self._now("signal")
        self._signals.append(Signal(time, *check_signal(name, price, text)))

    def dataset(self, name: str) -> DatasetView:
        self._now("dataset")
        found = self._datasets.get(name)
        if found is None:
            raise DatasetNotListed(name)
        return found

    @property
    def rng(self) -> Rng:
        return self._rng

    def _kind(self, what: str, name: str) -> str:
        kind = self._kinds.get(name)
        if kind is None:
            raise ValueError(f"{what}: {name!r} is not a declared chart element")
        return kind

    def record(self, name: str, value: Value) -> None:
        time = self._now("record")
        kind = self._kind("record", name)
        try:
            checked = check_value(kind, value)
        except ValueError as e:
            raise ValueError(f"record: {name} = {value} {e}") from None
        if (name, time) in self._used:
            raise ValueError(f"record: {name} recorded twice in one step")
        self._used[(name, time)] = checked

    def revise(self, name: str, time: datetime, value: Value | None) -> None:
        now = self._now("revise")
        kind = self._kind("revise", name)
        if time not in self._step_times:
            raise ValueError(f"revise: {name} at {time.isoformat()}: not a step time of the run")
        if time > now:
            raise ValueError(f"revise: {name} at {time.isoformat()}: after the current step")
        if value is None:
            self._final[(name, time)] = None
            return
        try:
            self._final[(name, time)] = check_value(kind, value)
        except ValueError as e:
            raise ValueError(f"revise: {name} = {value} {e}") from None


def _error_text(e: Exception) -> str:
    if isinstance(e, DatasetNotListed):
        return str(e)
    text = str(e)
    return f"{type(e).__name__}: {text}" if text else type(e).__name__


def _idle(broker: Broker) -> bool:
    """No pending order and no stop loss or take profit: an M1 bar can change nothing."""
    if broker.pending:
        return False
    pos = broker.position
    return pos is None or (pos.sl is None and pos.tp is None)


def _feed(broker: Broker, m1: M1Columns, start: int, until: datetime) -> int:
    """Give the broker the M1 bars from index `start` that close at or before `until` (AC-9) and
    return the index after them. While the broker is idle only the last of them is given, which
    sets the close `set_stops` is checked against (plan 1.9, AC-28)."""
    end = bisect_right(m1.times, to_ms(until) - _M1_MS, lo=start)
    i = start
    while i < end:
        if _idle(broker):
            i = end - 1
        broker.on_bar(
            from_ms(m1.times[i]), m1.opens[i], m1.highs[i], m1.lows[i], m1.closes[i], m1.spreads[i]
        )
        i += 1
    return end


def run_engine(
    strategy: Strategy,
    bars: Mapping[Timeframe, Sequence[ClosedBar]],
    steps: Sequence[Step],
    instrument: Instrument,
    sizing: Sizing,
    costs: CostSettings,
    seed: int,
    make_rng: Callable[[int], Rng],
    datasets: Mapping[str, AsOfDataset],
    elements: Sequence[ChartElement] = (),
    *,
    m1: M1Columns,
    period_end: datetime,
    progress: Callable[[str], None] = lambda line: None,
    terms_at: Callable[[datetime], Terms] | None = None,
    rule: ServerTimeRule | None = None,
    account: AccountSettings = AccountSettings(),  # noqa: B008  # frozen
    daily_close: DailyClose | None = None,
    rules_at: Callable[[datetime], VolumeRules] | None = None,
) -> EngineResult:
    """The run's closed trades, element rows, order events and signals. Raises StrategyFailed.

    `bars` holds each timeframe's closed bars, `steps` the run's steps (`steps()`), and `m1` the
    run's M1 bars, on which orders fill (B1-execution D-1); `period_end` is the end of the `--to`
    broker day, up to which an order's expiry is recorded at the end (B1-execution AC-33). The
    strategy reads `datasets` as of each step time (AC-22) and records only the declared
    `elements`, already checked (AC-46).
    `progress` gets `processed YYYY-MM` once a server month's M1 bars are done (B1-execution
    AC-56). `terms_at` and `rule` switch swaps on (B1-costs-margin AC-9); without them none is
    charged. `terms_at` also switches the margin check on, against `account` (AC-14).
    `sizing` is the config's `risk`; `rules_at` gives the symbol's `volume_rules` as of a step time
    (B1-shared-parts AC-15, AC-43, AC-44).
    """
    if not steps:
        return EngineResult(trades=[], elements=[], orders=[], signals=[])
    tfs = lowest_first(list(bars))
    lowest = tfs[0]
    broker = Broker(
        instrument, sizing.volume or 1.0, costs, terms_at=terms_at, rule=rule, account=account
    )
    views = {tf: BarView(bars[tf]) for tf in tfs}
    ctx = _Context(
        views,
        broker,
        make_rng(seed),
        strategy.params,
        instrument,
        datasets,
        elements,
        {s.time for s in steps},
        rule,
        daily_close,
        sizing,
        rules_at,
    )
    try:
        strategy.setup(ctx)
    except Exception as e:
        raise StrategyFailed(strategy.type_id, None, _error_text(e)) from e
    month_ends = m1.month_ends
    done, month = 0, 0
    for step in steps:
        done = _feed(broker, m1, done, step.time)
        while month < len(month_ends) and month_ends[month][0] <= done:
            progress(f"processed {month_ends[month][1]}")
            month += 1
        for c in step.closed:
            views[c.tf]._len += 1
        if step is not steps[-1]:
            # the account at a day-end step includes its swap; not at the last step, whose
            # day end falls after the end-of-run close (recorded at the last bar's open)
            broker.charge_swaps(step.time)
        ctx._start_step(step.time)
        try:
            strategy.on_step(ctx, step.closed)
        except Exception as e:
            raise StrategyFailed(strategy.type_id, step.time, _error_text(e)) from e
    for _, name in month_ends[month:]:  # bars after the last step change nothing
        progress(f"processed {name}")
    if bars[lowest]:
        last = bars[lowest][-1]
        # the M1 bar whose close ends the lowest timeframe's last bar (plan 1.5)
        k = bisect_left(m1.times, to_ms(last.close_utc)) - 1
        broker.finish(steps[-1].time, last.bar, period_end, m1.spreads[k] if k >= 0 else 0)
    rows = element_rows(ctx._kinds, ctx._used, ctx._final)
    orders = sorted(broker.events, key=lambda e: e.time)  # stable: then the order they happened
    return EngineResult(trades=broker.trades, elements=rows, orders=orders, signals=ctx._signals)
