"""The step loop: `setup` once, then per step the M1 bars closed by the step time through the
broker, the bars closed by the step time and `on_step`; at the end pending orders are cancelled
and an open position closes (B1-strategy-sdk AC-9, AC-11–AC-13, AC-16, AC-21, AC-22, AC-34–AC-38;
B1-walking-skeleton AC-23, AC-32; B1-execution AC-1, AC-2, AC-5, AC-7–AC-9, AC-33, AC-36, AC-56).

`Engine` takes one step at a time, so a backtest, a live run and a signal run run the same loop
(ARCH-4.4). A step with `trade` false is a warm-up step: the strategy sees it, but its order
calls, signals and chart values are dropped (B3-live-runner AC-10, D-5).
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol, overload

from backtester.domain.execution.broker import (
    KEEP,
    Broker,
    Kind,
    OrderEvent,
    OrderInfo,
    PositionInfo,
    Side,
    Trade,
    _Keep,
    check_tag,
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
_OrderArg = float | datetime | str | None  # `volume`, `sl`, `tp`, `expires`, `oco` or `tag`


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


class OrderBroker(Protocol):
    """What the step loop and the strategy's context use of a broker: the simulated `Broker`, or
    a broker that sends the orders to MT5 (B3-live-runner D-3, D-4). `events` and `trades` are
    what it recorded, oldest first."""

    events: list[OrderEvent]
    trades: list[Trade]

    @property
    def position(self) -> PositionInfo | None: ...

    @property
    def positions(self) -> list[PositionInfo]:
        """The open positions, oldest first."""
        ...

    @property
    def account_mode(self) -> Literal["netting", "hedging"]: ...

    @property
    def account(self) -> AccountInfo: ...

    @property
    def pending(self) -> list[OrderInfo]: ...

    def place(
        self,
        kind: Kind,
        side: Side,
        time: datetime,
        *,
        volume: float | None = None,
        price: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        expires: datetime | None = None,
        oco: str | None = None,
        tag: str | None = None,
    ) -> int: ...

    def close(
        self, time: datetime, volume: float | None = None, position: int | None = None
    ) -> int: ...

    def set_stops(
        self, time: datetime, sl: float | None, tp: float | None, position: int | None = None
    ) -> None: ...

    def cancel(self, order_id: int, time: datetime) -> None: ...

    def change(
        self,
        order_id: int,
        time: datetime,
        *,
        price: float | _Keep = KEEP,
        sl: float | None | _Keep = KEEP,
        tp: float | None | _Keep = KEEP,
        expires: datetime | None | _Keep = KEEP,
    ) -> None: ...

    def on_bar(
        self,
        time: datetime,
        open_: float,
        high: float,
        low: float,
        close: float,
        spread: int = 0,
    ) -> None: ...

    def charge_swaps(self, until: datetime) -> None: ...

    def finish(
        self, last_step_time: datetime, last_bar: Bar, period_end: datetime, last_spread: int = 0
    ) -> None: ...


class BarView(Sequence[Bar]):
    """The closed bars of one timeframe so far; any later bar raises IndexError (AC-16)."""

    def __init__(self) -> None:
        self._bars: list[Bar] = []

    def __len__(self) -> int:
        return len(self._bars)

    @overload
    def __getitem__(self, index: int) -> Bar: ...
    @overload
    def __getitem__(self, index: slice) -> Sequence[Bar]: ...
    def __getitem__(self, index: int | slice) -> Bar | Sequence[Bar]:
        if isinstance(index, slice):
            return self._bars[index]
        n = len(self._bars)
        k = index + n if index < 0 else index
        if not 0 <= k < n:
            raise IndexError(f"bar {index} is not closed yet: {n} bars are")
        return self._bars[k]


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
        broker: OrderBroker,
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
        self._trading = True
        self._trade_from: datetime | None = None  # the first step that trades
        self._dropped = 0  # order calls dropped while not trading

    def _start_step(self, time: datetime, trade: bool) -> None:
        self._time = time
        self._trading = trade
        if trade and self._trade_from is None:
            self._trade_from = time

    def _view(self, tf: Timeframe) -> BarView:
        """The view of `tf`, added in lowest-first order the first time a bar of `tf` closes."""
        view = self._views.get(tf)
        if view is None:
            self._views[tf] = view = BarView()
            self._views = {t: self._views[t] for t in lowest_first(list(self._views))}
            self._tfs = tuple(self._views)
        return view

    def _drop(self, what: str) -> int | None:
        """While not trading, a negative ID for a dropped order call (AC-10); else None."""
        self._now(what)
        if self._trading:
            return None
        self._dropped += 1
        return -self._dropped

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
        if self._broker.account_mode == "hedging":
            raise RuntimeError("position is not available with account.mode hedging: use positions")
        return self._broker.position

    @property
    def positions(self) -> list[PositionInfo]:
        self._now("positions")
        return self._broker.positions

    @property
    def account_mode(self) -> Literal["netting", "hedging"]:
        return self._broker.account_mode

    def _named(self, what: str, position: int | None) -> None:
        """A `close` or `set_stops` names an open position, and in `hedging` mode must (AC-9,
        AC-10)."""
        if position is None:
            if self._broker.account_mode == "hedging":
                raise ValueError(f"{what}: position is needed with account.mode hedging")
            return
        if isinstance(position, bool) or not isinstance(position, int):
            raise ValueError(f"{what}: position must be a position ID, got {position!r}")
        if position not in {p.id for p in self._broker.positions}:
            raise ValueError(f"{what}: position {position} is not an open position")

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
        tag: str | None = None,
    ) -> int:
        dropped = self._drop(what)
        if dropped is not None:
            return dropped
        time = self._now(what)
        if volume is None and self._sizing.mode != "fixed":
            raise ValueError(f"volume is needed with risk mode {self._sizing.mode}")  # AC-43
        if expires is not None and not (isinstance(expires, datetime) and expires.tzinfo):
            raise ValueError(f"expires must be a UTC time, got {expires!r}")
        if oco is not None and not (isinstance(oco, str) and oco):
            raise ValueError(f"oco must be a text, got {oco!r}")
        check_tag(tag)  # AC-7
        return self._broker.place(
            kind,
            side,
            time,
            volume=volume,
            price=price,
            sl=sl,
            tp=tp,
            expires=expires,
            oco=oco,
            tag=tag,
        )

    def buy(
        self,
        *,
        volume: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        tag: str | None = None,
    ) -> int:
        return self._place("buy", "market", "buy", volume=volume, sl=sl, tp=tp, tag=tag)

    def sell(
        self,
        *,
        volume: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        tag: str | None = None,
    ) -> int:
        return self._place("sell", "market", "sell", volume=volume, sl=sl, tp=tp, tag=tag)

    def buy_limit(self, price: float, **kw: _OrderArg) -> int:
        return self._place("buy_limit", "limit", "buy", price, **kw)  # type: ignore[arg-type]

    def sell_limit(self, price: float, **kw: _OrderArg) -> int:
        return self._place("sell_limit", "limit", "sell", price, **kw)  # type: ignore[arg-type]

    def buy_stop(self, price: float, **kw: _OrderArg) -> int:
        return self._place("buy_stop", "stop", "buy", price, **kw)  # type: ignore[arg-type]

    def sell_stop(self, price: float, **kw: _OrderArg) -> int:
        return self._place("sell_stop", "stop", "sell", price, **kw)  # type: ignore[arg-type]

    def close(self, volume: float | None = None, position: int | None = None) -> int:
        dropped = self._drop("close")
        if dropped is not None:
            return dropped
        self._named("close", position)
        return self._broker.close(self._now("close"), volume, position)

    def cancel(self, order_id: int) -> None:
        if self._drop("cancel") is None:
            self._broker.cancel(order_id, self._now("cancel"))

    def change(self, order_id: int, **changes: float | datetime | None) -> None:
        if self._drop("change") is not None:
            return
        time = self._now("change")
        unknown = sorted(set(changes) - _CHANGEABLE)
        if unknown:
            raise ValueError(f"change: unknown {', '.join(unknown)}: price, sl, tp or expires")
        expires = changes.get("expires")
        if expires is not None and not (isinstance(expires, datetime) and expires.tzinfo):
            raise ValueError(f"expires must be a UTC time, got {expires!r}")
        self._broker.change(order_id, time, **changes)  # type: ignore[arg-type]

    def set_stops(self, sl: float | None, tp: float | None, position: int | None = None) -> None:
        if self._drop("set_stops") is None:
            self._named("set_stops", position)
            self._broker.set_stops(self._now("set_stops"), sl, tp, position)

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
        if self._trading:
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
        if not self._trading:
            return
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
        if not self._trading:
            return
        kind = self._kind("revise", name)
        if time > now:
            raise ValueError(f"revise: {name} at {time.isoformat()}: after the current step")
        if time not in self._step_times:
            raise ValueError(f"revise: {name} at {time.isoformat()}: not a step time of the run")
        if self._trade_from is not None and time < self._trade_from:
            return  # a warm-up step: the run stores no element there (D-5)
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


def _idle(broker: OrderBroker) -> bool:
    """No pending order and no stop loss or take profit: an M1 bar can change nothing."""
    if broker.pending:
        return False
    return all(p.sl is None and p.tp is None for p in broker.positions)


def _feed(broker: OrderBroker, m1: M1Columns, start: int, until: datetime) -> int:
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


class Engine:
    """One run's loop, a step at a time: `setup()` once, `step()` per step, `finish()` after a
    backtest's last step, and `result()` at any time (B3-live-runner D-4, D-5). Raises
    StrategyFailed.

    `broker` fills the orders: the simulated `Broker` (backtest and signal run) or one that sends
    them to MT5 (live run); it applies `costs`, which the engine keeps for its caller. The
    strategy reads `datasets` as of each step time (AC-22) and records only the declared
    `elements`, already checked (AC-46); `sizing` is the config's `risk` and `rules_at` gives
    the symbol's `volume_rules` as of a step time (B1-shared-parts AC-15, AC-43, AC-44).
    `timeframes` are the run's; any left out are added when their first bar closes.
    """

    def __init__(
        self,
        strategy: Strategy,
        instrument: Instrument,
        sizing: Sizing,
        costs: CostSettings,
        seed: int,
        make_rng: Callable[[int], Rng],
        datasets: Mapping[str, AsOfDataset],
        elements: Sequence[ChartElement] = (),
        *,
        broker: OrderBroker,
        rule: ServerTimeRule | None,
        daily_close: DailyClose | None,
        rules_at: Callable[[datetime], VolumeRules] | None,
        timeframes: Sequence[Timeframe] = (),
    ) -> None:
        self.broker = broker
        self.costs = costs
        self._strategy = strategy
        self._last_step: datetime | None = None
        self._ctx = _Context(
            {tf: BarView() for tf in lowest_first(list(timeframes))},
            broker,
            make_rng(seed),
            strategy.params,
            instrument,
            datasets,
            elements,
            set(),
            rule,
            daily_close,
            sizing,
            rules_at,
        )

    def setup(self) -> None:
        try:
            self._strategy.setup(self._ctx)
        except Exception as e:
            raise StrategyFailed(self._strategy.type_id, None, _error_text(e)) from e

    def step(self, step: Step, m1: Sequence[Bar], trade: bool) -> None:
        """Give the broker `m1`, the M1 bars closed since the step before, oldest first (AC-9),
        then the strategy `step`. With `trade` false the strategy's order calls, signals and
        chart values are dropped; the broker still gets the bars (B3-live-runner AC-10)."""
        broker = self.broker
        i, end = 0, len(m1)
        while i < end:
            if _idle(broker):  # as `_feed`: only the last bar can matter
                i = end - 1
            b = m1[i]
            broker.on_bar(b.time_utc, b.open, b.high, b.low, b.close, b.spread)
            i += 1
        self._act(step, trade, swaps=True)

    def _act(self, step: Step, trade: bool, *, swaps: bool) -> None:
        """The strategy's part of a step, once its M1 bars reached the broker. `swaps` charges
        the day ends up to the step time first, so the account at a day-end step includes them."""
        ctx = self._ctx
        for c in step.closed:
            ctx._view(c.tf)._bars.append(c.bar)
        if swaps:
            self.broker.charge_swaps(step.time)
        ctx._step_times.add(step.time)
        ctx._start_step(step.time, trade)
        self._last_step = step.time
        try:
            self._strategy.on_step(ctx, step.closed)
        except Exception as e:
            raise StrategyFailed(self._strategy.type_id, step.time, _error_text(e)) from e

    def finish(self, last_bar: Bar, period_end: datetime, last_spread: int = 0) -> None:
        """End a backtest after its last step: pending orders expire or are cancelled and the
        open positions close at `last_bar`, the lowest timeframe's last bar (`Broker.finish`)."""
        if self._last_step is None:
            raise ValueError("finish needs a step first")
        self.broker.finish(self._last_step, last_bar, period_end, last_spread)

    def result(self) -> EngineResult:
        """What the run recorded so far; it needs no `finish`."""
        ctx = self._ctx
        rows = element_rows(ctx._kinds, ctx._used, ctx._final)
        orders = sorted(self.broker.events, key=lambda e: e.time)  # stable: then as they happened
        return EngineResult(
            trades=list(self.broker.trades),
            elements=rows,
            orders=orders,
            signals=list(ctx._signals),
        )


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
    trade_from: datetime | None = None,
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
    (B1-shared-parts AC-15, AC-43, AC-44). Steps before `trade_from` are warm-up steps: the
    strategy sees them, but nothing it orders or records there is kept (B3-live-runner AC-10,
    AC-24, D-5).
    """
    if not steps:
        return EngineResult(trades=[], elements=[], orders=[], signals=[])
    tfs = lowest_first(list(bars))
    lowest = tfs[0]
    broker = Broker(
        instrument, sizing.volume or 1.0, costs, terms_at=terms_at, rule=rule, account=account
    )
    engine = Engine(
        strategy,
        instrument,
        sizing,
        costs,
        seed,
        make_rng,
        datasets,
        elements,
        broker=broker,
        rule=rule,
        daily_close=daily_close,
        rules_at=rules_at,
        timeframes=tfs,
    )
    engine.setup()
    month_ends = m1.month_ends
    done, month = 0, 0
    for step in steps:
        done = _feed(broker, m1, done, step.time)
        while month < len(month_ends) and month_ends[month][0] <= done:
            progress(f"processed {month_ends[month][1]}")
            month += 1
        # the account at a day-end step includes its swap; not at the last step, whose day end
        # falls after the end-of-run close (recorded at the last bar's open)
        trade = trade_from is None or step.time >= trade_from
        engine._act(step, trade, swaps=step is not steps[-1])
    for _, name in month_ends[month:]:  # bars after the last step change nothing
        progress(f"processed {name}")
    if bars[lowest]:
        last = bars[lowest][-1]
        # the M1 bar whose close ends the lowest timeframe's last bar (plan 1.5)
        k = bisect_left(m1.times, to_ms(last.close_utc)) - 1
        engine.finish(last.bar, period_end, m1.spreads[k] if k >= 0 else 0)
    return engine.result()
