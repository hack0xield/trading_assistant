"""Run metrics and the equity curve from the run's trades (B1-walking-skeleton AC-37;
B1-run-store AC-1–AC-10)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime

from backtester.domain.execution.broker import OrderEvent, Trade

STARTING_BALANCE = 100_000.0


@dataclass(frozen=True)
class Metrics:
    trades: int
    wins: int
    losses: int
    win_rate: float | None
    net_points: float
    net_usd: float
    gross_profit_usd: float
    gross_loss_usd: float
    profit_factor: float | None
    expectancy_usd: float | None
    expectancy_points: float | None
    avg_r: float | None
    r_trades: int
    starting_balance: float
    final_balance: float
    max_drawdown_points: float
    max_drawdown_usd: float
    max_drawdown_pct: float
    max_consecutive_losses: int
    worst_day: dict | None
    commission_usd: float
    swap_usd: float

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class EquityPoint:
    time_utc: datetime
    balance: float
    drawdown_usd: float


def _max_drawdown(results: list[float], start: float) -> float:
    """The largest drop from the running peak of `start` plus the results so far, positive."""
    balance = peak = start
    worst = 0.0
    for r in results:
        balance += r
        peak = max(peak, balance)
        worst = max(worst, peak - balance)
    return worst


def equity_curve(
    trades: list[Trade], start_utc: datetime, starting_balance: float = STARTING_BALANCE
) -> list[EquityPoint]:
    """The starting balance at the period start, then the balance after each trade at its exit
    time, in the order given, with the drop from the running peak (AC-9)."""
    balance = peak = starting_balance
    points = [EquityPoint(start_utc, starting_balance, 0.0)]
    for t in trades:
        balance = round(balance + t.usd, 2)
        peak = max(peak, balance)
        points.append(EquityPoint(t.exit_time, balance, round(peak - balance, 2) + 0.0))
    return points


def _max_drawdown_pct(curve: list[EquityPoint]) -> float:
    peak = curve[0].balance
    worst = 0.0
    for p in curve:
        peak = max(peak, p.balance)
        if peak > 0:
            worst = max(worst, (peak - p.balance) / peak * 100)
    return worst


def trade_r(
    points: float, entry_price: float, initial_sl: float | None, point: float
) -> float | None:
    """A trade's points over its initial stop distance in points, unrounded; None without a stop
    or with a stop at the entry (B2-run-panels AC-3)."""
    if initial_sl is None or not abs(entry_price - initial_sl) > 0:
        return None
    return points / (abs(entry_price - initial_sl) / point)


def _avg_r(trades: list[Trade], point: float) -> tuple[float | None, int]:
    """Mean of points over the initial stop distance in points, for trades that have one."""
    rs = [
        r
        for t in trades
        if (r := trade_r(t.points, t.entry_price, t.initial_sl, point)) is not None
    ]
    return (round(sum(rs) / len(rs), 2) + 0.0 if rs else None), len(rs)


def _max_consecutive_losses(usd: list[float]) -> int:
    longest = run = 0
    for u in usd:
        run = run + 1 if u < 0 else 0
        longest = max(longest, run)
    return longest


def _worst_day(trades: list[Trade], server_day: Callable[[datetime], date]) -> dict | None:
    days: dict[date, float] = {}
    for t in trades:
        day = server_day(t.exit_time)
        days[day] = days.get(day, 0.0) + t.usd
    if not days:
        return None
    day = min(days, key=lambda d: (round(days[d], 2), d))
    return {"day": day.isoformat(), "usd": round(days[day], 2) + 0.0}


def metrics(
    trades: list[Trade],
    starting_balance: float,
    point: float,
    server_day: Callable[[datetime], date],
) -> Metrics:
    """Sums come from each trade's rounded points and USD and are rounded again (plan 1.4).

    A win is a trade with USD above 0, a loss one below 0 (AC-2).
    """
    points = [t.points for t in trades]
    usd = [t.usd for t in trades]
    wins = sum(1 for u in usd if u > 0)
    losses = sum(1 for u in usd if u < 0)
    n = len(trades)
    net_usd = round(sum(usd), 2) + 0.0
    net_points = round(sum(points), 1) + 0.0
    gross_profit = round(sum(u for u in usd if u > 0), 2) + 0.0
    gross_loss = round(-sum(u for u in usd if u < 0), 2) + 0.0
    avg_r, r_trades = _avg_r(trades, point)
    curve = equity_curve(trades, datetime.min, starting_balance)
    return Metrics(
        trades=n,
        wins=wins,
        losses=losses,
        win_rate=round(wins / n, 4) if n else None,
        net_points=net_points,
        net_usd=net_usd,
        gross_profit_usd=gross_profit,
        gross_loss_usd=gross_loss,
        profit_factor=round(gross_profit / gross_loss, 2) if gross_loss > 0 else None,
        expectancy_usd=round(net_usd / n, 2) + 0.0 if n else None,
        expectancy_points=round(net_points / n, 1) + 0.0 if n else None,
        avg_r=avg_r,
        r_trades=r_trades,
        starting_balance=starting_balance,
        final_balance=round(starting_balance + net_usd, 2),
        max_drawdown_points=round(_max_drawdown(points, 0.0), 1) + 0.0,
        max_drawdown_usd=round(_max_drawdown(usd, starting_balance), 2) + 0.0,
        max_drawdown_pct=round(_max_drawdown_pct(curve), 2) + 0.0,
        max_consecutive_losses=_max_consecutive_losses(usd),
        worst_day=_worst_day(trades, server_day),
        commission_usd=round(sum(t.commission for t in trades), 2) + 0.0,
        swap_usd=round(sum(t.swap for t in trades), 2) + 0.0,
    )


_MICRO = 1_000_000  # the risk sums are exact integers of millionths of a USD
_ENTRY_TYPES = ("market", "limit", "stop")


def _bar(t: datetime) -> int:
    """The M1 bar of a time: whole minutes since the epoch."""
    return int(t.timestamp()) // 60


def _segments(
    trade: Trade, events: list[OrderEvent], last_bar: int, size: float
) -> tuple[int, int, list[tuple[int, int, int]]]:
    """A hedging position's first and last counted bar, and its risk from each bar on as
    `(bar, millionths of a USD, 1 if it holds no stop loss else 0)`, valid until the next one
    starts (B1-independent-positions AC-26–AC-28, D-7). The last bar's entry is the state just
    before the final exit; a position with no entry fill among its events starts from its trade."""
    start = _bar(trade.entry_time)
    end = max(start, last_bar if trade.exit_reason == "end_of_run" else _bar(trade.exit_time))
    exits = [i for i, e in enumerate(events) if e.event == "filled" and e.type not in _ENTRY_TYPES]
    kept = events[: exits[-1]] if exits else events
    entered = any(e.event == "filled" and e.type in _ENTRY_TYPES for e in kept)
    volume, sl = (0.0, None) if entered else (trade.volume, trade.initial_sl)

    def state() -> tuple[int, int]:
        if sl is None:
            return 0, 1
        loss = max(0.0, (trade.entry_price - sl) * trade.direction) * size * volume
        return round(loss * _MICRO), 0

    steps: list[tuple[int, int, int]] = []
    for e in kept:
        if e.event == "filled" and e.type in _ENTRY_TYPES:
            volume, sl = round(volume + (e.volume or 0.0), 8), e.sl
        elif e.event == "filled":
            volume = round(volume - (e.volume or 0.0), 8)
        elif e.event == "changed" and e.type == "position":
            sl = e.sl
        else:
            continue
        at = min(max(_bar(e.time), start), end)
        if steps and steps[-1][0] == at:
            steps.pop()
        steps.append((at, *state()))
    last = (end, *state())
    steps = [x for x in steps if x[0] < end]
    if end > start and (not steps or steps[0][0] > start):
        steps.insert(0, (start, *state()))
    return start, end, [*steps, last]


def position_metrics(
    trades: list[Trade], events: list[OrderEvent], last_m1: datetime, contract_size: float
) -> tuple[int, float | None]:
    """`max_open_positions` and `peak_open_risk_usd` of a hedging run (B1-independent-positions
    AC-26–AC-28, D-7), from its trades and order events, after the run. A position counts on
    each M1 bar from its first fill through its last exit, an `end_of_run` exit on `last_m1`; its
    risk is its loss to the stop loss it holds at the bar's end, or just before its last exit,
    at least 0. The peak is None when any counted position holds no stop loss, 0.0 with no
    trade."""
    by_position: dict[int, list[OrderEvent]] = {}
    for e in events:
        if e.position_id is not None:
            by_position.setdefault(e.position_id, []).append(e)
    last_bar = _bar(last_m1)
    deltas: dict[int, list[int]] = {}  # bar -> change of [count, risk, positions without a stop]

    def add(bar: int, count: int, risk: int, bare: int) -> None:
        d = deltas.setdefault(bar, [0, 0, 0])
        d[0] += count
        d[1] += risk
        d[2] += bare

    for t in trades:
        if t.position_id is None:
            continue
        found = by_position.get(t.position_id, [])
        start, end, steps = _segments(t, found, last_bar, contract_size)
        add(start, 1, 0, 0)
        add(end + 1, -1, 0, 0)
        for i, (bar, risk, bare) in enumerate(steps):
            nxt = steps[i + 1][0] if i + 1 < len(steps) else end + 1
            add(bar, 0, risk, bare)
            add(nxt, 0, -risk, -bare)
    count = risk = bare = most = peak = 0
    unbounded = False
    for bar in sorted(deltas):
        d = deltas[bar]
        count, risk, bare = count + d[0], risk + d[1], bare + d[2]
        most = max(most, count)
        peak = max(peak, risk)
        unbounded = unbounded or bare > 0
    return most, None if unbounded else round(peak / _MICRO, 2) + 0.0
