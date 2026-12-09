"""The step loop: `setup` once, then per step the fills, the bars closed by the step time and
`on_step`; an open position closes at the end (B1-strategy-sdk AC-9, AC-11–AC-13, AC-16, AC-19–
AC-22, AC-34–AC-38; B1-walking-skeleton AC-23–AC-27, AC-32)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import overload

from backtester.domain.execution.simulated import Order, SimulatedBroker, Trade
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.steps import Step, lowest_first
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.asof import AsOfDataset, DatasetNotListed
from backtester.domain.strategy.base import DatasetView, Position, Rng, Strategy
from backtester.domain.strategy.elements import (
    ChartElement,
    ElementRow,
    Value,
    check_value,
    element_rows,
)
from backtester.domain.strategy.params import StrategyParams

ENGINE_VERSION = "1"


@dataclass(frozen=True)
class EngineResult:
    """The run's closed trades, oldest first, and its element rows (AC-38)."""

    trades: list[Trade]
    elements: list[ElementRow]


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
        broker: SimulatedBroker,
        rng: Rng,
        params: StrategyParams,
        instrument: Instrument,
        datasets: Mapping[str, AsOfDataset],
        elements: Sequence[ChartElement],
        step_times: set[datetime],
    ) -> None:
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

    def bars(self, tf: Timeframe) -> Sequence[Bar]:
        self._now("bars")
        view = self._views.get(tf)
        if view is None:
            raise KeyError(f"{tf} is not a timeframe of this run")
        return view

    @property
    def position(self) -> Position:
        self._now("position")
        return self._broker.position

    def _place(self, order: Order) -> None:
        self._broker.place(order, self._now(order))

    def buy(self) -> None:
        self._place("buy")

    def sell(self) -> None:
        self._place("sell")

    def close(self) -> None:
        self._place("close")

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


def run_engine(
    strategy: Strategy,
    bars: Mapping[Timeframe, Sequence[ClosedBar]],
    steps: Sequence[Step],
    instrument: Instrument,
    volume: float,
    spread_points: int,
    seed: int,
    make_rng: Callable[[int], Rng],
    datasets: Mapping[str, AsOfDataset],
    elements: Sequence[ChartElement] = (),
) -> EngineResult:
    """The run's closed trades and element rows. Raises StrategyFailed.

    `bars` holds each timeframe's closed bars, `steps` the run's steps (`steps()`). The strategy
    reads `datasets` as of each step time (AC-22) and records only the declared `elements`,
    already checked (AC-46).
    """
    if not steps:
        return EngineResult(trades=[], elements=[])
    tfs = lowest_first(list(bars))
    lowest = tfs[0]
    broker = SimulatedBroker(instrument, volume, spread_points)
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
    )
    try:
        strategy.setup(ctx)
    except Exception as e:
        raise StrategyFailed(strategy.type_id, None, _error_text(e)) from e
    for step in steps:
        for c in step.closed:
            if c.tf is lowest:
                broker.fill(c.bar)
            views[c.tf]._len += 1
        ctx._start_step(step.time)
        try:
            strategy.on_step(ctx, step.closed)
        except Exception as e:
            raise StrategyFailed(strategy.type_id, step.time, _error_text(e)) from e
    if bars[lowest]:
        broker.finish(bars[lowest][-1].bar)
    rows = element_rows(ctx._kinds, ctx._used, ctx._final)
    return EngineResult(trades=broker.trades, elements=rows)
