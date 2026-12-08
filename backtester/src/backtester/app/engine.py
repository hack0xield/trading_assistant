"""The bar loop: hands bars 0…i to the strategy, fills its orders, keeps its recorded values,
closes at the end (B1-walking-skeleton AC-23–AC-27, AC-32; B1-minimal-chart AC-2, AC-3)."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import overload

from pydantic import BaseModel

from backtester.domain.execution.simulated import SimulatedBroker, Trade
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.asof import AsOfDataset, DatasetNotListed
from backtester.domain.strategy.base import DatasetView, Position, Recorded, Rng, Strategy

ENGINE_VERSION = "1"


@dataclass(frozen=True)
class EngineResult:
    """The run's closed trades and recorded values, both oldest first."""

    trades: list[Trade]
    elements: list[Recorded]


class StrategyFailed(Exception):
    """The strategy raised on a bar (AC-8). The bar time is UTC; the caller formats it."""

    def __init__(self, type_id: str, bar_time_utc: datetime, error: str) -> None:
        super().__init__(f"strategy {type_id} failed at {bar_time_utc.isoformat()}: {error}")
        self.type_id = type_id
        self.bar_time_utc = bar_time_utc
        self.error = error


class BarView(Sequence[Bar]):
    """Bars 0…i of the run; any later bar raises IndexError (AC-23)."""

    def __init__(self, bars: Sequence[Bar]) -> None:
        self._bars = bars
        self._len = 0

    def _advance(self, i: int) -> None:
        self._len = i + 1

    def __len__(self) -> int:
        return self._len

    @overload
    def __getitem__(self, index: int) -> Bar: ...
    @overload
    def __getitem__(self, index: slice) -> Sequence[Bar]: ...
    def __getitem__(self, index: int | slice) -> Bar | Sequence[Bar]:
        if isinstance(index, slice):
            return [self._bars[k] for k in range(*index.indices(self._len))]
        k = index + self._len if index < 0 else index
        if not 0 <= k < self._len:
            raise IndexError(f"bar {index} is not readable on bar {self._len - 1}")
        return self._bars[k]


class _DatasetView:
    def __init__(self, data: AsOfDataset, ctx: _Context) -> None:
        self._data = data
        self._ctx = ctx

    def row(self, *key: object) -> dict[str, object] | None:
        return self._data.row(key, self._ctx.known)

    def events(self, start: datetime, end: datetime) -> list[dict[str, object]]:
        return self._data.events(start, end, self._ctx.known)


class _Context:
    def __init__(
        self,
        view: BarView,
        broker: SimulatedBroker,
        rng: Rng,
        params: BaseModel,
        tf: Timeframe,
        datasets: Mapping[str, AsOfDataset],
    ) -> None:
        self._view = view
        self._broker = broker
        self._rng = rng
        self._params = params
        self._tf = tf
        self._datasets = {name: _DatasetView(d, self) for name, d in datasets.items()}
        self.elements: list[Recorded] = []
        self._names_on_bar: set[str] = set()
        self.known = datetime.min

    def _start_bar(self) -> None:
        self._names_on_bar.clear()
        self.known = self._view[-1].time_utc + self._tf.bar  # AC-23

    def dataset(self, name: str) -> DatasetView:
        found = self._datasets.get(name)
        if found is None:
            raise DatasetNotListed(name)
        return found

    @property
    def bars(self) -> Sequence[Bar]:
        return self._view

    @property
    def position(self) -> Position:
        return self._broker.position

    @property
    def rng(self) -> Rng:
        return self._rng

    @property
    def params(self) -> BaseModel:
        return self._params

    def buy(self) -> None:
        self._broker.place("buy")

    def sell(self) -> None:
        self._broker.place("sell")

    def close(self) -> None:
        self._broker.place("close")

    def record(self, name: str, value: float) -> None:
        finite = (
            isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)
        )
        if not finite:
            raise ValueError(f"record: {name} = {value} is not a finite number")
        if name in self._names_on_bar:
            raise ValueError(f"record: {name} recorded twice on one bar")
        self._names_on_bar.add(name)
        self.elements.append(Recorded(name, self._view[-1].time_utc, float(value)))


def _error_text(e: Exception) -> str:
    if isinstance(e, DatasetNotListed):
        return str(e)
    text = str(e)
    return f"{type(e).__name__}: {text}" if text else type(e).__name__


def run_engine(
    strategy: Strategy,
    bars: Sequence[Bar],
    instrument: Instrument,
    volume: float,
    spread_points: int,
    seed: int,
    make_rng: Callable[[int], Rng],
    *,
    tf: Timeframe,
    datasets: Mapping[str, AsOfDataset],
) -> EngineResult:
    """The run's closed trades and recorded values. Raises StrategyFailed.

    The strategy reads `datasets` as of each bar's known time (B1-reference-data AC-23).
    """
    if not bars:
        return EngineResult(trades=[], elements=[])
    broker = SimulatedBroker(instrument, volume, spread_points)
    view = BarView(bars)
    ctx = _Context(view, broker, make_rng(seed), strategy.params, tf, datasets)
    for i, bar in enumerate(bars):
        broker.fill(bar)
        view._advance(i)
        ctx._start_bar()
        try:
            strategy.on_bar(ctx)
        except Exception as e:
            raise StrategyFailed(strategy.type_id, bar.time_utc, _error_text(e)) from e
    broker.finish(bars[-1])
    return EngineResult(trades=broker.trades, elements=ctx.elements)
