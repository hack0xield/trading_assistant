"""The `data` of the events a live or signal run stores for `assistant`: trade signals, strategy
signals and problems (B3-live-events AC-17–AC-19, AC-25, AC-26, D-1, D-6). Each event goes in the
envelope of `B4-api` AC-24."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal

from backtester.domain.execution.broker import OrderEvent
from backtester.domain.strategy.signals import Signal

TRADE_SIGNAL = "trade_signal"
STRATEGY_SIGNAL = "strategy_signal"
PROBLEM = "live_run.problem"
SIGNAL_TYPES = (TRADE_SIGNAL, STRATEGY_SIGNAL)

Problem = Literal["order_rejected", "terminal_lost", "terminal_back"]

_MT5_REFUSAL = re.compile(r"MT5 -?\d+: ")


def common_data(
    *,
    mode: str,
    strategy_type: str,
    name: str,
    version: int,
    instrument: str,
    timeframes: Sequence[str],
    link: str | None,
    tier: str,
    backtest_run_id: str | None,
    backtest_link: str | None,
) -> dict:
    """The fields every trade signal and strategy signal holds (AC-19): `backtest` is the newest
    stored backtest under the strategy's name, or None when there is none (D-6)."""
    backtest = None
    if backtest_run_id is not None:
        backtest = {"run_id": backtest_run_id, "link": backtest_link}
    return {
        "mode": mode,
        "strategy": {"type": strategy_type, "name": name, "version": version},
        "instrument": instrument,
        "timeframes": list(timeframes),
        "link": link,
        "tier": tier,
        "backtest": backtest,
    }


def _seconds(t: datetime | None) -> int | None:
    """A time as `GET /api/v1/runs/{run_id}/orders` answers it: Unix seconds."""
    return None if t is None else int(t.timestamp())


def order_data(e: OrderEvent) -> dict:
    """A trade signal's `order`: the order event as the run's orders table holds it (AC-17),
    with its position ID and tag (B1-independent-positions AC-36)."""
    return {
        "order_id": e.order_id,
        "time": _seconds(e.time),
        "event": e.event,
        "type": e.type,
        "side": e.side,
        "volume": e.volume,
        "price": e.price,
        "sl": e.sl,
        "tp": e.tp,
        "expires": _seconds(e.expires),
        "oco": e.oco,
        "fill_price": e.fill_price,
        "reason": e.reason,
        "position_id": e.position_id,
        "tag": e.tag,
    }


def signal_data(number: int, s: Signal) -> dict:
    """A strategy signal's `signal`: signal `number` (1-based) as
    `GET /api/v1/runs/{run_id}/signals` answers it (AC-18)."""
    return {
        "number": number,
        "time": s.time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "name": s.name,
        "price": s.price,
        "text": s.text,
    }


def problem_data(
    problem: Problem,
    *,
    mode: str,
    strategy_type: str,
    name: str,
    link: str | None,
    order_id: int | None,
    message: str,
) -> dict:
    """A `live_run.problem` event's `data` (AC-25, AC-26)."""
    return {
        "problem": problem,
        "mode": mode,
        "strategy": {"type": strategy_type, "name": name},
        "link": link,
        "order_id": order_id,
        "message": message,
    }


def mt5_refusal(reason: str | None) -> bool:
    """Whether a `rejected` event's reason is MT5's refusal, its return code and comment
    (`MT5 <code>: <comment>`), not a terminal that did not answer or the run's own check
    (AC-25, spec 6.3, 6.11)."""
    return reason is not None and _MT5_REFUSAL.match(reason) is not None
