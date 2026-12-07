"""The engine and simulated fills, hand-calculated (B1-walking-skeleton AC-23–AC-27, AC-30, AC-32).

Instrument: 5 digits (point 0.00001), contract size 100,000; spread 10 points (0.00010).
"""

import random
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import BaseModel

from backtester.app.engine import StrategyFailed, run_engine
from backtester.domain.execution.simulated import Trade
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.strategy.base import Context, Strategy

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
T0 = datetime(2025, 1, 6, tzinfo=UTC)
OPENS = [1.10000, 1.10050, 1.10100, 1.10200, 1.10150]
CLOSES = [1.10040, 1.10090, 1.10180, 1.10160, 1.10300]


def t(i: int) -> datetime:
    return T0 + timedelta(hours=i)


def series(n: int = len(OPENS)) -> list[Bar]:
    return [Bar(t(i), OPENS[i], 1.2, 1.0, CLOSES[i], 1, 0) for i in range(n)]


class NoParams(BaseModel):
    pass


class Scripted(Strategy):
    """Places the orders of `script[i]` on bar i."""

    type_id = "scripted"
    version = "1"
    Params = NoParams

    def __init__(self, script: dict[int, list[str]]) -> None:
        super().__init__(NoParams())
        self.script = script
        self.seen: list[tuple[int, str | None]] = []

    def on_bar(self, ctx: Context) -> None:
        i = len(ctx.bars) - 1
        self.seen.append((i, ctx.position))
        for order in self.script.get(i, []):
            getattr(ctx, order)()


def run(strategy: Strategy, bars: list[Bar] | None = None, volume: float = 1.0) -> list[Trade]:
    bars = series() if bars is None else bars
    return run_engine(strategy, bars, EURUSD, volume, 10, 0, random.Random)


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


# AC-27


def test_second_open_while_a_position_is_open_fails_the_run() -> None:
    with pytest.raises(StrategyFailed) as e:
        run(Scripted({0: ["buy"], 1: ["buy"]}))
    assert e.value.type_id == "scripted"
    assert e.value.bar_time_utc == t(1)
    assert "OrderRefused" in e.value.error


def test_two_opens_on_one_bar_fail_the_run() -> None:
    with pytest.raises(StrategyFailed) as e:
        run(Scripted({0: ["buy", "sell"]}))
    assert e.value.bar_time_utc == t(0)


def test_close_then_buy_on_one_bar_reverses() -> None:
    trades = run(Scripted({0: ["sell"], 2: ["close", "buy"]}))
    assert trades == [
        Trade(-1, t(1), 1.10050, t(3), 1.10210, 1.0, -160.0, -160.0, "signal"),
        # Long from bar 3 open 1.10200 + spread; end of run at bar 4 close 1.10300.
        Trade(1, t(3), 1.10210, t(4), 1.10300, 1.0, 90.0, 90.0, "end_of_run"),
    ]


def test_close_without_a_position_does_nothing() -> None:
    assert run(Scripted({0: ["close"], 1: ["close"]})) == []


# AC-23


class Peeker(Strategy):
    type_id = "peeker"
    version = "1"
    Params = NoParams

    def __init__(self, index: int) -> None:
        super().__init__(NoParams())
        self.index = index
        self.read: list[float] = []

    def on_bar(self, ctx: Context) -> None:
        i = len(ctx.bars) - 1
        self.read.append(ctx.bars[i + self.index].close)


def test_reading_the_next_bar_fails_the_run() -> None:
    with pytest.raises(StrategyFailed) as e:
        run(Peeker(1))
    assert e.value.bar_time_utc == t(0)
    assert "IndexError" in e.value.error


def test_bars_hold_0_to_i_only() -> None:
    seen: list[tuple[int, float, list[float], list[float]]] = []

    class Reader(Peeker):
        def on_bar(self, ctx: Context) -> None:
            sliced = [b.close for b in ctx.bars[:]]
            iterated = [b.close for b in ctx.bars]
            seen.append((len(ctx.bars), ctx.bars[-1].close, sliced, iterated))

    run(Reader(0))
    assert [n for n, _, _, _ in seen] == [1, 2, 3, 4, 5]
    assert [last for _, last, _, _ in seen] == CLOSES
    assert all(s == it == CLOSES[:n] for n, _, s, it in seen)


# AC-8


def test_any_strategy_error_names_the_type_and_bar() -> None:
    class Broken(Peeker):
        def on_bar(self, ctx: Context) -> None:
            if len(ctx.bars) == 3:
                raise ValueError("boom")

    with pytest.raises(StrategyFailed) as e:
        run(Broken(0))
    assert (e.value.type_id, e.value.bar_time_utc, e.value.error) == (
        "peeker",
        t(2),
        "ValueError: boom",
    )


# AC-32


class Drawer(Peeker):
    def on_bar(self, ctx: Context) -> None:
        self.read.append(ctx.rng.random())


def draws(seed: int) -> list[float]:
    strategy = Drawer(0)
    run_engine(strategy, series(), EURUSD, 1.0, 10, seed, random.Random)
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

    run_engine(Drawer(0), series(), EURUSD, 1.0, 10, 42, make_rng)
    assert seeds == [42]


def test_no_bars_no_trades() -> None:
    assert run(Scripted({}), bars=[]) == []
