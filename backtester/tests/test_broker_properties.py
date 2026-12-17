"""Property tests of the simulated broker through the engine (B1-execution AC-51–AC-55, D-10;
B1-costs-margin AC-6, AC-7, AC-14, AC-19, AC-26; B1-independent-positions AC-49, AC-50).

Hypothesis draws M1 bars with gaps of minutes, hours and a weekend, and a seed; a strategy on M5
uses `random.Random(seed)` to make, at every step, random valid calls of every AC-1 kind. Each
case runs `run_engine` on all the bars with `period_end` the end of their last server day, and
again on the bars up to the end of a drawn server day with `period_end` that day's end (plan 1.15).

Each case also draws cost settings (a fixed spread or the bars' own with a floor, commission,
slippage, balance, leverage, account mode) and swap and margin terms. In `hedging` mode `close`
and `set_stops` name a random open position. The oracles recompute commissions, slipped
fill prices, free margin at each entry and the net result from the bars, events and trades.

Instrument: 5 digits (point 0.00001), contract size 100,000.
"""

import random
from bisect import bisect_left
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from backtester.app.engine import EngineResult, run_engine
from backtester.domain.execution.broker import OrderEvent
from backtester.domain.execution.costs import AccountSettings, CostSettings, Terms, day_ends, swap
from backtester.domain.market.bars import BarBuilder, ClosedBar
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.m1 import M1Columns
from backtester.domain.market.steps import steps
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import metrics
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.parts.sizing import Sizing
from strategies import NoParams

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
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
    "account",
    "signal",
)
TERMINAL = {"filled", "cancelled", "expired", "rejected"}
LOTS = 8  # decimals of an open volume: volumes are lot counts, not float sums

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
            bars.append(
                Bar(
                    t, o / 1e5, high / 1e5, low / 1e5, close / 1e5, 1, rng.choice((0, 0, 3, 12, 30))
                )
            )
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


@dataclass(frozen=True)
class Config:
    """The drawn cost, account and instrument-terms settings of one case. `spread` None means the
    bars' own, never below `floor`."""

    spread: int | None
    floor: int
    commission: float
    slippage: int
    balance: float
    leverage: int
    terms: Terms
    mode: str = "netting"

    @property
    def costs(self) -> CostSettings:
        return CostSettings(self.spread, self.floor, self.commission, self.slippage)

    def points(self, bar: Bar) -> int:
        return self.spread if self.spread is not None else max(bar.spread, self.floor)

    def ask(self, bar: Bar, bid: float) -> float:
        return round(bid + self.points(bar) * EURUSD.point, EURUSD.digits)


@st.composite
def terms_of(draw: st.DrawFn) -> Terms:
    calc_mode = draw(st.sampled_from((0, 4)))
    base = draw(st.booleans()) if calc_mode == 0 else False
    rate = st.integers(-2000, 2000).map(lambda n: n / 100)
    return Terms(
        draw(st.sampled_from((0, 1))), draw(rate), draw(rate), draw(st.integers(0, 6)),
        calc_mode, EURUSD.contract_size, base,
    )  # fmt: skip


configs = st.builds(
    lambda spread, floor, comm, slip, balance, lev, terms, mode: Config(
        spread,
        0 if spread is not None else floor,
        comm / 100,
        slip,
        float(balance),
        lev,
        terms,
        mode,
    ),
    spread=st.one_of(st.none(), st.integers(0, 30)),
    floor=st.integers(0, 5),
    comm=st.integers(0, 1000),
    slip=st.integers(0, 20),
    balance=st.integers(100, 1_000_000),
    lev=st.integers(1, 1000),
    terms=terms_of(),
    mode=st.sampled_from(("netting", "hedging")),
)
# Both entry rejections and fills are common at this account size.
MIXED = Config(None, 2, 3.5, 5, 2_000.0, 100, Terms(1, -7.5, 2.1, 3, 0, 100_000.0, False))

gaps = st.one_of(
    st.tuples(st.just("minutes"), st.integers(1, 30)),
    st.tuples(st.just("hours"), st.integers(1, 20)),
    st.tuples(st.just("weekend"), st.integers(0, 90)),
)
segments = st.lists(st.tuples(st.integers(1, 200), gaps), min_size=1, max_size=6)
M1_GAP: Gap = ("minutes", 1)
# Thursday 22:30 to Friday 00:40 server, then one bar at Monday 00:00 server
FRIDAY_TO_MONDAY: list[tuple[int, Gap]] = [(131, ("weekend", 0)), (1, M1_GAP)]


class RandomCalls(Strategy):
    """At each step, zero to four calls, each of a random AC-1 kind, with valid arguments: prices,
    stops and volumes above 0, `expires` after the step, `oco` only on pending orders, `cancel`
    and `change` only of pending orders, `set_stops` only with a position open, which `close` and
    `set_stops` name in `hedging` mode. Stops may be on the wrong side, which the broker records
    as a rejection (AC-26–AC-28)."""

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
        volume = self.r.choice((None, None, 0.1, 0.5, 1.0, 3.0))
        if ctx.account_mode == "netting":
            ctx.close(volume)
        elif ctx.positions:
            ctx.close(volume, position=self.r.choice(ctx.positions).id)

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
        if ctx.account_mode == "netting":
            pos = ctx.position
            if pos is not None:
                ctx.set_stops(*self._stops(_side(pos.side), self._last(ctx)))
        elif ctx.positions:
            pos = self.r.choice(ctx.positions)
            ctx.set_stops(*self._stops(_side(pos.side), self._last(ctx)), position=pos.id)

    def _orders(self, ctx: Context) -> None:
        ctx.orders  # noqa: B018

    def _trades(self, ctx: Context) -> None:
        ctx.trades  # noqa: B018

    def _position(self, ctx: Context) -> None:
        if ctx.account_mode == "netting":
            ctx.position  # noqa: B018
        else:
            ctx.positions  # noqa: B018

    def _account(self, ctx: Context) -> None:
        ctx.account  # noqa: B018

    def _signal(self, ctx: Context) -> None:
        price = self.r.choice((None, self._last(ctx)))
        ctx.signal(self.r.choice(("level", "reset")), price, self.r.choice((None, "note")))


def _side(position_side: str) -> str:
    return "buy" if position_side == "long" else "sell"


@dataclass(frozen=True)
class Run:
    cfg: Config
    m1: list[Bar]
    m5: list[ClosedBar]
    result: EngineResult
    made: Counter[str]


def run(m1: list[Bar], seed: int, period_end: datetime, cfg: Config) -> Run:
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
        Sizing(),
        cfg.costs,
        0,
        random.Random,
        {},
        m1=columns,
        period_end=period_end,
        terms_at=lambda t: cfg.terms,
        rule=RULE,
        account=AccountSettings(cfg.balance, cfg.leverage, cfg.mode),  # type: ignore[arg-type]
    )
    return Run(cfg, m1, kept[M5], result, strategy.made)


def bar_at(r: Run, time: datetime) -> Bar:
    [bar] = [b for b in r.m1 if b.time_utc == time]
    return bar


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
    bar = bar_at(r, e.time)
    low, high = (
        (bar.low, bar.high)
        if e.side == "sell"
        else tuple(r.cfg.ask(bar, x) for x in (bar.low, bar.high))
    )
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
            # the ask of a short's close has the spread of the M1 bar that ends the last M5 bar
            ender = [b for b in r.m1 if b.time_utc < r.m5[-1].close_utc][-1]
            assert e.fill_price == (
                last.close if e.side == "sell" else r.cfg.ask(ender, last.close)
            ), e
        else:
            assert e.reason in ("stop_loss", "take_profit"), e
            assert in_bar(r, e), f"position fill outside its M1 bar: {e}"


def check_balance(r: Run) -> None:
    """AC-54: the final balance is the starting balance plus the trades' results; those results
    are the cash of every fill, within the cent each trade is rounded to."""
    trades = r.result.trades
    m = metrics(trades, 100_000.0, EURUSD.point, lambda t: t.date())
    assert m.final_balance == round(m.starting_balance + sum(t.usd for t in trades), 2)
    cash = sum(
        (1 if e.side == "sell" else -1) * e.fill_price * e.volume * EURUSD.contract_size  # type: ignore[operator]
        for e in r.result.orders
        if e.event == "filled"
    )
    gross = sum(t.usd - t.commission - t.swap for t in trades)  # the price result of AC-19
    assert abs(cash - gross) <= 0.005 * len(trades) + 1e-6


ENTRY_TYPES = {"market", "limit", "stop"}


def expected_price(r: Run, e: OrderEvent) -> float | None:
    """The price AC-7 and AC-8 give an entry or exit event: the unslipped price of B1-execution
    AC-10–AC-13 and AC-19, moved by the slippage where it applies, to within the bar's range.
    None for an end-of-run close."""
    if e.reason == "end_of_run":
        return None
    cfg, bar = r.cfg, bar_at(r, e.time)
    move = cfg.slippage * EURUSD.point
    bid_o, ask_o = bar.open, cfg.ask(bar, bar.open)
    buy = e.side == "buy"
    open_ = ask_o if buy else bid_o
    slipped = False
    if e.type == "market":
        base, slipped = open_, True
    elif e.type in ("limit", "stop"):
        price = e.price
        assert price is not None
        down = (e.type == "limit") == buy
        at_open = open_ <= price if down else open_ >= price
        base, slipped = (open_ if at_open else price), e.type == "stop"
    elif e.type == "close":
        base, slipped = open_, True
    elif e.reason == "stop_loss":
        assert e.sl is not None
        # a sell closes a long (stop below), a buy a short (stop above)
        base, slipped = (min(e.sl, open_) if not buy else max(e.sl, open_)), True
    elif e.reason == "take_profit":
        assert e.tp is not None
        base = max(e.tp, open_) if not buy else min(e.tp, open_)
    else:
        raise AssertionError(e)
    if not slipped or move == 0:
        return round(base, EURUSD.digits)
    if buy:
        return round(min(base + move, cfg.ask(bar, bar.high)), EURUSD.digits)
    return round(max(base - move, bar.low), EURUSD.digits)


def check_fill_prices(r: Run) -> None:
    """AC-7, AC-8: each fill equals the unslipped price moved against the account by the slippage
    (market orders, `close`, stop entries, stop losses), capped at the bar's range."""
    for e in r.result.orders:
        if e.event == "filled":
            want = expected_price(r, e)
            if want is not None:
                assert abs(e.fill_price - want) < 1e-9, f"{e}: expected {want}"  # type: ignore[operator]


def margin_of(cfg: Config, volume: float, price: float) -> float:
    """AC-13 written out again."""
    t = cfg.terms
    value = volume * t.contract_size / cfg.leverage
    if t.calc_mode == 4:
        value *= price
    if t.margin_in_base:
        value *= price
    return value


def check_costs_and_margin(r: Run) -> None:
    """Replays the events: AC-6 (each trade's commission is the sum of its fills' charges), AC-19
    (`usd` is the price result plus commission plus swap), and AC-14 (a filled entry's margin is at
    most the free margin before it, a rejected one's above it, skipping a margin within 0.01 USD
    of it)."""
    cfg, trades = r.cfg, r.result.trades
    # the end-of-run close is recorded at the last M5 open, before later M1 bars' events
    events = [e for e in r.result.orders if e.event in ("filled", "rejected")]
    events = [e for e in events if e.reason != "end_of_run"] + [
        e for e in events if e.reason == "end_of_run"
    ]
    opens = [b.time_utc for b in r.m1]
    entries: list[tuple[float, float]] = []
    exits: list[tuple[float, float]] = []
    direction, fees, swaps, done, charged = 0, 0.0, 0.0, 0, None
    for e in events:
        # an end_of_run fill also charges the day ends since the last event (AC-9: a position
        # held from Friday to a Monday 00:00 last bar pays Friday's swap); only forward in time
        if charged is None or e.time > charged:
            if entries and charged is not None:
                # the open lots, not 0.25 - 0.1 - 0.1 = 0.04999999999999999, whose swap of
                # 0.195 USD would round down
                volume = round(sum(v for _, v in entries) - sum(v for _, v in exits), LOTS)
                for _, weekday in day_ends(RULE, charged, e.time):
                    swaps += swap(cfg.terms, direction, volume, EURUSD.point, weekday)
            charged = e.time
        if e.event == "rejected" and e.reason != "insufficient_margin":
            continue
        is_entry = e.type in ENTRY_TYPES
        if is_entry:
            price = expected_price(r, e)
            assert price is not None
            d = 1 if e.side == "buy" else -1
            volume = sum(v for _, v in entries) - sum(v for _, v in exits)
            balance = cfg.balance + sum(t.usd for t in trades[:done])
            used, floating = 0.0, 0.0
            if entries:
                avg = sum(p * v for p, v in entries) / sum(v for _, v in entries)
                used = margin_of(cfg, volume, avg)
                floating = sum((x - avg) * direction * 100_000 * v for x, v in exits)
                k = bisect_left(opens, e.time) - 1
                if k >= 0:
                    prev = r.m1[k]
                    last = prev.close if direction == 1 else cfg.ask(prev, prev.close)
                    floating += (last - avg) * direction * 100_000 * volume
                floating += fees + swaps
            free = balance + floating - used
            needed = margin_of(cfg, e.volume, price)  # type: ignore[arg-type]
            if abs(needed - free) >= 0.01:
                assert (needed <= free) == (e.event == "filled"), (
                    f"{e}: needs {needed}, free {free}"
                )
        if e.event == "rejected":
            continue
        fill = e.fill_price
        assert fill is not None and e.volume is not None
        if is_entry:
            if not entries:
                direction, fees, swaps, exits = d, 0.0, 0.0, []
            entries.append((fill, e.volume))
        else:
            exits.append((fill, e.volume))
        fees += -round(cfg.commission * e.volume, 2)
        if abs(sum(v for _, v in entries) - sum(v for _, v in exits)) < 1e-9:
            t = trades[done]
            assert abs(t.commission - round(fees, 2)) < 1e-9, (
                f"trade {done}: {t.commission}, {fees}"
            )
            assert abs(t.swap - round(swaps, 2)) < 1e-9, f"trade {done}: {t.swap}, {swaps}"
            raw = (t.exit_price - t.entry_price) * t.direction * 100_000 * t.volume
            assert abs(t.usd - (raw + t.commission + t.swap)) <= 0.005 + 1e-6, t
            assert t.usd == round(t.usd, 2)
            done += 1
            entries, exits = [], []
    assert done == len(trades)


@dataclass
class _Held:
    """A `hedging` position as the oracle replays it."""

    direction: int
    entry: float
    volume: float
    fees: float
    exits: list[tuple[float, float]]
    swaps: float = 0.0


def check_hedging_costs_and_margin(r: Run) -> None:
    """`check_costs_and_margin` per position in `hedging` mode (B1-independent-positions AC-21,
    AC-22): each position pays its own commissions and swaps on its own volume, and an entry's
    margin is checked against the free margin of every open position, each counted in full."""
    cfg, point = r.cfg, EURUSD.point
    trades = {t.position_id: t for t in r.result.trades}
    assert len(trades) == len(r.result.trades) and None not in trades, "a position ID per trade"
    events = [e for e in r.result.orders if e.event in ("filled", "rejected")]
    events = [e for e in events if e.reason != "end_of_run"] + [
        e for e in events if e.reason == "end_of_run"
    ]
    opens = [b.time_utc for b in r.m1]
    held: dict[int, _Held] = {}
    closed_usd, done, charged = 0.0, 0, None
    for e in events:
        if charged is None or e.time > charged:  # as `check_costs_and_margin`
            if charged is not None:
                for _, weekday in day_ends(RULE, charged, e.time):
                    for p in held.values():
                        p.swaps += swap(cfg.terms, p.direction, p.volume, point, weekday)
            charged = e.time
        if e.event == "rejected" and e.reason != "insufficient_margin":
            continue
        is_entry = e.type in ENTRY_TYPES
        if is_entry:
            price = expected_price(r, e)
            assert price is not None
            k = bisect_left(opens, e.time) - 1
            used, floating = 0.0, 0.0
            for p in held.values():
                used += margin_of(cfg, p.volume, p.entry)
                floating += sum((x - p.entry) * p.direction * 100_000 * v for x, v in p.exits)
                if k >= 0:
                    prev = r.m1[k]
                    last = prev.close if p.direction == 1 else cfg.ask(prev, prev.close)
                    floating += (last - p.entry) * p.direction * 100_000 * p.volume
                floating += p.fees + p.swaps
            free = cfg.balance + closed_usd + floating - used
            needed = margin_of(cfg, e.volume, price)  # type: ignore[arg-type]
            if abs(needed - free) >= 0.01:
                assert (needed <= free) == (e.event == "filled"), (
                    f"{e}: needs {needed}, free {free}"
                )
        if e.event == "rejected":
            continue
        fill, pid = e.fill_price, e.position_id
        assert fill is not None and e.volume is not None and pid is not None, e
        fee = -round(cfg.commission * e.volume, 2)
        if is_entry:
            assert pid == e.order_id and pid not in held, e
            held[pid] = _Held(1 if e.side == "buy" else -1, fill, e.volume, fee, [])
            continue
        p = held[pid]
        p.exits.append((fill, e.volume))
        p.fees += fee
        p.volume = round(p.volume - e.volume, LOTS)  # as in `check_costs_and_margin`
        if abs(p.volume) < 1e-9:
            t = trades[pid]
            assert abs(t.commission - round(p.fees, 2)) < 1e-9, f"position {pid}: {t}, {p}"
            assert abs(t.swap - round(p.swaps, 2)) < 1e-9, f"position {pid}: {t}, {p}"
            raw = (t.exit_price - t.entry_price) * t.direction * 100_000 * t.volume
            assert abs(t.usd - (raw + t.commission + t.swap)) <= 0.005 + 1e-6, t
            assert t.usd == round(t.usd, 2)
            closed_usd += t.usd
            done += 1
            del held[pid]
    assert not held and done == len(trades)


def check_trade_volumes(r: Run) -> None:
    """B1-independent-positions AC-50: in `hedging` mode the trades' volumes sum to the entry
    fills' volumes, one trade per entry fill."""
    entries = [e for e in r.result.orders if e.event == "filled" and e.type in ENTRY_TYPES]
    trades = r.result.trades
    assert len(trades) == len(entries)
    total = sum(e.volume for e in entries)  # type: ignore[misc]
    assert abs(sum(t.volume for t in trades) - total) < 1e-9


def check_costs(r: Run) -> None:
    if r.cfg.mode == "hedging":
        check_hedging_costs_and_margin(r)
        check_trade_volumes(r)
    else:
        check_costs_and_margin(r)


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
    cut = run([b for b in full.m1 if b.time_utc < end], seed, end, full.cfg)

    def orders(res: EngineResult) -> list[OrderEvent]:
        return [e for e in res.orders if e.time < end and e.reason != "end_of_run"]

    def trades(res: EngineResult) -> list:
        return [t for t in res.trades if t.exit_time < end and t.exit_reason != "end_of_run"]

    assert orders(cut.result) == orders(full.result)
    assert [s for s in cut.result.signals if s.time < end] == [
        s for s in full.result.signals if s.time < end
    ]
    assert trades(cut.result) == trades(full.result)


@pytest.mark.slow
@settings(max_examples=200, derandomize=True, deadline=None, database=None)
@given(
    price_seed=st.integers(0, 2**32 - 1),
    parts=segments,
    seed=st.integers(0, 2**32 - 1),
    cut=st.integers(0, 1000),
    cfg=configs,
)
# a position held from Friday to a last bar at Monday 00:00 pays Friday's swap at its end_of_run
# close; the drawn cases reach this only with some sets of imported modules (Hypothesis mines
# their constants), so it is pinned
@example(0, FRIDAY_TO_MONDAY, 35, 0, MIXED)
@example(0, FRIDAY_TO_MONDAY, 35, 0, replace(MIXED, balance=100_000.0, mode="hedging"))
# position 59 holds 0.25 - 0.1 - 0.1 lots over Friday: a swap of 0.195 USD, rounded to 0.2
@example(424, [(180, M1_GAP), (9, M1_GAP), (168, M1_GAP), (1, M1_GAP), (89, ("weekend", 0)),
              (1, M1_GAP)], 34, 0,
         Config(None, 0, 0.0, 0, 81269.0, 4, Terms(1, 3.9, 0.0, 0, 4, 100_000.0, False),
                "hedging"))  # fmt: skip
def test_ip_ac49_ip_ac50_broker_invariants_hold_for_random_bars_orders_costs_and_modes(
    price_seed: int, parts: list[tuple[int, Gap]], seed: int, cut: int, cfg: Config
) -> None:
    m1 = make_bars(price_seed, parts)
    days = server_days(m1)
    full = run(m1, seed, day_end(days[-1]), cfg)
    check_no_fill_before_the_order(full)
    check_orders_end_once_inside_the_bar(full)
    check_balance(full)
    check_fill_prices(full)
    check_costs(full)
    if len(days) > 1:
        check_cut_run(full, seed, days[:-1][cut % (len(days) - 1)])


def test_the_cases_exercise_every_call_and_outcome() -> None:
    """The generator is not vacuous: over a few fixed cases every AC-1 call is made, and orders
    fill, are cancelled, expire and are rejected, and trades close at a stop loss and a target."""
    made: Counter[str] = Counter()
    events: set[str] = set()
    exits: set[str] = set()
    reasons: set[str | None] = set()
    swaps: set[bool] = set()
    weekend = [
        (120, ("minutes", 3)),
        (90, ("hours", 2)),
        (150, ("weekend", 5)),
        (200, ("minutes", 1)),
    ]
    for seed in range(5):
        m1 = make_bars(seed, weekend)
        r = run(m1, seed, day_end(server_days(m1)[-1]), MIXED)
        check_fill_prices(r)
        check_costs_and_margin(r)
        made += r.made
        events |= {e.event for e in r.result.orders}
        exits |= {t.exit_reason for t in r.result.trades}
        reasons |= {e.reason for e in r.result.orders}
        swaps |= {t.swap != 0 for t in r.result.trades}
    assert set(made) == set(CALLS)
    assert TERMINAL <= events
    assert {"stop_loss", "take_profit"} <= exits
    assert "insufficient_margin" in reasons
    assert True in swaps


def opposite_entries(r: Run) -> int:
    """Entry fills made while a position of the other direction was open."""
    held: dict[int, tuple[str, float]] = {}  # position ID: entry side, open volume
    count = 0
    for e in r.result.orders:
        if e.event != "filled" or e.position_id is None or e.reason == "end_of_run":
            continue
        assert e.volume is not None
        if e.type in ENTRY_TYPES:
            count += any(side != e.side for side, _ in held.values())
            held[e.position_id] = (e.side, e.volume)
        else:
            side, volume = held.pop(e.position_id)
            if volume - e.volume > 1e-9:
                held[e.position_id] = (side, volume - e.volume)
    return count


def test_ip_ac49_ip_ac50_the_hedging_cases_exercise_opposite_entries_and_named_closes() -> None:
    """In `hedging` mode the same fixed cases make every call, fill entries against an open
    position of the other direction, and close and change single positions by ID."""
    made: Counter[str] = Counter()
    opposite = 0
    filled: set[tuple[str, str | None]] = set()
    reasons: set[str | None] = set()
    weekend = [
        (120, ("minutes", 3)),
        (90, ("hours", 2)),
        (150, ("weekend", 5)),
        (200, ("minutes", 1)),
    ]
    for seed in range(5):
        m1 = make_bars(seed, weekend)
        r = run(m1, seed, day_end(server_days(m1)[-1]), replace(MIXED, mode="hedging"))
        check_fill_prices(r)
        check_costs(r)
        made += r.made
        opposite += opposite_entries(r)
        filled |= {(e.type, e.reason) for e in r.result.orders if e.event == "filled"}
        reasons |= {e.reason for e in r.result.orders if e.position_id is not None}
    assert set(made) == set(CALLS)
    assert opposite > 0
    assert {("close", None), ("position", "stop_loss"), ("position", "take_profit")} <= filled
    assert {"volume_exceeds_position", "invalid_stops"} <= reasons
