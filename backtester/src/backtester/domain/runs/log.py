"""A run's log rows: what the run met on its way (B2-run-panels AC-9–AC-14, D-1), and what a live
or signal run did: its order events, trades, requotes, starts and ends, and outages
(B3-live-events AC-5–AC-11, D-5)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from backtester.domain.execution.broker import OrderEvent, Trade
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


def order_row(e: OrderEvent) -> LogRow:
    """The row of an order event (AC-5): its event, type, side, volume and price, the fill price
    for `filled`, and its reason; `warning` for `rejected`."""
    noun = "Position" if e.type == "position" else "Order"
    what = e.side if e.type == "position" else f"{e.type} {e.side}"
    if e.volume is not None:
        what += f" {e.volume} lots"
    price = e.fill_price if e.event == "filled" else e.price
    if price is not None:
        what += f" at {price}"
    message = f"{noun} {e.event}: {what}"
    if e.reason:
        message += f"; reason: {e.reason}"
    level = "warning" if e.event == "rejected" else "info"
    return LogRow(e.time, level, "execution", f"{message}.", None, e.order_id, None)


def trade_row(number: int, t: Trade) -> LogRow:
    """The row of trade `number` at its exit (AC-6): its exit reason and net P&L in USD, profit
    plus commission and swap."""
    message = f"Trade {number} closed by {t.exit_reason}: net P&L {t.usd:.2f} USD."
    return LogRow(t.exit_time, "info", "execution", message, number, None, None)


def requote_row(
    time: datetime, order_id: int | None, retcode: int, comment: str, attempt: int
) -> LogRow:
    """The row of an MT5 answer that requoted try `attempt` of an order (AC-7)."""
    message = f"MT5 requoted try {attempt}: {retcode} {comment}."
    return LogRow(time, "warning", "execution", message, None, order_id, None)


_LOST, _BACK = "MT5 has not answered for 60 s or more", "MT5 answers again after "
_RUN = {
    "started": "Run started.",
    "resumed": "Run resumed after a restart of the live service",
    "stopped": "Run stopped.",
}


def run_row(
    time: datetime,
    kind: Literal["started", "resumed", "stopped"],
    untraded: tuple[datetime, datetime] | None = None,
) -> LogRow:
    """The row of a run's start, resume or stop (AC-8). A resume's names the first and last step
    that got no order, `untraded`, or says none did."""
    message = _RUN[kind]
    if kind == "resumed":
        if untraded is None:
            message += "; every step got its orders."
        else:
            first, last = (f"{t:%Y-%m-%d %H:%M} UTC" for t in untraded)
            message += f"; the steps from {first} to {last} got no order."
    return LogRow(time, "info", "run", message, None, None, None)


def failed_row(time: datetime, error: str) -> LogRow:
    """The row of a run that ended `failed` with `error` (AC-9)."""
    return LogRow(time, "error", "run", f"Run failed: {error}", None, None, None)


def lost_row(time: datetime, error: str) -> LogRow:
    """The row of an outage of 60 s or more, at its first failed read (AC-10, D-5)."""
    message = f"{_LOST}: {error}"
    return LogRow(time, "warning", "run", message, None, None, None)


def back_row(time: datetime, minutes: int) -> LogRow:
    """The row of MT5 answering again after an outage of `minutes` (AC-11)."""
    message = f"{_BACK}{gap_length(minutes)}."
    return LogRow(time, "info", "run", message, None, None, None)


def _price_row(time_text: str, level: str, message: str) -> LogRow:
    return LogRow(datetime.fromisoformat(time_text), level, "price_data", message, None, None, None)


_ENDS_OUTAGE = (_BACK, _RUN["started"], _RUN["resumed"])


def is_lost(row: LogRow) -> bool:
    """Whether `row` is a lost row (`lost_row`): the start of an outage (B3-live-events AC-10)."""
    return row.source == "run" and row.message.startswith(_LOST)


def terminal_off_since(rows: Iterable[LogRow]) -> datetime | None:
    """The time of the last lost row (`lost_row`) among the `run` rows, when no back, start or
    resume row follows it; None otherwise (B3-live-view AC-13, AC-28). `rows` come in file order."""
    since = None
    for row in rows:
        if row.source != "run":
            continue
        if is_lost(row):
            since = row.time_utc
        elif row.message.startswith(_ENDS_OUTAGE):
            since = None
    return since
