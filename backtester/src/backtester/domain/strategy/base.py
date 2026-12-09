"""What a strategy type is, and the context it sees the run through (B1-strategy-sdk AC-9, AC-11,
AC-16, D-2; plan 1.7).

The engine calls `setup` once, then `on_step` once per close time with every bar closing then,
lowest timeframe first. The context is the strategy's only window on the run; nothing in it tells
a backtest from a live or signal run.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import ClassVar, Literal, Protocol

from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.elements import ChartElement, Value
from backtester.domain.strategy.params import StrategyParams

Position = Literal["long", "short"] | None


class Rng(Protocol):
    """A random number generator seeded only from the run's seed (B1-walking-skeleton D-8)."""

    def random(self) -> float: ...


class DatasetView(Protocol):
    """One listed dataset, read with the step time as the known time (B1-reference-data AC-23,
    AC-49; B1-strategy-sdk AC-22)."""

    def row(self, *key: object) -> dict[str, object] | None:
        """The key's row valid at the known time: column → value, times as UTC datetimes; None
        when there is none (AC-24, AC-25)."""
        ...

    def events(self, start: datetime, end: datetime) -> list[dict[str, object]]:
        """Events with `start ≤ time < end` published by the known time (AC-26)."""
        ...


class OrderRefused(Exception):
    """An order that would leave a second position open (B1-walking-skeleton AC-27)."""


class Context(Protocol):
    """The run as the strategy sees it (AC-11). Reading bars, the position or a dataset, placing
    an order, or recording during `setup` raises (AC-12)."""

    @property
    def params(self) -> StrategyParams: ...

    @property
    def instrument(self) -> Instrument: ...

    @property
    def timeframes(self) -> tuple[Timeframe, ...]:
        """The run's timeframes, lowest first."""
        ...

    @property
    def time(self) -> datetime | None:
        """The step time (UTC); None during `setup`."""
        ...

    def bars(self, tf: Timeframe) -> Sequence[Bar]:
        """The bars of `tf` closed at or before the step time, oldest first; a later bar raises
        IndexError (AC-16)."""
        ...

    @property
    def position(self) -> Position:
        """The open position; an order fills when the lowest timeframe's bar opening at or after
        its step time closes (AC-19)."""
        ...

    def buy(self) -> None:
        """A market buy of the run's volume (AC-19)."""
        ...

    def sell(self) -> None:
        """A market sell of the run's volume (AC-19)."""
        ...

    def close(self) -> None:
        """Close the open position at the next fill."""
        ...

    def dataset(self, name: str) -> DatasetView:
        """A dataset the config lists; any other raises `DatasetNotListed` (B1-reference-data
        AC-21, AC-28)."""
        ...

    @property
    def rng(self) -> Rng: ...

    def record(self, name: str, value: Value) -> None:
        """Store `value` as the value of the declared element `name` used at this step: a number
        for `line` and `level`, a `Zone` or a `Marker` (AC-34). A wrong shape, a number that is
        not finite or a name recorded twice in one step raises (AC-35)."""
        ...

    def revise(self, name: str, time: datetime, value: Value | None) -> None:
        """Set the final value of the declared element `name` at the step `time`, this one or an
        earlier one, to `value`, or to no value with None; the last revision counts (AC-36,
        AC-37)."""
        ...


class Strategy:
    """One strategy type: an id, a version, a description, a parameter schema, its timeframe rule,
    and `setup` and `on_step`."""

    type_id: ClassVar[str]
    # An integer from 1, raised when a logic change changes results (B1-strategy-sdk D-8).
    version: ClassVar[int]
    description: ClassVar[str] = ""
    Params: ClassVar[type[StrategyParams]]
    # The fewest and most timeframes a config may list (B1-strategy-sdk AC-4).
    timeframe_count: ClassVar[tuple[int, int]] = (1, 1)

    def __init__(self, params: StrategyParams) -> None:
        self.params = params

    @classmethod
    def chart_elements(cls, params: StrategyParams) -> list[ChartElement]:
        """The elements a run with `params` may record, in legend order (AC-33, D-10)."""
        return []

    def setup(self, ctx: Context) -> None:
        """Called once before the first step."""

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        """Called once per step with the bars closing at the step time, lowest timeframe first."""
        raise NotImplementedError
