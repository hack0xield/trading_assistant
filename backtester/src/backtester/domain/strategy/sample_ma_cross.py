"""`sample_ma_cross`: long when the fast SMA of the close crosses above the slow one, short when it
crosses below (B1-walking-skeleton AC-28, AC-29, D-6). An entry gets a stop loss and a take profit
`stop_points` and `target_points` from the crossing bar's close, none at 0, and each cross records
a `cross up` or `cross down` signal at that close (B1-execution AC-42, AC-43, D-8).
Declares both averages as `line` elements `SMA <fast>` and `SMA <slow>` and records them from the
first bar each is defined on (B1-minimal-chart AC-5; B1-strategy-sdk AC-39)."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import Field, model_validator

from backtester.domain.market.bars import ClosedBar
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.elements import ChartElement
from backtester.domain.strategy.params import StrategyParams


class SampleMaCrossParams(StrategyParams):
    fast: int = Field(
        10,
        ge=2,
        le=200,
        description="Bars in the fast simple moving average of the close",
        json_schema_extra={"x-category": "Entry"},
    )
    slow: int = Field(
        30,
        ge=3,
        le=500,
        description="Bars in the slow simple moving average of the close; above fast",
        json_schema_extra={"x-category": "Entry"},
    )
    stop_points: int = Field(
        0,
        ge=0,
        le=100_000,
        description="Stop loss this many points from the entry bar's close; 0 for none",
        json_schema_extra={"x-category": "Exit"},
    )
    target_points: int = Field(
        0,
        ge=0,
        le=100_000,
        description="Take profit this many points from the entry bar's close; 0 for none",
        json_schema_extra={"x-category": "Exit"},
    )

    @model_validator(mode="after")
    def _fast_below_slow(self) -> SampleMaCrossParams:
        if self.fast >= self.slow:
            raise ValueError("fast must be below slow")
        return self


class SampleMaCross(Strategy):
    """Keeps running sums, so each bar costs the same whatever the averages' lengths.

    A cross above on bar `i`: `fast[i-1] <= slow[i-1]` and `fast[i] > slow[i]`; below mirrored.
    Both averages need bars `i-1` and `i`, so the first cross can come at index `slow`.
    """

    type_id = "sample_ma_cross"
    version = 1
    description = (
        "Sample: long when the fast SMA of the close crosses above the slow one, short when it "
        "crosses below"
    )
    Params = SampleMaCrossParams
    timeframe_count = (1, 1)

    @classmethod
    def chart_elements(cls, params: SampleMaCrossParams) -> list[ChartElement]:  # type: ignore[override]
        return [
            ChartElement(f"SMA {params.fast}", "line"),
            ChartElement(f"SMA {params.slow}", "line"),
        ]

    def __init__(self, params: SampleMaCrossParams) -> None:
        super().__init__(params)
        self.fast = params.fast
        self.slow = params.slow
        self.stop_points = params.stop_points
        self.target_points = params.target_points
        self._fast_sum = 0.0
        self._slow_sum = 0.0
        self._prev: tuple[float, float] | None = None

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        bars = ctx.bars(ctx.timeframes[0])  # its one timeframe
        i = len(bars) - 1
        self._fast_sum += bars[i].close
        self._slow_sum += bars[i].close
        if i >= self.fast:
            self._fast_sum -= bars[i - self.fast].close
        if i >= self.slow:
            self._slow_sum -= bars[i - self.slow].close
        if i >= self.fast - 1:
            ctx.record(f"SMA {self.fast}", self._fast_sum / self.fast)
        if i < self.slow - 1:
            return
        now = (self._fast_sum / self.fast, self._slow_sum / self.slow)
        ctx.record(f"SMA {self.slow}", now[1])
        prev, self._prev = self._prev, now
        if prev is None:
            return
        close = bars[i].close
        if prev[0] <= prev[1] and now[0] > now[1]:
            ctx.signal("cross up", close)
            self._go(ctx, "long", close)
        elif prev[0] >= prev[1] and now[0] < now[1]:
            ctx.signal("cross down", close)
            self._go(ctx, "short", close)

    def _go(self, ctx: Context, side: str, close: float) -> None:
        held = None if ctx.position is None else ctx.position.side
        if held == side:
            return
        if held is not None:
            ctx.close()
        sign = 1 if side == "long" else -1
        sl = self._offset(ctx, close, -sign * self.stop_points)
        tp = self._offset(ctx, close, sign * self.target_points)
        if side == "long":
            ctx.buy(sl=sl, tp=tp)
        else:
            ctx.sell(sl=sl, tp=tp)

    @staticmethod
    def _offset(ctx: Context, close: float, points: int) -> float | None:
        """`close` moved by `points`, rounded to the instrument's digits; None for 0 points."""
        if points == 0:
            return None
        return round(close + points * ctx.instrument.point, ctx.instrument.digits)
