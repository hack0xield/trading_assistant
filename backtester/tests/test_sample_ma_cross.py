"""`sample_ma_cross` on hand-made closes (B1-walking-skeleton AC-28, edge case 6.4)."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel

from backtester.domain.market.broker import Bar
from backtester.domain.strategy.base import Position
from backtester.domain.strategy.sample_ma_cross import SampleMaCross, SampleMaCrossParams

T0 = datetime(2025, 1, 6, tzinfo=UTC)


class FakeContext:
    """Bars 0…i and the position; records the orders placed as (bar index, order)."""

    def __init__(self, params: BaseModel) -> None:
        self.bars: Sequence[Bar] = []
        self.position: Position = None
        self.params = params
        self.rng = None
        self.orders: list[tuple[int, str]] = []

    def _order(self, name: str) -> None:
        self.orders.append((len(self.bars) - 1, name))

    def buy(self) -> None:
        self._order("buy")

    def sell(self) -> None:
        self._order("sell")

    def close(self) -> None:
        self._order("close")


def bars(closes: list[float]) -> list[Bar]:
    return [Bar(T0 + timedelta(hours=i), c, c, c, c, 1, 0) for i, c in enumerate(closes)]


def drive(
    closes: list[float], fast: int = 2, slow: int = 3, position: Position = None
) -> list[tuple[int, str]]:
    params = SampleMaCrossParams(fast=fast, slow=slow)
    strategy, ctx = SampleMaCross(params), FakeContext(params)
    ctx.position = position
    series = bars(closes)
    for i in range(len(series)):
        ctx.bars = series[: i + 1]
        strategy.on_bar(ctx)
    return ctx.orders


def test_type_id_and_version() -> None:
    assert (SampleMaCross.type_id, SampleMaCross.version) == ("sample_ma_cross", "1")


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
        ctx.bars = series[: i + 1]
        strategy.on_bar(ctx)
    expected = naive(closes, 4, 11)
    assert len(expected) > 10
    assert ctx.orders == expected
