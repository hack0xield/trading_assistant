"""Strategy types used only by tests (B1-strategy-sdk plan 1.12)."""

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import ClassVar, Literal

from pydantic import Field

from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.elements import ChartElement
from backtester.domain.strategy.params import StrategyParams
from backtester.domain.strategy.parts.exits import Exits
from backtester.domain.strategy.parts.filters import EntryFilters
from backtester.domain.strategy.parts.params import ExitParams, SessionParams, VolatilityParams
from backtester.domain.strategy.registry import STRATEGY_TYPES


class NoParams(StrategyParams):
    pass


class MultiFrame(Strategy):
    """Takes one to three timeframes and does nothing."""

    type_id = "multi_frame"
    version = 1
    Params = NoParams
    timeframe_count = (1, 3)

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        pass


class TwoFrames(MultiFrame):
    """Takes exactly two timeframes."""

    type_id = "two_frames"
    timeframe_count = (2, 2)


class StepScript(Strategy):
    """Places the orders of `script[step time]` and notes what each step showed it."""

    type_id = "step_script"
    version = 1
    Params = NoParams
    timeframe_count = (1, 3)

    def __init__(
        self, params: NoParams | None = None, script: dict[datetime, list[str]] | None = None
    ) -> None:
        super().__init__(params or NoParams())
        self.script = script or {}
        self.seen: list[tuple[datetime | None, tuple[str, ...], str | None]] = []

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        side = None if ctx.position is None else ctx.position.side
        self.seen.append((ctx.time, tuple(str(c.tf) for c in closed), side))
        for order in self.script.get(ctx.time, []):  # type: ignore[arg-type]
            getattr(ctx, order)()


# Types that break the parameter rules (B1-strategy-sdk AC-27, AC-28, D-6, D-8)


def bad_type(type_id: str, params: type[StrategyParams], version: object = 1) -> type[Strategy]:
    """A copy of `MultiFrame` with its own id, parameters and version."""
    attrs = {"type_id": type_id, "Params": params, "version": version}
    return type(type_id.title().replace("_", ""), (MultiFrame,), attrs)


def cat(name: str) -> dict:
    return {"x-category": name}


class NoDescription(StrategyParams):
    n: int = Field(1, ge=1, le=5, json_schema_extra=cat("Entry"))


class NoCategory(StrategyParams):
    n: int = Field(1, ge=1, le=5, description="n")


class EmptyCategory(StrategyParams):
    n: int = Field(1, ge=1, le=5, description="n", json_schema_extra=cat(""))


class NoDefault(StrategyParams):
    n: int = Field(ge=1, le=5, description="n", json_schema_extra=cat("Entry"))


class NoMaximum(StrategyParams):
    n: float = Field(1.0, ge=0, description="n", json_schema_extra=cat("Entry"))


class NoMinimum(StrategyParams):
    n: int = Field(1, le=5, description="n", json_schema_extra=cat("Entry"))


class FreeText(StrategyParams):
    n: str = Field("a", description="n", json_schema_extra=cat("Entry"))


class AListParam(StrategyParams):
    n: list[int] = Field(default_factory=list, description="n", json_schema_extra=cat("Entry"))


class GoodParams(StrategyParams):
    """One of each kind, every rule met."""

    n: int = Field(3, ge=1, le=5, description="bars", json_schema_extra=cat("Entry"))
    x: float = Field(0.5, gt=0, lt=1, description="share", json_schema_extra=cat("Exit"))
    on: bool = Field(True, description="switch", json_schema_extra=cat("Risk"))
    mode: Literal["a", "b"] = Field("a", description="mode", json_schema_extra=cat("Entry"))
    step: Literal[1, 2, 4] = Field(2, description="step", json_schema_extra=cat("Entry"))


class Colour(StrEnum):
    RED = "red"
    BLUE = "blue"


class MixedChoices(StrategyParams):
    """Choices whose values JSON keeps apart but Python's `==` does not: `True == 1`."""

    c: Literal[1, "a"] = Field(1, description="c", json_schema_extra=cat("Entry"))
    d: Literal[1, 2.5] = Field(1, description="d", json_schema_extra=cat("Entry"))
    flag: Literal[True, False] = Field(True, description="flag", json_schema_extra=cat("Entry"))
    colour: Literal[Colour.RED, Colour.BLUE] = Field(
        Colour.RED, description="colour", json_schema_extra=cat("Entry")
    )


# Types with chart elements (B1-strategy-sdk AC-18, AC-32, AC-35, AC-46)


class DailyClose(Strategy):
    """On H1 and D1, records the last closed D1 bar's close at every step once one has closed."""

    type_id = "daily_close"
    version = 1
    Params = NoParams
    timeframe_count = (2, 2)

    @classmethod
    def chart_elements(cls, params: StrategyParams) -> list[ChartElement]:
        return [ChartElement("D1 close", "line")]

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        d1 = ctx.bars(Timeframe.D1)
        if len(d1):
            ctx.record("D1 close", d1[-1].close)


class NameLength(StrategyParams):
    n: int = Field(3, ge=0, le=60, description="name length", json_schema_extra=cat("Entry"))


class LongNames(MultiFrame):
    """Declares one line named `n` times `x`."""

    type_id = "long_names"
    Params = NameLength

    @classmethod
    def chart_elements(cls, params: NameLength) -> list[ChartElement]:  # type: ignore[override]
        return [ChartElement("x" * params.n, "line")]


class RecordsUndeclared(MultiFrame):
    """Records an element it does not declare."""

    type_id = "records_undeclared"

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        ctx.record("nope", 1.0)


class NeedsFrames(MultiFrame):
    """Needs M1 and H4, EURUSD, and the dataset `trading_calendar`; needs a daily close; shows
    what its context gives."""

    type_id = "needs_frames"
    required_timeframes = (Timeframe.M1, Timeframe.H4)
    needs_daily_close = True

    seen: ClassVar[list[tuple[object, object]]] = []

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
        if instruments != ["EURUSD"]:
            return "instruments", "needs_frames supports EURUSD"
        if "trading_calendar" not in datasets:
            return "datasets", "needs_frames needs dataset trading_calendar"
        return None

    def setup(self, ctx: Context) -> None:
        self.seen.append((ctx.server_time, ctx.daily_close))


# A type using every shared part (B1-shared-parts plan 2.2; steps 2.3 and 2.4 extend it)


class PartsProbeParams(SessionParams, VolatilityParams, ExitParams):
    pass


class PartsProbe(Strategy):
    """Enters (`buy` or `sell` of `script[step time]`) when the filters allow, and records the
    signal `probe entry` then; `stop_points` and `target_points` are not parameters."""

    type_id = "parts_probe"
    version = 1
    Params = PartsProbeParams
    timeframe_count = (1, 3)

    def __init__(
        self,
        params: PartsProbeParams | None = None,
        script: dict[datetime, str] | None = None,
    ) -> None:
        params = params or PartsProbeParams()
        super().__init__(params)
        self.script = script or {}
        self.filters = EntryFilters(params)
        self.exits = Exits(params)

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        self.exits.on_step(ctx)
        self.filters.on_step(ctx)
        order = self.script.get(ctx.time)  # type: ignore[arg-type]
        if order is None:
            return
        price = ctx.bars(ctx.timeframes[0])[-1].close
        if self.filters.allows(ctx, price):
            ctx.signal("probe entry", price)
            getattr(ctx, order)()


TEST_TYPES: dict[str, type[Strategy]] = {
    t.type_id: t
    for t in (
        MultiFrame,
        TwoFrames,
        StepScript,
        DailyClose,
        LongNames,
        RecordsUndeclared,
        NeedsFrames,
        PartsProbe,
    )
}
TYPES: dict[str, type[Strategy]] = STRATEGY_TYPES | TEST_TYPES
