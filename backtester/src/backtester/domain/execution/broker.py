"""The simulated broker: market, limit and stop entries, `close`, and one net position with a stop
loss and a take profit, filled on M1 bid bars (B1-execution D-1–D-4, D-6, D-9). In `hedging`
mode each entry fill opens its own position instead (B1-independent-positions D-1, D-3, D-5).

Prices in bars are bids; the ask is the bid plus the bar's spread in points (B1-costs-margin
AC-4). The engine places the orders of a step, then calls `on_bar` for each M1 bar; an order
is considered first on the bar opening at or after its step time (AC-8), and each bar runs in
the order of AC-29. Every order call, fill and refusal becomes an `OrderEvent` (AC-34).
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal

from backtester.domain.execution.costs import (
    AccountInfo,
    AccountSettings,
    CostSettings,
    Terms,
    commission,
    day_ends,
    margin,
    swap,
)
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.instrument import Instrument

Kind = Literal["market", "limit", "stop"]
OrderType = Literal["market", "limit", "stop", "close", "position"]
Side = Literal["buy", "sell"]
EventName = Literal["placed", "changed", "filled", "cancelled", "expired", "rejected"]
ExitReason = Literal["signal", "stop_loss", "take_profit", "end_of_run"]

_VOLUME_DIGITS = 8  # so 0.1 + 0.2 lots is 0.3, not 0.30000000000000004
TAG_MAX = 40


def check_tag(tag: object) -> str | None:
    """`tag` when it is None or a text of 1 to `TAG_MAX` characters with no control character,
    else ValueError (B1-independent-positions AC-7)."""
    if tag is None:
        return None
    if not isinstance(tag, str):
        raise ValueError(f"tag {tag!r} is not a text")
    if not tag:
        raise ValueError("tag is empty")
    if len(tag) > TAG_MAX:
        raise ValueError(f"tag {tag!r} is over {TAG_MAX} characters")
    if any(unicodedata.category(c) == "Cc" for c in tag):
        raise ValueError(f"tag {tag!r} has a control character")
    return tag


@dataclass(frozen=True)
class Trade:
    """One position from its first fill until it is flat (D-4). `direction` is 1 for a long, -1
    for a short; prices are volume-weighted averages and `volume` the total entered (AC-40)."""

    direction: int
    entry_time: datetime
    entry_price: float
    exit_time: datetime
    exit_price: float
    volume: float
    points: float
    usd: float
    exit_reason: ExitReason
    initial_sl: float | None = None
    initial_tp: float | None = None
    ambiguous: bool = False
    commission: float = 0.0
    swap: float = 0.0
    position_id: int | None = None  # in `hedging` mode the position's ID, else None
    tag: str | None = None  # the tag of the order whose fill opened the position


def trade_result(
    instrument: Instrument, direction: int, entry: float, exit_: float, volume: float
) -> tuple[float, float]:
    """Points rounded to 1 decimal and USD to 2 (B1-walking-skeleton AC-30, D-5)."""
    move = (exit_ - entry) * direction
    points = round(move / instrument.point, 1)
    usd = round(move * instrument.contract_size * volume, 2)
    return points + 0.0, usd + 0.0  # no -0.0


@dataclass(frozen=True)
class OrderEvent:
    """One row of `orders.parquet` (AC-34); `order_id` is None for type `position`."""

    order_id: int | None
    time: datetime
    event: EventName
    type: OrderType
    side: Side
    volume: float | None
    price: float | None = None
    sl: float | None = None
    tp: float | None = None
    expires: datetime | None = None
    oco: str | None = None
    fill_price: float | None = None
    reason: str | None = None
    position_id: int | None = None  # set in `hedging` mode only
    tag: str | None = None


@dataclass(frozen=True)
class OrderInfo:
    """An order not yet filled, cancelled, expired or rejected. A `close` without `volume`
    closes the whole position."""

    id: int
    time: datetime
    type: Literal["market", "limit", "stop", "close"]
    side: Side
    volume: float | None
    price: float | None = None
    sl: float | None = None
    tp: float | None = None
    expires: datetime | None = None
    oco: str | None = None
    tag: str | None = None


@dataclass(frozen=True)
class PositionInfo:
    """An open position: `avg_price` is the volume-weighted average of its entry fills and
    `opened` the time of its first fill (AC-2); `id` is the order ID of the entry whose fill
    opened it and `tag` that order's tag (B1-independent-positions AC-5, AC-6, D-3)."""

    side: Literal["long", "short"]
    volume: float
    avg_price: float
    opened: datetime
    sl: float | None
    tp: float | None
    id: int
    tag: str | None = None


@dataclass
class _Position:
    direction: int
    opened: datetime
    sl: float | None
    tp: float | None
    initial_sl: float | None
    initial_tp: float | None
    volume: float = 0.0
    avg_price: float = 0.0
    entries: list[tuple[float, float]] = field(default_factory=list)  # (price, volume)
    exits: list[tuple[float, float]] = field(default_factory=list)
    exit_time: datetime | None = None
    exit_reason: ExitReason = "signal"
    ambiguous: bool = False
    commission: float = 0.0
    swap: float = 0.0
    id: int = 0
    tag: str | None = None


class _Keep:
    """A `change` argument not given: the order keeps its value."""


KEEP = _Keep()


def _positive(name: str, x: float | None, *, required: bool = False) -> None:
    if x is None:
        if required:
            raise ValueError(f"{name} is required")
        return
    if isinstance(x, bool) or not isinstance(x, int | float) or not math.isfinite(x) or x <= 0:
        raise ValueError(f"{name} must be a finite number above 0, got {x!r}")


def _direction(side: Side) -> int:
    return 1 if side == "buy" else -1


def _closing_side(direction: int) -> Side:
    return "sell" if direction == 1 else "buy"


def _beyond(direction: int, price: float, sl: float | None, tp: float | None) -> bool:
    """A long's stop at or above `price` or its target at or below it; a short's mirrored."""
    if direction == 1:
        return (sl is not None and sl >= price) or (tp is not None and tp <= price)
    return (sl is not None and sl <= price) or (tp is not None and tp >= price)


def _info(p: _Position) -> PositionInfo:
    side = "long" if p.direction == 1 else "short"
    return PositionInfo(side, p.volume, p.avg_price, p.opened, p.sl, p.tp, p.id, p.tag)


def _vwap(fills: list[tuple[float, float]]) -> float:
    if len(fills) == 1:
        return fills[0][0]
    return sum(p * v for p, v in fills) / sum(v for _, v in fills)


class Broker:
    """At most one position, long or short (D-3), or in `hedging` mode any number, each keyed by
    the ID of the entry that opened it; orders fill in the fixed order of AC-29."""

    def __init__(
        self,
        instrument: Instrument,
        volume: float,
        costs: CostSettings,
        *,
        terms_at: Callable[[datetime], Terms] | None = None,
        rule: ServerTimeRule | None = None,
        account: AccountSettings = AccountSettings(),  # noqa: B008  # frozen
    ) -> None:
        """Without `terms_at` and `rule` no swap is charged; without `terms_at` no margin is
        checked (plan 1.2)."""
        self.instrument = instrument
        self.volume = volume
        self._costs = costs
        self._terms_at = terms_at
        self._rule = rule
        self._account = account
        self._last_time: datetime | None = None  # open time of the last processed M1 bar
        self._spread = 0.0
        self._set_spread(0)
        self._swapped_to: datetime | None = None  # day ends up to this time are charged
        self.events: list[OrderEvent] = []
        self.trades: list[Trade] = []
        self._closed_usd = 0.0  # the sum of `trades`' usd, kept for `account`
        self._orders: dict[int, OrderInfo] = {}
        self._next_id = 1
        self._pos: _Position | None = None  # the netting position
        self._hedged: dict[int, _Position] = {}  # hedging positions by ID, oldest first
        self._targets: dict[int, int] = {}  # a hedging `close` order's position ID
        self._last_close: float | None = None  # the bid close of the last processed M1 bar
        self._last_ask = 0.0  # its ask close, by that bar's own spread
        self._closed_inside: list[int] = []  # indices in `trades` closed inside the current bar
        self._bid = (0.0, 0.0, 0.0)  # open, high and low of the bar being processed
        self._ask = (0.0, 0.0, 0.0)

    @property
    def position(self) -> PositionInfo | None:
        """The netting position; always None in `hedging` mode, which has `positions`."""
        return None if self._pos is None else _info(self._pos)

    @property
    def positions(self) -> list[PositionInfo]:
        """The open positions, oldest first: in `netting` mode the one position or none (D-3)."""
        return [_info(p) for p in self._open()]

    @property
    def account_mode(self) -> Literal["netting", "hedging"]:
        return self._account.mode

    @property
    def account(self) -> AccountInfo:
        """Balance, equity, used and free margin in USD at the last processed M1 close (AC-15)."""
        balance = self._account.balance + self._closed_usd
        open_ = self._open()
        if not open_:
            return AccountInfo(balance, balance, 0.0, balance)
        point_value = self.instrument.contract_size
        terms = None
        if self._terms_at is not None and self._last_time is not None:
            terms = self._terms_at(self._last_time)
        equity, used = balance, 0.0
        for pos in open_:  # hedging: every position, its margin in full (AC-21)
            floating = sum(
                (x - pos.avg_price) * pos.direction * point_value * v for x, v in pos.exits
            )
            if self._last_close is not None:
                last = self._last_close if pos.direction == 1 else self._last_ask
                floating += (last - pos.avg_price) * pos.direction * point_value * pos.volume
            equity = equity + floating + pos.commission + pos.swap
            if terms is not None:
                used += margin(terms, pos.volume, pos.avg_price, self._account.leverage)
        return AccountInfo(balance, equity, used, equity - used)

    @property
    def pending(self) -> list[OrderInfo]:
        """Orders not yet filled, cancelled, expired or rejected, in the order placed."""
        return list(self._orders.values())

    def place(
        self,
        kind: Kind,
        side: Side,
        time: datetime,
        *,
        volume: float | None = None,
        price: float | None = None,
        sl: float | None = None,
        tp: float | None = None,
        expires: datetime | None = None,
        oco: str | None = None,
        tag: str | None = None,
    ) -> int:
        """Place an entry order at step time `time`; a wrong argument raises ValueError (AC-4)."""
        if kind not in ("market", "limit", "stop"):
            raise ValueError(f"unknown order kind {kind!r}")
        if side not in ("buy", "sell"):
            raise ValueError(f"unknown order side {side!r}")
        _positive("volume", volume)
        _positive("sl", sl)
        _positive("tp", tp)
        if kind == "market":
            if price is not None or expires is not None or oco is not None:
                raise ValueError("a market order takes no price, expires or oco")
        else:
            _positive("price", price, required=True)
            if expires is not None and expires <= time:
                raise ValueError(f"expires {expires} is not after the step time {time}")
        vol = self.volume if volume is None else volume
        order = OrderInfo(
            self._new_id(), time, kind, side, vol, price, sl, tp, expires, oco, check_tag(tag)
        )
        self._record(order, time, "placed")
        if price is not None and _beyond(_direction(side), price, sl, tp):
            self._record(order, time, "rejected", reason="invalid_stops")  # AC-26
        else:
            self._orders[order.id] = order
        return order.id

    def close(
        self, time: datetime, volume: float | None = None, position: int | None = None
    ) -> int:
        """Close `volume` lots, or the whole position, at the next M1 open (AC-19, AC-20).
        `position` names the position: the one netting position needs no name, while in `hedging`
        mode a missing or closed one raises ValueError (B1-independent-positions AC-13)."""
        _positive("volume", volume)
        if self._hedging:
            pos = self._named("close", position)
            side = _closing_side(pos.direction)
            shown = pos.volume if volume is None else volume
        else:
            side = self._expected_closing_side()
            shown = volume if volume is not None or self._pos is None else self._pos.volume
        order = OrderInfo(self._new_id(), time, "close", side, volume)
        if self._hedging:
            self._targets[order.id] = position  # type: ignore[assignment]  # checked by _named
        self._record(replace(order, volume=shown), time, "placed")
        self._orders[order.id] = order
        return order.id

    def set_stops(
        self, time: datetime, sl: float | None, tp: float | None, position: int | None = None
    ) -> None:
        """Replace the position's stops at once, checked against the last M1 close (AC-22,
        AC-28); with no position open it raises ValueError (spec 6.12). `position` names the
        position: the one netting position needs no name, while in `hedging` mode a missing or
        closed one raises ValueError (B1-independent-positions AC-15)."""
        if self._hedging:
            pos = self._named("set_stops", position)
        else:
            pos = self._pos
            if pos is None:
                raise ValueError("set_stops needs an open position")
        _positive("sl", sl)
        _positive("tp", tp)
        assert self._last_close is not None  # a position opens only on a processed bar
        last = self._last_close if pos.direction == 1 else self._to_ask(self._last_close)
        if _beyond(pos.direction, last, sl, tp):
            self._position_event(pos, time, "rejected", pos.volume, sl, tp, reason="invalid_stops")
            return
        pos.sl, pos.tp = sl, tp
        self._position_event(pos, time, "changed", pos.volume, sl, tp)

    def on_bar(
        self,
        time: datetime,
        open_: float,
        high: float,
        low: float,
        close: float,
        spread: int = 0,
    ) -> None:
        """Process one M1 bid bar opening at `time` with its `spread` in points, in the order of
        AC-29, where an entry inside the bar takes its stop loss but not its take profit in that
        bar (AC-30, plan 1.8); in `hedging` mode per position (`_hedging_bar`). Swaps of the day
        ends up to `time` are charged first."""
        self._charge_swaps(time)
        self._last_time = time
        self._set_spread(spread)
        self._bid = (open_, high, low)
        self._ask = (self._to_ask(open_), self._to_ask(high), self._to_ask(low))
        for o in [o for o in self._orders.values() if o.expires is not None and o.expires <= time]:
            del self._orders[o.id]
            self._record(o, o.expires, "expired")  # type: ignore[arg-type]  # AC-15
        due = [o for o in self._orders.values() if o.time <= time]
        self._closed_inside = []
        if self._hedging:
            self._hedging_bar(time, due)
            self._last_close = close
            self._last_ask = self._to_ask(close)
            return
        # (1) at the open
        self._exits(time, at_open=True)
        for o in due:
            if o.type == "close":
                self._fill_close(o, time)
            elif o.type == "market":
                self._enter(o, time, self._prices(o.side)[0], at_open=True)
        for o in due:
            if o.type in ("limit", "stop") and o.id in self._orders and self._reached(o, True):
                self._enter(o, time, self._prices(o.side)[0], at_open=True)
        # (2) inside the bar: pending orders nearest the open first, then in the order placed
        self._exits(time, at_open=False, take_profit=False)
        entered: _Position | None = None
        for o in sorted((o for o in due if o.id in self._orders), key=self._distance):
            if o.id not in self._orders or not self._reached(o, False):
                continue
            if self._enter(o, time, o.price, at_open=False):  # type: ignore[arg-type]
                entered = self._pos
                self._exits(time, at_open=False, take_profit=False)  # AC-30
        if self._pos is not None and self._pos is not entered:
            self._exits(time, at_open=False, stop_loss=False)
        self._last_close = close
        self._last_ask = self._to_ask(close)

    def _hedging_bar(self, time: datetime, due: list[OrderInfo]) -> None:
        """One M1 bar in `hedging` mode, in the order of AC-29 applied to every position, in ID
        order within each part (B1-independent-positions AC-17, D-5)."""
        # (1) at the open: every stop loss, then every take profit (D-5)
        for pos in self._by_id():
            self._levels(pos, time, at_open=True, take_profit=False)
        for pos in self._by_id():
            self._levels(pos, time, at_open=True, stop_loss=False)
        for o in due:
            if o.type == "close":
                self._fill_close(o, time)
            elif o.type == "market":
                self._enter(o, time, self._prices(o.side)[0], at_open=True)
        for o in due:
            if o.type in ("limit", "stop") and o.id in self._orders and self._reached(o, True):
                self._enter(o, time, self._prices(o.side)[0], at_open=True)
        # (2) inside the bar: every stop loss, then pending orders nearest the open first, each new
        # position taking its own stop loss, then the take profits of the older positions
        for pos in self._by_id():
            self._levels(pos, time, at_open=False, take_profit=False)
        opened: set[int] = set()
        for o in sorted((o for o in due if o.id in self._orders), key=self._distance):
            if o.id not in self._orders or not self._reached(o, False):
                continue
            if self._enter(o, time, o.price, at_open=False):  # type: ignore[arg-type]
                opened.add(o.id)
                self._levels(self._hedged[o.id], time, at_open=False, take_profit=False)
        for pos in self._by_id():
            if pos.id not in opened:
                self._levels(pos, time, at_open=False, stop_loss=False)

    def cancel(self, order_id: int, time: datetime) -> None:
        """Cancel a pending order at once (AC-17); an ID that is not pending raises (AC-4)."""
        order = self._pending_order(order_id)
        del self._orders[order_id]
        self._record(order, time, "cancelled", reason="strategy")

    def change(
        self,
        order_id: int,
        time: datetime,
        *,
        price: float | _Keep = KEEP,
        sl: float | None | _Keep = KEEP,
        tp: float | None | _Keep = KEEP,
        expires: datetime | None | _Keep = KEEP,
    ) -> None:
        """Change what is named of a pending order at once (AC-17); `None` removes a stop or the
        expiry. Wrong stops reject the order (AC-26); a wrong argument raises (AC-4)."""
        order = self._pending_order(order_id)
        if order.type == "close":
            raise ValueError(f"order {order_id} is a close: it has no price, stops or expiry")
        changes: dict[str, object] = {}
        if not isinstance(price, _Keep):
            _positive("price", price, required=True)
            changes["price"] = price
        if not isinstance(expires, _Keep):
            if expires is not None and expires <= time:
                raise ValueError(f"expires {expires} is not after the step time {time}")
            changes["expires"] = expires
        if order.type == "market" and changes:
            raise ValueError("a market order takes no price or expires")
        for name, value in (("sl", sl), ("tp", tp)):
            if not isinstance(value, _Keep):
                _positive(name, value)
                changes[name] = value
        new = replace(order, **changes)  # type: ignore[arg-type]
        if new.price is not None and _beyond(_direction(new.side), new.price, new.sl, new.tp):
            del self._orders[order_id]
            self._record(new, time, "rejected", reason="invalid_stops")
            return
        self._orders[order_id] = new
        self._record(new, time, "changed")

    def finish(
        self,
        last_step_time: datetime,
        last_bar: Bar,
        period_end: datetime,
        last_spread: int = 0,
    ) -> None:
        """After the last step: record each pending order with `expires` at or before
        `period_end`, the end of the `--to` broker day, as expired at `expires`, since no M1 bar is
        left before it (D-11, spec 6.7); cancel the others at the last step time; then close the
        position at the close of `last_bar`, the lowest timeframe's last bar, with its open time
        (AC-33, B1-strategy-sdk AC-21, plan 1.5, 1.15); in `hedging` mode every open position,
        oldest first (B1-independent-positions AC-20). A short closes at the ask of `last_spread`,
        the spread of the M1 bar that ends `last_bar` (B1-costs-margin plan 1.5)."""
        orders = list(self._orders.values())
        self._orders.clear()
        live = []
        for o in orders:
            if o.expires is not None and o.expires <= period_end:
                self._record(o, o.expires, "expired")
            else:
                live.append(o)
        for o in live:
            self._record(o, last_step_time, "cancelled", reason="end_of_run")
        open_ = self._open()
        if open_:
            self._charge_swaps(last_bar.time_utc)
            self._set_spread(last_spread)
            for pos in open_:
                price = last_bar.close if pos.direction == 1 else self._to_ask(last_bar.close)
                self._exit(pos, last_bar.time_utc, price, pos.volume, "end_of_run")

    @property
    def _hedging(self) -> bool:
        return self._account.mode == "hedging"

    def _open(self) -> list[_Position]:
        """The open positions, oldest first."""
        if self._hedging:
            return list(self._hedged.values())
        return [] if self._pos is None else [self._pos]

    def _by_id(self) -> list[_Position]:
        return sorted(self._hedged.values(), key=lambda p: p.id)

    def _named(self, what: str, position: int | None) -> _Position:
        """The open `hedging` position `position` names, else ValueError."""
        if position is None:
            raise ValueError(f"{what}: position is needed with account.mode hedging")
        pos = None if isinstance(position, bool) else self._hedged.get(position)
        if pos is None:
            raise ValueError(f"{what}: position {position!r} is not an open position")
        return pos

    def _pending_order(self, order_id: int) -> OrderInfo:
        order = self._orders.get(order_id)
        if order is None:
            raise ValueError(f"order {order_id} is not a pending order of the run")
        return order

    def _distance(self, order: OrderInfo) -> tuple[float, int]:
        """How far the order's price is from the open of the side it fills on (the ask for a buy,
        the bid for a sell), then its ID."""
        return abs(order.price - self._prices(order.side)[0]), order.id  # type: ignore[operator]

    def _new_id(self) -> int:
        oid = self._next_id
        self._next_id += 1
        return oid

    def _set_spread(self, bar_spread: int) -> None:
        c = self._costs
        points = (
            max(bar_spread, c.min_spread_points) if c.spread_points is None else c.spread_points
        )
        self._spread = points * self.instrument.point

    def _slipped(self, side: Side, price: float) -> float:
        """`price` moved against the account by the slippage, to no more than the bar's ask high
        for a buy and no less than its bid low for a sell (AC-7)."""
        move = self._costs.slippage_points * self.instrument.point
        if move == 0:
            return price
        if side == "buy":
            return min(price + move, self._ask[1])
        return max(price - move, self._bid[2])

    def charge_swaps(self, until: datetime) -> None:
        """Charge the day ends up to `until` now, so `account` at a step time includes them."""
        self._charge_swaps(until)

    def _charge_swaps(self, until: datetime) -> None:
        """Charge each open position the swap of each day end in (last charged, `until`] on its
        own volume (AC-9, B1-independent-positions AC-22)."""
        after, self._swapped_to = self._swapped_to, max(until, self._swapped_to or until)
        open_ = self._open()
        if not open_ or after is None or self._terms_at is None or self._rule is None:
            return
        for utc, weekday in day_ends(self._rule, after, until):
            terms = self._terms_at(utc)
            for pos in open_:
                pos.swap += swap(terms, pos.direction, pos.volume, self.instrument.point, weekday)

    def _to_ask(self, bid: float) -> float:
        return round(bid + self._spread, self.instrument.digits)

    def _prices(self, side: Side) -> tuple[float, float, float]:
        """Open, high and low of the bar on the side an order of `side` fills on."""
        return self._ask if side == "buy" else self._bid

    def _hit(self, side: Side, down: bool, level: float, at_open: bool) -> bool:
        """Whether the bar's price for `side` reaches `level` going down (or up)."""
        o, h, low = self._prices(side)
        if at_open:
            return o <= level if down else o >= level
        return low <= level if down else h >= level

    def _reached(self, order: OrderInfo, at_open: bool) -> bool:
        down = (order.type == "limit") == (order.side == "buy")  # buy limit, sell stop: below
        return self._hit(order.side, down, order.price, at_open)  # type: ignore[arg-type]

    def _expected_closing_side(self) -> Side:
        """The side a `close` placed now would trade: against the position, else against the
        last market entry waiting for its bar, else `sell`."""
        if self._pos is not None:
            return _closing_side(self._pos.direction)
        for o in reversed(self._orders.values()):
            if o.type == "market":
                return _closing_side(_direction(o.side))
        return "sell"

    def _record(
        self,
        order: OrderInfo,
        time: datetime,
        event: EventName,
        *,
        fill_price: float | None = None,
        reason: str | None = None,
        position_id: int | None = None,
    ) -> None:
        """`position_id` is the position a hedging entry fill opened; a hedging `close` order's
        events carry the position it names (B1-independent-positions AC-24)."""
        o = order
        if position_id is None:
            position_id = self._targets.get(o.id)
        self.events.append(
            OrderEvent(
                o.id,
                time,
                event,
                o.type,
                o.side,
                o.volume,
                o.price,
                o.sl,
                o.tp,
                o.expires,
                o.oco,
                fill_price,
                reason,
                position_id,
                o.tag,
            )  # fmt: skip
        )

    def _position_event(
        self,
        pos: _Position,
        time: datetime,
        event: EventName,
        volume: float,
        sl: float | None,
        tp: float | None,
        *,
        fill_price: float | None = None,
        reason: str | None = None,
    ) -> None:
        side = _closing_side(pos.direction)
        self.events.append(
            OrderEvent(
                None,
                time,
                event,
                "position",
                side,
                volume,
                None,
                sl,
                tp,
                None,
                None,
                fill_price,
                reason,
                pos.id if self._hedging else None,
                pos.tag,
            )  # fmt: skip
        )

    def _enter(self, order: OrderInfo, time: datetime, price: float, *, at_open: bool) -> bool:
        """Fill an entry at `price`, at the bar's open or inside it, or reject it (AC-16, AC-18,
        AC-21, AC-24, AC-27, AC-31). In `hedging` mode the fill opens its own position with the
        order's stops only (B1-independent-positions AC-11, AC-12)."""
        del self._orders[order.id]
        d = _direction(order.side)
        hedging = self._hedging
        pos = None if hedging else self._pos
        if pos is not None and pos.direction != d:
            self._record(order, time, "rejected", reason="opposite_position")
            return False
        if order.type in ("market", "stop"):
            price = self._slipped(order.side, price)
        price = round(price, self.instrument.digits)
        sl = order.sl if order.sl is not None or pos is None else pos.sl
        tp = order.tp if order.tp is not None or pos is None else pos.tp
        if _beyond(d, price, sl, tp):
            self._record(order, time, "rejected", reason="invalid_stops")
            return False
        vol = order.volume
        assert vol is not None
        if self._terms_at is not None:
            needed = margin(self._terms_at(time), vol, price, self._account.leverage)
            if needed > self.account.free_margin:
                self._record(order, time, "rejected", reason="insufficient_margin")
                return False
        old_tp = None if pos is None else pos.tp
        if pos is None:
            pos = _Position(d, time, sl, tp, sl, tp, id=order.id, tag=order.tag)
            if hedging:
                self._hedged[order.id] = pos
            else:
                self._pos = pos
        pos.entries.append((price, vol))
        pos.commission += commission(self._costs, vol)
        pos.volume = round(pos.volume + vol, _VOLUME_DIGITS)
        pos.avg_price = _vwap(pos.entries)
        pos.sl, pos.tp = sl, tp
        self._record(
            order, time, "filled", fill_price=price, position_id=order.id if hedging else None
        )
        if order.oco is not None:
            self._cancel_group(pos, order, time, at_open)
        if not at_open:
            self._flag_inside_entry(pos, old_tp)
        return True

    def _fill_close(self, order: OrderInfo, time: datetime) -> None:
        """A `close` at the open: the bid for a long, the ask for a short (AC-19, AC-20, AC-25);
        in `hedging` mode of the position it names (B1-independent-positions AC-13, AC-14)."""
        del self._orders[order.id]
        pos = self._hedged.get(self._targets[order.id]) if self._hedging else self._pos
        if pos is None:
            self._record(order, time, "rejected", reason="no_position")
            return
        order = replace(order, side=_closing_side(pos.direction))
        vol = pos.volume if order.volume is None else order.volume
        if vol > pos.volume:
            self._record(order, time, "rejected", reason="volume_exceeds_position")
            return
        price = self._slipped(order.side, self._prices(order.side)[0])
        self._exit(pos, time, price, vol, "signal", replace(order, volume=vol))

    def _exits(
        self, time: datetime, *, at_open: bool, stop_loss: bool = True, take_profit: bool = True
    ) -> None:
        """`_levels` of the netting position, if one is open."""
        if self._pos is not None:
            self._levels(
                self._pos, time, at_open=at_open, stop_loss=stop_loss, take_profit=take_profit
            )

    def _levels(
        self,
        pos: _Position,
        time: datetime,
        *,
        at_open: bool,
        stop_loss: bool = True,
        take_profit: bool = True,
    ) -> None:
        """Close `pos` at its stop loss or take profit if the bar reaches it, at the worse of the
        level and the side's open (AC-13, AC-23, D-6): an entry filled at the open on the other
        side of the spread can get a level that open already passed."""
        side = _closing_side(pos.direction)
        long = pos.direction == 1
        for level, down, reason, wanted in (
            (pos.sl, long, "stop_loss", stop_loss),
            (pos.tp, not long, "take_profit", take_profit),
        ):
            if wanted and level is not None and self._hit(side, down, level, at_open):
                if not at_open and reason == "stop_loss" and self._reaches(pos, tp=pos.tp):
                    pos.ambiguous = True  # AC-31: stop loss and take profit in one bar
                o = self._prices(side)[0]
                price = min(level, o) if down else max(level, o)
                if reason == "stop_loss":
                    price = self._slipped(side, price)
                self._exit(pos, time, price, pos.volume, reason)  # type: ignore[arg-type]
                if not at_open:
                    self._closed_inside.append(len(self.trades) - 1)
                return

    def _reaches(self, pos: _Position, *, sl: float | None = None, tp: float | None = None) -> bool:
        """Whether the bar reaches a stop loss `sl` or a take profit `tp` of `pos`."""
        side, long = _closing_side(pos.direction), pos.direction == 1
        return (sl is not None and self._hit(side, long, sl, False)) or (
            tp is not None and self._hit(side, not long, tp, False)
        )

    def _cancel_group(
        self, pos: _Position, order: OrderInfo, time: datetime, at_open: bool
    ) -> None:
        """Cancel the rest of a filled order's `oco` group (AC-16); a member the bar reached as
        well, at the open or inside it as the fill was, flags `pos`, which the fill entered
        (AC-31)."""
        for other in [o for o in self._orders.values() if o.oco == order.oco]:
            if other.time <= time and self._reached(other, at_open):
                pos.ambiguous = True
            del self._orders[other.id]
            self._record(other, time, "cancelled", reason="oco")

    def _flag_inside_entry(self, pos: _Position, old_tp: float | None) -> None:
        """An entry inside a bar that also reaches the position's stop loss or take profit, or
        after a trade closed inside it, leaves the order to the same-bar rule (AC-31, 6.3). In
        `hedging` mode only the position's own levels count (B1-independent-positions AC-18,
        AC-19)."""
        closed = [] if self._hedging else self._closed_inside
        if closed or self._reaches(pos, sl=pos.sl, tp=pos.tp) or (self._reaches(pos, tp=old_tp)):
            pos.ambiguous = True
            for i in closed:
                self.trades[i] = replace(self.trades[i], ambiguous=True)

    def _exit(
        self,
        pos: _Position,
        time: datetime,
        price: float,
        volume: float,
        reason: ExitReason,
        order: OrderInfo | None = None,
    ) -> None:
        price = round(price, self.instrument.digits)
        if order is None:
            self._position_event(
                pos, time, "filled", volume, pos.sl, pos.tp, fill_price=price, reason=reason
            )
        else:
            self._record(order, time, "filled", fill_price=price)
        pos.exits.append((price, volume))
        pos.commission += commission(self._costs, volume)
        pos.exit_time, pos.exit_reason = time, reason
        pos.volume = round(pos.volume - volume, _VOLUME_DIGITS)
        if pos.volume <= 0:
            trade = self._trade(pos)
            self.trades.append(trade)
            self._closed_usd += trade.usd
            if self._hedging:
                del self._hedged[pos.id]
            else:
                self._pos = None

    def _trade(self, pos: _Position) -> Trade:
        """Averages and sums over the position's fills (AC-40, plan 1.6)."""
        d, avg = pos.direction, pos.avg_price
        total = round(sum(v for _, v in pos.entries), _VOLUME_DIGITS)
        point, size = self.instrument.point, self.instrument.contract_size
        points = round(sum((x - avg) * d / point * (v / total) for x, v in pos.exits), 1)
        fees, swaps = round(pos.commission, 2) + 0.0, round(pos.swap, 2) + 0.0
        usd = round(sum((x - avg) * d * size * v for x, v in pos.exits) + fees + swaps, 2)
        assert pos.exit_time is not None
        return Trade(
            d, pos.opened, avg, pos.exit_time, _vwap(pos.exits), total, points + 0.0, usd + 0.0,
            pos.exit_reason, pos.initial_sl, pos.initial_tp, pos.ambiguous, fees, swaps,
            pos.id if self._hedging else None, pos.tag,
        )  # fmt: skip
