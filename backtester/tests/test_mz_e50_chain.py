"""The chain of `margin_zone_e50`: a child zone after each take profit, entered on a daily
crossing or a limit retest (B1-mz-e50-chain AC-1, AC-4 to AC-19, AC-22). Prices are those of the
synthetic series of `test_mz_e50_strategy` (plan 1.8): its short trade (H 1.102, E50 1.09675)
gives the child E50 1.0915, MZ0 1.08675, MZ100 1.08575.

Priority tests need their own setups on this series. A take profit always makes a newer extreme,
and so a newer zone. The gate refuses a regular cross for "close known before the last exit" only
while the TP bar's H4 bar is still open (TP in bar 1000). A regular cross supersedes a sell limit
only with a zone whose E50 is below the limit (second margin row, dFMZ 0.005). A child
`insufficient_margin` needs `terms_at` to change the contract size after the TP: a plain small
account gains enough from the TP. A regular and a chain cross at one step need a spike above the
12-bar window (a new short zone) and a TP bar low below Monday's close; otherwise that close is a
new low and flips the zone long."""

import random
from datetime import datetime

import pytest
from test_engine import FAR, FIXED_SPREAD, columns
from test_mz_e50_strategy import (
    DAILY_CLOSE,
    ENTRY_STEP,
    EURUSD,
    FRIDAY_STEP,
    M1,
    MARGIN_ROW,
    MZ0,
    RULE,
    TUESDAY_STEP,
    E,
    N,
    adverse,
    at,
    bar_time,
    bars_of,
    build_m1,
    datasets,
    made_by,
    rows,
    run,
    signals,
)

from backtester.app.engine import EngineResult, run_engine
from backtester.domain.execution.costs import AccountSettings, Terms
from backtester.domain.market.broker import run_range
from backtester.domain.market.steps import steps
from backtester.domain.strategy.margin_zone_e50.strategy import MarginZoneE50, MarginZoneE50Params
from backtester.domain.strategy.parts.sizing import Sizing, VolumeRules

CHILD_E50, CHILD_MZ0, CHILD_MZ100 = 1.0915, 1.08675, 1.08575
TP_STEP = bar_time(913) + M1.bar  # the step that sees the take profit of bar 913
LONGER = 1200  # bars: through Wednesday's close, known at bar 1104


def tp_run(close: float, n: int = N, bars: dict | None = None, **moves: float) -> EngineResult:
    """The short trade of the series takes its profit in bar 913, which closes at `close`."""
    bar_913 = (E, E, 1.0915, close)
    return run(build_m1(n, bars={913: bar_913, **(bars or {})}, **moves), chain=True)


def run_small(m1: list, terms_at, **params: object) -> EngineResult:
    """`run` on a 100 USD account whose margin follows `terms_at`."""
    kept, run_steps = steps(bars_of(m1), FAR)
    last = RULE.to_server(m1[-1].time_utc).date()
    chart = MarginZoneE50Params(**params)
    return run_engine(
        MarginZoneE50(chart),
        kept,
        run_steps,
        EURUSD,
        Sizing(),
        FIXED_SPREAD,
        0,
        random.Random,
        datasets(30, [MARGIN_ROW]),
        MarginZoneE50.chart_elements(chart),
        m1=columns(m1),
        period_end=run_range(RULE, last, last)[1],
        terms_at=terms_at,
        rule=RULE,
        account=AccountSettings(balance=100.0),
        daily_close=DAILY_CLOSE,
        rules_at=lambda _: VolumeRules(100_000.0, 0.01, 0.01),
    )


def chain_signals(r: EngineResult) -> list[tuple]:
    return [(s.time, s.name, s.price, s.text) for s in r.signals if s.name.startswith("chain")]


def test_a_take_profit_makes_one_child_with_the_levels_and_the_signal_text() -> None:
    r = tp_run(1.0917, from_914=1.0917)
    assert chain_signals(r) == [
        (TP_STEP, "chain zone", CHILD_E50, "depth 1, daily, MZ0 1.08675, MZ100 1.08575")
    ]
    assert [t.exit_reason for t in r.trades] == ["take_profit"]
    assert at(r, "Chain E50", TP_STEP).value == pytest.approx(CHILD_E50)
    zone = at(r, "Chain zone", TP_STEP)
    assert (zone.low, zone.high) == pytest.approx((CHILD_MZ100, CHILD_MZ0))


@pytest.mark.parametrize(
    ("close", "mode"), [(1.0917, "daily"), (1.0915, "daily"), (1.0910, "limit")]
)
def test_the_mode_is_chosen_from_the_bid_close_of_the_newest_m1_bar(
    close: float, mode: str
) -> None:
    # P exactly at the child's E50 is `daily` (AC-7): the levels carry no float noise.
    r = tp_run(close, from_914=close)
    [(_, _, price, text)] = chain_signals(r)
    assert (price, text.split(", ")[1]) == (CHILD_E50, mode)


def test_a_close_at_mz0_or_beyond_ends_the_chain_at_creation() -> None:
    r = tp_run(1.0865, from_914=1.0865)
    assert chain_signals(r) == [
        (TP_STEP, "chain zone", CHILD_E50, "depth 1, ended, MZ0 1.08675, MZ100 1.08575"),
        (TP_STEP, "chain target reached", 1.0865, "at creation"),
    ]
    # An ended child is never pending: no chain values are recorded (plan 1.5).
    assert rows(r, "Chain E50") == [] and rows(r, "Chain zone") == []


def test_a_close_exactly_at_mz0_ends_the_chain_at_creation() -> None:
    r = tp_run(1.08675, from_914=1.08675)
    assert [s[1] for s in chain_signals(r)] == ["chain zone", "chain target reached"]


def test_a_stop_loss_an_early_exit_and_the_end_of_the_run_make_no_child() -> None:
    stopped = run(build_m1(N, bars={913: (E, 1.1005, E, E)}), chain=True)
    assert [t.exit_reason for t in stopped.trades] == ["stop_loss"]
    early = run(adverse(), chain=True, early_exit=True, last_day=30)
    assert early.trades[0].exit_reason == "signal"
    ended = run(build_m1(N), chain=True)
    assert ended.trades[0].exit_reason == "end_of_run"
    for r in (stopped, early, ended):
        assert chain_signals(r) == []
        assert rows(r, "Chain E50") == []


def test_with_chain_off_a_take_profit_makes_no_child_and_no_elements() -> None:
    r = run(build_m1(N, bars={913: (E, E, 1.0915, 1.0917)}, from_914=1.0917))
    assert [t.exit_reason for t in r.trades] == ["take_profit"]
    assert chain_signals(r) == []
    assert not any(x.name.startswith("Chain") for x in r.elements)


def test_a_daily_child_enters_on_the_next_two_closes() -> None:
    # Friday closes at 1.0917, above the child's E50, Monday at 1.0905, below it: a true cross.
    r = tp_run(1.0917, from_914=1.0917, from_960=1.0905)
    assert [s[1] for s in chain_signals(r)] == ["chain zone", "chain cross"]
    assert signals(r)[-1] == (TUESDAY_STEP, "chain cross", 1.0905)
    placed = [e for e in r.orders if e.type == "market" and e.event == "placed"]
    assert [(e.time, e.side, e.sl, e.tp) for e in placed] == [
        (ENTRY_STEP, "sell", None, MZ0),
        (TUESDAY_STEP, "sell", None, CHILD_MZ0),
    ]
    [filled] = [
        e for e in r.orders if e.type == "market" and e.event == "filled" and e.time > TP_STEP
    ]
    assert filled.fill_price == pytest.approx(1.0905)
    # The stops: `2E - MZ100` and the take profit (AC-17), set at the step after the fill.
    [stops] = [
        e for e in r.orders if e.type == "position" and e.event == "changed" and e.time > TP_STEP
    ]
    assert (stops.time, stops.sl, stops.tp) == (TUESDAY_STEP + M1.bar, 1.09525, CHILD_MZ0)


def test_no_chain_cross_is_recorded_while_the_daily_childs_trade_is_open() -> None:
    # The child enters on Tuesday (Friday 1.0917, Monday 1.0905). Wednesday closes at 1.0917, above
    # its E50 (an early-exit warning), Thursday at 1.0905 below it: no `chain cross`, no order.
    r = tp_run(
        1.0917,
        n=1400,
        from_914=1.0917,
        from_960=1.0905,
        from_1009=1.0917,
        from_1057=1.0905,
    )
    assert [s.time for s in r.signals if s.name == "chain cross"] == [TUESDAY_STEP]
    assert len([e for e in r.orders if e.type == "market" and e.event == "placed"]) == 2
    assert [t.exit_reason for t in r.trades] == ["take_profit", "end_of_run"]


def test_a_crossing_with_a_close_known_before_the_child_does_not_enter() -> None:
    # Thursday's close (1.096) was known before the child; Friday's (1.0905) crosses E50, yet the
    # pair is no chain cross (AC-15).
    r = tp_run(1.0917, from_914=1.0905)
    assert [s[1] for s in chain_signals(r)] == ["chain zone"]
    assert len([e for e in r.orders if e.type == "market" and e.event == "placed"]) == 1


def test_a_false_cross_on_the_child_makes_no_signal_and_no_entry() -> None:
    r = tp_run(1.0917, from_914=1.0905, from_960=1.0917)
    assert [s[1] for s in chain_signals(r)] == ["chain zone"]
    assert r.trades[0].exit_reason == "take_profit" and len(r.trades) == 1


def test_a_rejected_chain_cross_leaves_the_child_pending_and_a_later_one_enters() -> None:
    # Monday's entry fills at 1.0865, beyond the child's MZ0, and is rejected (AC-16); Tuesday
    # closes above E50, Wednesday below it: the child enters.
    r = tp_run(
        1.0917,
        n=LONGER,
        bars={1008: (1.0865,) * 4},
        from_914=1.0917,
        from_960=1.0905,
        from_1009=1.0917,
        from_1057=1.0905,
    )
    crosses = [s for s in r.signals if s.name == "chain cross"]
    assert [s.time for s in crosses] == [TUESDAY_STEP, bar_time(1104)]
    market = [
        (e.time, e.event, e.reason) for e in r.orders if e.type == "market" and e.time > TP_STEP
    ]
    assert market == [
        (TUESDAY_STEP, "placed", None),
        (TUESDAY_STEP, "rejected", "invalid_stops"),
        (bar_time(1104), "placed", None),
        (bar_time(1104), "filled", None),
    ]
    assert [t.direction for t in r.trades] == [-1, -1]
    assert [s.name for s in r.signals].count("chain zone") == 1  # still the first child


def test_a_take_profit_of_a_child_trade_makes_a_depth_2_child() -> None:
    # The child enters at 1.0905 on Monday's close and reaches its MZ0 in bar 1009; the second
    # child has anchor 1.0915 and the inherited distances 0.01 and 0.011 (AC-4, AC-5).
    r = tp_run(
        1.0917,
        bars={1009: (1.0905, 1.0905, 1.0865, 1.0870)},
        from_914=1.0917,
        from_960=1.0905,
        from_1010=1.0870,
    )
    zones = [s for s in r.signals if s.name == "chain zone"]
    assert [s.text for s in zones] == [
        "depth 1, daily, MZ0 1.08675, MZ100 1.08575",
        "depth 2, daily, MZ0 1.08150, MZ100 1.08050",
    ]
    assert zones[1].price == pytest.approx(1.08625)
    assert [t.exit_reason for t in r.trades] == ["take_profit", "take_profit"]
    assert zones[1].time == bar_time(1009) + M1.bar
    assert at(r, "Chain E50", zones[1].time).value == pytest.approx(1.08625)


def test_the_chain_elements_are_recorded_at_creation_and_each_h4_close_while_pending() -> None:
    r = tp_run(1.0917, from_914=1.0917)
    times = [x.time for x in rows(r, "Chain E50")]
    h4_closes = [x.time for x in rows(r, "E50") if x.time > TP_STEP]
    assert times == [TP_STEP, *h4_closes] and len(times) > 1
    assert [x.time for x in rows(r, "Chain zone")] == times
    assert all(x.value == pytest.approx(CHILD_E50) for x in rows(r, "Chain E50"))
    assert not any(x.time < TP_STEP for x in rows(r, "Chain E50"))


def test_the_chain_elements_stop_when_the_chain_ends() -> None:
    # The child trade's take profit closes at 1.0810, beyond the second child's MZ0 1.0815.
    r = tp_run(
        1.0917,
        bars={1009: (1.0905, 1.0905, 1.0805, 1.0810)},
        from_914=1.0917,
        from_960=1.0905,
        from_1010=1.0810,
    )
    [end] = [s for s in r.signals if s.name == "chain target reached"]
    assert end.time == bar_time(1009) + M1.bar and end.text == "at creation"
    assert not any(x.time > end.time for x in rows(r, "Chain E50"))
    assert not any(x.time == end.time for x in rows(r, "Chain E50"))


# The limit mode (AC-11 to AC-14)

LIMIT_CLOSE = 1.0910  # between the child's E50 1.0915 and MZ0 1.08675: mode `limit`
FILL_BAR = 960  # Monday's first bar
LIMIT_FILL = (LIMIT_CLOSE, 1.0916, LIMIT_CLOSE, LIMIT_CLOSE)  # reaches E50 from below


def limit_run(n: int = N, bars: dict | None = None, **moves: float) -> EngineResult:
    return tp_run(LIMIT_CLOSE, n=n, bars=bars, from_914=LIMIT_CLOSE, **moves)


def child_orders(r: EngineResult, type_: str = "limit") -> list[tuple]:
    return [
        (e.time, e.event, e.side, e.price, e.sl, e.tp, e.fill_price, e.reason)
        for e in r.orders
        if e.type == type_ and e.time >= TP_STEP
    ]


def test_a_limit_child_places_a_sell_limit_at_e50_with_the_take_profit_and_no_stop() -> None:
    r = limit_run()
    assert child_orders(r)[0] == (TP_STEP, "placed", "sell", CHILD_E50, None, CHILD_MZ0, None, None)
    # An unfilled limit is cancelled at the end of the run (6.8): no trade, one `end_of_run`.
    assert child_orders(r)[1:] == [
        (r.orders[-1].time, "cancelled", "sell", CHILD_E50, None, CHILD_MZ0, None, "end_of_run")
    ]
    assert [t.exit_reason for t in r.trades] == ["take_profit"]
    assert [s[1] for s in chain_signals(r)] == ["chain zone"]


def test_a_limit_fill_gets_the_stops_of_the_child_and_the_early_exit_against_its_e50() -> None:
    r = limit_run(bars={FILL_BAR: LIMIT_FILL})
    fills = [e for e in child_orders(r) if e[1] == "filled"]
    assert fills[0][0] == bar_time(FILL_BAR) and fills[0][6] == pytest.approx(CHILD_E50)
    [stops] = [
        e for e in r.orders if e.type == "position" and e.event == "changed" and e.time > TP_STEP
    ]
    assert stops.time == bar_time(FILL_BAR) + M1.bar
    assert (stops.sl, stops.tp) == (pytest.approx(2 * CHILD_E50 - CHILD_MZ100), CHILD_MZ0)
    assert [t.exit_reason for t in r.trades] == ["take_profit", "end_of_run"]
    # AC-17: the early exit works against the child's E50 (1.0915): two closes above it exit.
    early = run(
        build_m1(
            1200,
            bars={913: (E, E, 1.0915, LIMIT_CLOSE), FILL_BAR: LIMIT_FILL},
            from_914=LIMIT_CLOSE,
            from_961=1.0925,
        ),
        chain=True,
    )
    assert [t.exit_reason for t in early.trades] == ["take_profit", "signal"]


@pytest.mark.parametrize("low", [1.0865, CHILD_MZ0])  # beyond MZ0, and exactly at it (AC-12)
def test_mz0_reached_before_the_fill_cancels_the_limit_and_ends_the_chain(low: float) -> None:
    r = limit_run(bars={FILL_BAR: (LIMIT_CLOSE, LIMIT_CLOSE, low, 1.0870)}, from_961=1.0870)
    step = bar_time(FILL_BAR) + M1.bar
    assert chain_signals(r)[1:] == [(step, "chain target reached", CHILD_MZ0, "before fill")]
    assert child_orders(r)[1:] == [
        (step, "cancelled", "sell", CHILD_E50, None, CHILD_MZ0, None, "strategy")
    ]
    assert [t.exit_reason for t in r.trades] == ["take_profit"]
    assert not any(x.time > step for x in rows(r, "Chain E50"))


def test_a_fill_in_a_bar_that_also_reaches_mz0_keeps_the_trade_and_flags_it_ambiguous() -> None:
    r = limit_run(bars={FILL_BAR: (LIMIT_CLOSE, 1.0916, 1.0860, 1.0870)}, from_961=1.0870)
    assert [s[1] for s in chain_signals(r)] == ["chain zone"]  # no `before fill`
    [first, child] = r.trades
    assert child.ambiguous is True and child.entry_time == bar_time(FILL_BAR)
    assert child.exit_reason != "take_profit" or child.exit_time > bar_time(FILL_BAR) + M1.bar
    assert first.ambiguous is False


def test_a_limit_the_broker_rejects_for_margin_ends_the_chain_with_no_trade() -> None:
    # The first entry needs little margin (contract 5,000); by the child's fill the contract is
    # 100,000 and the 100 USD account cannot carry 1,091 USD of margin.
    def terms_at(t: datetime) -> Terms:
        return Terms(0, 0.0, 0.0, 3, 0, 5_000.0 if t < TP_STEP else 100_000.0, False)

    m1 = build_m1(N, bars={913: (E, E, 1.0915, LIMIT_CLOSE), FILL_BAR: LIMIT_FILL}, from_914=1.0910)
    r = run_small(m1, terms_at, chain=True)
    assert [s[1] for s in chain_signals(r)] == ["chain zone"]
    assert [e[1:] for e in child_orders(r)][1:] == [
        ("rejected", "sell", CHILD_E50, None, CHILD_MZ0, None, "insufficient_margin")
    ]
    assert len(r.trades) == 1
    # The chain is over: a later fill-level price places nothing more.
    assert len([e for e in r.orders if e.type == "limit" and e.event == "placed"]) == 1


# Priority (AC-18, 6.4)

SMALLER = {**MARGIN_ROW, "valid_from": bar_time(905), "margin": 625.0}  # dFMZ 0.005 from here


def test_a_regular_entry_supersedes_a_pending_limit() -> None:
    # A low at 1.0885 makes a long zone with E50 1.091125, below the child's limit at 1.0915; the
    # close of Monday crosses it at 1.0913 without touching the limit.
    m1 = build_m1(N, bars={913: (E, E, 1.0915, LIMIT_CLOSE)}, from_914=1.0910, from_930=1.0885)
    m1 = m1[:1007] + build_m1(N, from_914=1.0910, from_930=1.0885, from_1007=1.0913)[1007:]
    r = run(m1, chain=True, margins=[MARGIN_ROW, SMALLER])
    cross_step = TUESDAY_STEP
    assert [s[1] for s in chain_signals(r)] == ["chain zone", "chain superseded"]
    assert chain_signals(r)[1] == (cross_step, "chain superseded", 1.0913, None)
    assert child_orders(r) == [
        (TP_STEP, "placed", "sell", CHILD_E50, None, CHILD_MZ0, None, None),
        (cross_step, "cancelled", "sell", CHILD_E50, None, CHILD_MZ0, None, "strategy"),
    ]
    market = [e for e in r.orders if e.type == "market" and e.time > TP_STEP]
    assert [(e.time, e.event, e.side) for e in market] == [
        (cross_step, "placed", "buy"),
        (cross_step, "filled", "buy"),
    ]
    assert not any(x.time > cross_step for x in rows(r, "Chain E50"))  # the chain ended


def test_a_regular_entry_supersedes_a_pending_daily_child_and_no_chain_cross_enters() -> None:
    r = tp_run(1.0917, from_914=1.0917, from_960=1.0975)
    assert [(s[1], s[2]) for s in chain_signals(r)[1:]] == [("chain superseded", 1.0975)]
    assert "chain cross" not in [s.name for s in r.signals]
    market = [e for e in r.orders if e.type == "market" and e.time > TP_STEP]
    assert [(e.event, e.side) for e in market] == [("placed", "buy"), ("filled", "buy")]
    assert not any(x.time > market[0].time for x in rows(r, "Chain E50"))


def test_a_regular_and_a_chain_cross_at_one_step_place_only_the_regular_entry() -> None:
    # A spike to 1.103 in bar 930 makes a short zone: dFMZ 0.02192 from a margin of 2740 puts its
    # E50 at 1.09149, next to the child's 1.0915. Friday closes above both, Monday below both.
    wide = {**MARGIN_ROW, "valid_from": bar_time(905), "margin": 2740.0}
    m1 = build_m1(
        N,
        bars={913: (E, E, 1.089, 1.0917), 930: (1.0917, 1.103, 1.0917, 1.0917)},
        from_914=1.0917,
        from_960=1.0905,
    )
    r = run(m1, chain=True, margins=[MARGIN_ROW, wide])
    assert [(s.time, s.name) for s in r.signals if s.time >= TUESDAY_STEP] == [
        (TUESDAY_STEP, "true cross"),
        (TUESDAY_STEP, "chain cross"),
        (TUESDAY_STEP, "chain superseded"),
    ]
    market = [e for e in r.orders if e.type == "market" and e.time > TP_STEP]
    assert [(e.time, e.event, e.side) for e in market] == [
        (TUESDAY_STEP, "placed", "sell"),
        (TUESDAY_STEP, "filled", "sell"),
    ]
    assert market[0].tp == pytest.approx(1.103 - 0.02192, abs=1e-5)  # the regular zone's MZ0
    assert market[0].tp != CHILD_MZ0
    assert not any(x.time > TUESDAY_STEP for x in rows(r, "Chain E50"))  # the chain ended


def test_a_regular_cross_the_gate_refuses_leaves_the_child() -> None:
    # The parent exits in bar 1000, after Friday's close and before Monday's: the pair that
    # crosses the long zone (1.0955 to 1.1035) has a close known before the exit (6.4).
    r = run(
        build_m1(N, bars={1000: (E, E, 1.0915, 1.0917)}, from_1001=1.0917, from_1007=1.1035),
        chain=True,
    )
    assert [s.name for s in r.signals][-1] == "true cross"
    assert [s[1] for s in chain_signals(r)] == ["chain zone"]
    assert len([e for e in r.orders if e.type == "market" and e.event == "placed"]) == 1
    assert rows(r, "Chain E50")[-1].time == rows(r, "E50")[-1].time  # still recorded at the end


# AC-22


@pytest.mark.slow
@pytest.mark.parametrize("mode", ["limit", "daily"])
def test_a_chain_run_cut_at_a_step_time_equals_the_full_run_up_to_it(mode: str) -> None:
    close = LIMIT_CLOSE if mode == "limit" else 1.0917
    m1 = build_m1(
        N,
        bars={913: (E, E, 1.0915, close), FILL_BAR: (close, 1.0916, close, close)},
        from_914=close,
        from_961=1.0905 if mode == "daily" else close,
    )
    full = run(m1, chain=True)
    assert any(s.name == "chain zone" for s in full.signals)
    for cut in (
        bar_time(913),
        TP_STEP,
        TP_STEP + M1.bar,
        bar_time(930),
        FRIDAY_STEP,
        bar_time(FILL_BAR),
        bar_time(FILL_BAR) + M1.bar,
        TUESDAY_STEP,
        TUESDAY_STEP + 2 * M1.bar,
    ):
        assert made_by(run(m1, cut=cut, chain=True), cut) == made_by(full, cut), cut
