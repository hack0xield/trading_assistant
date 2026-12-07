"""`sample_ma_cross`: long when the fast SMA of the close crosses above the slow one, short when it
crosses below (B1-walking-skeleton AC-28, AC-29, D-6). Records both averages as `SMA <fast>` and
`SMA <slow>` from the first bar each is defined on (B1-minimal-chart AC-5)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from backtester.domain.strategy.base import Context, Strategy


class SampleMaCrossParams(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    fast: int = Field(10, ge=2, le=200)
    slow: int = Field(30, ge=3, le=500)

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
    version = "1"
    Params = SampleMaCrossParams

    def __init__(self, params: SampleMaCrossParams) -> None:
        super().__init__(params)
        self.fast = params.fast
        self.slow = params.slow
        self._fast_sum = 0.0
        self._slow_sum = 0.0
        self._prev: tuple[float, float] | None = None

    def on_bar(self, ctx: Context) -> None:
        bars = ctx.bars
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
        if prev[0] <= prev[1] and now[0] > now[1]:
            self._go(ctx, "long")
        elif prev[0] >= prev[1] and now[0] < now[1]:
            self._go(ctx, "short")

    @staticmethod
    def _go(ctx: Context, side: str) -> None:
        if ctx.position == side:
            return
        if ctx.position is not None:
            ctx.close()
        if side == "long":
            ctx.buy()
        else:
            ctx.sell()
