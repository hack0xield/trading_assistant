"""`sample_ma_cross` on hand-made closes (B1-walking-skeleton AC-28, edge case 6.4;
B1-strategy-sdk AC-9)."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import BaseModel

from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.base import Position
from backtester.domain.strategy.elements import ChartElement
from backtester.domain.strategy.sample_ma_cross import SampleMaCross, SampleMaCrossParams

T0 = datetime(2025, 1, 6, tzinfo=UTC)
H1 = Timeframe.H1


class FakeContext:
    """Bars 0…i of its one timeframe and the position; records the orders placed as (bar index,
    order)."""

    def __init__(self, params: BaseModel) -> None:
        self.series: Sequence[Bar] = []
        self.timeframes = (H1,)
        self.position: Position = None
        self.params = params
        self.rng = None
        self.orders: list[tuple[int, str]] = []
        self.recorded: list[tuple[int, str, float]] = []

    def bars(self, tf: Timeframe) -> Sequence[Bar]:
        assert tf is H1
        return self.series

    def record(self, name: str, value: float) -> None:
        self.recorded.append((len(self.series) - 1, name, value))

    def _order(self, name: str) -> None:
        self.orders.append((len(self.series) - 1, name))

    def buy(self) -> None:
        self._order("buy")

    def sell(self) -> None:
        self._order("sell")

    def close(self) -> None:
        self._order("close")


def bars(closes: list[float]) -> list[Bar]:
    return [Bar(T0 + timedelta(hours=i), c, c, c, c, 1, 0) for i, c in enumerate(closes)]


def step(strategy: SampleMaCross, ctx: FakeContext, series: list[Bar], i: int) -> None:
    """Step `i`: bar `i` closes."""
    ctx.series = series[: i + 1]
    bar = series[i]
    strategy.on_step(ctx, (ClosedBar(H1, bar, bar.time_utc + H1.bar),))  # type: ignore[arg-type]


def drive_ctx(
    closes: list[float], fast: int = 2, slow: int = 3, position: Position = None
) -> FakeContext:
    params = SampleMaCrossParams(fast=fast, slow=slow)
    strategy, ctx = SampleMaCross(params), FakeContext(params)
    ctx.position = position
    series = bars(closes)
    for i in range(len(series)):
        step(strategy, ctx, series, i)
    return ctx


def drive(
    closes: list[float], fast: int = 2, slow: int = 3, position: Position = None
) -> list[tuple[int, str]]:
    return drive_ctx(closes, fast, slow, position).orders


def test_type_id_and_version() -> None:
    assert (SampleMaCross.type_id, SampleMaCross.version) == ("sample_ma_cross", 1)


def test_cross_above_opens_a_long() -> None:
    # i=3: fast 3, slow 3; i=4: fast 4.5 > slow 4.
    assert drive([3, 3, 3, 3, 6]) == [(4, "buy")]


def test_cross_below_opens_a_short() -> None:
    # i=4: fast 1.5 < slow 2.
    assert drive([3, 3, 3, 3, 0]) == [(4, "sell")]


def test_cross_above_closes_a_short_first() -> None:
    assert drive([3, 3, 3, 3, 6], position="short") == [(4, "close"), (4, "buy")]


def test_cross_below_closes_a_long_first() -> None:
    assert drive([3, 3, 3, 3, 0], position="long") == [(4, "close"), (4, "sell")]


def test_cross_in_the_direction_already_held_places_nothing() -> None:
    assert drive([3, 3, 3, 3, 6], position="long") == []


def test_first_cross_can_come_at_index_slow() -> None:
    # i=2: fast 1 = slow 1; i=3: fast 2.5 > slow 2.
    assert drive([1, 1, 1, 4]) == [(3, "buy")]


def test_touching_is_not_a_cross() -> None:
    # i=2: fast 3.5 < slow 4; i=3: fast 4 = slow 4 (touch); i=4: fast 6.5 > slow 16/3.
    assert drive([5, 4, 3, 5, 8]) == [(4, "buy")]


def test_flat_averages_place_nothing() -> None:
    assert drive([3] * 10) == []


def test_fewer_bars_than_slow_place_nothing() -> None:
    assert drive([1, 9], fast=2, slow=3) == []
    assert drive([1, 9, 1, 9], fast=2, slow=5) == []


def naive(closes: list[float], fast: int, slow: int) -> list[tuple[int, str]]:
    """The same rule computed from scratch on every bar, with no position kept."""
    out: list[tuple[int, str]] = []
    position: Position = None
    for i in range(slow, len(closes)):
        f0 = sum(closes[i - fast : i]) / fast
        s0 = sum(closes[i - slow : i]) / slow
        f1 = sum(closes[i - fast + 1 : i + 1]) / fast
        s1 = sum(closes[i - slow + 1 : i + 1]) / slow
        side = "long" if f0 <= s0 and f1 > s1 else "short" if f0 >= s0 and f1 < s1 else None
        if side is None or side == position:
            continue
        if position is not None:
            out.append((i, "close"))
        out.append((i, "buy" if side == "long" else "sell"))
        position = side
    return out


class TrackingContext(FakeContext):
    """Fills each order at once, so the position follows the orders."""

    def buy(self) -> None:
        super().buy()
        self.position = "long"

    def sell(self) -> None:
        super().sell()
        self.position = "short"


def test_running_sums_match_the_naive_rule_on_a_long_series() -> None:
    closes = [float((i * 37) % 23 + (i // 40) % 7) for i in range(400)]
    params = SampleMaCrossParams(fast=4, slow=11)
    strategy, ctx = SampleMaCross(params), TrackingContext(params)
    series = bars(closes)
    for i in range(len(series)):
        step(strategy, ctx, series, i)
    expected = naive(closes, 4, 11)
    assert len(expected) > 10
    assert ctx.orders == expected


# B1-minimal-chart AC-5, edge case 6.1


def test_records_both_averages_from_the_first_bar_each_is_defined_on() -> None:
    # fast 2: (1+2)/2, (2+3)/2, (3+4)/2 on bars 1-3; slow 3: (1+2+3)/3, (2+3+4)/3 on bars 2-3.
    ctx = drive_ctx([1, 2, 3, 4], fast=2, slow=3)
    assert sorted(ctx.recorded) == [
        (1, "SMA 2", 1.5),
        (2, "SMA 2", 2.5),
        (2, "SMA 3", 2.0),
        (3, "SMA 2", 3.5),
        (3, "SMA 3", 3.0),
    ]


def test_one_bar_records_nothing() -> None:
    assert drive_ctx([5]).recorded == []


def test_recording_leaves_the_trades_unchanged() -> None:
    closes = [float((i * 37) % 23 + (i // 40) % 7) for i in range(400)]
    params = SampleMaCrossParams(fast=4, slow=11)
    strategy, ctx = SampleMaCross(params), TrackingContext(params)
    series = bars(closes)
    for i in range(len(series)):
        step(strategy, ctx, series, i)
    assert ctx.orders == naive(closes, 4, 11)
    fast = {i: v for i, n, v in ctx.recorded if n == "SMA 4"}
    slow = {i: v for i, n, v in ctx.recorded if n == "SMA 11"}
    assert sorted(fast) == list(range(3, 400))
    assert sorted(slow) == list(range(10, 400))
    assert fast[50] == pytest.approx(sum(closes[47:51]) / 4)
    assert slow[50] == pytest.approx(sum(closes[40:51]) / 11)


# B1-strategy-sdk AC-39


def test_declares_both_averages_as_lines() -> None:
    params = SampleMaCrossParams(fast=10, slow=30)
    assert SampleMaCross.chart_elements(params) == [
        ChartElement("SMA 10", "line"),
        ChartElement("SMA 30", "line"),
    ]
    recorded = {name for _, name, _ in drive_ctx([1, 2, 3, 4], fast=2, slow=3).recorded}
    declared = SampleMaCross.chart_elements(SampleMaCrossParams(fast=2, slow=3))
    assert recorded == {e.name for e in declared}
