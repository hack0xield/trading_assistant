"""Market orders filled at the next bar's open with a fixed spread (B1-walking-skeleton AC-24–27).

Prices are bid prices; the ask is the bid plus `spread_points` points. `B1-execution` and
`B1-costs-margin` replace this (spec 3.3, 3.4).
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
    """At most one position of `volume` lots; orders placed on a bar fill at the next bar's open,
    in the order placed."""

    def __init__(self, instrument: Instrument, volume: float, spread_points: int) -> None:
        self.instrument = instrument
        self.volume = volume
        self.spread = spread_points * instrument.point
        self.trades: list[Trade] = []
        self._open: _Open | None = None
        self._pending: list[Order] = []

    @property
    def position(self) -> Position:
        if self._open is None:
            return None
        return "long" if self._open.direction == 1 else "short"

    def _ask(self, bid: float) -> float:
        return round(bid + self.spread, self.instrument.digits)

    def _open_after_pending(self) -> bool:
        is_open = self._open is not None
        for order in self._pending:
            is_open = order != "close"
        return is_open

    def place(self, order: Order) -> None:
        """Queue an order for the next bar's open; refuse one that opens a second position."""
        if order != "close" and self._open_after_pending():
            raise OrderRefused(f"{order} refused: a position is already open")
        self._pending.append(order)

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
        """Fill the orders placed on the bar before, at this bar's open."""
        pending, self._pending = self._pending, []
        for order in pending:
            if order == "close":
                if self._open is not None:
                    self._close(bar.time_utc, bar.open, "signal")
            elif order == "buy":
                self._open = _Open(1, bar.time_utc, self._ask(bar.open))
            else:
                self._open = _Open(-1, bar.time_utc, bar.open)

    def finish(self, last: Bar) -> None:
        """Drop orders from the last bar; close an open position at its close (AC-25, AC-26)."""
        self._pending = []
        if self._open is not None:
            self._close(last.time_utc, last.close, "end_of_run")
