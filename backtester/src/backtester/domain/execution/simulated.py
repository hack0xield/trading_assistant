"""Market orders filled at the next open with a fixed spread (B1-walking-skeleton AC-24–27).

An order placed at step time `T` fills at the open of the first bar of the run's lowest timeframe
that opens at or after `T` (B1-strategy-sdk AC-19, AC-20, D-4; plan 1.8). Prices are bid prices;
the ask is the bid plus `spread_points` points. `B1-execution` and `B1-costs-margin` replace this
(spec 3.3, 3.4).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.strategy.base import OrderRefused, Position

Order = Literal["buy", "sell", "close"]
ExitReason = Literal["signal", "end_of_run"]


@dataclass(frozen=True)
class Trade:
    """One closed position. `direction` is 1 for a long, -1 for a short."""

    direction: int
    entry_time: datetime
    entry_price: float
    exit_time: datetime
    exit_price: float
    volume: float
    points: float
    usd: float
    exit_reason: ExitReason


def trade_result(
    instrument: Instrument, direction: int, entry: float, exit_: float, volume: float
) -> tuple[float, float]:
    """Points rounded to 1 decimal and USD to 2 (AC-30, D-5)."""
    move = (exit_ - entry) * direction
    points = round(move / instrument.point, 1)
    usd = round(move * instrument.contract_size * volume, 2)
    return points + 0.0, usd + 0.0  # no -0.0


@dataclass(frozen=True)
class _Open:
    direction: int
    time: datetime
    price: float


class SimulatedBroker:
    """At most one position of `volume` lots; orders fill in the order placed."""

    def __init__(self, instrument: Instrument, volume: float, spread_points: int) -> None:
        self.instrument = instrument
        self.volume = volume
        self.spread = spread_points * instrument.point
        self.trades: list[Trade] = []
        self._open: _Open | None = None
        self._pending: list[tuple[Order, datetime]] = []  # order and its step time

    @property
    def position(self) -> Position:
        if self._open is None:
            return None
        return "long" if self._open.direction == 1 else "short"

    def _ask(self, bid: float) -> float:
        return round(bid + self.spread, self.instrument.digits)

    def _open_after_pending(self) -> bool:
        is_open = self._open is not None
        for order, _ in self._pending:
            is_open = order != "close"
        return is_open

    def place(self, order: Order, time: datetime) -> None:
        """Queue an order placed at step time `time`; refuse one that opens a second position."""
        if order != "close" and self._open_after_pending():
            raise OrderRefused(f"{order} refused: a position is already open")
        self._pending.append((order, time))

    def _close(self, time: datetime, bid: float, reason: ExitReason) -> None:
        assert self._open is not None
        direction = self._open.direction
        price = bid if direction == 1 else self._ask(bid)
        points, usd = trade_result(self.instrument, direction, self._open.price, price, self.volume)
        self.trades.append(
            Trade(
                direction,
                self._open.time,
                self._open.price,
                time,
                price,
                self.volume,
                points,
                usd,
                reason,
            )
        )
        self._open = None

    def fill(self, bar: Bar) -> None:
        """Fill, at the open of `bar` (a bar of the lowest timeframe), the orders placed at or
        before its open time; later orders stay pending."""
        due = [order for order, t in self._pending if t <= bar.time_utc]
        self._pending = [(order, t) for order, t in self._pending if t > bar.time_utc]
        for order in due:
            if order == "close":
                if self._open is not None:
                    self._close(bar.time_utc, bar.open, "signal")
            elif order == "buy":
                self._open = _Open(1, bar.time_utc, self._ask(bar.open))
            else:
                self._open = _Open(-1, bar.time_utc, bar.open)

    def finish(self, last: Bar) -> None:
        """Drop unfilled orders; close an open position at the close of `last`, the lowest
        timeframe's last bar, with its open time (AC-25, AC-26; B1-strategy-sdk AC-21)."""
        self._pending = []
        if self._open is not None:
            self._close(last.time_utc, last.close, "end_of_run")
