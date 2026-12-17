"""Run metrics and the equity curve from the run's trades (B1-walking-skeleton AC-37;
B1-run-store AC-1–AC-10)."""

from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.metrics.metrics import (
    EquityPoint,
    Metrics,
    equity_curve,
    metrics,
    position_metrics,
    trade_r,
)

T = datetime(2025, 1, 6, tzinfo=UTC)
START = 100_000.0
POINT = 0.00001


def day(t: datetime) -> date:
    return t.date()


def trade(points: float, usd: float, **kw) -> Trade:
    return Trade(1, T, 1.1, kw.pop("exit_time", T), 1.1, 1.0, points, usd, "signal", **kw)


def m(trades: list[Trade]) -> Metrics:
    return metrics(trades, START, POINT, day)


def test_no_trades() -> None:
    assert m([]) == Metrics(
        trades=0, wins=0, losses=0, win_rate=None, net_points=0.0, net_usd=0.0,
        gross_profit_usd=0.0, gross_loss_usd=0.0, profit_factor=None, expectancy_usd=None,
        expectancy_points=None, avg_r=None, r_trades=0, starting_balance=START,
        final_balance=START, max_drawdown_points=0.0, max_drawdown_usd=0.0,
        max_drawdown_pct=0.0, max_consecutive_losses=0, worst_day=None, commission_usd=0.0,
        swap_usd=0.0,
    )  # fmt: skip


def test_hand_calculated() -> None:
    trades = [
        trade(120.0, 120.0),  # balance 100,120 (peak)
        trade(-50.5, -50.5),  # 100,069.50
        trade(-30.0, -30.0),  # 100,039.50: drop 80.50 from the peak
        trade(0.0, 0.0),  # neither a win nor a loss
        trade(200.3, 200.3),  # 100,239.80 (new peak)
        trade(-10.1, -10.1),  # 100,229.70
    ]
    r = m(trades)
    assert (r.trades, r.wins, r.losses) == (6, 2, 3)  # AC-2
    assert r.win_rate == 0.3333
    assert r.net_points == 229.7
    assert r.net_usd == 229.7
    assert r.final_balance == 100_229.7
    assert r.max_drawdown_points == 80.5
    assert r.max_drawdown_usd == 80.5
    assert (r.gross_profit_usd, r.gross_loss_usd) == (320.3, 90.6)  # AC-3
    assert r.profit_factor == 3.54  # 320.3 / 90.6 = 3.5353
    assert r.max_consecutive_losses == 2  # AC-7: the zero trade ends the run
    # AC-6: 80.5 / 100,120
    assert r.max_drawdown_pct == 0.08


def test_a_win_counts_by_usd_not_points() -> None:
    # B1-run-store AC-2: positive points, but costs make the trade a loss
    r = m([trade(5.0, -1.2, commission=-3.0), trade(-5.0, 2.0)])
    assert (r.wins, r.losses) == (1, 1)


def test_drawdown_counts_from_the_starting_balance() -> None:
    r = m([trade(-40.0, -400.0), trade(10.0, 100.0), trade(-25.0, -250.0)])
    # USD: 99,600 -> 99,700 -> 99,450: the peak is still 100,000. Points peak at 0.
    assert r.max_drawdown_usd == 550.0
    assert r.max_drawdown_points == 55.0
    assert r.wins == 1
    assert r.win_rate == 0.3333
    assert r.final_balance == 99_450.0
    assert r.max_drawdown_pct == 0.55  # AC-6: 550 / 100,000
    assert r.max_consecutive_losses == 1


def test_only_wins_have_no_drawdown_and_no_profit_factor() -> None:
    r = m([trade(1.0, 10.0), trade(2.0, 20.0)])
    assert (r.max_drawdown_points, r.max_drawdown_usd, r.win_rate) == (0.0, 0.0, 1.0)
    assert (r.max_drawdown_pct, r.profit_factor, r.gross_loss_usd) == (0.0, None, 0.0)


def test_sums_are_rounded() -> None:
    r = m([trade(0.1, 0.1), trade(0.2, 0.2)])
    assert (r.net_points, r.net_usd) == (0.3, 0.3)


def test_expectancy() -> None:
    # AC-4: net 30.00 USD and 7.5 points over 3 trades
    r = m([trade(10.0, 10.0), trade(-2.5, -5.0), trade(0.0, 25.0)])
    assert (r.expectancy_usd, r.expectancy_points) == (10.0, 2.5)
    r = m([trade(1.0, 1.0), trade(0.0, 0.0), trade(0.0, 0.0)])
    assert (r.expectancy_usd, r.expectancy_points) == (0.33, 0.3)


def test_average_r() -> None:
    # AC-5: entry 1.1, stop 1.099 is 100 points away; stop 1.098 is 200 points away
    trades = [
        trade(200.0, 20.0, initial_sl=1.099),  # +2.0 R
        trade(-200.0, -20.0, initial_sl=1.098),  # -1.0 R
        trade(50.0, 5.0),  # no stop: not counted
        trade(50.0, 5.0, initial_sl=1.1),  # a stop at the entry: not counted
    ]
    r = m(trades)
    assert (r.avg_r, r.r_trades) == (0.5, 2)
    assert m([trade(1.0, 1.0)]).avg_r is None


@pytest.mark.parametrize(
    ("points", "entry", "sl", "r"),
    [
        (30.0, 1.1, 1.0998, 1.5),  # +30 points on a 20-point stop
        (-20.0, 1.1, 1.1002, -1.0),  # a short's stop above the entry
        (200.0, 1.1, 1.099, 2.0),
        (50.0, 1.1, None, None),  # no stop
        (50.0, 1.1, 1.1, None),  # a stop at the entry
    ],
)
def test_trade_r(points: float, entry: float, sl: float | None, r: float | None) -> None:
    got = trade_r(points, entry, sl, POINT)
    assert got == (None if r is None else pytest.approx(r))


def test_trade_r_is_unrounded() -> None:
    # 10 points on a 30-point stop is 1/3 R, not 0.33
    assert trade_r(10.0, 1.1, 1.0997, POINT) == pytest.approx(1 / 3, abs=1e-9)
    assert trade_r(10.0, 1.1, 1.0997, POINT) != 0.33


def test_max_consecutive_losses() -> None:
    usd = [-1, -1, 1, -1, -1, -1, 0, -1]
    assert m([trade(u, float(u)) for u in usd]).max_consecutive_losses == 3


def test_worst_day_is_the_server_day_of_exit_with_the_lowest_sum() -> None:
    d1, d2, d3 = T, T + timedelta(days=1), T + timedelta(days=2)
    trades = [
        trade(0.0, -30.0, exit_time=d1),
        trade(0.0, 10.0, exit_time=d2),
        trade(0.0, -20.0, exit_time=d2),
        trade(0.0, -10.0, exit_time=d1),
        trade(0.0, -40.0, exit_time=d3),
    ]
    assert m(trades).worst_day == {"day": "2025-01-06", "usd": -40.0}  # tie: earliest day
    assert m(trades[:3]).worst_day == {"day": "2025-01-06", "usd": -30.0}
    # the day comes from the function given, not from UTC
    shifted = metrics(trades[1:3], START, POINT, lambda t: (t + timedelta(days=5)).date())
    assert shifted.worst_day == {"day": "2025-01-12", "usd": -10.0}


def test_equity_curve() -> None:
    # AC-9: the start, then one point per trade in the order given
    t1, t2 = T + timedelta(hours=1), T + timedelta(hours=2)
    curve = equity_curve(
        [trade(1.0, 100.0, exit_time=t1), trade(-1.0, -150.5, exit_time=t2)], T, START
    )
    assert curve == [
        EquityPoint(T, 100_000.0, 0.0),
        EquityPoint(t1, 100_100.0, 0.0),
        EquityPoint(t2, 99_949.5, 150.5),
    ]
    assert equity_curve([], T, START) == [EquityPoint(T, 100_000.0, 0.0)]


def test_as_dict_has_the_ac1_fields() -> None:
    assert set(m([]).as_dict()) == {
        "trades",
        "wins",
        "losses",
        "win_rate",
        "net_points",
        "net_usd",
        "gross_profit_usd",
        "gross_loss_usd",
        "profit_factor",
        "expectancy_usd",
        "expectancy_points",
        "avg_r",
        "r_trades",
        "starting_balance",
        "final_balance",
        "max_drawdown_points",
        "max_drawdown_usd",
        "max_drawdown_pct",
        "max_consecutive_losses",
        "worst_day",
        "commission_usd",
        "swap_usd",
    }


@st.composite
def trade_lists(draw) -> list[Trade]:
    out = []
    for i in range(draw(st.integers(0, 30))):
        cents = draw(st.integers(-500_000, 500_000))
        sl = draw(st.one_of(st.none(), st.floats(1.0, 1.2)))
        out.append(
            trade(cents / 1000, cents / 100, exit_time=T + timedelta(hours=i), initial_sl=sl)
        )
    return out


@pytest.mark.slow
@given(trade_lists())
def test_properties(trades: list[Trade]) -> None:
    r = m(trades)
    assert abs((r.gross_profit_usd - r.gross_loss_usd) - r.net_usd) <= 0.01
    assert r.wins + r.losses <= r.trades
    curve = equity_curve(trades, T, START)
    assert abs(curve[-1].balance - r.final_balance) <= 0.01
    assert all(p.drawdown_usd >= 0 for p in curve)
    assert 0 <= r.max_drawdown_pct


def test_commission_and_swap_are_summed_in_dollars() -> None:
    # B1-costs-margin AC-19: the trades' own charges, rounded again.
    trades = [
        Trade(1, T, 1.1, T, 1.1, 1.0, 10.0, 6.8, "signal", commission=-3.5, swap=-0.7),
        Trade(1, T, 1.1, T, 1.1, 1.0, 10.0, 4.2, "signal", commission=-3.5, swap=-2.1),
    ]
    r = m(trades)
    assert (r.commission_usd, r.swap_usd) == (-7.0, -2.8)
    assert r.net_usd == 11.0


# B1-independent-positions AC-26–AC-28, 6.9, 6.13: contract size 100,000, long positions at 1.1000


def at(i: int) -> datetime:
    """The open of M1 bar i."""
    return T + timedelta(minutes=i)


def hedged(pid: int, first: int, last: int, sl: float | None, reason: str = "signal",
           volume: float = 1.0, exit_at: int | None = None) -> Trade:  # fmt: skip
    return Trade(
        1, at(first), 1.1, at(last if exit_at is None else exit_at), 1.1, volume, 0.0, 0.0,
        reason, sl, None, False, 0.0, 0.0, pid, None,
    )  # fmt: skip


def entry(pid: int, i: int, sl: float | None, volume: float = 1.0) -> OrderEvent:
    return OrderEvent(pid, at(i), "filled", "market", "buy", volume, None, sl, None, None, None,
                      1.1, None, pid, None)  # fmt: skip


def stop_change(pid: int, i: int, sl: float | None) -> OrderEvent:
    return OrderEvent(None, at(i), "changed", "position", "sell", 1.0, None, sl, None, None, None,
                      None, None, pid, None)  # fmt: skip


def leave(pid: int, i: int, volume: float = 1.0, reason: str = "signal") -> OrderEvent:
    return OrderEvent(None, at(i), "filled", "position", "sell", volume, None, None, None, None,
                      None, 1.1, reason, pid, None)  # fmt: skip


def test_ip_ac26_ip_ac27_two_overlapping_positions_count_and_add_their_risk() -> None:
    # position 1 on bars 0..4 (stop 1.0900: 100 pips x 100,000 = 1,000 USD per lot);
    # position 2 on bars 3..6, 0.5 lot (stop 1.0800: 2,000 USD x 0.5 = 1,000 USD)
    trades = [hedged(1, 0, 4, 1.09), hedged(2, 3, 6, 1.08, volume=0.5)]
    events = [entry(1, 0, 1.09), leave(1, 4), entry(2, 3, 1.08, 0.5), leave(2, 6, 0.5)]
    assert position_metrics(trades, events, at(9), 100_000.0) == (2, 2000.0)


def test_ip_ac26_a_position_that_opens_and_closes_on_one_bar_counts_on_that_bar() -> None:
    trades = [hedged(1, 5, 5, 1.09)]
    events = [entry(1, 5, 1.09), leave(1, 5, reason="stop_loss")]
    assert position_metrics(trades, events, at(9), 100_000.0) == (1, 1000.0)


def test_ip_ac27_the_stop_it_holds_on_the_bar_counts_and_break_even_counts_zero() -> None:
    # stop 1.0900 on bars 0..1, moved to 1.1000 (risk 0) from bar 2; the peak is bar 0's 1,000
    trades = [hedged(1, 0, 3, 1.09)]
    events = [entry(1, 0, 1.09), stop_change(1, 2, 1.1), leave(1, 3)]
    assert position_metrics(trades, events, at(9), 100_000.0) == (1, 1000.0)
    # moved above the entry (risk is at least 0), the first bar still 1,000
    events = [entry(1, 0, 1.09), stop_change(1, 1, 1.105), leave(1, 3)]
    assert position_metrics(trades, events, at(9), 100_000.0) == (1, 1000.0)
    events = [entry(1, 0, 1.105), leave(1, 3)]
    assert position_metrics(trades, events, at(9), 100_000.0) == (1, 0.0)


def test_ip_ac27_the_volume_and_stop_just_before_the_last_exit_count_on_the_exit_bar() -> None:
    # 1 lot, stop 1.0900: 1,000 on bar 0; half closed on bar 1: 500; on bar 2 the stop moves to
    # 1.0700 and the last 0.5 lot leaves: that bar counts the state just before the exit,
    # 0.03 x 100,000 x 0.5 = 1,500
    trades = [hedged(1, 0, 2, 1.09)]
    events = [entry(1, 0, 1.09), leave(1, 1, 0.5), stop_change(1, 2, 1.07), leave(1, 2, 0.5)]
    assert position_metrics(trades, events, at(9), 100_000.0) == (1, 1500.0)
    # the half closed on bar 0 already: bars 0 and 1 hold 0.5 lot, 500
    events = [entry(1, 0, 1.09), leave(1, 0, 0.5), leave(1, 2, 0.5)]
    assert position_metrics(trades, events, at(9), 100_000.0) == (1, 500.0)


def test_ip_ac28_a_counted_position_without_a_stop_makes_the_peak_null() -> None:
    trades = [hedged(1, 0, 4, 1.09), hedged(2, 2, 3, None)]
    events = [entry(1, 0, 1.09), leave(1, 4), entry(2, 2, None), leave(2, 3)]
    assert position_metrics(trades, events, at(9), 100_000.0) == (2, None)


def test_ip_ac27_no_trade_gives_zero() -> None:
    assert position_metrics([], [], at(9), 100_000.0) == (0, 0.0)


def test_ip_ac26_ip_ac27_an_end_of_run_exit_counts_through_the_last_m1_bar() -> None:
    # 6.13: on a config above M1 the exit's stamp (bar 1) precedes the entry (bar 3); the
    # position counts on bars 3..8, with the stop and volume it holds there
    trades = [hedged(1, 3, 3, 1.09, "end_of_run", exit_at=1), hedged(2, 5, 6, 1.09)]
    events = [entry(1, 3, 1.09), leave(1, 1, reason="end_of_run"), entry(2, 5, 1.09), leave(2, 6)]
    assert position_metrics(trades, events, at(8), 100_000.0) == (2, 2000.0)
    # without the second position, bar 8 alone is 1 position
    assert position_metrics(trades[:1], events[:2], at(8), 100_000.0) == (1, 1000.0)


def test_ip_ac26_netting_trades_without_ids_count_nothing() -> None:
    assert position_metrics([trade(0.0, 0.0)], [], at(9), 100_000.0) == (0, 0.0)
