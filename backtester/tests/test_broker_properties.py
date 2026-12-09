"""Property tests of the simulated broker through the engine (B1-execution AC-51–AC-55, D-10).

Hypothesis draws M1 bars with gaps of minutes, hours and a weekend, and a seed; a strategy on M5
uses `random.Random(seed)` to make, at every step, random valid calls of every AC-1 kind. Each
case runs `run_engine` on all the bars with `period_end` the end of their last server day, and
again on the bars up to the end of a drawn server day with `period_end` that day's end (plan 1.15).

Instrument: 5 digits (point 0.00001), contract size 100,000; spread 10 points.
"""

import random
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from backtester.app.engine import EngineResult, run_engine
from backtester.domain.execution.broker import OrderEvent
from backtester.domain.market.bars import BarBuilder, ClosedBar
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.m1 import M1Columns
from backtester.domain.market.steps import steps
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import metrics
from backtester.domain.strategy.base import Context, Strategy
from strategies import NoParams

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
SPREAD = 10
M5 = Timeframe.M5
RULE = ServerTimeRule(zone="Europe/Athens")
START = datetime(2025, 1, 9, 20, 30, tzinfo=UTC)  # Thursday 22:30 server: a new day soon
FAR = datetime(2030, 1, 1, tzinfo=UTC)
CALLS = (
    "buy",
    "sell",
    "buy_limit",
    "sell_limit",
    "buy_stop",
    "sell_stop",
    "close",
    "cancel",
    "change",
    "set_stops",
    "orders",
    "trades",
    "position",
    "signal",
)
TERMINAL = {"filled", "cancelled", "expired", "rejected"}

Gap = tuple[str, int]  # ("minutes" | "hours" | "weekend", size)


def make_bars(price_seed: int, segments: Sequence[tuple[int, Gap]]) -> list[Bar]:
    """Runs of consecutive M1 bars, each followed by its gap; prices a random walk in points,
    with a larger jump at the open after a gap."""
    rng = random.Random(price_seed)
    bars: list[Bar] = []
    t, close, jump = START, 110_000, 0
    for length, (kind, size) in segments:
        for _ in range(length):
            o = close + jump
            close = o + rng.randint(-15, 15)
            high = max(o, close) + rng.randint(0, 10)
            low = min(o, close) - rng.randint(0, 10)
            bars.append(Bar(t, o / 1e5, high / 1e5, low / 1e5, close / 1e5, 1, 0))
            t += timedelta(minutes=1)
            jump = rng.randint(-2, 2)
        if kind == "minutes":
            t += timedelta(minutes=size)
        elif kind == "hours":
            t += timedelta(hours=size)
        else:  # to the next Monday, `size` minutes after 00:00 server
            server = RULE.to_server(t)
            monday = datetime(server.year, server.month, server.day) + timedelta(
                days=7 - server.weekday()
            )
            t = max(t, RULE.to_utc(monday + timedelta(minutes=size)))
        jump = rng.randint(-60, 60)
    return bars


gaps = st.one_of(
    st.tuples(st.just("minutes"), st.integers(1, 30)),
    st.tuples(st.just("hours"), st.integers(1, 20)),
    st.tuples(st.just("weekend"), st.integers(0, 90)),
)
segments = st.lists(st.tuples(st.integers(1, 200), gaps), min_size=1, max_size=6)


class RandomCalls(Strategy):
    """At each step, zero to four calls, each of a random AC-1 kind, with valid arguments: prices,
    stops and volumes above 0, `expires` after the step, `oco` only on pending orders, `cancel`
    and `change` only of pending orders, `set_stops` only with a position open. Stops may be on
    the wrong side, which the broker records as a rejection (AC-26–AC-28)."""

    type_id = "random_calls"
    version = 1
    Params = NoParams

    def __init__(self, seed: int) -> None:
        super().__init__(NoParams())
        self.r = random.Random(seed)
        self.made: Counter[str] = Counter()

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        for _ in range(self.r.choice((0, 0, 1, 1, 2, 4))):
            call = self.r.choice(CALLS)
            self.made[call] += 1
            getattr(self, f"_{call}")(ctx)

    def _price(self, ref: float, spread: int = 40) -> float:
        """`ref` plus up to `spread` points either way, now and then off the 5-digit grid."""
        p = round(ref + self.r.randint(-spread, spread) / 1e5, 5)
        return p + self.r.choice((0.0, 0.0, 0.0, 0.000004))

    def _stops(self, side: str, price: float) -> tuple[float | None, float | None]:
        d = 1 if side == "buy" else -1
        sl = None if self.r.random() < 0.3 else round(price - d * self.r.randint(-5, 60) / 1e5, 5)
        tp = None if self.r.random() < 0.3 else round(price + d * self.r.randint(-5, 80) / 1e5, 5)
        return sl, tp

    def _volume(self) -> float | None:
        return self.r.choice((None, 0.1, 0.25, 1.0, 2.0))

    def _expires(self, ctx: Context) -> datetime | None:
        if self.r.random() < 0.5:
            return None
        return ctx.time + timedelta(minutes=self.r.randint(1, 600))  # type: ignore[operator]

    def _last(self, ctx: Context) -> float:
        return ctx.bars(M5)[-1].close

    def _market(self, ctx: Context, side: str) -> None:
        sl, tp = self._stops(side, self._last(ctx))
        getattr(ctx, side)(volume=self._volume(), sl=sl, tp=tp)

    def _pending(self, ctx: Context, call: str) -> None:
        side = call.split("_")[0]
        price = self._price(self._last(ctx))
        sl, tp = self._stops(side, price)
        oco = self.r.choice((None, None, "a", "b"))
        kw = {"volume": self._volume(), "sl": sl, "tp": tp, "expires": self._expires(ctx)}
        getattr(ctx, call)(price, oco=oco, **kw)

    def _buy(self, ctx: Context) -> None:
        self._market(ctx, "buy")

    def _sell(self, ctx: Context) -> None:
        self._market(ctx, "sell")

    def _buy_limit(self, ctx: Context) -> None:
        self._pending(ctx, "buy_limit")

    def _sell_limit(self, ctx: Context) -> None:
        self._pending(ctx, "sell_limit")

    def _buy_stop(self, ctx: Context) -> None:
        self._pending(ctx, "buy_stop")

    def _sell_stop(self, ctx: Context) -> None:
        self._pending(ctx, "sell_stop")

    def _close(self, ctx: Context) -> None:
        ctx.close(self.r.choice((None, None, 0.1, 0.5, 1.0, 3.0)))

    def _cancel(self, ctx: Context) -> None:
        if ctx.orders:
            ctx.cancel(self.r.choice(ctx.orders).id)

    def _change(self, ctx: Context) -> None:
        orders = [o for o in ctx.orders if o.type != "close"]
        if not orders:
            return
        o = self.r.choice(orders)
        price = o.price if o.price is not None else self._last(ctx)
        sl, tp = self._stops(o.side, price)
        changes: dict[str, float | datetime | None] = {}
        if self.r.random() < 0.5:
            changes["sl"] = sl
        if self.r.random() < 0.5:
            changes["tp"] = tp
        if o.type != "market":
            if self.r.random() < 0.5:
                changes["price"] = self._price(price, 20)
            if self.r.random() < 0.5:
                changes["expires"] = self._expires(ctx)
        ctx.change(o.id, **changes)

    def _set_stops(self, ctx: Context) -> None:
        pos = ctx.position
        if pos is not None:
            ctx.set_stops(*self._stops("buy" if pos.side == "long" else "sell", self._last(ctx)))

    def _orders(self, ctx: Context) -> None:
        ctx.orders  # noqa: B018

    def _trades(self, ctx: Context) -> None:
        ctx.trades  # noqa: B018

    def _position(self, ctx: Context) -> None:
        ctx.position  # noqa: B018

    def _signal(self, ctx: Context) -> None:
        price = self.r.choice((None, self._last(ctx)))
        ctx.signal(self.r.choice(("level", "reset")), price, self.r.choice((None, "note")))


@dataclass(frozen=True)
class Run:
    m1: list[Bar]
    m5: list[ClosedBar]
    result: EngineResult
    made: Counter[str]


def run(m1: list[Bar], seed: int, period_end: datetime) -> Run:
    builder = BarBuilder(M5, RULE)
    builder.add(m1)
    kept, run_steps = steps({M5: builder.closed()}, FAR)
    columns = M1Columns(RULE)
    columns.add(m1)
    strategy = RandomCalls(seed)
    result = run_engine(
        strategy,
        kept,
        run_steps,
        EURUSD,
        1.0,
        SPREAD,
        0,
        random.Random,
        {},
        m1=columns,
        period_end=period_end,
    )
    return Run(m1, kept[M5], result, strategy.made)


def ask(bid: float) -> float:
    return round(bid + SPREAD * EURUSD.point, EURUSD.digits)


def by_order(events: list[OrderEvent]) -> dict[int, list[OrderEvent]]:
    out: dict[int, list[OrderEvent]] = {}
    for e in events:
        if e.order_id is not None:
            out.setdefault(e.order_id, []).append(e)
    return out


def check_no_fill_before_the_order(r: Run) -> None:
    """AC-52: a fill's time is the open of an M1 bar at or after the order's step time."""
    opens = {b.time_utc for b in r.m1}
    for oid, events in by_order(r.result.orders).items():
        placed = events[0].time
        for e in events:
            if e.event == "filled":
                assert e.time in opens, f"order {oid} filled at {e.time}: no M1 bar opens then"
                assert e.time >= placed, f"order {oid} placed at {placed} filled at {e.time}"


def in_bar(r: Run, e: OrderEvent) -> bool:
    """Whether the fill price is inside the bid range (a sell) or ask range (a buy) of the M1 bar
    opening at the fill's time."""
    [bar] = [b for b in r.m1 if b.time_utc == e.time]
    low, high = (bar.low, bar.high) if e.side == "sell" else (ask(bar.low), ask(bar.high))
    return low <= round(e.fill_price, EURUSD.digits) <= high  # type: ignore[arg-type]


def check_orders_end_once_inside_the_bar(r: Run) -> None:
    """AC-53: each order is placed, maybe changed, then ends in exactly one of `filled`,
    `cancelled`, `expired` or `rejected`, its last event; a fill is inside its M1 bar's range.
    A stop loss or take profit fill of the position is inside its bar too; the end-of-run close
    is at the last M5 close (B1-strategy-sdk AC-21)."""
    for oid, events in by_order(r.result.orders).items():
        names = [e.event for e in events]
        assert names[0] == "placed", f"order {oid}: {names}"
        assert sum(n in TERMINAL for n in names) == 1, f"order {oid}: {names}"
        assert names[-1] in TERMINAL, f"order {oid}: {names}"
        assert set(names[1:-1]) <= {"changed"}, f"order {oid}: {names}"
        fill = events[-1]
        if fill.event == "filled":
            assert in_bar(r, fill), f"order {oid} filled outside its M1 bar: {fill}"
    last = r.m5[-1].bar if r.m5 else None
    for e in r.result.orders:
        if e.type != "position" or e.event != "filled":
            continue
        if e.reason == "end_of_run":
            assert last is not None and e.time == last.time_utc
            assert e.fill_price == (last.close if e.side == "sell" else ask(last.close)), e
        else:
            assert e.reason in ("stop_loss", "take_profit"), e
            assert in_bar(r, e), f"position fill outside its M1 bar: {e}"


def check_balance(r: Run) -> None:
    """AC-54: the final balance is the starting balance plus the trades' results; those results
    are the cash of every fill, within the cent each trade is rounded to."""
    trades = r.result.trades
    m = metrics(trades)
    assert m.final_balance == round(m.starting_balance + sum(t.usd for t in trades), 2)
    cash = sum(
        (1 if e.side == "sell" else -1) * e.fill_price * e.volume * EURUSD.contract_size  # type: ignore[operator]
        for e in r.result.orders
        if e.event == "filled"
    )
    assert abs(cash - sum(t.usd for t in trades)) <= 0.005 * len(trades) + 1e-6


def day_end(day: datetime) -> datetime:
    """The UTC time the server day `day` (a naive server date) ends."""
    return RULE.to_utc(day + timedelta(days=1))


def server_days(bars: list[Bar]) -> list[datetime]:
    days = {RULE.to_server(b.time_utc).replace(hour=0, minute=0) for b in bars}
    return sorted(days)


def check_cut_run(full: Run, seed: int, day: datetime) -> None:
    """AC-55: rerun with the bars up to the end of server day `day`, as `--to day` reads them.
    Rows of that day or earlier, other than `end_of_run` ones, and the trades closed by then,
    other than `end_of_run` exits, are equal in both runs."""
    end = day_end(day)
    cut = run([b for b in full.m1 if b.time_utc < end], seed, end)

    def orders(res: EngineResult) -> list[OrderEvent]:
        return [e for e in res.orders if e.time < end and e.reason != "end_of_run"]

    def trades(res: EngineResult) -> list:
        return [t for t in res.trades if t.exit_time < end and t.exit_reason != "end_of_run"]

    assert orders(cut.result) == orders(full.result)
    assert [s for s in cut.result.signals if s.time < end] == [
        s for s in full.result.signals if s.time < end
    ]
    assert trades(cut.result) == trades(full.result)


@settings(max_examples=200, derandomize=True, deadline=None, database=None)
@given(
    price_seed=st.integers(0, 2**32 - 1),
    parts=segments,
    seed=st.integers(0, 2**32 - 1),
    cut=st.integers(0, 1000),
)
def test_broker_invariants_hold_for_random_bars_and_orders(
    price_seed: int, parts: list[tuple[int, Gap]], seed: int, cut: int
) -> None:
    m1 = make_bars(price_seed, parts)
    days = server_days(m1)
    full = run(m1, seed, day_end(days[-1]))
    check_no_fill_before_the_order(full)
    check_orders_end_once_inside_the_bar(full)
    check_balance(full)
    if len(days) > 1:
        check_cut_run(full, seed, days[:-1][cut % (len(days) - 1)])


def test_the_cases_exercise_every_call_and_outcome() -> None:
    """The generator is not vacuous: over a few fixed cases every AC-1 call is made, and orders
    fill, are cancelled, expire and are rejected, and trades close at a stop loss and a target."""
    made: Counter[str] = Counter()
    events: set[str] = set()
    exits: set[str] = set()
    weekend = [
        (120, ("minutes", 3)),
        (90, ("hours", 2)),
        (150, ("weekend", 5)),
        (200, ("minutes", 1)),
    ]
    for seed in range(5):
        m1 = make_bars(seed, weekend)
        r = run(m1, seed, day_end(server_days(m1)[-1]))
        made += r.made
        events |= {e.event for e in r.result.orders}
        exits |= {t.exit_reason for t in r.result.trades}
    assert set(made) == set(CALLS)
    assert TERMINAL <= events
    assert {"stop_loss", "take_profit"} <= exits
