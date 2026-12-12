"""A run's log rows: what the run met on its way (B2-run-panels AC-9–AC-14, D-1)."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from backtester.domain.execution.broker import Trade
from backtester.domain.market.quality import RANGE_FACTOR

LEVELS = ("info", "warning", "error")
SOURCES = ("price_data", "reference_data", "costs", "execution", "run")
WARNING = "warning: "

_MONTH = re.compile(r"\S+ \d{4}-\d{2} v\d")
_OUTLIERS = {
    "invalid": "invalid prices",
    "range": f"range over {RANGE_FACTOR} times the day's median",
}


@dataclass(frozen=True)
class LogRow:
    """`trade` and `signal` are 1-based numbers; `trade`, `order_id` and `signal` are None for
    a row about none of them."""

    time_utc: datetime
    level: str
    source: str
    message: str
    trade: int | None
    order_id: int | None
    signal: int | None


def gap_length(minutes: int) -> str:
    """`46 m` under an hour, else `2 h 05 m`; hours count on past a day (`26 h 05 m`)."""
    hours, rest = divmod(minutes, 60)
    return f"{rest} m" if not hours else f"{hours} h {rest:02d} m"


def warning_source(text: str) -> str:
    """The source of a `warning: <text>` line by its fixed wording (plan 1.6); `run` for a line
    it does not know."""
    if text.startswith("dataset "):
        return "reference_data"
    if _MONTH.match(text) or text.startswith("short history accepted"):
        return "price_data"
    if " M1 bars have spread 0" in text:
        return "costs"
    return "run"


def run_log(
    warnings: Sequence[str],
    quality: dict | None,
    trades: Sequence[Trade],
    symbol: str,
    period_start: datetime,
    day_start: Callable[[date], datetime],
) -> list[LogRow]:
    """The rows of `warnings` (lines starting `warning: `) at `period_start`, then of the quality
    check's gaps, outliers and closed weekdays (at `day_start` of the broker day), then of the
    ambiguous trades, sorted by time with ties in that order (AC-9)."""
    rows = []
    for line in warnings:
        text = line.removeprefix(WARNING)
        rows.append(LogRow(period_start, "warning", warning_source(text), text, None, None, None))
    if quality is not None:
        for g in quality["gaps"]:
            message = f"No {symbol} M1 bars for {gap_length(g['minutes'])} on an open day."
            rows.append(_price_row(g["start_utc"], "warning", message))
        for o in quality["outliers"]:
            message = f"Outlier {symbol} M1 bar: {_OUTLIERS[o['reason']]}."
            rows.append(_price_row(o["time_utc"], "warning", message))
        for d in quality["missing_sessions"]:
            message = "No session: the trading calendar marks this weekday closed."
            start = day_start(date.fromisoformat(d))
            rows.append(LogRow(start, "info", "price_data", message, None, None, None))
    for number, t in enumerate(trades, 1):
        if t.ambiguous:
            message = (
                "Stop loss and take profit were both inside one M1 bar; the worse outcome counts."
            )
            rows.append(LogRow(t.exit_time, "warning", "execution", message, number, None, None))
    rows.sort(key=lambda r: r.time_utc)
    return rows


def _price_row(time_text: str, level: str, message: str) -> LogRow:
    return LogRow(datetime.fromisoformat(time_text), level, "price_data", message, None, None, None)
