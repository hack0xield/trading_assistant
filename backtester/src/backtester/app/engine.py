"""The bar loop: hands bars 0…i to the strategy, fills its orders, closes at the end
(B1-walking-skeleton AC-23–AC-27, AC-32)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import overload

from pydantic import BaseModel

from backtester.domain.execution.simulated import SimulatedBroker, Trade
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.strategy.base import Position, Rng, Strategy

ENGINE_VERSION = "1"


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


class _Context:
    def __init__(self, view: BarView, broker: SimulatedBroker, rng: Rng, params: BaseModel) -> None:
        self._view = view
        self._broker = broker
        self._rng = rng
        self._params = params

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


def _error_text(e: Exception) -> str:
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
) -> list[Trade]:
    """The run's closed trades, oldest first. Raises StrategyFailed."""
    if not bars:
        return []
    broker = SimulatedBroker(instrument, volume, spread_points)
    view = BarView(bars)
    ctx = _Context(view, broker, make_rng(seed), strategy.params)
    for i, bar in enumerate(bars):
        broker.fill(bar)
        view._advance(i)
        try:
            strategy.on_bar(ctx)
        except Exception as e:
            raise StrategyFailed(strategy.type_id, bar.time_utc, _error_text(e)) from e
    broker.finish(bars[-1])
    return broker.trades
