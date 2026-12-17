"""`margin_zone_e50` version 1: margin zones from an H4 ZigZag, entry on two daily closes across
E50, take profit and original stop, optional two-close early exit (B1-mz-e50-core AC-5 to AC-33,
D-1 to D-10). Source: `docs/strategies/margin_zone_e50/source/eng/e50-near-tp-exit2c.md`.

The type steps on M1 (fills, daily closes, entries) and on H4 (ZigZag, zones). At each step the
order is fixed (AC-24): a new fill's stops, then the daily closes with the early exit, then the
entry against the zone known before the step, then the H4 update.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Literal

from pydantic import Field

from backtester.domain.indicators.zigzag import Point, ZigZag
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar
from backtester.domain.market.daily_close import Close, DailyCloses
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.elements import ChartElement, Marker, Zone
from backtester.domain.strategy.margin_zone_e50.rules import (
    PRODUCTS,
    ChainMode,
    EarlyExit,
    EntryGate,
    ZoneVersion,
    chain_mode,
    child_zone,
    cross,
    stops,
    target,
    zone,
)
from backtester.domain.strategy.params import StrategyParams

CALENDAR = "trading_calendar"
MARGINS = "cme_margins"


class MarginZoneE50Params(StrategyParams):
    take_profit: Literal["mz0", "mz100"] = Field(
        "mz0",
        description="Take profit at the zone's near boundary (mz0) or its far one (mz100)",
        json_schema_extra={"x-category": "Exit"},
    )
    early_exit: bool = Field(
        True,
        description="Close at market after two consecutive adverse daily closes",
        json_schema_extra={"x-category": "Exit"},
    )
    zigzag_depth: int = Field(
        12,
        ge=2,
        le=100,
        description="ZigZag depth: bars in which a high or low must be the extreme",
        json_schema_extra={"x-category": "Entry"},
    )
    zigzag_deviation: int = Field(
        5,
        ge=0,
        le=10_000,
        description="ZigZag deviation in points",
        json_schema_extra={"x-category": "Entry"},
    )
    zigzag_backstep: int = Field(
        3,
        ge=1,
        le=50,
        description="ZigZag backstep: bars between two extremes of the same kind",
        json_schema_extra={"x-category": "Entry"},
    )
    chain: bool = Field(
        False,
        description="After each take profit, enter a child zone anchored at the trade's E50",
        json_schema_extra={"x-category": "Entry"},
    )


class MarginZoneE50(Strategy):
    type_id = "margin_zone_e50"
    version = 2
    description = (
        "Margin zones from an H4 ZigZag and CME margins; enters on two daily closes across the "
        "zone's E50"
    )
    Params = MarginZoneE50Params
    timeframe_count = (2, 2)
    required_timeframes = (Timeframe.M1, Timeframe.H4)
    default_datasets = (MARGINS, CALENDAR)
    needs_daily_close = True
    sizes_by_risk = True

    @classmethod
    def chart_elements(cls, params: StrategyParams) -> list[ChartElement]:
        elements = [
            ChartElement("ZigZag", "line"),
            ChartElement("E50", "line"),
            ChartElement("MZ0", "line"),
            ChartElement("MZ100", "line"),
            ChartElement("Margin zone", "zone"),
            ChartElement("Daily close", "marker"),
        ]
        if isinstance(params, MarginZoneE50Params) and params.chain:
            elements += [ChartElement("Chain E50", "line"), ChartElement("Chain zone", "zone")]
        return elements

    @classmethod
    def config_problem(
        cls,
        instruments: list[str],
        datasets: list[str],
        *,
        risk_mode: str,
        account_mode: str,
        params: StrategyParams,
    ) -> tuple[str, str] | None:
        if any(s not in PRODUCTS for s in instruments):
            return "instruments", f"{cls.type_id} supports {', '.join(PRODUCTS)}"
        if not {MARGINS, CALENDAR} <= set(datasets):
            return "datasets", f"{cls.type_id} needs datasets {MARGINS} and {CALENDAR}"
        if risk_mode != "fixed" and getattr(params, "chain", False):  # AC-35
            return "risk", f"{risk_mode} needs chain false"
        return None

    def __init__(self, params: MarginZoneE50Params) -> None:
        super().__init__(params)
        self.p = params
        self._gate = EntryGate()
        self._zone: ZoneVersion | None = None  # the newest zone version
        self._candidate: tuple[float, str] | None = None  # the newest candidate version's key
        self._versions = 0
        self._h4_times: list[datetime] = []  # step time of each H4 bar fed to the ZigZag
        self._points: list[Point] = []
        self._shown: dict[int, float] = {}  # H4 index -> the ZigZag value the final view shows
        self._prev: Close | None = None  # the previous daily close
        self._awaiting: ZoneVersion | None = None  # the zone of an entry placed, fill unknown
        self._awaiting_trades = 0
        self._open: ZoneVersion | None = None  # the zone of the position seen open, any depth
        self._child: ZoneVersion | None = None  # the chain's zone: pending, or with an open trade
        self._child_mode: ChainMode | None = None
        self._child_order: int | None = None  # the pending limit's order id
        self._limit_step: datetime | None = None  # the step the limit was placed at
        self._early: EarlyExit | None = None

    def setup(self, ctx: Context) -> None:
        rule, daily_close = ctx.server_time, ctx.daily_close
        if rule is None or daily_close is None:
            raise ValueError(f"{self.type_id} needs a broker profile with a daily_close")
        self._closes = DailyCloses(rule, daily_close)
        point = ctx.instrument.point
        deviation = self.p.zigzag_deviation * point
        self._zz = ZigZag(self.p.zigzag_depth, deviation, self.p.zigzag_backstep)
        self._product, self._unit = PRODUCTS[ctx.instrument.symbol]

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        time = ctx.time
        assert time is not None
        digits = ctx.instrument.digits
        self._follow_position(ctx, digits)
        m1 = [c.bar for c in closed if c.tf is Timeframe.M1]
        self._limit_target(ctx, m1)
        entries: list[tuple[Close, Close]] = []
        chain_cross = False
        closes = self._closes.step(time, m1, self._status(ctx) if m1 else None)
        marker: Marker | None = None
        for close in closes:
            crossing = None
            if self._prev is not None and self._zone is not None:
                crossing = cross(self._prev, close, self._zone)
            if crossing is not None:
                ctx.signal(crossing, close.price)
                if crossing == "true cross":
                    entries.append((self._prev, close))  # type: ignore[arg-type]
            if self._child_mode == "daily" and self._prev is not None and self._child_pending():
                assert self._child is not None
                if cross(self._prev, close, self._child) == "true cross":
                    ctx.signal("chain cross", close.price)
                    chain_cross = True
            if close.valid and close.price is not None:
                text = None if crossing is None else crossing.split()[0].capitalize()
                marker = Marker(close.price, text)
            self._early_exit(ctx, close)
            self._prev = close
        if marker is not None:  # several closes in one step: the newest one's marker
            ctx.record("Daily close", marker)
        for prev, cur in entries:
            self._enter(ctx, prev, cur, digits)
        if chain_cross:
            self._enter_child(ctx, digits)
        for c in closed:
            if c.tf is Timeframe.H4:
                self._h4(ctx, c)

    # --- the calendar and the position -------------------------------------------------------

    def _status(self, ctx: Context) -> str | None:
        row = ctx.dataset(CALENDAR).row(ctx.instrument.symbol)
        return None if row is None else str(row["status"])

    def _follow_position(self, ctx: Context, digits: int) -> None:
        """A flat position after one was open is an exit; a new fill gets its stops (AC-21)."""
        pos = ctx.position
        if self._open is not None and pos is None:
            trade = ctx.trades[-1]
            self._gate.exited(trade.exit_time)
            parent, self._open, self._early = self._open, None, None
            self._after_exit(ctx, trade.exit_reason, parent, digits)
        if self._awaiting is None or ctx.orders:
            return
        zone_ = self._awaiting
        self._awaiting = None
        limit, self._child_order = self._child_order is not None, None
        if pos is None:
            if len(ctx.trades) > self._awaiting_trades:  # filled and out again in one step
                self._gate.filled(zone_)
                self._gate.exited(ctx.trades[-1].exit_time)
                self._after_exit(ctx, ctx.trades[-1].exit_reason, zone_, digits)
            elif limit:  # a child limit rejected at its fill: the chain ends (AC-13)
                self._end_chain()
            return  # else rejected: the version stays unused (6.8)
        self._gate.filled(zone_)
        self._open = zone_
        sl, tp = stops(pos.avg_price, zone_, self.p.take_profit, digits)
        ctx.set_stops(sl, tp)
        after = ctx.position
        if after is None or after.sl != sl:  # the broker refused the stops (AC-22)
            ctx.close()
            ctx.signal("invalid trade geometry", pos.avg_price)
            return
        if self.p.early_exit:
            self._early = EarlyExit(zone_.e50, zone_.direction, pos.opened)

    # --- the chain ---------------------------------------------------------------------------

    def _after_exit(self, ctx: Context, reason: str, parent: ZoneVersion, digits: int) -> None:
        """The trade on `parent` is out: the chain it belonged to ends, and a take profit makes
        the next child (AC-4, AC-6)."""
        self._end_chain()
        if self.p.chain and reason == "take_profit":
            self._make_child(ctx, parent, digits)

    def _make_child(self, ctx: Context, parent: ZoneVersion, digits: int) -> None:
        time = ctx.time
        assert time is not None
        child = child_zone(parent, time)
        price = ctx.bars(Timeframe.M1)[-1].close  # P: the bid close of the step's newest M1 bar
        mode = chain_mode(child, price)
        mz0, mz100 = (f"{round(x, digits):.{digits}f}" for x in (child.mz0, child.mz100))
        text = f"depth {child.depth}, {mode}, MZ0 {mz0}, MZ100 {mz100}"
        ctx.signal("chain zone", round(child.e50, digits), text)
        if mode == "ended":
            ctx.signal("chain target reached", price, "at creation")
            return
        self._child, self._child_mode = child, mode
        if mode == "limit":
            self._place_limit(ctx, child, digits)
        self._record_child(ctx)

    def _end_chain(self) -> None:
        self._child, self._child_mode, self._child_order = None, None, None

    def _place_limit(self, ctx: Context, child: ZoneVersion, digits: int) -> None:
        """The limit retest of a child: at its E50, take profit its MZ0, no stop loss (AC-11)."""
        place = ctx.sell_limit if child.direction == "short" else ctx.buy_limit
        self._awaiting_trades = len(ctx.trades)
        self._awaiting = child
        self._limit_step = ctx.time
        self._child_order = place(round(child.e50, digits), tp=target(child, "mz0", digits))

    def _limit_target(self, ctx: Context, m1: list[Bar]) -> None:
        """A pending child limit whose zone's MZ0 the bid reached first is cancelled (AC-12). The
        placing step's own bars are not looked at (1.2)."""
        child, order = self._child, self._child_order
        if child is None or order is None or self._limit_step == ctx.time:
            return
        if not any(o.id == order for o in ctx.orders):
            return  # filled, or rejected: _follow_position has handled it
        short = child.direction == "short"
        if not any((b.low <= child.mz0) if short else (b.high >= child.mz0) for b in m1):
            return
        ctx.cancel(order)
        digits = ctx.instrument.digits
        ctx.signal("chain target reached", round(child.mz0, digits), "before fill")
        self._awaiting = None
        self._end_chain()

    def _child_pending(self) -> bool:
        """The child has no trade yet: no position of it is seen open and no market order of it
        awaits its fill (AC-10). A pending limit still counts as pending."""
        child = self._child
        if child is None or self._open is child:
            return False
        return self._awaiting is not child or self._child_order is not None

    def _record_child(self, ctx: Context) -> None:
        c = self._child
        if c is not None:
            ctx.record("Chain E50", c.e50)
            ctx.record("Chain zone", Zone(min(c.mz0, c.mz100), max(c.mz0, c.mz100)))

    def _enter_child(self, ctx: Context, digits: int) -> None:
        """A `chain cross` enters at market unless a position or an order is there (AC-15)."""
        child = self._child
        if child is None:  # superseded at this step (AC-18)
            return
        if ctx.position is not None or self._awaiting is not None or ctx.orders:
            return
        self._place(ctx, child, digits)

    def _early_exit(self, ctx: Context, close: Close) -> None:
        if self._early is None or ctx.position is None:
            return
        event = self._early.on_close(close)
        if event is None:
            return
        ctx.signal(event, close.price)
        if event == "early exit":
            ctx.close()
        elif event == "warning reset" and self._early.warned:
            ctx.signal("warning", close.price)

    # --- entry -------------------------------------------------------------------------------

    def _enter(self, ctx: Context, prev: Close, cur: Close, digits: int) -> None:
        zone_ = self._zone
        assert zone_ is not None
        child_limit = self._child_order  # the child's limit is no pending entry here (1.4)
        pending = (self._awaiting is not None and child_limit is None) or any(
            o.id != child_limit for o in ctx.orders
        )
        if not self._gate.allows(zone_, prev, cur, flat=ctx.position is None, pending=pending):
            return
        if self._child_pending():
            if child_limit is not None:
                ctx.cancel(child_limit)
                self._awaiting = None
            ctx.signal("chain superseded", cur.price)
            self._end_chain()
        self._place(ctx, zone_, digits, cur.price)

    def _place(
        self, ctx: Context, zone_: ZoneVersion, digits: int, close: float | None = None
    ) -> None:
        """Place the entry. A regular entry (`close` given) is sized by `risk` against the stop it
        will get (AC-33, AC-34); a chain child keeps the default volume."""
        volume = None
        if close is not None:
            sized = ctx.size(close, round(2 * close - zone_.mz100, digits))
            if sized.volume is None:
                ctx.signal("entry blocked", close, sized.reason)  # AC-17
                return
            volume = sized.volume
        tp = target(zone_, "mz0", digits)
        self._awaiting_trades = len(ctx.trades)
        self._awaiting = zone_
        if zone_.direction == "short":
            ctx.sell(volume=volume, tp=tp)
        else:
            ctx.buy(volume=volume, tp=tp)

    # --- H4: ZigZag and zones ----------------------------------------------------------------

    def _h4(self, ctx: Context, c: ClosedBar) -> None:
        time = ctx.time
        assert time is not None
        index = len(self._h4_times)
        self._h4_times.append(time)
        zz = self._zz
        zz.update(c.bar.high, c.bar.low)
        cand = zz.candidate
        if cand is not None and (cand.price, cand.kind) != self._candidate:
            self._candidate = (cand.price, cand.kind)
            self._versions += 1
            ctx.record("ZigZag", cand.price)
            self._shown[index] = cand.price
            self._new_zone(ctx, cand, time)
        self._revise(ctx, index)
        z = self._zone
        if z is not None:
            ctx.record("E50", z.e50)
            ctx.record("MZ0", z.mz0)
            ctx.record("MZ100", z.mz100)
            ctx.record("Margin zone", Zone(min(z.mz0, z.mz100), max(z.mz0, z.mz100)))
        if self._child is not None and self._child.known != time:  # recorded at creation
            self._record_child(ctx)

    def _new_zone(self, ctx: Context, cand: Point, time: datetime) -> None:
        row = ctx.dataset(MARGINS).row(self._product)
        mm = None if row is None else float(row["margin"])  # type: ignore[arg-type]
        made = zone(self._versions, cand, mm, self._unit, time)
        if made is not None:
            self._zone = made

    def _revise(self, ctx: Context, index: int) -> None:
        """Set the final `ZigZag` value of every step whose point moved, appeared or went (AC-6)."""
        zz = self._zz
        start = zz.recalc_start
        old, new = self._points, zz.points
        before = {p.index: p.price for p in _tail(old, start)}
        after = {p.index: p.price for p in _tail(new, start)}
        self._points = new
        for i in sorted(before.keys() | after.keys() | {index}):
            want = after.get(i)
            if self._shown.get(i) == want:
                continue
            ctx.revise("ZigZag", self._h4_times[i], want)
            if want is None:
                self._shown.pop(i, None)
            else:
                self._shown[i] = want


def _tail(points: list[Point], start: int) -> list[Point]:
    """The points from bar `start` on; the list is ordered by index."""
    i = len(points)
    while i and points[i - 1].index >= start:
        i -= 1
    return points[i:]
