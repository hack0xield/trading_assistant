"""The broker of a live run: the strategy's orders as MT5 orders of the run (B3-live-runner D-3,
D-6).

An order call is checked as the simulated `Broker` checks it (spec 6.5) and waits for `sync`,
which sends it, then reads the run's MT5 orders, positions and deals and records what MT5 did:
fills, closes, stop losses and take profits hit, orders cancelled or closed by hand (AC-20,
AC-21, spec 6.4), and orders and positions of the run it has no record of (spec 6.10). The run's
MT5 positions, all on one side, are the strategy's one net position (AC-17). MT5 holds the
pending orders, stop losses and take profits; when `sync` sees a fill it applies the rules MT5
has none for: it cancels the rest of a one-cancels-other group, and closes at once an entry
against the position, which a backtest rejects (AC-19). Only orders and positions with the run's
magic number are read or changed (AC-26). In `hedging` mode each MT5 position of the run is a
position of its own, with its entry order's ID and tag and its own stops, and a close or a stop
change touches only it (B1-independent-positions D-8); no fill is against a position there.

Every MT5 write goes through `_write`, and what the run holds changes only once MT5 did it. Each
read that answers is reconciled with MT5: what MT5 holds of a pending order is taken, and what the
run still owes MT5 is sent again, a cancel of a one-cancels-other group, the run's stops on a leg
that has others, the close of a fill against the position. A failed write is tried again at the
next read until it is done, or until the run ends, when its error is the stop's (AC-32). A market
order or a close that MT5 requotes is sent again inside `_write`, after `RETRY_PAUSE_S`, up to
`RETRIES` more times within `RETRY_WINDOW` of the first try; a call that raised is never sent
again, as MT5 may have done it (B3-live-events D-4, AC-1–AC-4).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import partial
from typing import Literal

from backtester.app.ports import OrderTerminal
from backtester.domain.execution.broker import (
    KEEP,
    EventName,
    ExitReason,
    Kind,
    OrderEvent,
    OrderInfo,
    PositionInfo,
    Side,
    Trade,
    _beyond,
    _Keep,
    _positive,
    _vwap,
    check_tag,
)
from backtester.domain.execution.costs import AccountInfo, AccountSettings
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument

_DONE = frozenset({10008, 10009, 10010})  # TRADE_RETCODE_PLACED, _DONE, _DONE_PARTIAL
_STOP_REASONS: dict[int, ExitReason] = {4: "stop_loss", 5: "take_profit"}  # DEAL_REASON_SL, _TP
_LOOKBACK = timedelta(hours=1)  # deals are read from this long before the position or now
_AHEAD = timedelta(days=1)  # and to this long after now, for a terminal clock running ahead
_VOLUME_DIGITS = 8
_EPS = 1e-9
_M1 = timedelta(minutes=1)  # the bars `on_bar` gets
NOT_TRIED = "not tried: the stop ran out of time"  # a stop's cancel or close never sent (AC-32)
# TRADE_RETCODE_REQUOTE, _PRICE_CHANGED, _PRICE_OFF: MT5 did not execute (B3-live-events D-4)
REQUOTES = frozenset({10004, 10020, 10021})
RETRIES = 3  # more tries of a requoted market order or close (AC-1)
RETRY_WINDOW = timedelta(seconds=10)  # from the first try
RETRY_PAUSE_S = 1.0  # between tries


@dataclass(frozen=True)
class Left:
    """An MT5 order or position of the run left open when it stopped (AC-29, AC-32): `price` is
    the order's price or the position's open price; `error` is why it could not be cancelled or
    closed, None when it was kept on request."""

    kind: Literal["order", "position"]
    ticket: int
    side: Side
    volume: float
    price: float | None
    sl: float | None
    tp: float | None
    error: str | None = None


@dataclass(frozen=True)
class Requote:
    """An MT5 answer with a code of `REQUOTES` (B3-live-events AC-7): when it came, the order it
    answered (None for a position's close the strategy did not order), MT5's code and comment,
    and which try it was, 1 for the first."""

    time: datetime
    order_id: int | None
    retcode: int
    comment: str
    attempt: int


@dataclass
class _Leg:
    """One MT5 position of the net position. `volume` is what is open on MT5 at the last read, 0
    once it is gone; `entered` and `exited` are the volumes of its deals."""

    ticket: int
    time: datetime
    price: float
    entered: float
    volume: float
    sl: float | None = None
    tp: float | None = None
    profit: float = 0.0
    swap: float = 0.0
    exited: float = 0.0


@dataclass
class _Net:
    """The strategy's one position from its first fill until flat, with MT5's deals of its legs."""

    direction: int
    opened: datetime
    initial_sl: float | None
    initial_tp: float | None
    legs: dict[int, _Leg] = field(default_factory=dict)
    entries: list[tuple[float, float]] = field(default_factory=list)  # (price, volume)
    exits: list[tuple[float, float]] = field(default_factory=list)
    exit_time: datetime | None = None
    exit_reason: ExitReason = "signal"
    commission: float = 0.0
    swap: float = 0.0
    profit: float = 0.0
    id: int = 0  # the order ID of the entry whose fill opened it (B1-independent-positions D-3)
    tag: str | None = None
    sl: float | None = None  # in `hedging` mode the run's stops of the position, its one leg's
    tp: float | None = None  # once MT5 holds them


@dataclass
class _Closing:
    """A close the strategy ordered, until a deal of each MT5 close it took is seen."""

    order: OrderInfo
    tickets: set[int] = field(default_factory=set)
    fills: list[tuple[float, float]] = field(default_factory=list)


def _direction(side: str) -> int:
    return 1 if side == "buy" else -1


def _closing_side(direction: int) -> Side:
    return "sell" if direction == 1 else "buy"


def _level(value: float) -> float | None:
    """MT5's 0 for no stop loss, take profit or price is None."""
    return value or None


def _refusal(answer: dict) -> str | None:
    """MT5's return code and comment when it refused, else None (AC-21)."""
    if answer["retcode"] in _DONE:
        return None
    return f"MT5 {answer['retcode']}: {answer['comment']}"


class LiveBroker:
    """The `OrderBroker` of a live run on `terminal`, for orders with `magic` and the run ID as
    their comment (AC-25). `account` is the config's: the strategy sees its balance plus the
    run's own P&L, never the demo account's (AC-22, D-6). `volume` is an order's volume when it
    gives none, as for the simulated `Broker`. `now` and `sleep` time the tries of a requoted
    market order or close (`REQUOTES`); each requote MT5 answers is kept in `requotes`.

    The caller calls `sync(now)` after each step and each poll; a terminal error raised there
    leaves the step's unsent orders rejected, and the next `sync` adopts what MT5 did anyway.
    Deals are read from `deals_from`, which a resumed run sets before its first `sync` to reach
    back to its positions' entries (AC-37); else it starts an hour before the first `sync`.
    """

    def __init__(
        self,
        terminal: OrderTerminal,
        instrument: Instrument,
        magic: int,
        run_id: str,
        account: AccountSettings,
        *,
        volume: float = 1.0,
        now: Callable[[], datetime],
        sleep: Callable[[float], None],
    ) -> None:
        self.terminal = terminal
        self._clock, self._sleep = now, sleep
        self.requotes: list[Requote] = []
        self.instrument = instrument
        self.magic = magic
        self.run_id = run_id
        self.volume = volume
        self._settings = account
        self.events: list[OrderEvent] = []
        self.trades: list[Trade] = []
        self.deals_from: datetime | None = None
        self._orders: dict[int, OrderInfo] = {}  # what the strategy sees as pending
        self._tickets: dict[int, int] = {}  # order ID -> its MT5 pending order
        # MT5 order -> the entry waiting for its deal, as MT5 holds it: its fill, expiry or
        # cancel is recorded with these values, not those of a change MT5 has not taken.
        self._awaiting: dict[int, OrderInfo] = {}
        self._closing: dict[int, _Closing] = {}  # MT5 close order -> the strategy's close
        self._end_closes: set[int] = set()  # MT5 close orders of `close_out`
        self._end_tried: set[int] = set()  # positions `close_out` sent a close for
        self._end_closed: set[int] = set()  # those MT5 closed, until a read answers
        self._errors: dict[tuple[str, int], str] = {}  # (cancel|close, ticket) -> last failure
        self._owed: dict[int, str] = {}  # order ID -> the reason of a cancel MT5 has not made
        self._stops_refused: dict[int, tuple] = {}  # leg -> the run's stops MT5 refused on it
        self._ending = False  # `close_out` began: `sync` only reads
        self.read_error: str | None = None  # why the last read of MT5 failed, None if it answered
        self._queue: list[tuple] = []  # what the step asked for, sent by `sync`
        self._net: _Net | None = None
        self._sl: float | None = None  # the run's stops, on every leg
        self._tp: float | None = None
        self._held_stops: tuple[float | None, float | None] = (None, None)  # as MT5 took them
        self._fresh: set[int] = set()  # legs filled at this read
        self._strays: set[int] = set()  # MT5 positions against the net position, closed at once
        self._open_strays: set[int] = set()  # those MT5 still had open at the last read
        self._stray_positions: dict[int, dict] = {}  # MT5's position of each of those
        self._stray_deals: dict[int, float] = {}  # deal ticket -> P&L, of the strays' deals
        self._seen: set[int] = set()  # deals read
        self._cancelled: set[int] = set()  # MT5 orders the run cancelled
        self._next_id = 1
        self._now: datetime | None = None  # of the last `sync`
        self._last_close: float | None = None  # bid close of the last M1 bar
        self._last_ask = 0.0
        # A resumed run's trades stored before the restart, the newest time stored, the entry
        # fills stored, and how far the run has seen: a stored trade counts once it is seen.
        self._prior: list[Trade] = []
        self._cut: datetime | None = None
        self._stored_fills: list[OrderEvent] = []
        self._seen_until: datetime | None = None
        # `hedging` mode (B1-independent-positions D-8): each position is one MT5 position, a
        # `_Net` with one leg; `_net`, the strays and the run's stops above stay unused.
        self._hedged: dict[int, _Net] = {}  # position ID -> position, until its trade
        self._ticket_ids: dict[int, int] = {}  # MT5 position -> position ID, kept once closed
        self._targets: dict[int, int] = {}  # close order ID -> the position it names
        self._known: dict[int, tuple[int, str | None]] = {}  # a resume's ticket -> (ID, tag)

    # What the strategy sees.

    @property
    def position(self) -> PositionInfo | None:
        """The netting position; always None in `hedging` mode, which has `positions`."""
        net = self._net
        if net is None or self._hedging:
            return None
        volume = round(sum(leg.volume for leg in net.legs.values()), _VOLUME_DIGITS)
        if volume <= 0:
            return None
        side = "long" if net.direction == 1 else "short"
        return PositionInfo(
            side, volume, _vwap(net.entries), net.opened, self._sl, self._tp, net.id, net.tag
        )

    @property
    def positions(self) -> list[PositionInfo]:
        """The open positions, oldest first: the one net position or none, or in `hedging` mode
        one per MT5 position of the run (B1-independent-positions AC-37)."""
        if self._hedging:
            return [self._info(p) for p in self._open_positions()]
        pos = self.position
        return [] if pos is None else [pos]

    @property
    def account_mode(self) -> Literal["netting", "hedging"]:
        return self._settings.mode

    @property
    def tickets(self) -> list[list]:
        """`[MT5 ticket, position ID, tag]` of each position of a `hedging` run not yet closed,
        by ticket, for a resume (`resume_from`, B1-independent-positions AC-41)."""
        return sorted([ticket, p.id, p.tag] for p in self._hedged.values() for ticket in p.legs)

    @property
    def account(self) -> AccountInfo:
        """The config's balance plus the run's closed P&L; equity adds its open position's
        floating P&L, commission and swap as MT5 reported them at the last `sync` (AC-22). A
        resumed run's P&L counts its stored trades, each once the run has seen its close, and
        not the ones it reads from MT5 again."""
        seen, cut = self._seen_until, self._cut
        prior = sum(t.usd for t in self._prior if seen is not None and t.exit_time <= seen)
        own = sum(t.usd for t in self.trades if cut is None or t.exit_time > cut)
        strays = sum(self._stray_deals.values())
        balance = self._settings.balance + prior + own + strays
        nets = list(self._hedged.values()) if self._hedging else [self._net]
        floating = 0.0
        for net in nets:
            if net is None:
                continue
            floating += net.profit + net.commission + net.swap
            floating += sum(leg.profit + leg.swap for leg in net.legs.values() if leg.volume > 0)
        equity = balance + floating
        return AccountInfo(balance, equity, 0.0, equity)

    @property
    def pending(self) -> list[OrderInfo]:
        return list(self._orders.values())

    @property
    def strays(self) -> dict[int, float]:
        """The P&L of each deal of the fills against the position it closed (AC-19), by deal
        ticket, for a resume to count again (`resume_from`)."""
        return dict(self._stray_deals)

    @property
    def open_strays(self) -> list[int]:
        """The tickets of the MT5 positions of fills against the position (AC-19) that MT5 still
        had open at the last read, as its close was refused, for a resume (`resume_from`)."""
        return sorted(self._open_strays)

    def resume_from(
        self,
        trades: list[Trade],
        orders: list[OrderEvent],
        cut: datetime,
        strays: Mapping[int, float] | None = None,
        open_strays: Iterable[int] = (),
        tickets: Mapping[int, tuple[int, str | None]] | None = None,
    ) -> None:
        """A resumed run's broker, before its first `sync`: `trades`, `orders`, `strays`,
        `open_strays` and `tickets` are what its folder stores, `cut` the newest time in it. The
        stored trades and strays count in the balance (AC-22), the strays' deals are not read
        again, the open strays are never taken as the run's position, and a position it adopts
        keeps the initial stops of its stored entry. In `hedging` mode `tickets` maps each MT5
        position the folder names to its position ID and tag, which it keeps, and new order IDs
        continue past the highest stored one (B1-independent-positions AC-41, 1.6)."""
        self._prior, self._cut = list(trades), cut
        self._stray_deals = dict(strays or {})
        self._seen |= set(self._stray_deals)
        self._strays |= set(open_strays)
        self._stored_fills = [
            e for e in orders if e.event == "filled" and e.type in ("market", "limit", "stop")
        ]
        if self._hedging:
            self._known = dict(tickets or {})
            ids = [i for e in orders for i in (e.order_id, e.position_id) if i is not None]
            ids += [t.position_id for t in trades if t.position_id is not None]
            ids += [i for i, _ in self._known.values()]
            self._next_id = max(ids, default=0) + 1

    # Order calls of a step, checked as the simulated broker checks them (spec 6.5).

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
            self._record(order, time, "rejected", reason="invalid_stops")
        else:
            self._orders[order.id] = order
            self._queue.append(("send", order.id))
        return order.id

    def close(
        self, time: datetime, volume: float | None = None, position: int | None = None
    ) -> int:
        """Close `volume` lots, or the whole position, from the oldest MT5 positions (AC-18); in
        `hedging` mode of the MT5 position of the position `position` names, and a missing or
        closed one raises ValueError (B1-independent-positions AC-38)."""
        _positive("volume", volume)
        if self._hedging:
            pos = self._named("close", position)
            order = OrderInfo(self._new_id(), time, "close", _closing_side(pos.direction), volume)
            self._targets[order.id] = pos.id
            shown = self._leg(pos).volume if volume is None else volume
            self._record(replace(order, volume=shown), time, "placed")
            self._orders[order.id] = order
            self._queue.append(("send", order.id))
            return order.id
        order = OrderInfo(self._new_id(), time, "close", self._expected_closing_side(), volume)
        pos = self.position
        shown = volume if volume is not None or pos is None else pos.volume
        self._record(replace(order, volume=shown), time, "placed")
        self._orders[order.id] = order
        self._queue.append(("send", order.id))
        return order.id

    def set_stops(
        self, time: datetime, sl: float | None, tp: float | None, position: int | None = None
    ) -> None:
        """New stops for every MT5 position of the run (AC-16), checked against the last M1
        close as a backtest checks them; in `hedging` mode for the MT5 position of the position
        `position` names only (B1-independent-positions AC-39)."""
        if self._hedging:
            self._set_position_stops(time, sl, tp, self._named("set_stops", position))
            return
        pos, net = self.position, self._net
        if pos is None or net is None:
            raise ValueError("set_stops needs an open position")
        _positive("sl", sl)
        _positive("tp", tp)
        if self._last_close is not None:
            last = self._last_close if net.direction == 1 else self._last_ask
            if _beyond(net.direction, last, sl, tp):
                self._position_event(time, "rejected", pos.volume, sl, tp, reason="invalid_stops")
                return
        self._queue.append(("stops", time, sl, tp))
        self._sl, self._tp = sl, tp

    def cancel(self, order_id: int, time: datetime) -> None:
        order = self._pending_order(order_id)
        del self._orders[order_id]
        if order_id in self._tickets:
            self._queue.append(("cancel", order_id, order, time, "strategy"))
        else:  # not sent yet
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
        sent = order_id in self._tickets
        if new.price is not None and _beyond(_direction(new.side), new.price, new.sl, new.tp):
            del self._orders[order_id]
            self._record(new, time, "rejected", reason="invalid_stops")
            if sent:
                self._queue.append(("cancel", order_id, order, time, None))
            return
        self._orders[order_id] = new
        if sent:
            self._queue.append(("modify", order_id, order, new, time))
        else:
            self._record(new, time, "changed")

    def on_bar(
        self,
        time: datetime,
        open_: float,
        high: float,
        low: float,
        close: float,
        spread: int = 0,
    ) -> None:
        """MT5 fills the orders; a bar only sets the last price stops are checked against."""
        self._see(time + _M1)
        self._last_close = close
        self._last_ask = round(close + spread * self.instrument.point, self.instrument.digits)

    def charge_swaps(self, until: datetime) -> None:
        """MT5 charges swaps; the deals carry them."""

    def finish(
        self, last_step_time: datetime, last_bar: Bar, period_end: datetime, last_spread: int = 0
    ) -> None:
        raise NotImplementedError("a live run ends with close_out, not a backtest's finish")

    # Sending and reading.

    def sync(self, now: datetime) -> None:
        """Send what the steps since the last `sync` asked for, then record what MT5 did for the
        run and reconcile it with MT5 (`_reconcile`). A terminal error while sending is raised
        after the unsent orders are recorded as rejected. Once `close_out` began it only reads."""
        self._now = now
        self._see(now)
        if self.deals_from is None:
            self.deals_from = now - _LOOKBACK
        queue, self._queue = self._queue, []
        moved = False
        for i, command in enumerate(queue):
            try:
                if moved:  # the next order sees the position the last one made
                    self._read(now, reconcile=False)
                moved = self._send(command)
            except Exception as e:
                for rest in queue[i:]:
                    self._drop(rest, f"not sent: {e}")
                raise
        self._read(now)

    def begin_close_out(self) -> None:
        """The run ends: what the steps asked for and `sync` has not sent is never sent (AC-40),
        and from now on `sync` only reads. Orders never sent are cancelled by `close_out`. Each
        dropped change goes back to what MT5 holds, so what is left or closed names it."""
        self._ending = True
        queue, self._queue = self._queue, []
        for command in queue:
            kind = command[0]
            if kind in ("cancel", "modify") and command[1] in self._tickets:
                # still on MT5 as it holds it: cancelled by `close_out`
                self._orders[command[1]] = self._held(command[1], command[2])
            elif kind == "stops":
                self._sl, self._tp = self._held_stops
            elif kind == "position_stops":
                self._unwant(command[2])

    def close_out(
        self, keep_positions: bool, expired: Callable[[], bool] | None = None
    ) -> list[Left]:
        """Cancel the run's pending orders and close its positions, or keep them with their
        stops; return what is left on MT5 (AC-28, AC-29, AC-32). A fill against the position
        (AC-19) is closed even when positions are kept: it is never the strategy's position.
        Events take the time of the last `sync`. Calling it again tries only what is left, after
        a `sync`. Once `expired()` is true no cancel or close is sent: what is not tried is left
        with the error of its last try. When the read after the closes fails, `read_error` says
        so: the closes are recorded at the next read that answers."""
        self.begin_close_out()
        when = self._now
        lefts: list[Left] = []
        for oid, order in list(self._orders.items()):
            ticket = self._tickets.get(oid)
            if ticket is None:  # never sent
                del self._orders[oid]
                self._record(order, when or order.time, "cancelled", reason="end_of_run")
                continue
            _, error = self._try_end(
                ("cancel", ticket), partial(self.terminal.cancel, ticket), expired
            )
            if error is not None:
                left = Left("order", ticket, order.side, order.volume or 0.0, order.price,
                            order.sl, order.tp, error)  # fmt: skip
                lefts.append(left)
                continue
            del self._orders[oid]
            self._forget(oid)
            self._record(order, when or order.time, "cancelled", reason="end_of_run")
        closed = False
        for side, leg in self._end_legs():
            if leg.ticket in self._end_closed:  # closed; its deal is read at the next read
                continue
            if keep_positions:
                lefts.append(
                    Left("position", leg.ticket, side, leg.volume, leg.price, leg.sl, leg.tp)
                )
                continue
            self._end_tried.add(leg.ticket)
            answer, error = self._try_end(
                ("close", leg.ticket), partial(self.terminal.close, leg.ticket), expired
            )
            if answer is None or error is not None:
                lefts.append(
                    Left("position", leg.ticket, side, leg.volume, leg.price, leg.sl, leg.tp, error)
                )
                continue
            self._end_closes.add(answer["order"])
            self._end_closed.add(leg.ticket)
            closed = True
        if closed:
            self._read_after_closes(when)
        closed = False
        for ticket in sorted(self._open_strays):
            p = self._stray_positions[ticket]
            answer, error = self._try_end(
                ("close", ticket), partial(self.terminal.close, ticket), expired
            )
            if answer is None or error is not None:
                lefts.append(
                    Left("position", ticket, p["side"], p["volume"], p["price_open"],
                         _level(p["sl"]), _level(p["tp"]), error)
                )  # fmt: skip
                continue
            self._open_strays.discard(ticket)
            closed = True
        if closed:
            self._read_after_closes(when)
        return lefts

    def _read_after_closes(self, when: datetime | None) -> None:
        """Read the closes `close_out` made; an error leaves `read_error` set for the caller."""
        if when is not None:
            with suppress(Exception):
                self._read(when)

    def _close_strays(self) -> None:
        """Try again to close each fill against the position MT5 still had open (AC-19, AC-26);
        an error is kept for the stop that names it (AC-32)."""
        for ticket in sorted(self._open_strays):
            _, error = self._write(
                partial(self.terminal.close, ticket), ("close", ticket), retry=True
            )
            if error is None:
                self._open_strays.discard(ticket)

    def _try_end(
        self,
        key: tuple[str, int],
        call: Callable[[], dict],
        expired: Callable[[], bool] | None,
    ) -> tuple[dict | None, str | None]:
        """`_write` of a stop's cancel or close, unless the stop's time is up: then the error of
        its last try."""
        if expired is not None and expired():
            return None, self._errors.get(key, NOT_TRIED)
        return self._write(call, key, retry=key[0] == "close")

    def _write(
        self,
        call: Callable[[], dict],
        key: tuple[str, int] | None = None,
        *,
        queued: bool = False,
        retry: bool = False,
        order_id: int | None = None,
    ) -> tuple[dict | None, str | None]:
        """Every MT5 write of the run: MT5's answer to `call`, and why it did not do it, its
        refusal (AC-21) or the error raised, or None when it did. The caller changes what it
        holds only when MT5 did it. A failure is kept by `key`, a cancel or close of a ticket,
        for the stop that names it (AC-32). For a queued command the error raised is raised
        again, so `sync` rejects the rest of the queue (AC-38). Each requote is kept in
        `requotes` for `order_id`; with `retry`, a market order's or a close's, the call is sent
        again while the tries and the window last, and the last answer counts (D-4)."""
        first = self._clock()
        attempt = 1
        while True:
            try:
                answer = call()
            except Exception as e:  # MT5 may have done it: never sent again (AC-4)
                if key is not None:
                    self._errors[key] = str(e)
                if queued:
                    raise
                return None, str(e)
            if answer["retcode"] not in REQUOTES:
                break
            self.requotes.append(
                Requote(self._clock(), order_id, answer["retcode"], answer["comment"], attempt)
            )
            if not retry or attempt > RETRIES:
                break
            self._sleep(RETRY_PAUSE_S)
            if self._clock() - first > RETRY_WINDOW:
                break
            attempt += 1
        error = _refusal(answer)
        if key is not None and error is not None:
            self._errors[key] = error
        return answer, error

    def _send(self, command: tuple) -> bool:
        """Send one command; True when it may have changed the position."""
        kind = command[0]
        if kind == "send":
            order = self._orders.get(command[1])
            if order is None:  # cancelled before it was sent
                return False
            if order.type == "close":
                return self._send_close(order)
            if order.type == "market":
                return self._send_market(order)
            self._send_pending(order)
            return False
        if kind == "modify":
            _, oid, old, new, time = command
            ticket = self._tickets.get(oid)
            if ticket is None or oid not in self._orders:  # filled or gone meanwhile
                return False
            call = partial(self.terminal.modify, ticket, new.price, new.sl, new.tp, new.expires)
            _, refused = self._write(call, queued=True, order_id=oid)
            if refused is None:
                self._orders[oid] = self._awaiting[ticket] = new
            else:
                self._orders[oid] = self._held(oid, old)
            self._record(new, time, "changed" if refused is None else "rejected", reason=refused)
            return False
        if kind == "cancel":
            _, oid, order, time, reason = command
            ticket = self._tickets.get(oid)
            if ticket is None:
                return False
            _, refused = self._write(
                partial(self.terminal.cancel, ticket), queued=True, order_id=oid
            )
            if refused is not None:
                # still pending on MT5 as it holds it, so a stop cancels it
                self._orders[oid] = self._held(oid, order)
                self._record(order, time, "rejected", reason=refused)
                return False
            self._forget(oid)
            if reason is not None:
                self._record(order, time, "cancelled", reason=reason)
            return False
        if kind == "position_stops":
            _, time, pid, sl, tp = command
            self._send_position_stops(time, pid, sl, tp)
            return False
        _, time, sl, tp = command
        self._send_stops(time, sl, tp)
        return False

    def _send_market(self, order: OrderInfo) -> bool:
        """In `hedging` mode the fill opens its own MT5 position with the order's stops only
        (B1-independent-positions AC-37)."""
        net = self._net if self.position is not None else None
        d = _direction(order.side)
        if net is not None and net.direction != d:
            return self._reject(order, "opposite_position")  # B1-execution D-3
        sl = order.sl if order.sl is not None or net is None else self._sl
        tp = order.tp if order.tp is not None or net is None else self._tp
        if self._last_close is not None:
            last = self._last_ask if d == 1 else self._last_close
            if _beyond(d, last, sl, tp):
                return self._reject(order, "invalid_stops")
        assert order.volume is not None
        call = partial(
            self.terminal.open,
            self.instrument.symbol, order.side, order.volume, self.magic, self.run_id, sl, tp,
        )  # fmt: skip
        answer, refused = self._write(call, queued=True, retry=True, order_id=order.id)
        if answer is None or refused is not None:
            return self._reject(order, refused or "")
        del self._orders[order.id]
        self._awaiting[answer["order"]] = order
        return True

    def _send_pending(self, order: OrderInfo) -> None:
        assert order.volume is not None and order.price is not None
        call = partial(
            self.terminal.place,
            self.instrument.symbol,
            order.type,
            order.side,
            order.volume,
            order.price,
            order.sl,
            order.tp,
            order.expires,
            self.magic,
            self.run_id,
        )
        answer, refused = self._write(call, queued=True, order_id=order.id)
        if answer is None or refused is not None:
            self._reject(order, refused or "")
            return
        self._tickets[order.id] = answer["order"]
        self._awaiting[answer["order"]] = order

    def _send_close(self, order: OrderInfo) -> bool:
        if self._hedging:
            return self._send_position_close(order)
        legs, net = self._open_legs(), self._net
        if not legs or net is None:
            return self._reject(order, "no_position")
        order = replace(order, side=_closing_side(net.direction))
        total = round(sum(leg.volume for leg in legs), _VOLUME_DIGITS)
        volume = total if order.volume is None else order.volume
        if volume > total + _EPS:
            return self._reject(order, "volume_exceeds_position")
        closing = _Closing(replace(order, volume=volume))
        rest, sent = volume, 0.0
        for leg in legs:  # the oldest first (AC-18)
            if rest <= _EPS:
                break
            part = round(min(leg.volume, rest), _VOLUME_DIGITS)
            call = partial(self.terminal.close, leg.ticket, None if part >= leg.volume else part)
            try:
                answer, refused = self._write(call, queued=True, retry=True, order_id=order.id)
            except Exception as e:
                if closing.tickets:  # else `sync` rejects it as not sent
                    self._part_closed(order, closing, sent, f"not sent: {e}")
                raise
            if answer is None or refused is not None:
                if closing.tickets:
                    self._part_closed(order, closing, sent, refused or "")
                else:
                    self._reject(order, refused or "")
                break
            self._orders.pop(order.id, None)
            closing.tickets.add(answer["order"])
            self._closing[answer["order"]] = closing
            sent = round(sent + part, _VOLUME_DIGITS)
            rest = round(rest - part, _VOLUME_DIGITS)
        return bool(closing.tickets)

    def _part_closed(self, order: OrderInfo, closing: _Closing, sent: float, reason: str) -> None:
        """A close MT5 made for only `sent` of its volume: the rest is rejected, and its fill is
        what MT5 closed."""
        rest = round((closing.order.volume or 0.0) - sent, _VOLUME_DIGITS)
        closing.order = replace(closing.order, volume=sent)
        self._record(replace(order, volume=rest), order.time, "rejected", reason=reason)

    def _send_stops(self, time: datetime, sl: float | None, tp: float | None) -> None:
        """New stops on every leg (AC-16). When MT5 refuses them on one, the run keeps the stops
        MT5 took last, and the next read puts them back on the legs that took the new ones."""
        legs = self._open_legs()
        if not legs:
            return
        volume = round(sum(leg.volume for leg in legs), _VOLUME_DIGITS)
        for leg in legs:
            if self._same_stops(leg, sl, tp):
                continue
            _, refused = self._write(partial(self.terminal.stops, leg.ticket, sl, tp), queued=True)
            if refused is not None:
                self._sl, self._tp = self._held_stops
                self._position_event(time, "rejected", volume, sl, tp, reason=refused)
                return
            leg.sl, leg.tp = sl, tp
        self._held_stops = (sl, tp)
        self._position_event(time, "changed", volume, sl, tp)

    # `hedging` mode: each position is one MT5 position (B1-independent-positions D-8).

    def _set_position_stops(
        self, time: datetime, sl: float | None, tp: float | None, pos: _Net
    ) -> None:
        _positive("sl", sl)
        _positive("tp", tp)
        leg = self._leg(pos)
        if self._last_close is not None:
            last = self._last_close if pos.direction == 1 else self._last_ask
            if _beyond(pos.direction, last, sl, tp):
                self._hedge_event(pos, time, "rejected", leg.volume, sl, tp, reason="invalid_stops")
                return
        self._queue.append(("position_stops", time, pos.id, sl, tp))
        pos.sl, pos.tp = sl, tp

    def _send_position_close(self, order: OrderInfo) -> bool:
        """Close the order's volume of the one MT5 position of the position it names (AC-38)."""
        pos = self._hedged.get(self._targets[order.id])
        leg = None if pos is None else self._leg(pos)
        if pos is None or leg is None or leg.volume <= 0:
            return self._reject(order, "no_position")
        volume = leg.volume if order.volume is None else order.volume
        if volume > leg.volume + _EPS:
            return self._reject(order, "volume_exceeds_position")
        part = None if volume >= leg.volume - _EPS else volume
        call = partial(self.terminal.close, leg.ticket, part)
        answer, refused = self._write(call, queued=True, retry=True, order_id=order.id)
        if answer is None or refused is not None:
            return self._reject(order, refused or "")
        self._orders.pop(order.id, None)
        self._closing[answer["order"]] = _Closing(replace(order, volume=volume), {answer["order"]})
        return True

    def _send_position_stops(
        self, time: datetime, pid: int, sl: float | None, tp: float | None
    ) -> None:
        """New stops on the position's one MT5 position (AC-39); when MT5 refuses them, the
        position keeps those MT5 holds. A position closed meanwhile gets none."""
        pos = self._hedged.get(pid)
        if pos is None or self._leg(pos).volume <= 0:
            return
        leg = self._leg(pos)
        if not self._same_stops(leg, sl, tp):
            call = partial(self.terminal.stops, leg.ticket, sl, tp)
            _, refused = self._write(call, queued=True)
            if refused is not None:
                self._unwant(pid)
                self._hedge_event(pos, time, "rejected", leg.volume, sl, tp, reason=refused)
                return
            leg.sl, leg.tp = sl, tp
        pos.sl, pos.tp = sl, tp
        self._hedge_event(pos, time, "changed", leg.volume, sl, tp)

    def _unwant(self, pid: int) -> None:
        """The position's stops go back to those MT5 holds."""
        pos = self._hedged.get(pid)
        if pos is not None:
            leg = self._leg(pos)
            pos.sl, pos.tp = leg.sl, leg.tp

    def _restop_positions(self, now: datetime) -> None:
        """Set each open position's stops on its MT5 position where MT5 holds others: a change
        MT5 did not answer, or one made by hand, as `_restop` does for the net position. MT5's
        refusal is recorded once for those stops."""
        for pos in self._open_positions():
            leg = self._leg(pos)
            if self._same_stops(leg, pos.sl, pos.tp):
                self._stops_refused.pop(leg.ticket, None)
                continue
            _, error = self._write(partial(self.terminal.stops, leg.ticket, pos.sl, pos.tp))
            if error is None:
                leg.sl, leg.tp = pos.sl, pos.tp
                self._stops_refused.pop(leg.ticket, None)
            elif self._stops_refused.get(leg.ticket) != (pos.sl, pos.tp):
                self._stops_refused[leg.ticket] = (pos.sl, pos.tp)
                self._hedge_event(pos, now, "rejected", leg.volume, pos.sl, pos.tp, reason=error)

    def _read_positions(
        self, deals: list[dict], positions_now: dict[int, dict], now: datetime
    ) -> None:
        """What MT5 did to the run's positions since the last read: each entry deal opens its own
        position, each exit deal closes part or all of its position (AC-37, AC-40), and an MT5
        position of the run with no record is adopted (AC-42). A position already gone from MT5
        at the last read whose closing deals still have not shown ends with no trade, as
        netting's legs do (`_deal_in`): none is coming, and no deal gives its exit."""
        gone = [p for p in self._hedged.values() if self._leg(p).volume <= 0]
        for d in deals:
            self._seen.add(d["ticket"])
            d = {**d, "price": round(d["price"], self.instrument.digits)}
            if d["entry"] == "in":
                self._position_in(d, positions_now, now)
            else:
                self._position_out(d)
        for ticket, p in positions_now.items():
            pid = self._ticket_ids.get(ticket)
            if pid is None:
                pos = self._adopt_ticket(p, now)
            else:
                pos = self._hedged.get(pid)
            if pos is None:  # closed by a deal read after the positions
                continue
            leg = pos.legs[ticket]
            leg.volume, leg.sl, leg.tp = p["volume"], _level(p["sl"]), _level(p["tp"])
            leg.profit, leg.swap = p["profit"], p["swap"]
        for pos in list(self._hedged.values()):
            for leg in pos.legs.values():
                if leg.ticket not in positions_now:
                    leg.volume = 0.0
            self._position_flat(pos)
        for pos in gone:
            if self._hedged.get(pos.id) is pos and self._leg(pos).volume <= 0:
                del self._hedged[pos.id]
                self._stops_refused.pop(self._leg(pos).ticket, None)

    def _identity(self, ticket: int, order: OrderInfo) -> tuple[int, str | None]:
        """A position's ID and tag: those a resume's folder holds for its MT5 position, else its
        entry order's (D-3); an adopted order has no tag (AC-41, AC-42)."""
        return self._known.get(ticket) or (order.id, order.tag)

    def _first_stops(self, pid: int, order: OrderInfo) -> tuple[float | None, float | None]:
        """The initial stops of position `pid`: those of its stored entry fill, else `order`'s."""
        for e in self._stored_fills:
            if e.position_id == pid:
                return e.sl, e.tp
        return order.sl, order.tp

    def _open_position(
        self, ticket: int, order: OrderInfo, time: datetime, price: float, volume: float
    ) -> _Net:
        pid, tag = self._identity(ticket, order)
        first_sl, first_tp = self._first_stops(pid, order)
        pos = _Net(_direction(order.side), time, first_sl, first_tp, id=pid, tag=tag)
        pos.sl, pos.tp = order.sl, order.tp
        pos.legs[ticket] = _Leg(ticket, time, price, volume, volume, order.sl, order.tp)
        pos.entries.append((price, volume))
        self._hedged[pid] = pos
        self._ticket_ids[ticket] = pid
        self._record(order, time, "filled", fill_price=price, position_id=pid)
        return pos

    def _position_in(self, d: dict, positions_now: dict[int, dict], now: datetime) -> None:
        if d["position"] in self._ticket_ids:  # read again: a resume reads back from its entry
            return
        order = self._awaiting.pop(d["order"], None)
        if order is not None:
            self._tickets.pop(order.id, None)
            self._orders.pop(order.id, None)
            self._owed.pop(order.id, None)
        else:
            p = positions_now.get(d["position"], {})
            sl, tp = _level(p.get("sl", 0.0)), _level(p.get("tp", 0.0))
            order = self._adopt(OrderInfo(0, now, "market", d["side"], d["volume"], sl=sl, tp=tp))
        pos = self._open_position(d["position"], order, d["time_utc"], d["price"], d["volume"])
        self._add_charges(pos, d)
        if order.oco is not None:
            self._cancel_group(order, d["time_utc"])

    def _adopt_ticket(self, p: dict, now: datetime) -> _Net:
        """An MT5 position of the run whose entry deal was not read (AC-41, AC-42)."""
        sl, tp = _level(p["sl"]), _level(p["tp"])
        order = self._adopt(OrderInfo(0, now, "market", p["side"], p["volume"], sl=sl, tp=tp))
        price = round(p["price_open"], self.instrument.digits)
        return self._open_position(p["ticket"], order, p["time_utc"] or now, price, p["volume"])

    def _position_out(self, d: dict) -> None:
        """An exit deal of a position's MT5 position: its close, its stop loss or take profit,
        or a close by hand (AC-40)."""
        pid = self._ticket_ids.get(d["position"])
        pos = self._hedged.get(pid) if pid is not None else None
        if pos is None:  # a position the run has no record of
            return
        leg = pos.legs[d["position"]]
        leg.exited = round(leg.exited + d["volume"], _VOLUME_DIGITS)
        pos.exits.append((d["price"], d["volume"]))
        pos.exit_time = d["time_utc"]
        self._add_charges(pos, d)
        closing = self._closing.pop(d["order"], None)
        reason: ExitReason
        stop = d["reason"] in _STOP_REASONS
        tried = closing is None and leg.ticket in self._end_tried and not stop
        if d["order"] in self._end_closes or tried:
            reason = "end_of_run"
            self._hedge_event(pos, d["time_utc"], "filled", d["volume"], leg.sl, leg.tp,
                              fill_price=d["price"], reason=reason)  # fmt: skip
        elif closing is not None:
            reason = "signal"
            self._record(closing.order, d["time_utc"], "filled", fill_price=d["price"])
        else:
            reason = _STOP_REASONS.get(d["reason"], "signal")
            why = reason if d["reason"] in _STOP_REASONS else "external"
            self._hedge_event(pos, d["time_utc"], "filled", d["volume"], leg.sl, leg.tp,
                              fill_price=d["price"], reason=why)  # fmt: skip
        pos.exit_reason = reason
        self._position_flat(pos)

    def _position_flat(self, pos: _Net) -> None:
        """Record the position's trade once its MT5 position's deals close it (AC-40)."""
        if any(leg.exited < leg.entered - _EPS for leg in pos.legs.values()):
            return
        self.trades.append(self._trade(pos, pos.id))
        del self._hedged[pos.id]
        for ticket in pos.legs:
            self._stops_refused.pop(ticket, None)

    def rename(self, ids: Mapping[int, tuple[int, str | None]]) -> None:
        """Give the positions opened by the orders `ids` names, by their IDs here, the ID and
        tag of the stored order each is (a resume's `_Rejoin`): a stored pending order MT5
        filled while the run was down opens the position of that order (D-3). A stored pending
        order still on MT5 becomes that order here, so its later fill opens that position."""
        for old, (new, tag) in ids.items():
            order = self._orders.pop(old, None)
            if order is not None:
                order = replace(order, id=new, tag=tag)
                self._orders[new] = order
                ticket = self._tickets.pop(old)
                self._tickets[new] = ticket
                self._awaiting[ticket] = order
                if old in self._owed:
                    self._owed[new] = self._owed.pop(old)
            pos = self._hedged.pop(old, None)
            if pos is not None:
                pos.id, pos.tag = new, tag
                self._hedged[new] = pos
            for ticket, pid in list(self._ticket_ids.items()):
                if pid == old:
                    self._ticket_ids[ticket] = new
        self.trades = [
            replace(t, position_id=ids[t.position_id][0], tag=ids[t.position_id][1])
            if t.position_id in ids
            else t
            for t in self.trades
        ]

    def _open_positions(self) -> list[_Net]:
        """The `hedging` positions MT5 holds open, oldest first."""
        held = [p for p in self._hedged.values() if self._leg(p).volume > 0]
        return sorted(held, key=lambda p: (p.opened, p.id))

    @staticmethod
    def _leg(pos: _Net) -> _Leg:
        return next(iter(pos.legs.values()))

    def _info(self, pos: _Net) -> PositionInfo:
        side = "long" if pos.direction == 1 else "short"
        leg = self._leg(pos)
        return PositionInfo(
            side, leg.volume, _vwap(pos.entries), pos.opened, pos.sl, pos.tp, pos.id, pos.tag
        )

    def _named(self, what: str, position: int | None) -> _Net:
        """The open `hedging` position `position` names, else ValueError."""
        if position is None:
            raise ValueError(f"{what}: position is needed with account.mode hedging")
        found = None if isinstance(position, bool) else self._hedged.get(position)
        if found is None or self._leg(found).volume <= 0:
            raise ValueError(f"{what}: position {position!r} is not an open position")
        return found

    def _end_legs(self) -> list[tuple[Side, _Leg]]:
        """The MT5 positions a stop closes or keeps, each with its side, oldest first."""
        if self._hedging:
            return [
                ("buy" if p.direction == 1 else "sell", self._leg(p))
                for p in self._open_positions()
            ]
        net = self._net
        if net is None:
            return []
        side: Side = "buy" if net.direction == 1 else "sell"
        return [(side, leg) for leg in self._open_legs()]

    def _hedge_event(
        self,
        pos: _Net,
        time: datetime,
        event: EventName,
        volume: float,
        sl: float | None,
        tp: float | None,
        *,
        fill_price: float | None = None,
        reason: str | None = None,
    ) -> None:
        self.events.append(
            OrderEvent(None, time, event, "position", _closing_side(pos.direction), volume, None,
                       sl, tp, None, None, fill_price, reason, pos.id, pos.tag)
        )  # fmt: skip

    def _reject(self, order: OrderInfo, reason: str) -> bool:
        self._orders.pop(order.id, None)
        self._record(order, order.time, "rejected", reason=reason)
        return False

    def _drop(self, command: tuple, reason: str) -> None:
        """A command not sent, or not answered, because the terminal raised. A change or cancel
        of an order no longer pending on MT5, filled at a read since the step, records nothing,
        as `_send` sends nothing for it."""
        kind = command[0]
        if kind == "send":
            order = self._orders.get(command[1])
            if order is not None:
                self._reject(order, reason)
        elif kind in ("modify", "cancel") and command[1] not in self._tickets:
            return
        elif kind == "modify":
            _, oid, old, new, time = command
            if oid in self._orders:
                self._orders[oid] = self._held(oid, old)
            self._record(new, time, "rejected", reason=reason)
        elif kind == "cancel":
            _, oid, order, time, _why = command
            self._orders[oid] = self._held(oid, order)  # still pending on MT5
            self._record(order, time, "rejected", reason=reason)
        elif kind == "position_stops":
            _, time, pid, sl, tp = command
            self._unwant(pid)
            pos = self._hedged.get(pid)
            if pos is not None and self._leg(pos).volume > 0:
                volume = self._leg(pos).volume
                self._hedge_event(pos, time, "rejected", volume, sl, tp, reason=reason)
        else:
            _, time, sl, tp = command
            self._sl, self._tp = self._held_stops
            pos = self.position
            if pos is not None:
                self._position_event(time, "rejected", pos.volume, sl, tp, reason=reason)

    def _read(self, now: datetime, *, reconcile: bool = True) -> None:
        """Record what MT5 did for the run since the last read (AC-20, spec 6.4, 6.10), then,
        unless `reconcile` is false, as while the step's commands are being sent, reconcile the
        run with MT5; keep in `read_error` why the read failed, if it did."""
        try:
            orders_now = self._read_once(now)
        except Exception as e:
            self.read_error = str(e)
            raise
        self.read_error = None
        self._end_closed.clear()  # what is still open now is tried again
        if reconcile:
            self._reconcile(orders_now, now)

    def _reconcile(self, orders_now: dict[int, dict], now: datetime) -> None:
        """Make what the run holds agree with what MT5 holds, which a write that failed, or a
        change by hand, leaves apart: a pending order takes MT5's price, stops and expiry; then,
        until `close_out` begins, the cancels of one-cancels-other groups MT5 has not made are
        sent again (AC-19), each leg with other stops than the run's gets them (AC-16, AC-17),
        and each fill against the position MT5 still has open is closed again (AC-19, AC-26).
        A write that fails is tried again at the next read."""
        self._settle_orders(orders_now, now)
        if self._ending:
            return
        self._cancel_owed(orders_now, now)
        if self._hedging:  # no net position, so no stray (B1-independent-positions AC-43)
            self._restop_positions(now)
            return
        self._restop(now)
        self._close_strays()

    def _settle_orders(self, orders_now: dict[int, dict], now: datetime) -> None:
        for oid, order in list(self._orders.items()):
            ticket = self._tickets.get(oid)
            o = orders_now.get(ticket) if ticket is not None else None
            if o is None:
                continue
            held = replace(order, price=o["price"], sl=_level(o["sl"]), tp=_level(o["tp"]),
                           expires=o["expires_utc"])  # fmt: skip
            self._awaiting[o["ticket"]] = held
            if (
                not self._same(order.price, held.price)
                or not self._same(order.sl, held.sl)
                or not self._same(order.tp, held.tp)
                or order.expires != held.expires
            ):
                self._orders[oid] = held
                self._record(held, now, "changed", reason="external")

    def _cancel_owed(self, orders_now: dict[int, dict], now: datetime) -> None:
        for oid, reason in list(self._owed.items()):
            ticket, order = self._tickets.get(oid), self._orders.get(oid)
            if ticket is None or order is None or ticket not in orders_now:
                # filled or gone, as the read records, or the strategy cancels it itself
                del self._owed[oid]
                continue
            _, error = self._write(
                partial(self.terminal.cancel, ticket), ("cancel", ticket), order_id=oid
            )
            if error is None:
                del self._orders[oid]
                self._forget(oid)
                self._record(order, now, "cancelled", reason=reason)

    def _read_once(self, now: datetime) -> dict[int, dict]:
        orders_now = {o["ticket"]: o for o in self.terminal.orders(self.magic)}
        orders_now = {t: o for t, o in orders_now.items() if o["magic"] == self.magic}
        positions_now = {
            p["ticket"]: p for p in self.terminal.positions() if p["magic"] == self.magic
        }
        assert self.deals_from is not None
        deals = self.terminal.deals(self.magic, self.deals_from, now + _AHEAD)
        deals = sorted(
            (d for d in deals if d["ticket"] not in self._seen),
            key=lambda d: (d["time_utc"], d["ticket"]),
        )
        if self._hedging:
            self._read_positions(deals, positions_now, now)
            self._resolve_orders(orders_now, now)
            opened = [p.opened for p in self._hedged.values()]
            self.deals_from = min(opened, default=now) - _LOOKBACK
            return orders_now
        self._fresh = set()
        for d in deals:
            self._seen.add(d["ticket"])
            # MT5 sends a price as a double that can miss the symbol's digits (1.0737700000000001)
            d = {**d, "price": round(d["price"], self.instrument.digits)}
            if d["entry"] == "in":
                self._deal_in(d, positions_now, now)
            else:
                self._deal_out(d)
        for ticket, p in positions_now.items():
            if ticket in self._strays:
                continue
            leg = self._net.legs.get(ticket) if self._net is not None else None
            if leg is None:
                leg = self._adopt_position(p, now)
                if leg is None:
                    continue
            leg.volume, leg.sl, leg.tp = p["volume"], _level(p["sl"]), _level(p["tp"])
            leg.profit, leg.swap = p["profit"], p["swap"]
        if self._net is not None:
            for leg in self._net.legs.values():
                if leg.ticket not in positions_now:
                    leg.volume = 0.0
        self._open_strays = self._strays & positions_now.keys()
        self._stray_positions = {t: positions_now[t] for t in self._open_strays}
        self._flat()
        self._resolve_orders(orders_now, now)
        self.deals_from = (self._net.opened if self._net is not None else now) - _LOOKBACK
        return orders_now

    def _deal_in(self, d: dict, positions_now: dict[int, dict], now: datetime) -> None:
        if d["position"] in self._strays:  # a stray a resume knows of, read from its entry
            self._stray_deals[d["ticket"]] = d["profit"] + d["commission"] + d["swap"]
            return
        order = self._awaiting.pop(d["order"], None)
        if order is not None:
            self._tickets.pop(order.id, None)
            self._orders.pop(order.id, None)
            self._owed.pop(order.id, None)
        direction = _direction(d["side"])
        if self._net is not None and self.position is None and not self._fresh:
            self._net = None  # its legs are gone and their closes never showed: none is coming
        net = self._net
        if net is not None and net.direction != direction:
            self._stray(d)
            if order is not None:
                self._record(order, d["time_utc"], "rejected", reason="opposite_position")
            return
        if order is None:
            p = positions_now.get(d["position"], {})
            sl, tp = _level(p.get("sl", 0.0)), _level(p.get("tp", 0.0))
            order = self._adopt(OrderInfo(0, now, "market", d["side"], d["volume"], sl=sl, tp=tp))
        if net is None:
            first_sl, first_tp = self._entry_stops(d["time_utc"], d["side"], order)
            net = self._net = _Net(direction, d["time_utc"], first_sl, first_tp)
            net.id, net.tag = self._entry_identity(d["time_utc"], d["side"], order)
            self._sl, self._tp = self._held_stops = order.sl, order.tp
        else:
            sl = self._sl if order.sl is None else order.sl
            tp = self._tp if order.tp is None else order.tp
            # the run's stops: the next reconcile sets them on every leg, and they are held once
            # every leg holds them (`_restop`)
            self._sl, self._tp = sl, tp
        leg = _Leg(d["position"], d["time_utc"], d["price"], d["volume"], d["volume"],
                   self._sl, self._tp)  # fmt: skip
        net.legs[leg.ticket] = leg
        net.entries.append((d["price"], d["volume"]))
        self._add_charges(net, d)
        self._fresh.add(leg.ticket)
        self._record(order, d["time_utc"], "filled", fill_price=d["price"])
        if order.oco is not None:
            self._cancel_group(order, d["time_utc"])

    def _deal_out(self, d: dict) -> None:
        ticket = d["position"]
        if ticket in self._strays:
            self._stray_deals[d["ticket"]] = d["profit"] + d["commission"] + d["swap"]
            return
        net = self._net
        leg = net.legs.get(ticket) if net is not None else None
        if net is None or leg is None:  # a position the run has no record of
            return
        leg.exited = round(leg.exited + d["volume"], _VOLUME_DIGITS)
        net.exits.append((d["price"], d["volume"]))
        net.exit_time = d["time_utc"]
        self._add_charges(net, d)
        closing = self._closing.pop(d["order"], None)
        reason: ExitReason
        # A stop's close whose answer never came (a bridge timeout) is still the stop's.
        tried = closing is None and ticket in self._end_tried and d["reason"] not in _STOP_REASONS
        if d["order"] in self._end_closes or tried:
            reason = "end_of_run"
            self._exit_event(d, net, leg, reason)
        elif closing is not None:
            reason = "signal"
            closing.tickets.discard(d["order"])
            closing.fills.append((d["price"], d["volume"]))
            if not closing.tickets:
                price = round(_vwap(closing.fills), self.instrument.digits)
                self._record(closing.order, d["time_utc"], "filled", fill_price=price)
        else:
            reason = _STOP_REASONS.get(d["reason"], "signal")
            self._exit_event(d, net, leg, reason if d["reason"] in _STOP_REASONS else "external")
        net.exit_reason = reason
        self._flat()

    def _exit_event(self, d: dict, net: _Net, leg: _Leg, reason: str) -> None:
        """A close MT5 made of `leg`, with the stops MT5 held on it."""
        side = _closing_side(net.direction)
        self.events.append(
            OrderEvent(None, d["time_utc"], "filled", "position", side, d["volume"],
                       None, leg.sl, leg.tp, None, None, d["price"], reason, None, net.tag)
        )  # fmt: skip

    @staticmethod
    def _add_charges(net: _Net, d: dict) -> None:
        net.commission += d["commission"]
        net.swap += d["swap"]
        net.profit += d["profit"]

    def _stray(self, d: dict) -> None:
        """An MT5 fill against the net position: a backtest rejects it, so `sync` closes it at
        once; its P&L counts in the run's balance."""
        self._strays.add(d["position"])
        self._stray_deals[d["ticket"]] = d["profit"] + d["commission"] + d["swap"]

    def _adopt(self, order: OrderInfo) -> OrderInfo:
        """An order of the run it has no record of, as `placed` with reason `adopted`."""
        order = replace(order, id=self._new_id())
        self._record(order, order.time, "placed", reason="adopted")
        return order

    def _adopt_position(self, p: dict, now: datetime) -> _Leg | None:
        direction = _direction(p["side"])
        net = self._net
        if net is not None and net.direction != direction:
            self._strays.add(p["ticket"])  # closed by `sync` as a fill against the position
            return None
        sl, tp = _level(p["sl"]), _level(p["tp"])
        order = self._adopt(OrderInfo(0, now, "market", p["side"], p["volume"], sl=sl, tp=tp))
        time = p["time_utc"] or now
        if net is None:
            first_sl, first_tp = self._entry_stops(time, p["side"], order)
            net = self._net = _Net(direction, time, first_sl, first_tp)
            net.id, net.tag = self._entry_identity(time, p["side"], order)
            self._sl, self._tp = self._held_stops = sl, tp
        price = round(p["price_open"], self.instrument.digits)
        leg = _Leg(p["ticket"], time, price, p["volume"], p["volume"], sl, tp)
        net.legs[leg.ticket] = leg
        net.entries.append((leg.price, leg.volume))
        self._fresh.add(leg.ticket)
        self._record(order, time, "filled", fill_price=leg.price)
        return leg

    def _restop(self, now: datetime) -> None:
        """Set the run's stops on each open leg MT5 holds others on: a new leg, all of them when
        a fill changed the stops (AC-17), one whose earlier change MT5 refused or did not answer
        (AC-16), or one changed by hand. MT5's refusal is recorded once for those stops. When a
        fill changed the run's stops and MT5 fails to set them on a leg, the run keeps the stops
        every leg held, records the refusal once, and puts those back on the legs that took the
        new ones."""
        sl, tp = self._sl, self._tp
        held = self._held_stops
        changed = not (self._same(sl, held[0]) and self._same(tp, held[1]))
        legs = self._open_legs()
        for leg in legs:
            if self._same_stops(leg, sl, tp):
                self._stops_refused.pop(leg.ticket, None)
                continue
            _, error = self._write(partial(self.terminal.stops, leg.ticket, sl, tp))
            if error is None:
                leg.sl, leg.tp = sl, tp
                self._stops_refused.pop(leg.ticket, None)
            elif changed:
                volume = round(sum(x.volume for x in legs), _VOLUME_DIGITS)
                self._sl, self._tp = held
                self._position_event(now, "rejected", volume, sl, tp, reason=error)
                self._restop(now)
                return
            elif self._stops_refused.get(leg.ticket) != (sl, tp):
                self._stops_refused[leg.ticket] = (sl, tp)
                self._position_event(now, "rejected", leg.volume, sl, tp, reason=error)
        if legs and all(self._same_stops(leg, sl, tp) for leg in legs):
            self._held_stops = (sl, tp)

    def _flat(self) -> None:
        """Record the trade once every leg's deals close it (AC-20)."""
        net = self._net
        if net is None or not net.legs:
            return
        if any(leg.exited < leg.entered - _EPS for leg in net.legs.values()):
            return
        self.trades.append(self._trade(net, None))
        self._net = None
        self._sl = self._tp = None
        self._held_stops = (None, None)
        self._stops_refused.clear()

    def _trade(self, net: _Net, position_id: int | None) -> Trade:
        """The trade of a closed position from MT5's deals (AC-20)."""
        d, avg = net.direction, _vwap(net.entries)
        total = round(sum(v for _, v in net.entries), _VOLUME_DIGITS)
        point = self.instrument.point
        points = round(sum((x - avg) * d / point * (v / total) for x, v in net.exits), 1)
        fees, swaps = round(net.commission, 2) + 0.0, round(net.swap, 2) + 0.0
        usd = round(net.profit + fees + swaps, 2) + 0.0
        assert net.exit_time is not None
        return Trade(
            d, net.opened, avg, net.exit_time, _vwap(net.exits), total, points + 0.0, usd,
            net.exit_reason, net.initial_sl, net.initial_tp, False, fees, swaps, position_id,
            net.tag,
        )  # fmt: skip

    def _resolve_orders(self, orders_now: dict[int, dict], now: datetime) -> None:
        """Pending orders gone from MT5 with no fill expired or were cancelled by hand (spec
        6.4); MT5 orders of the run it has no record of are adopted (spec 6.10)."""
        for ticket, order in list(self._awaiting.items()):
            if order.type == "market" or ticket in orders_now:
                continue
            del self._awaiting[ticket]
            self._tickets.pop(order.id, None)
            self._orders.pop(order.id, None)
            owed = self._owed.pop(order.id, None)  # its cancel was made, though not answered
            if order.expires is not None and order.expires <= now:
                self._record(order, order.expires, "expired")
            else:
                self._record(order, now, "cancelled", reason=owed or "external")
        for ticket, o in orders_now.items():
            if ticket in self._awaiting or ticket in self._cancelled:
                continue
            adopted = self._adopt(
                OrderInfo(0, now, o["type"], o["side"], o["volume"], o["price"],
                          _level(o["sl"]), _level(o["tp"]), o["expires_utc"])
            )  # fmt: skip
            self._orders[adopted.id] = adopted
            self._tickets[adopted.id] = ticket
            self._awaiting[ticket] = adopted

    def _cancel_group(self, order: OrderInfo, time: datetime) -> None:
        """Cancel the rest of a filled order's one-cancels-other group (AC-19): an order not sent
        at once, one on MT5 by the reconcile of this read, and again at each read until MT5
        cancels it, fills it or it is gone."""
        for other in [o for o in self._orders.values() if o.oco == order.oco]:
            if other.id in self._tickets:
                self._owed[other.id] = "oco"
                continue
            del self._orders[other.id]
            self._record(other, time, "cancelled", reason="oco")

    # Helpers.

    @property
    def _hedging(self) -> bool:
        return self._settings.mode == "hedging"

    def _see(self, t: datetime) -> None:
        if self._seen_until is None or t > self._seen_until:
            self._seen_until = t

    def _entry_stops(
        self, time: datetime, side: str, order: OrderInfo
    ) -> tuple[float | None, float | None]:
        """The initial stops of a position opened at `time`: those of its stored entry fill when
        a resumed run adopts it, else `order`'s."""
        for e in self._stored_fills:
            if e.time == time and e.side == side:
                return e.sl, e.tp
        return order.sl, order.tp

    def _entry_identity(
        self, time: datetime, side: str, order: OrderInfo
    ) -> tuple[int, str | None]:
        """The position's ID and tag: those of its stored entry fill when a resumed run adopts
        it, else `order`'s (B1-independent-positions AC-5, AC-6)."""
        for e in self._stored_fills:
            if e.time == time and e.side == side and e.order_id is not None:
                return e.order_id, e.tag
        return order.id, order.tag

    def _same(self, a: float | None, b: float | None) -> bool:
        """Two prices or stops MT5 holds as one: both none, or within half a point."""
        if a is None or b is None:
            return a is None and b is None
        return abs(a - b) < self.instrument.point / 2

    def _same_stops(self, leg: _Leg, sl: float | None, tp: float | None) -> bool:
        return self._same(leg.sl, sl) and self._same(leg.tp, tp)

    def _open_legs(self) -> list[_Leg]:
        if self._net is None:
            return []
        legs = [leg for leg in self._net.legs.values() if leg.volume > 0]
        return sorted(legs, key=lambda leg: (leg.time, leg.ticket))

    def _forget(self, order_id: int) -> None:
        """The order's MT5 order is cancelled."""
        self._owed.pop(order_id, None)
        ticket = self._tickets.pop(order_id, None)
        if ticket is not None:
            self._awaiting.pop(ticket, None)
            self._cancelled.add(ticket)

    def _held(self, order_id: int, other: OrderInfo) -> OrderInfo:
        """The sent order as MT5 holds it, else `other`."""
        ticket = self._tickets.get(order_id)
        return self._awaiting.get(ticket, other) if ticket is not None else other

    def _pending_order(self, order_id: int) -> OrderInfo:
        order = self._orders.get(order_id)
        if order is None:
            raise ValueError(f"order {order_id} is not a pending order of the run")
        return order

    def _expected_closing_side(self) -> Side:
        if self._net is not None and self.position is not None:
            return _closing_side(self._net.direction)
        for o in reversed(self._orders.values()):
            if o.type == "market":
                return _closing_side(_direction(o.side))
        return "sell"

    def _new_id(self) -> int:
        oid = self._next_id
        self._next_id += 1
        return oid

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
        """`position_id` is the position a `hedging` entry fill opened; a `hedging` close
        order's events carry the position it names (B1-independent-positions AC-24)."""
        o = order
        if position_id is None:
            position_id = self._targets.get(o.id)
        self.events.append(
            OrderEvent(o.id, time, event, o.type, o.side, o.volume, o.price, o.sl, o.tp,
                       o.expires, o.oco, fill_price, reason, position_id, o.tag)
        )  # fmt: skip

    def _position_event(
        self,
        time: datetime,
        event: EventName,
        volume: float,
        sl: float | None,
        tp: float | None,
        *,
        reason: str | None = None,
    ) -> None:
        side = _closing_side(self._net.direction) if self._net is not None else "sell"
        self.events.append(
            OrderEvent(None, time, event, "position", side, volume, None, sl, tp, None, None,
                       None, reason, None, self._net.tag if self._net is not None else None)
        )  # fmt: skip
