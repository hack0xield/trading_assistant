"""Sizing: `size`, `volume_rules` and the order volume under each risk mode (B1-shared-parts
AC-15, AC-16, AC-43, AC-44, spec 6.9, 6.10)."""

from collections.abc import Sequence
from datetime import datetime

import pytest
from test_engine import H1, run_full, series, t

from backtester.app.engine import StrategyFailed
from backtester.domain.market.bars import ClosedBar
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.parts.sizing import Size, Sizing, VolumeRules, size
from strategies import NoParams

EUR = VolumeRules(contract_size=100_000.0, volume_min=0.01, volume_step=0.01)
XAU = VolumeRules(contract_size=100.0, volume_min=0.01, volume_step=0.01)
MONEY = Sizing("money", None, None, 1000.0)
PERCENT = Sizing("percent", None, 1.0, None)


# AC-15: the hand-sized lots


def test_fixed_gives_the_config_volume_whatever_the_stop() -> None:
    assert size(Sizing("fixed", 0.3), EUR, 100_000.0, 1.1, None) == Size(0.3, None)
    assert size(Sizing("fixed", 0.3), EUR, 100_000.0, 1.1, 1.1) == Size(0.3, None)


def test_money_on_eurusd() -> None:
    # 1000 / (0.0020 x 100000) = 5.0 lots
    assert size(MONEY, EUR, 100_000.0, 1.1000, 1.0980) == Size(5.0, None)
    assert size(MONEY, EUR, 100_000.0, 1.0980, 1.1000) == Size(5.0, None)  # a short


def test_percent_takes_the_balance() -> None:
    # 1 % of 50,000 = 500; 500 / (0.0020 x 100000) = 2.5 lots
    assert size(PERCENT, EUR, 50_000.0, 1.1000, 1.0980) == Size(2.5, None)


def test_money_on_xauusd() -> None:
    # 6.10: 1000 / (distance x 100): a distance of 10 gives 1.0 lot, of 2.5 gives 4.0 lots
    assert size(MONEY, XAU, 100_000.0, 2000.0, 1990.0) == Size(1.0, None)
    assert size(MONEY, XAU, 100_000.0, 2000.0, 2002.5) == Size(4.0, None)


def test_the_volume_rounds_down_to_the_step() -> None:
    # 1000 / (0.0030 x 100000) = 3.333... -> 3.33 with step 0.01, 3.3 with step 0.1
    assert size(MONEY, EUR, 1.0, 1.1000, 1.0970).volume == 3.33
    coarse = VolumeRules(100_000.0, 0.1, 0.1)
    assert size(MONEY, coarse, 1.0, 1.1000, 1.0970).volume == 3.3


def test_a_volume_just_under_a_step_through_float_noise_keeps_the_step() -> None:
    # 1.1000 - 1.0980 is 0.0020000000000000018 in floats: 4.99999... lots must give 5.0
    assert size(MONEY, EUR, 1.0, 1.1000, 1.0980).volume == 5.0


# AC-16


def test_below_the_minimum_gives_no_volume() -> None:
    # 1000 / (1.0 x 100000) = 0.01 lots is the minimum; a distance of 1.5 gives 0.0066 -> 0.0
    assert size(MONEY, EUR, 1.0, 1.1, 2.6) == Size(None, "below min volume")
    assert size(MONEY, EUR, 1.0, 1.1, 2.1).volume == 0.01  # exactly the minimum is allowed


def test_a_minimum_above_the_step_refuses_the_steps_below_it() -> None:
    rules = VolumeRules(100_000.0, 0.1, 0.01)
    assert size(MONEY, rules, 1.0, 1.1000, 0.9000) == Size(None, "below min volume")


def test_no_stop_distance() -> None:
    assert size(MONEY, EUR, 1.0, 1.1, None) == Size(None, "no stop distance")
    assert size(PERCENT, EUR, 1.0, 1.1, 1.1) == Size(None, "no stop distance")


# The engine: sizes at the step time, from the balance


class Sizer(Strategy):
    """At step `i`: records `ctx.size(entry, stop)` and `ctx.volume_rules`, then places the
    orders of `script[i]` with volume 1.0."""

    type_id = "sizer"
    version = 1
    Params = NoParams

    def __init__(
        self,
        asks: dict[int, tuple[float, float | None]],
        script: dict[int, list[str]] | None = None,
    ) -> None:
        super().__init__(NoParams())
        self.asks = asks
        self.script = script or {}
        self.sizes: dict[int, Size] = {}
        self.rules: dict[int, VolumeRules] = {}

    def setup(self, ctx: Context) -> None:
        with pytest.raises(Exception, match="not available in setup"):
            _ = ctx.volume_rules
        with pytest.raises(Exception, match="not available in setup"):
            ctx.size(1.1, 1.0)

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        i = len(ctx.bars(H1)) - 1
        self.rules[i] = ctx.volume_rules
        if i in self.asks:
            self.sizes[i] = ctx.size(*self.asks[i])
        for order in self.script.get(i, []):
            if order == "close":
                ctx.close()
            else:
                getattr(ctx, order)(volume=1.0)


def sized(strategy: Sizer, sizing: Sizing, rules=EUR):
    return run_full(strategy, sizing=sizing, rules_at=lambda _: rules)


def test_size_in_a_run_uses_the_step_rules_and_the_balance() -> None:
    strategy = Sizer({0: (1.1000, 1.0980)})
    sized(strategy, MONEY)
    assert strategy.sizes[0] == Size(5.0, None)


def test_balance_after_a_loss_makes_the_next_size_smaller() -> None:
    # 6.9: the short of 1 lot opens at bar 1 (1.10050) and closes at bar 3 (1.10210): -160 USD.
    # Balance 99,840: 1 % = 998.4; 998.4 / (0.0020 x 100000) = 4.992 -> 4.99 lots.
    strategy = Sizer({0: (1.1, 1.098), 4: (1.1, 1.098)}, {0: ["sell"], 2: ["close"]})
    result = sized(strategy, PERCENT)
    assert [tr.usd for tr in result.trades] == [-160.0]
    assert strategy.sizes[0].volume == 5.0
    assert strategy.sizes[4].volume == 4.99


def test_an_open_positions_profit_does_not_move_the_size() -> None:
    # 6.9: the balance, not the equity; the long of bar 0 floats in profit at step 2
    strategy = Sizer({0: (1.1, 1.098), 2: (1.1, 1.098)}, {0: ["buy"]})
    sized(strategy, PERCENT)
    assert strategy.sizes[0] == strategy.sizes[2] == Size(5.0, None)


def test_the_rules_are_those_of_the_step_time() -> None:
    # AC-44: the contract size changes after the step of bar 1 (time t(2))
    def rules_at(time: datetime) -> VolumeRules:
        return EUR if time <= t(2) else XAU

    strategy = Sizer({1: (2000.0, 1990.0), 3: (2000.0, 1990.0)})
    run_full(strategy, sizing=MONEY, rules_at=rules_at)
    assert [strategy.rules[i] for i in range(5)] == [EUR, EUR, XAU, XAU, XAU]
    assert strategy.sizes[1] == Size(None, "below min volume")  # 1000 / (10 x 100000) = 0.001
    assert strategy.sizes[3].volume == 1.0  # 1000 / (10 x 100)


def test_the_rules_are_unavailable_without_a_source() -> None:
    class Reads(Sizer):
        def setup(self, ctx: Context) -> None:
            pass

    with pytest.raises(StrategyFailed, match="no volume rules"):
        run_full(Reads({0: (1.1, 1.0)}))


def test_fixed_sizes_without_volume_rules() -> None:
    # AC-15: fixed gives the config volume and needs no rules source
    strategy = Sizer({0: (1.1, 1.098)})

    def on_step(ctx: Context, closed: Sequence[ClosedBar]) -> None:
        strategy.sizes[0] = ctx.size(1.1, 1.098)

    strategy.setup = lambda ctx: None  # type: ignore[method-assign]
    strategy.on_step = on_step  # type: ignore[method-assign]
    run_full(strategy, sizing=Sizing(volume=0.5))
    assert strategy.sizes[0] == Size(0.5)


# AC-43


@pytest.mark.parametrize("sizing", [PERCENT, MONEY], ids=["percent", "money"])
def test_an_order_without_a_volume_raises(sizing: Sizing) -> None:
    class NoVolume(Sizer):
        def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
            ctx.buy()

    with pytest.raises(StrategyFailed, match=f"volume is needed with risk mode {sizing.mode}"):
        run_full(NoVolume({}), sizing=sizing, rules_at=lambda _: EUR)


def test_an_order_with_a_volume_is_placed_under_percent() -> None:
    result = sized(Sizer({}, {0: ["buy"], 2: ["close"]}), PERCENT)
    assert [tr.volume for tr in result.trades] == [1.0]


def test_fixed_keeps_the_default_volume() -> None:
    class Default(Sizer):
        def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
            if len(ctx.bars(H1)) == 1:
                ctx.buy()

    assert [tr.volume for tr in run_full(Default({}), series(), volume=0.4).trades] == [0.4]
