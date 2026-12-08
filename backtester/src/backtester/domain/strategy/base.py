"""What a strategy type is, and what it sees on each bar (B1-walking-skeleton AC-23, AC-32).

`B1-strategy-sdk` replaces this with the final strategy interface (spec 3.2).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar, Literal, Protocol

from pydantic import BaseModel

from backtester.domain.market.broker import Bar

Position = Literal["long", "short"] | None


class Rng(Protocol):
    """A random number generator seeded only from the run's seed (D-8)."""

    def random(self) -> float: ...


@dataclass(frozen=True)
class Recorded:
    """One value of the line `name` at the open time of the bar it was recorded on
    (B1-minimal-chart AC-2)."""

    name: str
    time_utc: datetime
    value: float


class DatasetView(Protocol):
    """One listed dataset, read at the bar's known time: its open time plus its timeframe's
    length (B1-reference-data AC-23, AC-49). `B1-strategy-sdk` may rename these."""

    def row(self, *key: object) -> dict[str, object] | None:
        """The key's row valid at the known time: column → value, times as UTC datetimes; None
        when there is none (AC-24, AC-25)."""
        ...

    def events(self, start: datetime, end: datetime) -> list[dict[str, object]]:
        """Events with `start ≤ time < end` published by the known time (AC-26)."""
        ...


class OrderRefused(Exception):
    """An order that would leave a second position open (AC-27)."""


class Context(Protocol):
    """The run as the strategy sees it on bar `i`."""

    @property
    def bars(self) -> Sequence[Bar]:
        """Bars 0…i; a later bar raises IndexError (AC-23)."""
        ...

    @property
    def position(self) -> Position:
        """The open position after this bar's open; orders placed on this bar fill at the next."""
        ...

    @property
    def rng(self) -> Rng: ...

    @property
    def params(self) -> BaseModel: ...

    def buy(self) -> None:
        """A market buy of the run's volume, filled at the next bar's open (AC-24)."""
        ...

    def sell(self) -> None:
        """A market sell of the run's volume, filled at the next bar's open (AC-24)."""
        ...

    def close(self) -> None:
        """Close the open position at the next bar's open."""
        ...

    def dataset(self, name: str) -> DatasetView:
        """A dataset the config lists; any other raises `DatasetNotListed` (B1-reference-data
        AC-21, AC-28)."""
        ...

    def record(self, name: str, value: float) -> None:
        """Store `value` as the line `name` at this bar (B1-minimal-chart AC-2, D-2).

        Raises ValueError for a value that is not a finite number, or a name recorded twice on
        one bar (AC-3).
        """
        ...


class Strategy:
    """One strategy type: an id, a version, a parameter schema and `on_bar`."""

    type_id: ClassVar[str]
    version: ClassVar[str]
    Params: ClassVar[type[BaseModel]]

    def __init__(self, params: BaseModel) -> None:
        self.params = params

    def on_bar(self, ctx: Context) -> None:
        raise NotImplementedError
