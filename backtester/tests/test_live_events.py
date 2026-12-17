"""The `data` builders of a run's signal and problem events (B3-live-events AC-17–AC-19, AC-25,
AC-26)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from backtester.domain.execution.broker import OrderEvent
from backtester.domain.runs.live_events import (
    PROBLEM,
    SIGNAL_TYPES,
    STRATEGY_SIGNAL,
    TRADE_SIGNAL,
    common_data,
    mt5_refusal,
    order_data,
    problem_data,
    signal_data,
)
from backtester.domain.strategy.signals import Signal

T = datetime(2025, 1, 6, 9, 2, tzinfo=UTC)


def test_the_event_types() -> None:
    assert (TRADE_SIGNAL, STRATEGY_SIGNAL, PROBLEM) == (
        "trade_signal", "strategy_signal", "live_run.problem",
    )  # fmt: skip
    assert SIGNAL_TYPES == (TRADE_SIGNAL, STRATEGY_SIGNAL)


def common(**kw: object) -> dict:
    args: dict = {
        "mode": "signal",
        "strategy_type": "margin_zone_e50",
        "name": "eurusd_c",
        "version": 3,
        "instrument": "EURUSD",
        "timeframes": ("H4", "M1"),
        "link": "https://bt.example/runs/R",
        "tier": "rare",
        "backtest_run_id": "B",
        "backtest_link": "https://bt.example/runs/B",
    }
    return common_data(**(args | kw))


def test_events_ac_19_common_fields() -> None:
    assert common() == {
        "mode": "signal",
        "strategy": {"type": "margin_zone_e50", "name": "eurusd_c", "version": 3},
        "instrument": "EURUSD",
        "timeframes": ["H4", "M1"],
        "link": "https://bt.example/runs/R",
        "tier": "rare",
        "backtest": {"run_id": "B", "link": "https://bt.example/runs/B"},
    }
    assert common(backtest_run_id=None, backtest_link=None)["backtest"] is None


def test_events_ac_17_order_data_holds_every_column_with_times_in_unix_seconds() -> None:
    e = OrderEvent(
        4, T, "placed", "limit", "buy", 0.5, 1.0995, 1.09, 1.11,
        datetime(2025, 1, 6, 10, tzinfo=UTC), "a", None, None,
    )  # fmt: skip
    assert order_data(e) == {
        "order_id": 4,
        "time": int(T.timestamp()),
        "event": "placed",
        "type": "limit",
        "side": "buy",
        "volume": 0.5,
        "price": 1.0995,
        "sl": 1.09,
        "tp": 1.11,
        "expires": int(datetime(2025, 1, 6, 10, tzinfo=UTC).timestamp()),
        "oco": "a",
        "fill_price": None,
        "reason": None,
        "position_id": None,
        "tag": None,
    }
    closed = OrderEvent(None, T, "filled", "position", "sell", 0.5, fill_price=1.1, reason="sl")
    assert order_data(closed)["order_id"] is None and order_data(closed)["expires"] is None


def test_ip_ac36_order_data_holds_the_position_id_and_tag() -> None:
    filled = OrderEvent(
        7, T, "filled", "limit", "buy", 0.5, 1.0995, 1.09, 1.11, None, None, 1.0995, None,
        7, "pullback",
    )  # fmt: skip
    data = order_data(filled)
    assert (data["position_id"], data["tag"]) == (7, "pullback")
    closed = OrderEvent(None, T, "filled", "position", "sell", 0.5, fill_price=1.09,
                        reason="stop_loss", position_id=7, tag="pullback")  # fmt: skip
    assert (order_data(closed)["position_id"], order_data(closed)["tag"]) == (7, "pullback")


def test_events_ac_18_signal_data_is_as_the_signals_api_answers() -> None:
    assert signal_data(2, Signal(T, "zone", 1.1, "entered")) == {
        "number": 2,
        "time": "2025-01-06T09:02:00Z",
        "name": "zone",
        "price": 1.1,
        "text": "entered",
    }


def test_events_ac_25_problem_data() -> None:
    data = problem_data(
        "order_rejected",
        mode="live",
        strategy_type="step_script",
        name="eurusd_m1",
        link=None,
        order_id=3,
        message="MT5 10019: No money",
    )
    assert data == {
        "problem": "order_rejected",
        "mode": "live",
        "strategy": {"type": "step_script", "name": "eurusd_m1"},
        "link": None,
        "order_id": 3,
        "message": "MT5 10019: No money",
    }


@pytest.mark.parametrize(
    ("reason", "refused"),
    [
        ("MT5 10019: No money", True),
        ("MT5 10004: Requote", True),
        ("MT5 -1: unknown", True),
        ("not sent: the bridge did not answer", False),
        ("invalid_stops", False),
        ("opposite_position", False),
        ("MT5 has not answered", False),
        (None, False),
    ],
)
def test_events_ac_25_only_mt5_refusals_are_problems(reason: str | None, refused: bool) -> None:
    assert mt5_refusal(reason) is refused
