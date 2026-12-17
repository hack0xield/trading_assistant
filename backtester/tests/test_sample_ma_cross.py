"""`sample_ma_cross` on hand-made closes (B1-walking-skeleton AC-28, edge case 6.4;
B1-strategy-sdk AC-9)."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Literal

import pytest
from pydantic import BaseModel

from backtester.domain.execution.broker import PositionInfo
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.elements import ChartElement
from backtester.domain.strategy.parts.sizing import Size
from backtester.domain.strategy.sample_ma_cross import SampleMaCross, SampleMaCrossParams

T0 = datetime(2025, 1, 6, tzinfo=UTC)
H1 = Timeframe.H1
Side = Literal["long", "short"] | None


class FakeContext:
    """Bars 0…i of its one timeframe and the position's side; records the orders placed as (bar
    index, order)."""

    def __init__(self, params: BaseModel) -> None:
        self.series: Sequence[Bar] = []
        self.timeframes = (H1,)
        self.side: Side = None
        self.params = params
        self.rng = None
        self.orders: list[tuple[int, str]] = []
        self.recorded: list[tuple[int, str, float]] = []
        self.stops: list[tuple[int, str, float | None, float | None]] = []
        self.signals: list[tuple[int, str, float | None, str | None]] = []
        self.instrument = Instrument("EURUSD", 5, 100_000.0, "USD")
        self.sized = Size(1.0)
        self.sizes: list[tuple[int, float, float | None]] = []
        self.volumes: list[float | None] = []
        self.account_mode: Literal["netting", "hedging"] = "netting"

    @property
    def time(self) -> datetime:
        return self.series[-1].time_utc + H1.bar

    def size(self, entry: float, stop: float | None) -> Size:
        self.sizes.append((len(self.series) - 1, entry, stop))
        return self.sized

    def bars(self, tf: Timeframe) -> Sequence[Bar]:
        assert tf is H1
        return self.series

    @property
    def position(self) -> PositionInfo | None:
        if self.account_mode == "hedging":
            raise RuntimeError("position is not available with account.mode hedging")
        if self.side is None:
            return None
        return PositionInfo(self.side, 1.0, 1.1, T0, None, None, 1)

    @property
    def positions(self) -> list[PositionInfo]:
        return [] if self.side is None else [PositionInfo(self.side, 1.0, 1.1, T0, None, None, 1)]

    def record(self, name: str, value: float) -> None:
        self.recorded.append((len(self.series) - 1, name, value))

    def _order(self, name: str) -> None:
        self.orders.append((len(self.series) - 1, name))

    def buy(
        self, *, volume: float | None = None, sl: float | None = None, tp: float | None = None
    ) -> None:
        self._order("buy")
        self.volumes.append(volume)
        self.stops.append((len(self.series) - 1, "buy", sl, tp))

    def sell(
        self, *, volume: float | None = None, sl: float | None = None, tp: float | None = None
    ) -> None:
        self._order("sell")
        self.volumes.append(volume)
        self.stops.append((len(self.series) - 1, "sell", sl, tp))

    def close(self) -> None:
        self._order("close")

    def signal(self, name: str, price: float | None = None, text: str | None = None) -> None:
        self.signals.append((len(self.series) - 1, name, price, text))


def bars(closes: list[float]) -> list[Bar]:
    return [Bar(T0 + timedelta(hours=i), c, c, c, c, 1, 0) for i, c in enumerate(closes)]


def step(strategy: SampleMaCross, ctx: FakeContext, series: list[Bar], i: int) -> None:
    """Step `i`: bar `i` closes."""
    ctx.series = series[: i + 1]
    bar = series[i]
    strategy.on_step(ctx, (ClosedBar(H1, bar, bar.time_utc + H1.bar),))  # type: ignore[arg-type]


def drive_ctx(
    closes: list[float],
    fast: int = 2,
    slow: int = 3,
    position: Side = None,
    stop_points: int = 0,
    target_points: int = 0,
    sized: Size = Size(1.0),  # noqa: B008
    mode: Literal["netting", "hedging"] = "netting",
    **parts: object,
) -> FakeContext:
    params = SampleMaCrossParams(
        fast=fast, slow=slow, stop_points=stop_points, target_points=target_points, **parts
    )
    strategy, ctx = SampleMaCross(params), FakeContext(params)
    ctx.account_mode = mode
    ctx.side = position
    ctx.sized = sized
    series = bars(closes)
    for i in range(len(series)):
        step(strategy, ctx, series, i)
    return ctx


def drive(
    closes: list[float], fast: int = 2, slow: int = 3, position: Side = None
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
    position: Side = None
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

    def buy(
        self, *, volume: float | None = None, sl: float | None = None, tp: float | None = None
    ) -> None:
        super().buy(volume=volume, sl=sl, tp=tp)
        self.side = "long"

    def sell(
        self, *, volume: float | None = None, sl: float | None = None, tp: float | None = None
    ) -> None:
        super().sell(volume=volume, sl=sl, tp=tp)
        self.side = "short"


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


# B1-execution AC-42, AC-43


def test_stop_and_target_params_default_to_none_and_sit_in_exit() -> None:
    params = SampleMaCrossParams()
    assert (params.stop_points, params.target_points) == (0, 0)
    props = SampleMaCrossParams.model_json_schema()["properties"]
    for name in ("stop_points", "target_points"):
        assert props[name]["type"] == "integer"
        assert (props[name]["minimum"], props[name]["maximum"]) == (0, 100_000)
        assert props[name]["x-category"] == "Exit"


@pytest.mark.parametrize("bad", [-1, 100_001])
def test_stop_and_target_out_of_range_are_refused(bad: int) -> None:
    with pytest.raises(ValueError):
        SampleMaCrossParams(stop_points=bad)
    with pytest.raises(ValueError):
        SampleMaCrossParams(target_points=bad)


UP = [1.1, 1.1, 1.1, 1.1, 1.2]  # i=4: fast 1.15 > slow 3.4/3, so a cross up at close 1.2
DOWN = [1.1, 1.1, 1.1, 1.1, 1.0]  # i=4: fast 1.05 < slow 3.2/3, so a cross down at close 1.0


def test_defaults_place_entries_without_stops() -> None:
    assert drive_ctx(UP).stops == [(4, "buy", None, None)]
    assert drive_ctx(DOWN).stops == [(4, "sell", None, None)]


def test_a_long_gets_its_stop_below_and_target_above_the_close() -> None:
    # Point 0.00001: 100 points = 0.001, 200 points = 0.002 from the close 1.2.
    ctx = drive_ctx(UP, stop_points=100, target_points=200)
    assert ctx.stops == [(4, "buy", 1.199, 1.202)]


def test_a_short_gets_its_stop_above_and_target_below_the_close() -> None:
    # From the close 1.0: stop 1.0 + 0.001, target 1.0 - 0.002.
    ctx = drive_ctx(DOWN, stop_points=100, target_points=200)
    assert ctx.stops == [(4, "sell", 1.001, 0.998)]


def test_only_a_stop_or_only_a_target() -> None:
    assert drive_ctx(UP, stop_points=150).stops == [(4, "buy", 1.1985, None)]
    assert drive_ctx(DOWN, target_points=300).stops == [(4, "sell", None, 0.997)]


def test_a_reversal_closes_then_enters_with_stops() -> None:
    ctx = drive_ctx(UP, position="short", stop_points=100, target_points=200)
    assert ctx.orders == [(4, "close"), (4, "buy")]
    assert ctx.stops == [(4, "buy", 1.199, 1.202)]


def test_each_cross_records_a_signal_at_its_close() -> None:
    assert drive_ctx(UP).signals == [(4, "cross up", 1.2, None)]
    assert drive_ctx(DOWN).signals == [(4, "cross down", 1.0, None)]


def test_a_cross_in_the_direction_held_still_records_its_signal() -> None:
    ctx = drive_ctx(UP, position="long")
    assert ctx.orders == []
    assert ctx.signals == [(4, "cross up", 1.2, None)]


def test_no_cross_records_no_signal() -> None:
    assert drive_ctx([3] * 10).signals == []


# B1-shared-parts AC-17, AC-30, AC-32: the filters and `size` refuse an entry, not the close


def test_a_cross_is_sized_with_its_close_and_stop_and_orders_that_volume() -> None:
    ctx = drive_ctx(UP, stop_points=100, sized=Size(0.37))
    assert ctx.sizes == [(4, 1.2, 1.199)]
    assert ctx.volumes == [0.37]
    ctx = drive_ctx(DOWN)  # no stop: `size` sees None
    assert ctx.sizes == [(4, 1.0, None)]


def test_a_refused_cross_still_closes_the_opposite_position() -> None:
    # Bar 4 closes at 05:00 UTC, outside New York's 13:00-22:00: the session filter refuses.
    ctx = drive_ctx(UP, position="short", session="new_york")
    assert ctx.orders == [(4, "close")]
    assert ctx.signals == [
        (4, "cross up", 1.2, None),
        (4, "entry blocked", 1.2, "session"),
    ]
    assert ctx.sizes == []


def test_size_refusing_places_no_order_and_records_its_reason() -> None:
    ctx = drive_ctx(UP, position="short", stop_points=100, sized=Size(None, "below min volume"))
    assert ctx.orders == [(4, "close")]
    assert ctx.signals[-1] == (4, "entry blocked", 1.2, "below min volume")


def test_a_cross_in_the_direction_held_is_not_sized() -> None:
    assert drive_ctx(UP, position="long").sizes == []


def test_the_sample_sizes_by_risk() -> None:
    assert SampleMaCross.sizes_by_risk is True
    assert (
        SampleMaCross.config_problem(
            ["EURUSD"], [], risk_mode="fixed", account_mode="netting", params=SampleMaCrossParams()
        )
        is None
    )
    for mode in ("percent", "money"):
        assert SampleMaCross.config_problem(
            ["EURUSD"], [], risk_mode=mode, account_mode="netting", params=SampleMaCrossParams()
        ) == ("risk", f"{mode} needs stop_points above 0")
        assert (
            SampleMaCross.config_problem(
                ["EURUSD"],
                [],
                risk_mode=mode,
                account_mode="netting",
                params=SampleMaCrossParams(stop_points=50),
            )
            is None
        )


# B1-independent-positions AC-46–AC-48, D-9


def test_ip_ac46_the_sample_supports_hedging_at_version_1() -> None:
    assert (SampleMaCross.supports_hedging, SampleMaCross.version) == (True, 1)


@pytest.mark.parametrize("held", [None, "long", "short"])
def test_ip_ac47_in_hedging_a_cross_places_its_order_and_closes_nothing(held: Side) -> None:
    ctx = drive_ctx(UP, position=held, stop_points=100, mode="hedging")
    assert ctx.orders == [(4, "buy")]
    assert ctx.stops == [(4, "buy", 1.199, None)]
    assert drive_ctx(DOWN, position=held, mode="hedging").orders == [(4, "sell")]


def test_ip_ac47_a_hedging_run_holds_a_long_and_a_short_together() -> None:
    from test_engine import run_full

    from backtester.domain.execution.costs import AccountSettings

    # fast 2, slow 3: a cross up at bar 4 (close 1.2), a cross down at bar 7 (fast 1.1 < 1.1333)
    closes = [1.1, 1.1, 1.1, 1.1, 1.2, 1.2, 1.2, 1.0, 1.0, 1.0]
    params = SampleMaCrossParams(fast=2, slow=3)

    def trades(mode: Literal["netting", "hedging"]) -> list[tuple]:
        result = run_full(
            SampleMaCross(params),
            bars(closes),
            account=AccountSettings(mode=mode),
            elements=SampleMaCross.chart_elements(params),
        )
        return [
            (t.direction, t.entry_time, t.exit_time, t.exit_reason, t.position_id)
            for t in result.trades
        ]

    hour = timedelta(hours=1)
    # each order fills at the next bar's open; both positions run to the last bar (bar 9)
    assert trades("hedging") == [
        (1, T0 + 5 * hour, T0 + 9 * hour, "end_of_run", 1),
        (-1, T0 + 8 * hour, T0 + 9 * hour, "end_of_run", 2),
    ]
    assert trades("netting") == [
        (1, T0 + 5 * hour, T0 + 8 * hour, "signal", None),
        (-1, T0 + 8 * hour, T0 + 9 * hour, "end_of_run", None),
    ]


def test_ip_ac48_the_hedging_config_is_the_m1_config_in_hedging_mode() -> None:
    import json
    from pathlib import Path

    from backtester.domain.strategy.config import parse_config
    from backtester.domain.strategy.registry import STRATEGY_TYPES

    folder = Path(__file__).resolve().parent.parent / "strategies" / "sample_ma_cross"
    m1 = json.loads((folder / "eurusd_m1.json").read_text())
    hedging = json.loads((folder / "eurusd_m1_hedging.json").read_text())
    assert hedging == m1 | {"account": {"mode": "hedging"}}
    assert parse_config(hedging, STRATEGY_TYPES).config.account.mode == "hedging"
