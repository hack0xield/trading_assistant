"""`sample_ma_cross`: long when the fast SMA of the close crosses above the slow one, short when it
crosses below (B1-walking-skeleton AC-28, AC-29, D-6). An entry gets a stop loss and a take profit
`stop_points` and `target_points` from the crossing bar's close, none at 0, and each cross records
a `cross up` or `cross down` signal at that close (B1-execution AC-42, AC-43, D-8).
Declares both averages as `line` elements `SMA <fast>` and `SMA <slow>` and records them from the
first bar each is defined on (B1-minimal-chart AC-5; B1-strategy-sdk AC-39).
It is built from the shared parts (B1-shared-parts AC-29): the session and volatility filters, the
volume by `risk.mode`, and the four exits. A refused cross still closes an opposite position
(AC-30); a refusal by `size` records `entry blocked` with its reason (AC-17).
In `hedging` mode each allowed cross opens a position of its own and closes none, so positions
end by their stops, the exits or the end of the run (B1-independent-positions AC-47, D-9)."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import Field, model_validator

from backtester.domain.indicators.sma import Sma
from backtester.domain.market.bars import ClosedBar
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.elements import ChartElement
from backtester.domain.strategy.params import StrategyParams
from backtester.domain.strategy.parts.exits import Exits
from backtester.domain.strategy.parts.filters import BLOCKED, EntryFilters
from backtester.domain.strategy.parts.params import ExitParams, SessionParams, VolatilityParams


class SampleMaCrossParams(SessionParams, VolatilityParams, ExitParams):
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
    """Keeps two shared `Sma`, so each bar costs the same whatever the averages' lengths.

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
    sizes_by_risk = True
    supports_hedging = True  # B1-independent-positions AC-46; netting results unchanged: version 1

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
        if risk_mode != "fixed" and params.stop_points == 0:  # type: ignore[attr-defined]
            return "risk", f"{risk_mode} needs stop_points above 0"  # AC-31
        return None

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
        self._fast = Sma(params.fast)
        self._slow = Sma(params.slow)
        self._filters = EntryFilters(params)
        self._exits = Exits(params)
        self._prev: tuple[float, float] | None = None

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        self._filters.on_step(ctx)
        gone = self._exits.on_step(ctx)  # the time stop closed the position: gone for the cross
        bars = ctx.bars(ctx.timeframes[0])  # its one timeframe
        close = bars[-1].close
        fast = self._fast.update(close)
        slow = self._slow.update(close)
        if fast is not None:
            ctx.record(f"SMA {self.fast}", fast)
        if slow is None or fast is None:
            return
        now = (fast, slow)
        ctx.record(f"SMA {self.slow}", slow)
        prev, self._prev = self._prev, now
        if prev is None:
            return
        if prev[0] <= prev[1] and now[0] > now[1]:
            ctx.signal("cross up", close)
            self._go(ctx, "long", close, gone)
        elif prev[0] >= prev[1] and now[0] < now[1]:
            ctx.signal("cross down", close)
            self._go(ctx, "short", close, gone)

    def _go(self, ctx: Context, side: str, close: float, gone: bool) -> None:
        if ctx.account_mode == "hedging":
            held = None  # D-9: a cross closes no position
        else:
            held = None if gone or ctx.position is None else ctx.position.side
        if held == side:
            return
        if held is not None:
            ctx.close()
        if not self._filters.allows(ctx, close):
            return
        sign = 1 if side == "long" else -1
        sl = self._offset(ctx, close, -sign * self.stop_points)
        tp = self._offset(ctx, close, sign * self.target_points)
        sized = ctx.size(close, sl)  # AC-32
        if sized.volume is None:
            ctx.signal(BLOCKED, close, sized.reason)
            return
        if side == "long":
            ctx.buy(volume=sized.volume, sl=sl, tp=tp)
        else:
            ctx.sell(volume=sized.volume, sl=sl, tp=tp)

    @staticmethod
    def _offset(ctx: Context, close: float, points: int) -> float | None:
        """`close` moved by `points`, rounded to the instrument's digits; None for 0 points."""
        if points == 0:
            return None
        return round(close + points * ctx.instrument.point, ctx.instrument.digits)
