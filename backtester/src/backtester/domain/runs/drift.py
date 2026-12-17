"""The trade-by-trade comparison of a live or signal run with its replay (B3-drift-check AC-23–
AC-28, D-3).

A trade's entry order is the `filled` order event at its entry time with its side and an entry
type (`market`, `limit`, `stop`); the time that order was placed is the trade's step. Trades pair
by direction and the step, side and type of their entry orders, earliest entry first (AC-23). An
unpaired trade is `missed` (the replay's) or `extra` (the run's), with a reason read from the
other side's orders at its step (AC-24).

A trade is open when the run still holds it at the cut-off or the replay closed it at its end of
run (AC-26): its row shows no exit, and it is in no P&L sum or exit slippage average, nor is the
trade paired with it. USD sums are counted in cents, so the parts of the net difference add up
to it exactly (AC-28).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

Result = Literal["paired", "missed", "extra"]
Reason = Literal["rejected", "not_filled", "run_down", "no_order"]
REASONS: tuple[Reason, ...] = ("rejected", "not_filled", "run_down", "no_order")
ENTRY_TYPES = ("market", "limit", "stop")
OPEN = "open"  # the exit reason a row shows for an open trade (AC-26)
_VOLUME_DIGITS = 8


@dataclass(frozen=True)
class DriftSide:
    """One side of the comparison: rows of `trades.parquet` and `orders.parquet`, as dicts keyed
    by column name in file order. Trades of runs stored before costs have no `commission` or
    `swap` (read as 0)."""

    trades: Sequence[Mapping[str, Any]]
    orders: Sequence[Mapping[str, Any]]


@dataclass(frozen=True)
class DriftLeg:
    """One side's trade in a row. `trade` is its row number in `trades.parquet`, None for the
    position a run still holds at the cut-off; an open trade has `exit_reason` `open` and no exit
    time, exit price or net P&L (AC-26)."""

    trade: int | None
    entry_time: datetime
    entry_price: float
    exit_time: datetime | None
    exit_price: float | None
    exit_reason: str
    volume: float
    net_usd: float | None


@dataclass(frozen=True)
class DriftRow:
    """A pair, a missed or an extra trade (AC-29). Slippage is in points and positive when the run
    was worse; `extra_costs_usd` and `net_difference_usd` are the run's minus the replay's
    (AC-25). Values the row has no side for, or an open trade has no exit for, are None."""

    result: Result
    reason: Reason | None
    direction: Literal["long", "short"]
    step_utc: datetime | None
    run: DriftLeg | None
    replay: DriftLeg | None
    entry_slippage_points: float | None = None
    exit_slippage_points: float | None = None
    extra_costs_usd: float | None = None
    net_difference_usd: float | None = None


@dataclass(frozen=True)
class DriftSummary:
    """The numbers of AC-27. `net_difference_usd` is `paired_usd + missed_usd + extra_usd`
    exactly (AC-28); the slippage averages are None with no pair to average."""

    cutoff_utc: datetime
    run_trades: int
    replay_trades: int
    paired: int
    missed: int
    extra: int
    missed_reasons: dict[str, int]
    extra_reasons: dict[str, int]
    run_net_usd: float
    replay_net_usd: float
    net_difference_usd: float
    paired_usd: float
    missed_usd: float
    extra_usd: float
    entry_slippage_points: float | None
    exit_slippage_points: float | None
    extra_costs_usd: float


@dataclass(frozen=True)
class Drift:
    summary: DriftSummary
    rows: list[DriftRow]  # newest entry first: the run's entry, else the replay's


@dataclass(frozen=True)
class _Trade:
    trade: int | None
    direction: int
    entry_time: datetime
    entry_price: float
    exit_time: datetime | None
    exit_price: float | None
    exit_reason: str
    volume: float
    cents: int | None  # net P&L; None while open
    cost_cents: int  # commission plus swap paid, positive when paid
    key: tuple[datetime, str, str] | None  # the entry order's step, side and type

    @property
    def is_open(self) -> bool:
        return self.cents is None

    def leg(self) -> DriftLeg:
        return DriftLeg(
            self.trade,
            self.entry_time,
            self.entry_price,
            None if self.is_open else self.exit_time,
            None if self.is_open else self.exit_price,
            OPEN if self.is_open else self.exit_reason,
            self.volume,
            None if self.cents is None else _usd(self.cents),
        )


@dataclass(frozen=True)
class _Orders:
    """A side's orders by their step, side and type, each with its state at the cut-off."""

    states: dict[tuple[datetime, str, str], list[str]]
    entries: dict[tuple[datetime, str], list[tuple[int, str]]]  # fills: (order_id, type)
    steps: dict[int, datetime]


def compare(
    run: DriftSide,
    replay: DriftSide,
    *,
    cutoff: datetime,
    untraded: list[tuple[datetime, datetime]],
    point: float,
) -> Drift:
    """Pair the run's trades with the replay's up to `cutoff`, the replay's cut-off, and split the
    net difference (AC-23–AC-28). `untraded` is the run record's `live.untraded`: the spans of
    steps the run caught up with no order, which give `run_down` (AC-24)."""
    run_orders = _orders(run.orders, cutoff)
    replay_orders = _orders(replay.orders, cutoff)
    ours = _trades(run, run_orders, cutoff, replay=False)
    theirs = _trades(replay, replay_orders, cutoff, replay=True)

    waiting: dict[tuple, list[_Trade]] = defaultdict(list)
    for t in sorted(theirs, key=_entry_order):
        if t.key is not None:
            waiting[(t.direction, *t.key)].append(t)
    for group in waiting.values():
        group.reverse()  # pop() takes the earliest
    pairs: list[tuple[_Trade, _Trade]] = []
    extra: list[_Trade] = []
    paired_replay: set[int] = set()
    for t in sorted(ours, key=_entry_order):
        group = waiting.get((t.direction, *t.key)) if t.key is not None else None
        if group:
            match = group.pop()
            pairs.append((t, match))
            paired_replay.add(id(match))
        else:
            extra.append(t)
    missed = [t for t in theirs if id(t) not in paired_replay]

    rows: list[DriftRow] = []
    paired_cents = run_cents = replay_cents = cost_cents = 0
    entry_slips: list[float] = []
    exit_slips: list[float] = []
    for a, b in pairs:
        closed = not (a.is_open or b.is_open)
        entry_slip = _points((a.entry_price - b.entry_price) * a.direction, point)
        entry_slips.append(entry_slip)
        exit_slip = diff = extra_cost = None
        if closed:
            assert a.cents is not None and b.cents is not None
            assert a.exit_price is not None and b.exit_price is not None
            exit_slip = _points((b.exit_price - a.exit_price) * a.direction, point)
            exit_slips.append(exit_slip)
            paired_cents += a.cents - b.cents
            run_cents += a.cents
            replay_cents += b.cents
            cost_cents += a.cost_cents - b.cost_cents
            diff = _usd(a.cents - b.cents)
            extra_cost = _usd(a.cost_cents - b.cost_cents)
        step = a.key[0] if a.key is not None else None
        rows.append(
            DriftRow(
                "paired",
                None,
                _direction(a.direction),
                step,
                a.leg(),
                b.leg(),
                entry_slippage_points=entry_slip,
                exit_slippage_points=exit_slip,
                extra_costs_usd=extra_cost,
                net_difference_usd=diff,
            )
        )
    missed_reasons = dict.fromkeys(REASONS, 0)
    missed_cents = 0
    for t in missed:
        reason = _reason(t, run_orders, untraded)
        missed_reasons[reason] += 1
        if t.cents is not None:
            missed_cents -= t.cents
            replay_cents += t.cents
        step = t.key[0] if t.key is not None else None
        rows.append(
            DriftRow(
                "missed",
                reason,
                _direction(t.direction),
                step,
                None,
                t.leg(),
                net_difference_usd=None if t.cents is None else _usd(-t.cents),
            )
        )
    extra_reasons = dict.fromkeys(REASONS, 0)
    extra_cents = 0
    for t in extra:
        reason = _reason(t, replay_orders, untraded)
        extra_reasons[reason] += 1
        if t.cents is not None:
            extra_cents += t.cents
            run_cents += t.cents
        step = t.key[0] if t.key is not None else None
        rows.append(
            DriftRow(
                "extra",
                reason,
                _direction(t.direction),
                step,
                t.leg(),
                None,
                net_difference_usd=None if t.cents is None else _usd(t.cents),
            )
        )
    rows.sort(key=_newest_key, reverse=True)
    summary = DriftSummary(
        cutoff_utc=cutoff,
        run_trades=len(ours),
        replay_trades=len(theirs),
        paired=len(pairs),
        missed=len(missed),
        extra=len(extra),
        missed_reasons=missed_reasons,
        extra_reasons=extra_reasons,
        run_net_usd=_usd(run_cents),
        replay_net_usd=_usd(replay_cents),
        net_difference_usd=_usd(run_cents - replay_cents),
        paired_usd=_usd(paired_cents),
        missed_usd=_usd(missed_cents),
        extra_usd=_usd(extra_cents),
        entry_slippage_points=_mean(entry_slips),
        exit_slippage_points=_mean(exit_slips),
        extra_costs_usd=_usd(cost_cents),
    )
    return Drift(summary, rows)


def _orders(events: Sequence[Mapping[str, Any]], cutoff: datetime) -> _Orders:
    """Each order's step (its `placed` time, else its first event's) and its state as of the
    cut-off: `filled`, `rejected`, or `not_filled` for cancelled, expired or still pending. A
    replay's `cancelled`/`end_of_run` row at its cut-off is such a pending order (AC-24)."""
    first: dict[int, tuple[str, str, datetime]] = {}
    placed: dict[int, datetime] = {}
    last: dict[int, str] = {}
    entries: dict[tuple[datetime, str], list[tuple[int, str]]] = defaultdict(list)
    for e in events:
        oid, kind = e["order_id"], e["type"]
        if oid is None or kind not in ENTRY_TYPES or e["time"] > cutoff:
            continue
        first.setdefault(oid, (e["side"], kind, e["time"]))
        if e["event"] == "placed":
            placed.setdefault(oid, e["time"])
        if e["event"] == "filled":
            entries[(e["time"], e["side"])].append((oid, kind))
        last[oid] = e["event"]
    states: dict[tuple[datetime, str, str], list[str]] = defaultdict(list)
    steps: dict[int, datetime] = {}
    for oid, (side, kind, at) in first.items():
        step = placed.get(oid, at)
        steps[oid] = step
        event = last[oid]
        state = event if event in ("filled", "rejected") else "not_filled"
        states[(step, side, kind)].append(state)
    return _Orders(states, entries, steps)


def _trades(side: DriftSide, orders: _Orders, cutoff: datetime, *, replay: bool) -> list[_Trade]:
    """The side's trades entered by the cut-off, each keyed by its entry order. A run's trade
    still held at the cut-off, and a replay's closed at its end of run, are open (AC-26); so is
    the position the run's fills leave at the cut-off with no trade row yet."""
    used: set[int] = set()
    out: list[_Trade] = []
    hedging = any(e.get("position_id") is not None for e in side.orders)
    for i, r in enumerate(side.trades):
        if r["entry_time"] > cutoff:
            continue
        direction = 1 if r["direction"] == "long" else -1
        held = r["exit_reason"] == "end_of_run" if replay else r["exit_time"] > cutoff
        cost = round(-((r.get("commission") or 0.0) + (r.get("swap") or 0.0)) * 100)
        out.append(
            _Trade(
                i,
                direction,
                r["entry_time"],
                r["entry_price"],
                r["exit_time"],
                r["exit_price"],
                r["exit_reason"],
                r["volume"],
                None if held else _cents(r["usd"]),
                cost,
                _entry_key(orders, r["entry_time"], _buy_or_sell(direction), used),
            )
        )
    if not replay:
        for oid, direction, at, price, volume in _held(side.orders, cutoff):
            if oid in used or (not hedging and any(t.is_open for t in out)):
                continue
            key = _entry_key(orders, at, _buy_or_sell(direction), used)
            out.append(_Trade(None, direction, at, price, None, None, OPEN, volume, None, 0, key))
    return out


def _entry_key(
    orders: _Orders, at: datetime, side: str, used: set[int]
) -> tuple[datetime, str, str] | None:
    """The step, side and type of the first entry fill at `at` with `side` no trade took yet."""
    for oid, kind in orders.entries.get((at, side), ()):
        if oid not in used:
            used.add(oid)
            return (orders.steps[oid], side, kind)
    return None


def _held(
    events: Sequence[Mapping[str, Any]], cutoff: datetime
) -> list[tuple[int | None, int, datetime, float, float]]:
    """The positions the run's fills up to the cut-off leave open: each one's first fill's order
    ID, direction, first fill time, average entry price and volume entered. Netting leaves at
    most one; in `hedging` mode, where fills carry a `position_id`, every position still open,
    by that ID, oldest first (B1-independent-positions AC-45). A `close` fill with no volume
    closes the whole position."""
    fills = [e for e in events if e["event"] == "filled" and e["time"] <= cutoff]
    fills.sort(key=lambda e: e["time"])  # stable: file order within a time
    if any(e.get("position_id") is not None for e in fills):
        return _held_hedging(fills)
    held = _held_netting(fills)
    return [] if held is None else [held]


def _held_hedging(
    fills: Sequence[Mapping[str, Any]],
) -> list[tuple[int | None, int, datetime, float, float]]:
    entered: dict[int, tuple[int | None, int, datetime, float]] = {}
    left: dict[int, float] = {}
    for e in fills:
        pid = e.get("position_id")
        if pid is None:
            continue
        if e["type"] in ENTRY_TYPES:
            price = e["fill_price"] if e["fill_price"] is not None else e["price"]
            sign = 1 if e["side"] == "buy" else -1
            entered[pid] = (e["order_id"], sign, e["time"], price)
            left[pid] = round(left.get(pid, 0.0) + e["volume"], _VOLUME_DIGITS)
        elif pid in left:
            left[pid] = (
                0.0 if e["volume"] is None else round(left[pid] - e["volume"], _VOLUME_DIGITS)
            )
    return [
        (*entered[pid][:3], entered[pid][3], volume)
        for pid, volume in sorted(left.items())
        if volume > 0
    ]


def _held_netting(
    fills: Sequence[Mapping[str, Any]],
) -> tuple[int | None, int, datetime, float, float] | None:
    net = 0.0
    opened: tuple[int | None, int, datetime] | None = None
    entered: list[tuple[float, float]] = []
    for e in fills:
        sign = 1 if e["side"] == "buy" else -1
        if e["volume"] is None:
            if e["type"] == "close":
                net, opened, entered = 0.0, None, []
            continue
        before = net
        net = round(net + sign * e["volume"], _VOLUME_DIGITS)
        price = e["fill_price"] if e["fill_price"] is not None else e["price"]
        if net == 0:
            opened, entered = None, []
        elif before == 0 or (before > 0) != (net > 0):
            opened, entered = (e["order_id"], sign, e["time"]), [(price, abs(net))]
        elif abs(net) > abs(before):
            entered.append((price, abs(net) - abs(before)))
    if opened is None or not entered:
        return None
    volume = round(sum(v for _, v in entered), _VOLUME_DIGITS)
    price = sum(p * v for p, v in entered) / volume
    return *opened, price, volume


def _reason(t: _Trade, other: _Orders, untraded: list[tuple[datetime, datetime]]) -> Reason:
    """Why the other side has no trade to pair with `t` (AC-24)."""
    if t.key is None:
        return "no_order"
    states = other.states.get(t.key, [])
    if "rejected" in states:
        return "rejected"
    if "not_filled" in states:
        return "not_filled"
    if not states and any(a <= t.key[0] <= b for a, b in untraded):
        return "run_down"
    return "no_order"


def _entry_order(t: _Trade) -> tuple:
    return (t.entry_time, t.trade if t.trade is not None else -1)


def _newest_key(row: DriftRow) -> tuple:
    leg = row.run or row.replay
    assert leg is not None
    return (leg.entry_time, row.result != "paired", leg.trade if leg.trade is not None else -1)


def _buy_or_sell(direction: int) -> str:
    return "buy" if direction == 1 else "sell"


def _direction(direction: int) -> Literal["long", "short"]:
    return "long" if direction == 1 else "short"


def _points(move: float, point: float) -> float:
    return round(move / point, 1) + 0.0  # no -0.0


def _cents(usd: float) -> int:
    return round(usd * 100)


def _usd(cents: int) -> float:
    return cents / 100 + 0.0


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) + 0.0 if values else None


def commission_per_lot(trades: Sequence[Mapping[str, Any]]) -> float:
    """The commission per lot a replay of a live run is offered (B3-drift-check AC-8): the
    commission of the run's closed trades as a positive USD amount over twice their volume in
    lots (each lot fills once in and once out), rounded to cents; 0 without a closed trade."""
    volume = sum(r["volume"] for r in trades)
    if not trades or volume <= 0:
        return 0.0
    paid = -sum(r.get("commission") or 0.0 for r in trades)
    return round(paid / (2 * volume), 2) + 0.0
