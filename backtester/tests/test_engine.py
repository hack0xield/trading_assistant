"""The engine and simulated fills, hand-calculated (B1-walking-skeleton AC-23–AC-27, AC-30, AC-32;
B1-strategy-sdk AC-9, AC-11–AC-13, AC-16, AC-19–AC-22; B1-execution AC-1, AC-2, AC-4, AC-5, AC-8,
AC-9, AC-33, AC-36, AC-37, AC-56).

Instrument: 5 digits (point 0.00001), contract size 100,000; spread 10 points (0.00010). On one
timeframe, step `i` is the close of bar `i`: `t(i + 1)`. Unless a test gives M1 bars, the lowest
timeframe's bars stand for the M1 bars, one at each bar's open time, so an order fills at the open
of the bar after its step, as before B1-execution (6.9).
"""

import random
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_broker_properties import Gap, RandomCalls, gaps, make_bars

from backtester.app.engine import EngineResult, StrategyFailed, run_engine
from backtester.domain.execution.broker import Broker, OrderEvent, OrderInfo, PositionInfo, Trade
from backtester.domain.execution.costs import (
    AccountInfo,
    AccountSettings,
    CostSettings,
    Terms,
)
from backtester.domain.market.bars import BarBuilder, ClosedBar
from backtester.domain.market.broker import Bar, DailyClose, ServerTimeRule, run_range
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.m1 import M1Columns
from backtester.domain.market.steps import Step, lowest_first, steps
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.asof import AsOfDataset
from backtester.domain.refdata.definition import parse_definition
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.elements import ChartElement, ElementRow, Marker, Zone
from backtester.domain.strategy.parts.sizing import Sizing, VolumeRules
from backtester.domain.strategy.signals import Signal
from strategies import NoParams, StepScript

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
M1, M5, H1, H4, D1 = Timeframe.M1, Timeframe.M5, Timeframe.H1, Timeframe.H4, Timeframe.D1
RULE = ServerTimeRule(zone="Europe/Athens")
T0 = datetime(2025, 1, 6, tzinfo=UTC)
FAR = datetime(2030, 1, 1, tzinfo=UTC)
FIXED_SPREAD = CostSettings(10)
OPENS = [1.10000, 1.10050, 1.10100, 1.10200, 1.10150]
CLOSES = [1.10040, 1.10090, 1.10180, 1.10160, 1.10300]


def t(i: int) -> datetime:
    return T0 + timedelta(hours=i)


def series(n: int = len(OPENS)) -> list[Bar]:
    return [Bar(t(i), OPENS[i], 1.2, 1.0, CLOSES[i], 1, 0) for i in range(n)]


def closed(tf: Timeframe, bars: list[Bar]) -> list[ClosedBar]:
    return [ClosedBar(tf, b, b.time_utc + tf.bar) for b in bars]


def columns(bars: Sequence[Bar]) -> M1Columns:
    out = M1Columns(RULE)
    out.add(bars)
    return out


def engine(
    strategy: Strategy,
    bars: Mapping[Timeframe, Sequence[ClosedBar]],
    *,
    m1: Sequence[Bar] | None = None,
    volume: float = 1.0,
    sizing: Sizing | None = None,
    rules_at: Callable[[datetime], VolumeRules] | None = None,
    seed: int = 0,
    make_rng=random.Random,
    datasets: Mapping[str, AsOfDataset] | None = None,
    elements: Sequence[ChartElement] = (),
    progress: Callable[[str], None] = lambda line: None,
    period_end: datetime | None = None,
    costs: CostSettings = FIXED_SPREAD,
    terms_at: Callable[[datetime], Terms] | None = None,
    account: AccountSettings = AccountSettings(),  # noqa: B008
    daily_close: DailyClose | None = None,
) -> EngineResult:
    """`period_end` defaults to the end of the server day of the last M1 bar, as `--to` that day
    gives it (B1-execution plan 1.15)."""
    kept, run_steps = steps(bars, FAR)
    if m1 is None:
        m1 = [c.bar for c in kept[lowest_first(list(kept))[0]]]
    if period_end is None:
        last = RULE.to_server(m1[-1].time_utc).date() if m1 else FAR.date()
        period_end = run_range(RULE, last, last)[1]
    return run_engine(
        strategy,
        kept,
        run_steps,
        EURUSD,
        Sizing(volume=volume) if sizing is None else sizing,
        costs,
        seed,
        make_rng,
        datasets or {},
        elements,
        m1=columns(m1),
        period_end=period_end,
        progress=progress,
        terms_at=terms_at,
        rule=RULE,
        account=account,
        daily_close=daily_close,
        rules_at=rules_at,
    )


def run_full(
    strategy: Strategy,
    bars: list[Bar] | None = None,
    volume: float = 1.0,
    tf: Timeframe = H1,
    **kwargs: object,
) -> EngineResult:
    bars = series() if bars is None else bars
    return engine(strategy, {tf: closed(tf, bars)}, volume=volume, **kwargs)  # type: ignore[arg-type]


def run(strategy: Strategy, bars: list[Bar] | None = None, volume: float = 1.0) -> list[Trade]:
    return run_full(strategy, bars, volume).trades


def side(ctx: Context) -> str | None:
    return None if ctx.position is None else ctx.position.side


class Scripted(Strategy):
    """Places the orders of `script[i]` at the step where bar i closes."""

    type_id = "scripted"
    version = 1
    Params = NoParams

    def __init__(self, script: dict[int, list[str]]) -> None:
        super().__init__(NoParams())
        self.script = script
        self.seen: list[tuple[int, str | None]] = []

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        i = len(ctx.bars(H1)) - 1
        self.seen.append((i, side(ctx)))
        for order in self.script.get(i, []):
            getattr(ctx, order)()


# AC-24, AC-30


def test_long_fills_at_next_open_plus_spread_and_closes_at_bid() -> None:
    [trade] = run(Scripted({0: ["buy"], 2: ["close"]}))
    # Buy on bar 0: bar 1 open 1.10050 + 0.00010. Close on bar 2: bar 3 open 1.10200.
    assert trade == Trade(1, t(1), 1.10060, t(3), 1.10200, 1.0, 140.0, 140.0, "signal")


def test_short_fills_at_next_open_and_closes_at_bid_plus_spread() -> None:
    [trade] = run(Scripted({0: ["sell"], 2: ["close"]}))
    # (1.10210 - 1.10050) x -1 = -0.00160: -160 points, -160 USD per lot.
    assert trade == Trade(-1, t(1), 1.10050, t(3), 1.10210, 1.0, -160.0, -160.0, "signal")


def test_usd_scales_with_volume() -> None:
    [trade] = run(Scripted({0: ["buy"], 2: ["close"]}), volume=0.5)
    assert (trade.points, trade.usd, trade.volume) == (140.0, 70.0, 0.5)


def test_position_is_seen_from_the_bar_after_the_order() -> None:
    strategy = Scripted({0: ["buy"], 2: ["close"]})
    run(strategy)
    assert strategy.seen == [(0, None), (1, "long"), (2, "long"), (3, None), (4, None)]


# AC-25


def test_order_on_the_last_bar_is_not_filled() -> None:
    assert run(Scripted({4: ["buy"]})) == []


def test_close_on_the_last_bar_leaves_end_of_run() -> None:
    [trade] = run(Scripted({3: ["sell"], 4: ["close"]}))
    assert trade.exit_reason == "end_of_run"


# AC-26


def test_open_long_closes_at_the_last_close_at_bid() -> None:
    [trade] = run(Scripted({0: ["buy"]}))
    # 1.10300 - 1.10060 = 0.00240.
    assert trade == Trade(1, t(1), 1.10060, t(4), 1.10300, 1.0, 240.0, 240.0, "end_of_run")


def test_open_short_closes_at_the_last_close_plus_spread() -> None:
    [trade] = run(Scripted({0: ["sell"]}))
    # (1.10310 - 1.10050) x -1 = -0.00260.
    assert trade == Trade(-1, t(1), 1.10050, t(4), 1.10310, 1.0, -260.0, -260.0, "end_of_run")


# B1-costs-margin AC-4, AC-6, AC-7: costs through the engine


def spread_series(spreads: list[int]) -> list[Bar]:
    return [Bar(t(i), OPENS[i], 1.2, 1.0, CLOSES[i], 1, sp) for i, sp in enumerate(spreads)]


def test_bar_spread_sets_the_ask_of_each_m1_bar_and_the_floor_applies() -> None:
    bars = spread_series([0, 30, 2, 0, 7])
    costs = CostSettings(None, min_spread_points=5)
    [trade] = run_full(Scripted({0: ["buy"]}), bars, costs=costs).trades
    # Buy at bar 1's open 1.10050 + max(30, 5) = 1.10080; the end-of-run close is at the bid
    # close 1.10300: 0.00220 = 220 points.
    assert (trade.entry_price, trade.exit_price) == (1.10080, 1.10300)
    assert (trade.points, trade.usd) == (220.0, 220.0)


def test_the_end_of_run_short_closes_at_the_ask_of_the_last_m1_bar_spread() -> None:
    bars = spread_series([0, 0, 0, 0, 25])
    [trade] = run_full(Scripted({0: ["sell"]}), bars, costs=CostSettings(None)).trades
    # Sell at bar 1's open bid 1.10050; closes at 1.10300 + 25 points = 1.10325.
    assert (trade.entry_price, trade.exit_price) == (1.10050, 1.10325)
    assert (trade.points, trade.usd) == (-275.0, -275.0)


def test_commission_and_slippage_reach_the_trade_through_the_engine() -> None:
    costs = CostSettings(10, commission_per_lot=3.5, slippage_points=4)
    [trade] = run_full(Scripted({0: ["buy"]}), costs=costs).trades
    # Buy at bar 1: ask open 1.10060 + 4 = 1.10064; the end-of-run close has no slippage:
    # 1.10300 bid. 0.00236 x 100,000 = 236.0 USD, less 2 x 3.5 commission = 229.0.
    assert (trade.entry_price, trade.exit_price) == (1.10064, 1.10300)
    assert (trade.points, trade.commission, trade.swap, trade.usd) == (236.0, -7.0, 0.0, 229.0)


# B1-costs-margin AC-14, AC-18: the account in the strategy context, the margin check


class AccountPeek(Scripted):
    """Notes `ctx.account` at every step."""

    def __init__(self, script: dict[int, list[str]]) -> None:
        super().__init__(script)
        self.accounts: list[AccountInfo] = []

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        self.accounts.append(ctx.account)
        super().on_step(ctx, closed)


FOREX = Terms(0, 0.0, 0.0, 3, 0, 100_000.0, False)


def test_the_strategy_sees_the_account_at_the_step_time() -> None:
    strategy = AccountPeek({0: ["buy"]})
    run_full(strategy, terms_at=lambda t: FOREX, account=AccountSettings(10_000.0, 100))
    first, second = strategy.accounts[:2]
    assert first == AccountInfo(10_000.0, 10_000.0, 0.0, 10_000.0)
    # Bought at bar 1's ask open 1.10060; at step 1 the last bid close is 1.10090: +30 USD.
    assert second.balance == 10_000.0
    assert second.equity == pytest.approx(10_030.0)
    assert second.margin == pytest.approx(1000.0)  # 1 lot, 100,000 / 100
    assert second.free_margin == pytest.approx(9030.0)


def test_an_entry_the_account_cannot_afford_is_rejected_through_the_engine() -> None:
    result = run_full(
        Scripted({0: ["buy"]}), terms_at=lambda t: FOREX, account=AccountSettings(999.0, 100)
    )
    assert result.trades == []
    assert [e.reason for e in result.orders if e.event == "rejected"] == ["insufficient_margin"]


def test_the_account_at_a_day_end_step_includes_that_days_swap() -> None:
    # 2025-01-06 is a Monday; 22:00Z is its server midnight (Europe/Athens, UTC+2). The H1 bar
    # opening 21:00Z closes then, so the step is at the day end. 1 lot long, -5 points: -5 USD.
    swapping = Terms(1, -5.0, 0.0, 3, 0, 100_000.0, False)
    bars = [Bar(t(i), 1.1, 1.1, 1.1, 1.1, 1, 0) for i in range(26)]
    strategy = AccountPeek({0: ["buy"]})
    run_full(strategy, bars, terms_at=lambda t: swapping)
    at_midnight = strategy.accounts[21]  # the step closing the 21:00Z bar, at 22:00Z
    before = strategy.accounts[20]
    assert before.equity == pytest.approx(100_000.0 - 10.0)  # the 10-point spread, no swap yet
    assert at_midnight.equity == pytest.approx(100_000.0 - 10.0 - 5.0)


def test_the_end_of_run_close_pays_no_swap_for_the_day_end_after_the_last_bar() -> None:
    # Same Monday midnight, but the last H1 bar (21:00Z) closes at 22:00Z: the end-of-run close
    # is recorded at its open, before that day end, so it pays no swap for it (AC-9).
    swapping = Terms(1, -5.0, 0.0, 3, 0, 100_000.0, False)
    bars = [Bar(t(i), 1.1, 1.1, 1.1, 1.1, 1, 0) for i in range(22)]
    [trade] = run_full(Scripted({0: ["buy"]}), bars, terms_at=lambda t: swapping).trades
    assert (trade.exit_reason, trade.swap) == ("end_of_run", 0.0)


def test_the_end_of_run_close_pays_no_swap_when_a_higher_timeframe_closes_at_the_day_end() -> None:
    # The last H1 bar (19:00Z) closes at 20:00Z. The H4 bar (18:00Z) and the D1 bar (the server
    # day opening 22:00Z the day before) close at 22:00Z, so the last step is that day end,
    # after the last lowest-timeframe close. The end-of-run close is at the last H1 bar's open,
    # before it: no swap (AC-9, plan 1.6).
    swapping = Terms(1, -5.0, 0.0, 3, 0, 100_000.0, False)
    h1 = [Bar(t(i), 1.1, 1.1, 1.1, 1.1, 1, 0) for i in range(20)]
    h4 = [Bar(t(18), 1.1, 1.1, 1.1, 1.1, 1, 0)]
    d1 = [Bar(t(-2), 1.1, 1.1, 1.1, 1.1, 1, 0)]
    bars = {H1: closed(H1, h1), H4: closed(H4, h4), D1: closed(D1, d1)}
    result = engine(Scripted({0: ["buy"]}), bars, terms_at=lambda t: swapping)
    [trade] = result.trades
    assert (trade.exit_reason, trade.exit_time, trade.swap) == ("end_of_run", t(19), 0.0)


# B1-execution AC-18, AC-24 (D-3): a second entry adds to the position; one against it is rejected


def test_a_second_buy_adds_to_the_long() -> None:
    [trade] = run(Scripted({0: ["buy"], 1: ["buy"], 3: ["close"]}))
    # Fills 1.10060 (bar 1) and 1.10110 (bar 2: 1.10100 + 0.00010): average 1.10085 on 2 lots.
    # Close at bar 4 open 1.10150: 0.00065 = 65 points; 0.00065 x 100,000 x 2 = 130 USD.
    assert (trade.entry_time, trade.exit_time, trade.exit_price) == (t(1), t(4), 1.10150)
    assert trade.entry_price == pytest.approx(1.10085, abs=1e-12)
    assert (trade.volume, trade.points, trade.usd, trade.exit_reason) == (
        2.0,
        65.0,
        130.0,
        "signal",
    )


def test_an_entry_against_the_position_is_rejected() -> None:
    result = run_full(Scripted({0: ["buy", "sell"]}))
    assert result.orders == [
        OrderEvent(1, t(1), "placed", "market", "buy", 1.0),
        OrderEvent(2, t(1), "placed", "market", "sell", 1.0),
        OrderEvent(1, t(1), "filled", "market", "buy", 1.0, fill_price=1.10060),
        OrderEvent(2, t(1), "rejected", "market", "sell", 1.0, reason="opposite_position"),
        # B1-execution AC-61: the end-of-run close at bar 4's close 1.10300, with its open time.
        OrderEvent(None, t(4), "filled", "position", "sell", 1.0, fill_price=1.10300,
                   reason="end_of_run"),
    ]  # fmt: skip
    assert [(tr.entry_price, tr.exit_reason) for tr in result.trades] == [(1.10060, "end_of_run")]


def test_close_then_buy_on_one_bar_reverses() -> None:
    trades = run(Scripted({0: ["sell"], 2: ["close", "buy"]}))
    assert trades == [
        Trade(-1, t(1), 1.10050, t(3), 1.10210, 1.0, -160.0, -160.0, "signal"),
        # Long from bar 3 open 1.10200 + spread; end of run at bar 4 close 1.10300.
        Trade(1, t(3), 1.10210, t(4), 1.10300, 1.0, 90.0, 90.0, "end_of_run"),
    ]


def test_close_without_a_position_is_rejected() -> None:
    result = run_full(Scripted({0: ["close"], 1: ["close"]}))
    assert result.trades == []
    assert [(e.order_id, e.time, e.event, e.reason) for e in result.orders] == [
        (1, t(1), "placed", None),
        (1, t(1), "rejected", "no_position"),  # B1-execution AC-25
        (2, t(2), "placed", None),
        (2, t(2), "rejected", "no_position"),
    ]


# AC-23


class Peeker(Strategy):
    type_id = "peeker"
    version = 1
    Params = NoParams

    def __init__(self, index: int) -> None:
        super().__init__(NoParams())
        self.index = index
        self.read: list[float] = []

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        i = len(ctx.bars(H1)) - 1
        self.read.append(ctx.bars(H1)[i + self.index].close)


def test_reading_the_next_bar_fails_the_run() -> None:
    with pytest.raises(StrategyFailed) as e:
        run(Peeker(1))
    assert e.value.time_utc == t(1)
    assert "IndexError" in e.value.error


def test_the_context_gives_the_server_time_rule_and_the_daily_close() -> None:
    # B1-mz-e50-core D-10: also in setup
    close = DailyClose(zone="America/New_York", time="17:00")
    seen: list[tuple[object, object]] = []

    class Reader(StepScript):
        def setup(self, ctx: Context) -> None:
            seen.append((ctx.server_time, ctx.daily_close))

        def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
            seen.append((ctx.server_time, ctx.daily_close))

    run_full(Reader(), daily_close=close)
    assert seen[0] == (RULE, close) and seen[-1] == (RULE, close)
    seen.clear()
    run_full(Reader())
    assert seen[0] == (RULE, None)


def test_bars_hold_0_to_i_only() -> None:
    seen: list[tuple[int, float, list[float], list[float]]] = []

    class Reader(Peeker):
        def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
            sliced = [b.close for b in ctx.bars(H1)[:]]
            iterated = [b.close for b in ctx.bars(H1)]
            seen.append((len(ctx.bars(H1)), ctx.bars(H1)[-1].close, sliced, iterated))

    run(Reader(0))
    assert [n for n, _, _, _ in seen] == [1, 2, 3, 4, 5]
    assert [last for _, last, _, _ in seen] == CLOSES
    assert all(s == it == CLOSES[:n] for n, _, s, it in seen)


# AC-8


def test_any_strategy_error_names_the_type_and_bar() -> None:
    class Broken(Peeker):
        def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
            if len(ctx.bars(H1)) == 3:
                raise ValueError("boom")

    with pytest.raises(StrategyFailed) as e:
        run(Broken(0))
    assert (e.value.type_id, e.value.time_utc, e.value.error) == (
        "peeker",
        t(3),
        "ValueError: boom",
    )
    assert str(e.value) == f"strategy peeker failed at {t(3).isoformat()}: ValueError: boom"


# AC-32


class Drawer(Peeker):
    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        self.read.append(ctx.rng.random())


def draws(seed: int) -> list[float]:
    strategy = Drawer(0)
    run_full(strategy, seed=seed)
    return strategy.read


def test_same_seed_same_draws() -> None:
    first = draws(7)
    assert len(first) == 5
    assert draws(7) == first
    assert first[0] == random.Random(7).random()
    assert draws(8) != first


def test_rng_is_made_from_the_run_seed_once() -> None:
    seeds: list[int] = []

    def make_rng(seed: int) -> random.Random:
        seeds.append(seed)
        return random.Random(seed)

    run_full(Drawer(0), seed=42, make_rng=make_rng)
    assert seeds == [42]


def test_no_bars_no_trades() -> None:
    assert run_full(Scripted({}), bars=[]) == EngineResult(
        trades=[], elements=[], orders=[], signals=[]
    )


# B1-strategy-sdk AC-34–AC-38: used and final element values, keyed by step time

LINES = [ChartElement("a", "line"), ChartElement("b", "level")]
ALL_KINDS = LINES + [ChartElement("z", "zone"), ChartElement("m", "marker")]


class Recorder(Strategy):
    """At the step where bar i closes, `record(name, value)` for each pair of `script[i]`, and
    `revise(name, time, value)` for each triple of `revisions[i]`."""

    type_id = "recorder"
    version = 1
    Params = NoParams

    def __init__(
        self,
        script: dict[int, list[tuple[object, object]]],
        revisions: dict[int, list[tuple[str, datetime, object]]] | None = None,
    ) -> None:
        super().__init__(NoParams())
        self.script = script
        self.revisions = revisions or {}

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        i = len(ctx.bars(H1)) - 1
        for name, value in self.script.get(i, []):
            ctx.record(name, value)  # type: ignore[arg-type]
        for name, time, value in self.revisions.get(i, []):
            ctx.revise(name, time, value)  # type: ignore[arg-type]


def rows(strategy: Strategy, elements=ALL_KINDS) -> list[ElementRow]:
    return run_full(strategy, elements=elements).elements


def fails(strategy: Strategy, elements=ALL_KINDS) -> StrategyFailed:
    with pytest.raises(StrategyFailed) as e:
        run_full(strategy, elements=elements)
    return e.value


def test_record_stores_the_used_value_at_the_step_time() -> None:
    out = rows(Recorder({0: [("a", 1.5)], 2: [("a", 2.0), ("b", -3)], 4: [("a", 0.0)]}))
    assert out == [
        ElementRow("a", "line", t(1), "used", value=1.5),
        ElementRow("a", "line", t(3), "used", value=2.0),
        ElementRow("a", "line", t(5), "used", value=0.0),
        ElementRow("b", "level", t(3), "used", value=-3.0),
    ]
    assert all(type(r.value) is float for r in out)


def test_zones_and_markers_fill_their_columns() -> None:
    out = rows(
        Recorder({1: [("z", Zone(1.1, 1.2)), ("m", Marker(1.15, "True"))], 2: [("m", Marker(1))]})
    )
    assert out == [
        ElementRow("m", "marker", t(2), "used", value=1.15, text="True"),
        ElementRow("m", "marker", t(3), "used", value=1.0),
        ElementRow("z", "zone", t(2), "used", low=1.1, high=1.2),
    ]


def test_no_record_no_elements() -> None:
    assert run_full(Scripted({})).elements == []


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (float("nan"), "nan"),
        (float("inf"), "inf"),
        (float("-inf"), "-inf"),
        (True, "True"),
        ("1.5", "1.5"),
        (None, "None"),
    ],
)
def test_record_of_a_non_finite_or_non_number_fails_the_run(value: object, shown: str) -> None:
    e = fails(Recorder({3: [("a", value)]}))
    assert (e.time_utc, e.error) == (
        t(4),
        f"ValueError: record: a = {shown} is not a finite number",
    )


@pytest.mark.parametrize(
    ("name", "value", "problem"),
    [
        ("z", 1.0, "is not a Zone"),
        ("z", Zone(1.2, 1.1), "has its low above its high"),
        ("z", Zone(float("nan"), 1.1), "has a low or high that is not a finite number"),
        ("m", 1.0, "is not a Marker"),
        ("m", Marker(float("inf")), "has a price that is not a finite number"),
        ("m", Marker(1.0, "x" * 41), "has a text that is over 40 characters"),
        ("m", Marker(1.0, "a\nb"), "has a text that has a control character"),
        ("a", Zone(1.0, 2.0), "is not a finite number"),
    ],
)
def test_record_of_the_wrong_shape_fails_the_run(name: str, value: object, problem: str) -> None:
    e = fails(Recorder({1: [(name, value)]}))
    assert e.time_utc == t(2)
    assert e.error == f"ValueError: record: {name} = {value} {problem}"


def test_a_marker_text_of_40_characters_is_fine() -> None:
    [row] = rows(Recorder({1: [("m", Marker(1.0, "x" * 40))]}))
    assert row.text == "x" * 40


def test_record_of_an_undeclared_name_fails_the_run() -> None:
    e = fails(Recorder({1: [("SMA 2", 1.0)]}))
    assert e.error == "ValueError: record: 'SMA 2' is not a declared chart element"


def test_record_of_one_name_twice_in_one_step_fails_the_run() -> None:
    e = fails(Recorder({1: [("a", 1.0), ("b", 2.0), ("a", 1.0)]}))
    assert (e.time_utc, e.error) == (t(2), "ValueError: record: a recorded twice in one step")


def test_one_name_at_two_steps_is_fine() -> None:
    assert [r.time for r in rows(Recorder({1: [("a", 1.0)], 2: [("a", 1.0)]}))] == [t(2), t(3)]


def test_a_revision_stores_a_final_row_where_it_differs() -> None:
    out = rows(
        Recorder(
            {0: [("a", 1.0)], 1: [("a", 2.0)], 2: [("z", Zone(1.0, 2.0))]},
            {
                2: [("a", t(1), 1.5), ("a", t(2), 2.0), ("z", t(3), Zone(0.5, 2.0))],
                3: [("a", t(1), 1.25)],  # the last revision counts
            },
        )
    )
    assert out == [
        ElementRow("a", "line", t(1), "final", value=1.25),
        ElementRow("a", "line", t(1), "used", value=1.0),
        ElementRow("a", "line", t(2), "used", value=2.0),  # 6.6: revised to its used value
        ElementRow("z", "zone", t(3), "final", low=0.5, high=2.0),
        ElementRow("z", "zone", t(3), "used", low=1.0, high=2.0),
    ]


def test_a_removed_value_and_a_value_where_none_was_used() -> None:
    out = rows(
        Recorder({0: [("a", 1.0)]}, {2: [("a", t(1), None), ("b", t(2), 7.0), ("b", t(3), None)]})
    )
    assert out == [
        ElementRow("a", "line", t(1), "final"),
        ElementRow("a", "line", t(1), "used", value=1.0),
        ElementRow("b", "level", t(2), "final", value=7.0),
    ]


def test_a_value_removed_then_restored_gives_no_final_row() -> None:
    out = rows(Recorder({0: [("a", 1.0)]}, {1: [("a", t(1), None)], 2: [("a", t(1), 1.0)]}))
    assert [r.view for r in out] == ["used"]


def test_a_declared_element_never_recorded_has_no_rows() -> None:
    # 6.5
    assert rows(Recorder({1: [("a", 1.0)]})) == [ElementRow("a", "line", t(2), "used", value=1.0)]


@pytest.mark.parametrize(
    ("revision", "error"),
    [
        (("x", t(1), 1.0), "ValueError: revise: 'x' is not a declared chart element"),
        (("a", t(4), 1.0), f"ValueError: revise: a at {t(4).isoformat()}: after the current step"),
        (
            ("a", t(0), 1.0),  # 6.7: before the first step
            f"ValueError: revise: a at {t(0).isoformat()}: not a step time of the run",
        ),
        (
            ("a", t(1) + timedelta(minutes=1), 1.0),
            f"ValueError: revise: a at {(t(1) + timedelta(minutes=1)).isoformat()}: "
            "not a step time of the run",
        ),
        (("a", t(1), float("nan")), "ValueError: revise: a = nan is not a finite number"),
        (
            ("z", t(1), Zone(2, 1)),
            "ValueError: revise: z = Zone(low=2, high=1) has its low above its high",
        ),
    ],
)
def test_a_bad_revision_fails_the_run(revision: tuple, error: str) -> None:
    e = fails(Recorder({}, {2: [revision]}))
    assert (e.time_utc, e.error) == (t(3), error)


# B1-reference-data AC-23, AC-28, AC-49

MARGINS = parse_definition(
    {
        "name": "margins",
        "kind": "effective_dated",
        "scope": "global",
        "description": "test",
        "key": ["product"],
        "columns": {"product": "text", "valid_from": "time", "initial": "number"},
    },
    "margins.json",
)
NEWS = parse_definition(
    {
        "name": "news",
        "kind": "events",
        "scope": "global",
        "description": "test",
        "key": [],
        "columns": {"time": "time", "published": "time?", "title": "text"},
    },
    "news.json",
)


class Reader(Strategy):
    """Reads `margins` and `news` on every bar."""

    type_id = "reader"
    version = 1
    Params = NoParams

    def __init__(self, name: str = "margins") -> None:
        super().__init__(NoParams())
        self.name = name
        self.rows: list[object] = []
        self.events: list[list[str]] = []

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        row = ctx.dataset(self.name).row("GC")
        self.rows.append(None if row is None else row["initial"])
        found = ctx.dataset("news").events(T0, T0 + timedelta(days=1))
        self.events.append([str(e["title"]) for e in found])


def data() -> dict[str, AsOfDataset]:
    margins = [
        {
            "product": "GC",
            "valid_from": t(1),
            "initial": 100.0,
        },  # known from bar 0 on (10:00 + 1 h)
        {"product": "GC", "valid_from": t(3), "initial": 200.0},
    ]
    news = [
        {"time": t(1), "published": None, "title": "always"},
        {"time": t(9), "published": t(2), "title": "scheduled at bar 1"},
        {"time": t(2), "published": t(3) + timedelta(seconds=1), "title": "late"},
    ]
    return {"margins": AsOfDataset(MARGINS, margins), "news": AsOfDataset(NEWS, news)}


def test_datasets_are_read_at_the_bar_known_time() -> None:
    reader = Reader()
    run_full(reader, datasets=data())
    # Bar i opens at t(i) and closes at its step, t(i + 1), the known time (AC-22).
    assert reader.rows == [100.0, 100.0, 200.0, 200.0, 200.0]
    assert reader.events[0] == ["always"]
    assert reader.events[1] == ["always", "scheduled at bar 1"]
    assert reader.events[3] == ["always", "late", "scheduled at bar 1"]


def test_a_known_time_follows_the_timeframe() -> None:
    reader = Reader()
    bars = [Bar(t(0), 1.1, 1.2, 1.0, 1.1, 1, 0)]
    run_full(reader, bars, tf=M1, datasets=data())
    assert reader.rows == [None]  # 00:01 is before the first row at 01:00


def test_reading_an_unlisted_dataset_fails_the_run() -> None:
    with pytest.raises(StrategyFailed) as e:
        run_full(Reader("cme"), datasets=data())
    assert e.value.error == "dataset cme is not listed in the config"
    assert e.value.time_utc == t(1)


# B1-strategy-sdk AC-9: setup once, then on_step once per step, and nothing else


class Spy(Strategy):
    type_id = "spy"
    version = 1
    Params = NoParams

    def __init__(self) -> None:
        super().__init__(NoParams())
        self.calls: list[str] = []
        self.ctx: Context | None = None

    def __getattribute__(self, name: str) -> object:
        value = object.__getattribute__(self, name)
        if callable(value) and not name.startswith("__"):
            object.__getattribute__(self, "calls").append(name)
        return value

    def setup(self, ctx: Context) -> None:
        self.ctx = ctx

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        pass

    def on_bar(self, ctx: Context) -> None:
        raise AssertionError("never called")


def test_setup_once_then_one_on_step_per_step() -> None:
    spy = Spy()
    run_full(spy)
    assert spy.calls == ["setup"] + ["on_step"] * len(OPENS)


# AC-11


def test_the_context_offers_exactly_its_members() -> None:
    spy = Spy()
    run_full(spy)
    names = {n for n in dir(spy.ctx) if not n.startswith("_")}
    assert names == {
        "params",
        "instrument",
        "timeframes",
        "time",
        "server_time",  # B1-mz-e50-core D-10
        "daily_close",
        "bars",
        "position",
        "positions",  # B1-independent-positions AC-4
        "account_mode",  # B1-independent-positions 1.4: the account's, not the run kind
        "account",
        "volume_rules",  # B1-shared-parts AC-44
        "size",  # AC-15
        "buy",
        "sell",
        "buy_limit",
        "sell_limit",
        "buy_stop",
        "sell_stop",
        "close",
        "cancel",
        "change",
        "set_stops",
        "orders",
        "trades",
        "signal",  # B1-execution AC-1, AC-36: a strategy's own signal, not the run kind
        "dataset",
        "rng",
        "record",
        "revise",
    }
    # Nothing public tells the run kind (D-2).
    words = ("kind", "mode", "live", "backtest")
    assert not any(w in n for n in names - {"account_mode"} for w in words)


# AC-12


class SetupUser(Strategy):
    """Runs `use(ctx)` in setup."""

    type_id = "setup_user"
    version = 1
    Params = NoParams

    def __init__(self, use) -> None:
        super().__init__(NoParams())
        self.use = use
        self.steps = 0

    def setup(self, ctx: Context) -> None:
        self.use(ctx)

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        self.steps += 1


@pytest.mark.parametrize(
    "use",
    [
        lambda ctx: ctx.bars(H1),
        lambda ctx: ctx.position,
        lambda ctx: ctx.account,
        lambda ctx: ctx.dataset("news"),
        lambda ctx: ctx.buy(),
        lambda ctx: ctx.sell(),
        lambda ctx: ctx.close(),
        lambda ctx: ctx.record("x", 1.0),
        lambda ctx: ctx.revise("x", T0, 1.0),
        # B1-execution AC-5
        lambda ctx: ctx.buy_limit(1.1),
        lambda ctx: ctx.sell_limit(1.1),
        lambda ctx: ctx.buy_stop(1.1),
        lambda ctx: ctx.sell_stop(1.1),
        lambda ctx: ctx.cancel(1),
        lambda ctx: ctx.change(1, price=1.1),
        lambda ctx: ctx.set_stops(1.0, None),
        lambda ctx: ctx.signal("x"),
        lambda ctx: ctx.orders,
        lambda ctx: ctx.trades,
    ],
    ids=[
        "bars",
        "position",
        "account",
        "dataset",
        "buy",
        "sell",
        "close",
        "record",
        "revise",
        "buy_limit",
        "sell_limit",
        "buy_stop",
        "sell_stop",
        "cancel",
        "change",
        "set_stops",
        "signal",
        "orders",
        "trades",
    ],  # fmt: skip
)
def test_run_reads_or_orders_in_setup_fail_the_run(use) -> None:
    strategy = SetupUser(use)
    with pytest.raises(StrategyFailed) as e:
        run_full(strategy, datasets=data())
    assert e.value.time_utc is None
    assert str(e.value).startswith("strategy setup_user failed in setup: NotInSetup: ")
    assert strategy.steps == 0


def test_setup_may_read_params_instrument_timeframes_time_and_rng() -> None:
    seen = []
    strategy = SetupUser(
        lambda ctx: seen.append(
            (ctx.params, ctx.instrument, ctx.timeframes, ctx.time, ctx.rng.random())
        )
    )
    run_full(strategy, seed=3)
    assert seen == [(NoParams(), EURUSD, (H1,), None, random.Random(3).random())]
    assert strategy.steps == len(OPENS)


def test_an_error_in_setup_names_no_time() -> None:
    def boom(ctx: Context) -> None:
        raise RuntimeError("no state")

    with pytest.raises(StrategyFailed) as e:
        run_full(SetupUser(boom))
    assert str(e.value) == "strategy setup_user failed in setup: RuntimeError: no state"


# AC-16, AC-19–AC-21 on several timeframes, built from M1 in server time (Europe/Athens),
# filled on those M1 bars (B1-execution AC-7, AC-8)


def m1(start: datetime, minutes: int, skip: range = range(0)) -> list[Bar]:
    """Flat M1 bars whose price is 1.1 plus the minute's index in points."""
    out = []
    for i in range(minutes):
        if i in skip:
            continue
        p = round(1.1 + i * 0.00001, 5)
        out.append(Bar(start + timedelta(minutes=i), p, p, p, p, 1, 0))
    return out


def built(tfs: list[Timeframe], bars: list[Bar]) -> dict[Timeframe, list[ClosedBar]]:
    out = {}
    for tf in tfs:
        builder = BarBuilder(tf, RULE)
        builder.add(bars)
        out[tf] = builder.closed()
    return out


# Wed 2025-01-15 00:00 server (2025-01-14 22:00Z) to Fri 2025-01-17 00:00 server.
TWO_DAYS = m1(datetime(2025, 1, 14, 22, tzinfo=UTC), 48 * 60)
MIDNIGHT = datetime(2025, 1, 15, 22, tzinfo=UTC)  # 00:00 server on Thursday


def test_bars_of_each_timeframe_up_to_the_step_time() -> None:
    seen = {}

    class Looker(StepScript):
        def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
            h4, d1 = ctx.bars(H4), ctx.bars(D1)
            seen[ctx.time] = (len(h4), len(d1), h4[-1].time_utc if h4 else None)
            if ctx.time == MIDNIGHT:
                with pytest.raises(IndexError):
                    h4[len(h4)]
                with pytest.raises(IndexError):
                    d1[1]
                assert d1[-1].time_utc == datetime(2025, 1, 14, 22, tzinfo=UTC)
            with pytest.raises(KeyError):
                ctx.bars(H1)

    engine(Looker(), built([H4, D1], TWO_DAYS), m1=TWO_DAYS)
    # The H4 bar closing at 00:00 server opened at 20:00 server (18:00Z); D1 holds Wednesday.
    assert seen[MIDNIGHT] == (6, 1, datetime(2025, 1, 15, 18, tzinfo=UTC))
    assert seen[MIDNIGHT - timedelta(hours=4)] == (5, 0, datetime(2025, 1, 15, 14, tzinfo=UTC))


def test_an_order_at_the_h4_and_d1_close_fills_at_the_next_m1_open() -> None:
    bars = built([H4, D1], TWO_DAYS)
    strategy = StepScript(script={MIDNIGHT: ["buy"], MIDNIGHT + timedelta(hours=8): ["close"]})
    [trade] = engine(strategy, bars, m1=TWO_DAYS).trades
    # The M1 open at an H4 open equals that H4 open.
    h4 = {c.bar.time_utc: c.bar for c in bars[H4]}
    entry, exit_ = h4[MIDNIGHT], h4[MIDNIGHT + timedelta(hours=8)]
    assert (trade.entry_time, trade.entry_price) == (MIDNIGHT, round(entry.open + 0.0001, 5))
    assert (trade.exit_time, trade.exit_price) == (exit_.time_utc, exit_.open)
    # The position shows from the first step after its M1 bar closes (AC-9).
    at = {time: position for time, _, position in strategy.seen}
    assert at[MIDNIGHT + timedelta(hours=4)] == "long"
    assert at[MIDNIGHT] is None


def test_an_order_at_a_d1_only_step_fills_at_the_next_m1_open() -> None:
    # 6.1: no M1 from 23:00 to 01:00 server on Wednesday night (21:00Z–23:00Z).
    bars = m1(datetime(2025, 1, 14, 22, tzinfo=UTC), 48 * 60, skip=range(23 * 60, 25 * 60))
    strategy = StepScript(script={datetime(2025, 1, 15, 22, tzinfo=UTC): ["sell"]})
    [trade] = engine(strategy, built([H1, D1], bars), m1=bars).trades
    assert ("D1",) in [kinds for _, kinds, _ in strategy.seen]
    # The next M1 bar opens at 01:00 server = 23:00Z, at minute 25 * 60 of the series.
    assert trade.entry_time == datetime(2025, 1, 15, 23, tzinfo=UTC)
    assert trade.entry_price == round(1.1 + 25 * 60 * 0.00001, 5)


def test_an_order_before_a_weekend_fills_at_mondays_first_open() -> None:
    # 6.11: Friday 2025-01-17 22:00–23:59 server, then Monday 2025-01-20 00:00–01:59 server.
    friday = m1(datetime(2025, 1, 17, 20, tzinfo=UTC), 120)
    monday = m1(datetime(2025, 1, 19, 22, tzinfo=UTC), 120)
    friday_close = datetime(2025, 1, 17, 22, tzinfo=UTC)  # 00:00 server on Saturday
    strategy = StepScript(script={friday_close: ["buy"]})
    [trade] = engine(strategy, built([H1], friday + monday), m1=friday + monday).trades
    assert trade.entry_time == datetime(2025, 1, 19, 22, tzinfo=UTC)
    assert trade.entry_price == round(monday[0].open + 0.0001, 5)
    assert trade.exit_reason == "end_of_run"


def test_an_order_at_the_last_step_is_never_filled() -> None:
    bars = built([H4, D1], TWO_DAYS)
    last = max(c.close_utc for v in bars.values() for c in v)
    assert engine(StepScript(script={last: ["buy"]}), bars, m1=TWO_DAYS).trades == []


def test_an_open_position_closes_at_the_lowest_timeframes_last_close() -> None:
    bars = built([H4, D1], TWO_DAYS)
    [trade] = engine(StepScript(script={MIDNIGHT: ["sell"]}), bars, m1=TWO_DAYS).trades
    last = bars[H4][-1].bar
    assert (trade.exit_time, trade.exit_reason) == (last.time_utc, "end_of_run")
    assert trade.exit_price == round(last.close + 0.0001, 5)


# B1-execution: orders on M1 bars. Three hours of flat M1 bid bars at 1.10000 (ask 1.10010) from
# Monday 2025-01-06 10:00Z (12:00 server), with some minutes changed; H1 steps at S1 11:00Z,
# S2 12:00Z and S3 13:00Z, the last.

H10 = datetime(2025, 1, 6, 10, tzinfo=UTC)
S1, S2, S3 = H10 + timedelta(hours=1), H10 + timedelta(hours=2), H10 + timedelta(hours=3)
FLAT = (1.10000, 1.10000, 1.10000, 1.10000)


def minute(i: int) -> datetime:
    return H10 + timedelta(minutes=i)


def hours(changed: Mapping[int, tuple[float, float, float, float]] | None = None) -> list[Bar]:
    """180 M1 bars; `changed[i]` gives minute i's (open, high, low, close)."""
    return [Bar(minute(i), *(changed or {}).get(i, FLAT), 1, 0) for i in range(180)]


class Calls(Strategy):
    """Runs `script[step time](ctx)` and keeps its result; notes the position, the pending orders
    and the closed trades at each step, before the call."""

    type_id = "calls"
    version = 1
    Params = NoParams

    def __init__(self, script: Mapping[datetime, Callable[[Context], object]]) -> None:
        super().__init__(NoParams())
        self.script = script
        self.returned: dict[datetime, object] = {}
        self.positions: dict[datetime, PositionInfo | None] = {}
        self.orders: dict[datetime, list[OrderInfo]] = {}
        self.trades: dict[datetime, list[Trade]] = {}

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        now = ctx.time
        assert now is not None
        self.positions[now] = ctx.position if ctx.account_mode == "netting" else None
        self.orders[now] = ctx.orders
        self.trades[now] = ctx.trades
        if now in self.script:
            self.returned[now] = self.script[now](ctx)


def run_calls(
    script: Mapping[datetime, Callable[[Context], object]],
    m1: list[Bar] | None = None,
    **kwargs: object,
) -> tuple[Calls, EngineResult]:
    bars = hours() if m1 is None else m1
    strategy = Calls(script)
    return strategy, engine(strategy, built([H1], bars), m1=bars, **kwargs)  # type: ignore[arg-type]


# AC-1, AC-2, AC-6, AC-8


def test_a_limit_is_first_considered_on_the_m1_bar_at_its_step_time() -> None:
    # Minute 59 (10:59, closing at S1) and minute 75 (11:15) both go down to bid 1.09900, ask
    # 1.09910, below the limit 1.09950. Placed at S1, it fills on minute 75 at the limit, the
    # lower of 1.09950 and the ask open 1.10010 (AC-11).
    dip = (1.10000, 1.10000, 1.09900, 1.10000)
    strategy, result = run_calls({S1: lambda c: c.buy_limit(1.09950)}, hours({59: dip, 75: dip}))
    assert strategy.returned[S1] == 1
    assert strategy.positions[S2] == PositionInfo("long", 1.0, 1.09950, minute(75), None, None, 1)
    assert result.orders[:2] == [
        OrderEvent(1, S1, "placed", "limit", "buy", 1.0, price=1.09950),
        OrderEvent(1, minute(75), "filled", "limit", "buy", 1.0, price=1.09950, fill_price=1.09950),
    ]


def test_order_ids_count_from_1_and_pending_orders_show_in_the_context() -> None:
    def place(c: Context) -> list[object]:
        ids = [
            c.sell_limit(1.10500, volume=0.5, sl=1.11000, tp=1.09000, expires=S3, oco="g"),
            c.buy_stop(1.10500, oco="g"),
            c.sell_stop(1.09500),
        ]
        return [ids, c.orders]

    strategy, _ = run_calls({S1: place})
    ids, pending = strategy.returned[S1]  # type: ignore[misc]
    assert ids == [1, 2, 3]
    assert pending == [
        OrderInfo(1, S1, "limit", "sell", 0.5, 1.10500, 1.11000, 1.09000, S3, "g"),
        OrderInfo(2, S1, "stop", "buy", 1.0, 1.10500, oco="g"),
        OrderInfo(3, S1, "stop", "sell", 1.0, 1.09500),
    ]
    assert [o.id for o in strategy.orders[S2]] == [1, 2, 3]  # nothing reached 1.10500 or 1.09500


def test_cancel_and_change_apply_at_once() -> None:
    def place(c: Context) -> None:
        a, b = c.buy_limit(1.09000), c.buy_limit(1.09100)
        c.cancel(a)
        c.change(b, price=1.09200, sl=1.08000)

    strategy, result = run_calls({S1: place})
    assert strategy.orders[S2] == [OrderInfo(2, S1, "limit", "buy", 1.0, 1.09200, 1.08000)]
    assert [(e.order_id, e.event, e.price, e.reason) for e in result.orders[:4]] == [
        (1, "placed", 1.09000, None),
        (2, "placed", 1.09100, None),
        (1, "cancelled", 1.09000, "strategy"),
        (2, "changed", 1.09200, None),
    ]


def test_trades_show_the_closed_trades_oldest_first() -> None:
    # Buy at S1: ask open 1.10010 at 11:00; close at S2: bid open 1.10000 at 12:00, -10 points.
    strategy, _ = run_calls({S1: lambda c: c.buy(), S2: lambda c: c.close()})
    assert strategy.trades[S2] == []
    assert strategy.trades[S3] == [
        Trade(1, S1, 1.10010, S2, 1.10000, 1.0, -10.0, -10.0, "signal"),
    ]


# AC-9


@pytest.mark.parametrize(("spike", "closed_at"), [(119, S2), (120, S3)])
def test_on_step_sees_every_m1_bar_closed_by_its_time_and_no_later_one(
    spike: int, closed_at: datetime
) -> None:
    # A long from S1 at ask 1.10010 with take profit 1.10100; one minute's bid high is 1.10200.
    # Minute 119 (11:59) closes at S2, so S2 sees the trade; minute 120 closes at 12:01, after S2.
    up = (1.10000, 1.10200, 1.10000, 1.10000)
    strategy, _ = run_calls({S1: lambda c: c.buy(tp=1.10100)}, hours({spike: up}))
    [trade] = strategy.trades[closed_at]
    # (1.10100 - 1.10010) = 0.00090: 90 points, 90 USD.
    assert trade == Trade(1, S1, 1.10010, minute(spike), 1.10100, 1.0, 90.0, 90.0, "take_profit",
                          initial_tp=1.10100)  # fmt: skip
    if closed_at == S3:
        assert strategy.positions[S2] is not None and strategy.trades[S2] == []


def test_set_stops_checks_the_last_m1_close_after_bars_with_nothing_to_do() -> None:
    # A long without stops from S1; minute 179 (12:59) closes at bid 1.09800. At S3 a stop loss
    # of 1.09900 is above that close, so it is rejected (AC-28); 1.09700 is accepted.
    drop = (1.10000, 1.10000, 1.09800, 1.09800)
    _, result = run_calls(
        {S1: lambda c: c.buy(), S3: lambda c: c.set_stops(1.09900, None)}, hours({179: drop})
    )
    assert OrderEvent(None, S3, "rejected", "position", "sell", 1.0, sl=1.09900,
                      reason="invalid_stops") in result.orders  # fmt: skip
    _, result = run_calls(
        {S1: lambda c: c.buy(), S3: lambda c: c.set_stops(1.09700, 1.20000)}, hours({179: drop})
    )
    assert OrderEvent(None, S3, "changed", "position", "sell", 1.0, sl=1.09700,
                      tp=1.20000) in result.orders  # fmt: skip


# AC-33


def test_the_end_cancels_pending_orders_at_the_last_step_and_closes_the_position() -> None:
    _, result = run_calls(
        {S1: lambda c: [c.sell(), c.sell_limit(1.20000)], S3: lambda c: c.close()}
    )
    # The short from S1 at bid 1.10000 closes at the last H1 bar's close 1.10000 + spread, with
    # that bar's open time S2; the limit and the last `close` are cancelled at S3 (6.10).
    assert [(e.order_id, e.time, e.event, e.reason) for e in result.orders] == [
        (1, S1, "placed", None),
        (2, S1, "placed", None),
        (1, S1, "filled", None),
        (None, S2, "filled", "end_of_run"),
        (3, S3, "placed", None),
        (2, S3, "cancelled", "end_of_run"),
        (3, S3, "cancelled", "end_of_run"),
    ]
    assert result.trades == [Trade(-1, S1, 1.10000, S2, 1.10010, 1.0, -10.0, -10.0, "end_of_run")]


def test_a_limit_expiring_after_the_last_m1_bar_inside_the_to_day_is_expired() -> None:
    # The last M1 bar opens at 12:59Z; the server day 2025-01-06 ends at 22:00Z (UTC+2), the
    # period end. Expiry 13:30Z is in the gap before it: expired at 13:30Z (6.7, D-11); 23:00Z is
    # after it: cancelled at the last step S3. Neither limit is reached by the flat bars.
    in_day, next_day = S3 + timedelta(minutes=30), datetime(2025, 1, 6, 23, tzinfo=UTC)
    _, result = run_calls(
        {
            S2: lambda c: [
                c.buy_limit(1.09000, expires=in_day),
                c.buy_limit(1.09000, expires=next_day),
            ]
        }
    )
    assert [(e.order_id, e.time, e.event, e.reason) for e in result.orders] == [
        (1, S2, "placed", None),
        (2, S2, "placed", None),
        (2, S3, "cancelled", "end_of_run"),
        (1, in_day, "expired", None),
    ]


# AC-4, spec 6.12


@pytest.mark.parametrize(
    ("call", "error"),
    [
        (lambda c: c.buy(volume=0), "ValueError: volume must be a finite number above 0, got 0"),
        (lambda c: c.sell(sl=float("nan")), "ValueError: sl must be a finite number above 0"),
        (lambda c: c.buy(tp=-1.0), "ValueError: tp must be a finite number above 0"),
        (lambda c: c.buy_limit(float("inf")), "ValueError: price must be a finite number"),
        (lambda c: c.sell_stop(1.1, expires=S1), "ValueError: expires "),
        (lambda c: c.buy_stop(1.1, oco=3), "ValueError: oco must be a text"),
        (lambda c: c.buy(oco="g"), "TypeError: "),
        (lambda c: c.close(oco="g"), "TypeError: "),
        (lambda c: c.close(volume=float("nan")), "ValueError: volume must be a finite number"),
        (lambda c: c.cancel(99), "ValueError: order 99 is not a pending order of the run"),
        (lambda c: c.change(99, price=1.1), "ValueError: order 99 is not a pending order"),
        (lambda c: c.change(c.buy_limit(1.0), size=2), "ValueError: change: unknown "),
        (lambda c: c.set_stops(1.0, None), "ValueError: set_stops needs an open position"),
    ],
)
def test_a_wrong_order_call_fails_the_run_at_its_step(call, error: str) -> None:
    with pytest.raises(StrategyFailed) as e:
        run_calls({S1: call})
    assert e.value.time_utc == S1
    assert e.value.error.startswith(error)


def test_cancelling_a_filled_order_fails_the_run() -> None:
    ids: list[int] = []
    with pytest.raises(StrategyFailed) as e:
        run_calls({S1: lambda c: ids.append(c.buy()), S2: lambda c: c.cancel(ids[0])})
    assert (e.value.time_utc, e.value.error) == (
        S2,
        "ValueError: order 1 is not a pending order of the run",
    )


# AC-36, AC-37


def test_signals_are_stored_at_the_step_time() -> None:
    _, result = run_calls(
        {
            S1: lambda c: c.signal("cross up", 1, "fast above slow"),
            S2: lambda c: [c.signal("reset"), c.signal("x" * 40, 1.5, "y" * 200)],
        }
    )
    assert result.signals == [
        Signal(S1, "cross up", 1.0, "fast above slow"),
        Signal(S2, "reset"),
        Signal(S2, "x" * 40, 1.5, "y" * 200),
    ]
    assert type(result.signals[0].price) is float


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (("",), "ValueError: signal: name is empty"),
        (("x" * 41,), f"ValueError: signal: name {'x' * 41!r} is over 40 characters"),
        (("a\tb",), "ValueError: signal: name 'a\\tb' has a control character"),
        ((5,), "ValueError: signal: name 5 is not a text"),
        (("s", float("nan")), "ValueError: signal: s price nan is not a finite number"),
        (("s", float("inf")), "ValueError: signal: s price inf is not a finite number"),
        (("s", True), "ValueError: signal: s price True is not a finite number"),
        (("s", "1.5"), "ValueError: signal: s price '1.5' is not a finite number"),
        (("s", None, "y" * 201), "ValueError: signal: s text is over 200 characters"),
        (("s", None, "a\nb"), "ValueError: signal: s text has a control character"),
    ],
)
def test_a_wrong_signal_fails_the_run(args: tuple, error: str) -> None:
    with pytest.raises(StrategyFailed) as e:
        run_calls({S2: lambda c: c.signal(*args)})
    assert (e.value.time_utc, e.value.error) == (S2, error)


# AC-56: progress per broker-server-time month; Europe/Athens is UTC+2 in winter, so February
# starts at 2025-01-31 22:00Z.


def test_m1_columns_keep_the_bars_and_the_server_month_ends() -> None:
    bars = m1(datetime(2025, 1, 31, 21, tzinfo=UTC), 180)
    whole, split = columns(bars), columns(bars[:30])
    split.add(bars[30:])
    for cols in (whole, split):
        assert len(cols) == 180
        assert cols.month_ends == [(60, "2025-01"), (180, "2025-02")]
    assert whole.opens[61] == bars[61].open and whole.closes[179] == bars[179].close
    assert (whole.highs[0], whole.lows[0]) == (bars[0].high, bars[0].low)
    assert whole.times[60] == int(datetime(2025, 1, 31, 22, tzinfo=UTC).timestamp() * 1000)
    with pytest.raises(ValueError):
        whole.add([bars[0]])
    assert M1Columns(RULE).month_ends == []


def test_progress_names_each_month_once_its_m1_bars_are_processed() -> None:
    bars = m1(datetime(2025, 1, 31, 21, tzinfo=UTC), 180)
    lines: list[str] = []

    class Noter(Strategy):
        type_id = "noter"
        version = 1
        Params = NoParams

        def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
            lines.append(f"step {ctx.time:%H:%M}")

    engine(Noter(NoParams()), built([H1], bars), m1=bars, progress=lines.append)
    # Steps at 22:00Z, 23:00Z and 00:00Z; minutes 0-59 (January) close by 22:00Z, the rest
    # (February) by 00:00Z.
    assert lines == [
        "processed 2025-01",
        "step 22:00",
        "step 23:00",
        "processed 2025-02",
        "step 00:00",
    ]


# B3-live-runner AC-10, AC-24: a warm-up from `--from` up to the run's start (D-5), and `Engine`
# stepped one step at a time as a live or signal run steps it, on the simulated broker (D-4).

WARM = m1(H10, 6 * 60)  # H1 steps at 11:00Z ... 16:00Z
START = H10 + timedelta(hours=3, minutes=30)  # 13:30Z: the steps at 11:00-13:00Z are warm-up


def hour(h: int) -> datetime:
    return H10 + timedelta(hours=h)


def warm_run(strategy: Strategy, bars: list[Bar], start: datetime, tfs=(H1,)) -> EngineResult:
    kept, run_steps = steps(built(list(tfs), bars), FAR)
    last = RULE.to_server(bars[-1].time_utc).date()
    return run_engine(
        strategy,
        kept,
        run_steps,
        EURUSD,
        Sizing(volume=1.0),
        FIXED_SPREAD,
        0,
        random.Random,
        {},
        m1=columns(bars),
        period_end=run_range(RULE, last, last)[1],
        rule=RULE,
        trade_from=start,
    )


def stepped(
    strategy: Strategy,
    tfs: list[Timeframe],
    bars: list[Bar],
    start: datetime,
    broker: Broker,
    after_step: Callable[[Step], None] = lambda step: None,
):  # -> Engine
    """`Engine` given each step with the M1 bars closed since the step before, trading from
    `start`."""
    from backtester.app.engine import Engine  # B3-live-runner; imported here so the rest collects

    _, run_steps = steps(built(tfs, bars), FAR)
    eng = Engine(
        strategy,
        EURUSD,
        Sizing(),
        FIXED_SPREAD,
        0,
        random.Random,
        {},
        (),
        broker=broker,
        rule=RULE,
        daily_close=None,
        rules_at=None,
    )
    eng.setup()
    i = 0
    for step in run_steps:
        j = i
        while j < len(bars) and bars[j].time_utc + M1.bar <= step.time:
            j += 1
        eng.step(step, bars[i:j], step.time >= start)
        i = j
        after_step(step)
    return eng


class WriteSpy(Broker):
    """The simulated broker, noting each call that places, changes, cancels or closes."""

    def __init__(self) -> None:
        super().__init__(EURUSD, 1.0, FIXED_SPREAD, rule=RULE)
        self.writes: list[str] = []

    def place(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self.writes.append("place")
        return super().place(*args, **kwargs)

    def close(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self.writes.append("close")
        return super().close(*args, **kwargs)

    def set_stops(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self.writes.append("set_stops")
        return super().set_stops(*args, **kwargs)

    def cancel(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self.writes.append("cancel")
        return super().cancel(*args, **kwargs)

    def change(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self.writes.append("change")
        return super().change(*args, **kwargs)


def test_ac_10_warm_up_steps_reach_the_strategy_first_and_record_nothing() -> None:
    # Warm-up: buy at 11:00, close at 12:00, sell at 13:00, all dropped. From the start: buy at
    # 14:00, filled at the 14:00 M1 open (minute 240: 1.10240) plus the spread, and close at
    # 15:00, filled at the 15:00 M1 open (minute 300: 1.10300).
    script = {hour(1): ["buy"], hour(2): ["close"], hour(3): ["sell"]}
    script |= {hour(4): ["buy"], hour(5): ["close"]}
    strategy = StepScript(script=script)

    result = warm_run(strategy, WARM, START)

    assert [time for time, _, _ in strategy.seen] == [hour(h) for h in range(1, 7)]
    assert [side for _, _, side in strategy.seen] == [None, None, None, None, "long", None]
    assert result.orders
    assert all(e.time >= START for e in result.orders)
    assert [
        (t.direction, t.entry_time, t.entry_price, t.exit_time, t.exit_price, t.exit_reason)
        for t in result.trades
    ] == [(1, hour(4), pytest.approx(1.10250), hour(5), pytest.approx(1.10300), "signal")]


def test_ac_10_a_warm_up_step_sends_nothing_to_the_broker() -> None:
    script = {hour(h): ["buy", "close"] for h in range(1, 7)}
    broker = WriteSpy()
    writes_at: dict[datetime, int] = {}

    stepped(
        StepScript(script=script),
        [H1],
        WARM,
        START,
        broker,
        lambda step: writes_at.__setitem__(step.time, len(broker.writes)),
    )

    assert [writes_at[hour(h)] for h in (1, 2, 3)] == [0, 0, 0]
    assert writes_at[hour(4)] > 0
    assert not [e for e in broker.events if e.time < START]


def check_stepped_equals_warm_run(
    price_seed: int, parts: list[tuple[int, Gap]], seed: int, cut: int
) -> None:
    bars = make_bars(price_seed, parts)
    start = bars[cut % len(bars)].time_utc + timedelta(seconds=30)  # never a step time
    tfs = [M5, H1]
    kept, run_steps = steps(built(tfs, bars), FAR)
    # `period_end` before every `expires` (each is after its order's step, at or after `start`):
    # the end of the backtest then only cancels and closes, with reason `end_of_run`.
    full = run_engine(
        RandomCalls(seed),
        kept,
        run_steps,
        EURUSD,
        Sizing(),
        FIXED_SPREAD,
        0,
        random.Random,
        {},
        m1=columns(bars),
        period_end=run_steps[0].time,
        rule=RULE,
        trade_from=start,
    )
    live = stepped(
        RandomCalls(seed), tfs, bars, start, Broker(EURUSD, 1.0, FIXED_SPREAD, rule=RULE)
    ).result()

    assert live.orders == [e for e in full.orders if e.reason != "end_of_run"]
    assert live.trades == [t for t in full.trades if t.exit_reason != "end_of_run"]
    assert all(e.time >= start for e in full.orders)


@pytest.mark.parametrize(
    ("price_seed", "parts", "seed", "cut"),
    [
        (1, [(200, ("minutes", 3)), (150, ("weekend", 5)), (200, ("minutes", 1))], 7, 120),
        (2, [(300, ("hours", 2)), (200, ("minutes", 1))], 3, 299),
        (3, [(400, ("minutes", 1))], 11, 0),
    ],
)
def test_ac_24_stepped_engine_equals_the_engine_trading_from_the_start(
    price_seed: int, parts: list[tuple[int, Gap]], seed: int, cut: int
) -> None:
    check_stepped_equals_warm_run(price_seed, parts, seed, cut)


@pytest.mark.slow
@settings(max_examples=80, derandomize=True, deadline=None, database=None)
@given(
    price_seed=st.integers(0, 2**32 - 1),
    parts=st.lists(st.tuples(st.integers(1, 200), gaps), min_size=1, max_size=5),
    seed=st.integers(0, 2**32 - 1),
    cut=st.integers(0, 1000),
)
def test_ac_24_stepped_engine_equals_the_engine_trading_from_the_start_for_random_bars(
    price_seed: int, parts: list[tuple[int, Gap]], seed: int, cut: int
) -> None:
    check_stepped_equals_warm_run(price_seed, parts, seed, cut)


# B1-independent-positions: the account mode and the position surface of the context

HEDGING = AccountSettings(mode="hedging")


def test_ip_ac4_ip_ac5_the_context_lists_the_open_position_with_the_id_of_its_entry() -> None:
    # Minute 60 (11:00) opens the long at the ask open 1.10010; S2 sees it.
    def enter(c: Context) -> object:
        return [c.positions, c.buy(sl=1.0, tp=1.2, tag="z1")]

    strategy, _ = run_calls({S1: enter, S2: lambda c: c.positions})
    before, oid = strategy.returned[S1]  # type: ignore[misc]
    assert before == [] and oid == 1
    assert strategy.returned[S2] == [
        PositionInfo("long", 1.0, 1.10010, minute(60), 1.0, 1.2, 1, "z1")
    ]


def test_ip_ac4_ip_ac5_the_id_of_a_scaled_in_position_is_its_first_entrys() -> None:
    def second(c: Context) -> object:
        c.buy(tag="second")
        return None

    strategy, _ = run_calls(
        {S1: lambda c: c.buy(tag="first"), S2: second, S3: lambda c: c.positions}
    )
    [pos] = strategy.returned[S3]  # type: ignore[misc]
    assert (pos.id, pos.tag, pos.volume) == (1, "first", 2.0)


def test_ip_ac6_the_tag_goes_to_the_events_and_the_trade_of_the_position() -> None:
    _, result = run_calls({S1: lambda c: c.buy(tag="z1"), S2: lambda c: c.buy_limit(1.0, tag="z2")})
    assert [(e.order_id, e.event, e.tag) for e in result.orders if e.order_id is not None] == [
        (1, "placed", "z1"),
        (1, "filled", "z1"),
        (2, "placed", "z2"),
        (2, "cancelled", "z2"),
    ]
    [exit_event] = [e for e in result.orders if e.type == "position"]
    assert (exit_event.tag, exit_event.position_id) == ("z1", None)
    assert [(t.tag, t.position_id) for t in result.trades] == [("z1", None)]


def test_ip_ac6_an_untagged_order_gives_none() -> None:
    _, result = run_calls({S1: lambda c: c.buy()})
    assert {e.tag for e in result.orders} == {None}
    assert [t.tag for t in result.trades] == [None]


@pytest.mark.parametrize("tag", ["", "x" * 41, "a\nb", "a\x00", 5])
@pytest.mark.parametrize(
    "call", ["buy", "sell", "buy_limit", "sell_limit", "buy_stop", "sell_stop"]
)
def test_ip_ac7_a_bad_tag_fails_the_run_on_each_entry_call(call: str, tag: object) -> None:
    def place(c: Context) -> object:
        args = () if call in ("buy", "sell") else (1.1,)
        return getattr(c, call)(*args, tag=tag)

    with pytest.raises(StrategyFailed) as e:
        run_calls({S1: place})
    assert e.value.time_utc == S1 and "tag" in e.value.error


def test_ip_ac7_a_tag_of_40_characters_is_taken() -> None:
    strategy, _ = run_calls({S1: lambda c: c.buy(tag="x" * 40)})
    assert strategy.returned[S1] == 1


def test_ip_ac8_reading_position_in_hedging_fails_the_run_naming_positions() -> None:
    with pytest.raises(StrategyFailed) as e:
        run_calls({S1: lambda c: c.position}, account=HEDGING)
    assert e.value.time_utc == S1 and "positions" in e.value.error


def test_ip_ac8_account_mode_and_positions_are_readable_in_both_modes() -> None:
    modes = {}
    for mode, account in (("netting", AccountSettings()), ("hedging", HEDGING)):
        strategy, _ = run_calls({S1: lambda c: (c.account_mode, c.positions)}, account=account)
        modes[mode] = strategy.returned[S1]
    assert modes == {"netting": ("netting", []), "hedging": ("hedging", [])}


def test_ip_ac9_close_and_set_stops_name_the_position_in_netting_too() -> None:
    def close_it(c: Context) -> object:
        [pos] = c.positions
        c.set_stops(1.0, None, position=pos.id)
        return c.close(0.5, position=pos.id)

    strategy, result = run_calls({S1: lambda c: c.buy(), S2: close_it})
    assert strategy.returned[S2] == 2
    assert [(t.volume, t.exit_reason) for t in result.trades] == [(1.0, "end_of_run")]
    assert any(e.order_id == 2 and e.event == "filled" and e.volume == 0.5 for e in result.orders)


@pytest.mark.parametrize("call", ["close", "set_stops"])
def test_ip_ac9_in_hedging_close_and_set_stops_need_a_position(call: str) -> None:
    def act(c: Context) -> object:
        return c.close() if call == "close" else c.set_stops(1.0, None)

    with pytest.raises(StrategyFailed) as e:
        run_calls({S1: lambda c: c.buy(), S2: act}, account=HEDGING)
    assert e.value.time_utc == S2 and "position is needed" in e.value.error


@pytest.mark.parametrize("account", [AccountSettings(), HEDGING])
@pytest.mark.parametrize("call", ["close", "set_stops"])
def test_ip_ac10_a_position_that_is_not_open_fails_the_run(
    call: str, account: AccountSettings
) -> None:
    def act(c: Context) -> object:
        if call == "close":
            return c.close(position=99)
        return c.set_stops(1.0, None, position=99)

    with pytest.raises(StrategyFailed) as e:
        run_calls({S1: lambda c: c.buy(), S2: act}, account=account)
    assert e.value.time_utc == S2 and "99 is not an open position" in e.value.error


def test_ip_ac10_the_id_of_an_entry_still_waiting_is_not_an_open_position() -> None:
    def both(c: Context) -> object:
        oid = c.buy()
        return c.close(position=oid)

    with pytest.raises(StrategyFailed) as e:
        run_calls({S1: both})
    assert "not an open position" in e.value.error
