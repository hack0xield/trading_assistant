"""What a strategy type is, and the context it sees the run through (B1-strategy-sdk AC-9, AC-11,
AC-16, D-2; plan 1.7; B1-execution AC-1, AC-2, AC-36).

The engine calls `setup` once, then `on_step` once per close time with every bar closing then,
lowest timeframe first. The context is the strategy's only window on the run; nothing in it tells
a backtest from a live or signal run.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import ClassVar, Literal, Protocol

from backtester.domain.execution.broker import OrderInfo, PositionInfo, Trade
from backtester.domain.execution.costs import AccountInfo
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar, DailyClose, ServerTimeRule
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.elements import ChartElement, Value
from backtester.domain.strategy.params import StrategyParams
from backtester.domain.strategy.parts.sizing import Size, VolumeRules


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


class Context(Protocol):
    """The run as the strategy sees it (AC-11). Reading bars, the position, the orders, the trades
    or a dataset, an order call, or recording during `setup` raises (AC-12; B1-execution AC-5).

    Orders fill on the run's M1 bars: an order placed at step time `T` is first considered on the
    first M1 bar opening at or after `T`, and each step sees every M1 bar closed by its time
    (B1-execution AC-8, AC-9). `volume` defaults to the config's `risk.volume`; under the modes
    `percent` and `money` it is needed (B1-shared-parts AC-43). Prices, `sl`, `tp` and `volume`
    must be finite numbers above 0, and `expires` (UTC) after the step time; a wrong
    call raises ValueError (AC-3, AC-4). Each order call returns the order's ID, from 1 (AC-6)."""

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

    @property
    def server_time(self) -> ServerTimeRule | None:
        """The broker profile's server time rule; also in `setup` (B1-mz-e50-core D-10)."""
        ...

    @property
    def daily_close(self) -> DailyClose | None:
        """The broker profile's rollover, None when it has none; also in `setup` (D-10)."""
        ...

    def bars(self, tf: Timeframe) -> Sequence[Bar]:
        """The bars of `tf` closed at or before the step time, oldest first; a later bar raises
        IndexError (AC-16)."""
        ...

    @property
    def volume_rules(self) -> VolumeRules:
        """The symbol's `contract_size`, `volume_min` and `volume_step` as of the step time; in
        `setup` it raises (B1-shared-parts AC-44)."""
        ...

    def size(self, entry: float, stop: float | None) -> Size:
        """The volume for an entry at `entry` with a stop at `stop` by the config's `risk`: its
        `volume` for `fixed`, else the volume that risks `percent` of the balance or `money`,
        rounded down to the `volume_step`, or no volume and a reason (AC-15, AC-16)."""
        ...

    @property
    def position(self) -> PositionInfo | None:
        """The open position, at most one, long or short (B1-execution AC-2, D-3); with
        `account_mode` `hedging` it raises, naming `positions` (B1-independent-positions AC-8)."""
        ...

    @property
    def positions(self) -> list[PositionInfo]:
        """The open positions, oldest first, each with its `id`; in `netting` mode the one
        position or none (B1-independent-positions AC-4)."""
        ...

    @property
    def account_mode(self) -> Literal["netting", "hedging"]:
        """The config's `account.mode`; also in `setup` (B1-independent-positions D-4)."""
        ...

    @property
    def account(self) -> AccountInfo:
        """Balance, equity, used and free margin in USD at the step time (B1-costs-margin AC-18);
        in `setup` it raises."""
        ...

    def buy(
        self,
        *,
        volume: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        tag: str | None = None,
    ) -> int:
        """A market buy at the ask open of the next M1 bar (B1-execution AC-10). Every entry call
        takes an optional `tag` of 1 to 40 characters, which the position its fill opens carries
        (B1-independent-positions AC-6, AC-7)."""
        ...

    def sell(
        self,
        *,
        volume: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        tag: str | None = None,
    ) -> int:
        """A market sell at the bid open of the next M1 bar (B1-execution AC-10)."""
        ...

    def buy_limit(
        self,
        price: float,
        *,
        volume: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        expires: datetime | None = None,
        oco: str | None = None,
        tag: str | None = None,
    ) -> int:
        """A buy at `price` or lower (B1-execution AC-11); `oco` names a one-cancels-other group
        (AC-16)."""
        ...

    def sell_limit(
        self,
        price: float,
        *,
        volume: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        expires: datetime | None = None,
        oco: str | None = None,
        tag: str | None = None,
    ) -> int:
        """A sell at `price` or higher (B1-execution AC-11)."""
        ...

    def buy_stop(
        self,
        price: float,
        *,
        volume: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        expires: datetime | None = None,
        oco: str | None = None,
        tag: str | None = None,
    ) -> int:
        """A buy once the ask reaches `price` (B1-execution AC-12)."""
        ...

    def sell_stop(
        self,
        price: float,
        *,
        volume: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        expires: datetime | None = None,
        oco: str | None = None,
        tag: str | None = None,
    ) -> int:
        """A sell once the bid reaches `price` (B1-execution AC-12)."""
        ...

    def close(self, volume: float | None = None, position: int | None = None) -> int:
        """Close `volume` lots, or the whole position, at the next M1 open (B1-execution AC-19,
        AC-20). `position` is the ID of an open position, needed with `account_mode` `hedging`
        (B1-independent-positions AC-9, AC-10)."""
        ...

    def cancel(self, order_id: int) -> None:
        """Cancel a pending order at once (B1-execution AC-17)."""
        ...

    def change(self, order_id: int, **changes: float | datetime | None) -> None:
        """Change a pending order's `price`, `sl`, `tp` or `expires` at once; None removes a
        stop or the expiry (B1-execution AC-17)."""
        ...

    def set_stops(self, sl: float | None, tp: float | None, position: int | None = None) -> None:
        """Replace the open position's stop loss and take profit, None removing one; with no
        position open it raises ValueError (B1-execution AC-22, 6.12). `position` as for
        `close`."""
        ...

    @property
    def orders(self) -> list[OrderInfo]:
        """The pending orders, in the order placed."""
        ...

    @property
    def trades(self) -> list[Trade]:
        """The closed trades, oldest first."""
        ...

    def signal(self, name: str, price: float | None = None, text: str | None = None) -> None:
        """Record a signal at the step time: a name of 1 to 40 characters, a finite price and a
        text of at most 200 characters, neither with a control character (B1-execution AC-36,
        AC-37)."""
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
    # When set, a config lists exactly these timeframes, in any order (B1-mz-e50-core D-10).
    required_timeframes: ClassVar[tuple[Timeframe, ...]] = ()
    # The datasets a config that leaves `datasets` out reads, each `<name>` or `<name>@<n>`
    # (fixes-2026-12-13 D-7).
    default_datasets: ClassVar[tuple[str, ...]] = ()
    # Whether the run's broker profile must have a `daily_close` (D-10).
    needs_daily_close: ClassVar[bool] = False
    # Whether a config may set `risk.mode` to `percent` or `money` (B1-shared-parts AC-18).
    sizes_by_risk: ClassVar[bool] = False
    # Whether a config may set `account.mode` to `hedging` (B1-independent-positions AC-3, D-4).
    supports_hedging: ClassVar[bool] = False

    def __init__(self, params: StrategyParams) -> None:
        self.params = params

    @classmethod
    def chart_elements(cls, params: StrategyParams) -> list[ChartElement]:
        """The elements a run with `params` may record, in legend order (AC-33, D-10)."""
        return []

    @classmethod
    def config_problem(
        cls,
        instruments: list[str],
        datasets: list[str],
        *,
        risk_mode: str,
        account_mode: str,
        params: StrategyParams,
    ) -> tuple[str, str] | None:
        """The config's field and message when its instruments, dataset names, risk mode or
        parameters break the type's rules, else None; run after the generic checks
        (B1-mz-e50-core D-10; B1-shared-parts AC-31, AC-35)."""
        return None

    def setup(self, ctx: Context) -> None:
        """Called once before the first step."""

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        """Called once per step with the bars closing at the step time, lowest timeframe first."""
        raise NotImplementedError
