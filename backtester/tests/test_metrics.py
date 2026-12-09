"""Run metrics from the run's trades (B1-walking-skeleton AC-37, plan 1.4)."""

from datetime import UTC, datetime

from backtester.domain.execution.broker import Trade
from backtester.domain.metrics.metrics import Metrics, metrics

T = datetime(2025, 1, 6, tzinfo=UTC)


def trade(points: float, usd: float) -> Trade:
    return Trade(1, T, 1.1, T, 1.1, 1.0, points, usd, "signal")


def test_no_trades() -> None:
    assert metrics([]) == Metrics(0, 0, None, 0.0, 0.0, 100_000.0, 100_000.0, 0.0, 0.0, 0.0, 0.0)


def test_hand_calculated() -> None:
    trades = [
        trade(120.0, 120.0),  # balance 100,120 (peak)
        trade(-50.5, -50.5),  # 100,069.50
        trade(-30.0, -30.0),  # 100,039.50: drop 80.50 from the peak
        trade(0.0, 0.0),  # not a win
        trade(200.3, 200.3),  # 100,239.80 (new peak)
        trade(-10.1, -10.1),  # 100,229.70
    ]
    m = metrics(trades)
    assert m.trades == 6
    assert m.wins == 2
    assert m.win_rate == 0.3333
    assert m.net_points == 229.7
    assert m.net_usd == 229.7
    assert m.starting_balance == 100_000.0
    assert m.final_balance == 100_229.7
    assert m.max_drawdown_points == 80.5
    assert m.max_drawdown_usd == 80.5


def test_drawdown_counts_from_the_starting_balance() -> None:
    m = metrics([trade(-40.0, -400.0), trade(10.0, 100.0), trade(-25.0, -250.0)])
    # USD: 99,600 → 99,700 → 99,450: the peak is still 100,000. Points peak at 0.
    assert m.max_drawdown_usd == 550.0
    assert m.max_drawdown_points == 55.0
    assert m.wins == 1
    assert m.win_rate == 0.3333
    assert m.final_balance == 99_450.0


def test_only_wins_have_no_drawdown() -> None:
    m = metrics([trade(1.0, 10.0), trade(2.0, 20.0)])
    assert (m.max_drawdown_points, m.max_drawdown_usd, m.win_rate) == (0.0, 0.0, 1.0)


def test_sums_are_rounded() -> None:
    m = metrics([trade(0.1, 0.1), trade(0.2, 0.2)])
    assert (m.net_points, m.net_usd) == (0.3, 0.3)


def test_as_dict_has_the_ac37_fields() -> None:
    assert set(metrics([]).as_dict()) == {
        "trades",
        "wins",
        "win_rate",
        "net_points",
        "net_usd",
        "starting_balance",
        "final_balance",
        "max_drawdown_points",
        "max_drawdown_usd",
        "commission_usd",
        "swap_usd",
    }


def test_commission_and_swap_are_summed_in_dollars() -> None:
    # B1-costs-margin AC-19: the trades' own charges, rounded again.
    trades = [
        Trade(1, T, 1.1, T, 1.1, 1.0, 10.0, 6.8, "signal", commission=-3.5, swap=-0.7),
        Trade(1, T, 1.1, T, 1.1, 1.0, 10.0, 4.2, "signal", commission=-3.5, swap=-2.1),
    ]
    m = metrics(trades)
    assert (m.commission_usd, m.swap_usd) == (-7.0, -2.8)
    assert m.net_usd == 11.0
