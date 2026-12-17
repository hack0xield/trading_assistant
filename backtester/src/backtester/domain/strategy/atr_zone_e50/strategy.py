"""`atr_zone_e50` version 2: zones from an ATR ZigZag on H4, a two-close E50 signal on H1, a
limit entry at E50 with its stops, cancelled at MZ0 or by a new zone (B1-atr-zone-e50 AC-7 to
AC-29, D-1 to D-7). Version 2 holds several orders and positions up to `max_positions`, skips
signals on the first anchor updates and names each zone version's update number (B1-atr-zone-e50-
variant-d AC-2 to AC-15). Source: `docs/strategies/atr_zone_e50/README.md` section 3.

Each step runs in a fixed order (AC-21): the step's M1 bars (the MZ0 cancel, a new fill), then
the H4 close (new zone versions), then the H1 close (the signal and the entry).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import Field

from backtester.domain.indicators.atr_zigzag import AtrZigZag, Candidate
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.atr_zone_e50.rules import (
    AnchorUpdates,
    Baseline,
    TakeProfit,
    ZoneVersion,
    allows,
    order_prices,
    reached_mz0,
    zone,
)
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.elements import ChartElement, Marker, Zone
from backtester.domain.strategy.params import StrategyParams


class AtrZoneE50Params(StrategyParams):
    atr_period: int = Field(
        14,
        ge=2,
        le=200,
        description="H4 bars in the Wilder ATR",
        json_schema_extra={"x-category": "Entry"},
    )
    zz_mult: float = Field(
        2.0,
        ge=0.5,
        le=10.0,
        description="ATRs a close must move beyond the candidate to start a new ZigZag swing",
        json_schema_extra={"x-category": "Entry"},
    )
    near_atr: float = Field(
        2.0,
        ge=0.1,
        le=10.0,
        description="ATRs from the anchor to the zone's near boundary MZ0",
        json_schema_extra={"x-category": "Entry"},
    )
    far_atr: float = Field(
        2.5,
        ge=0.1,
        le=10.0,
        description="ATRs from the anchor to the zone's far boundary MZ100; above near_atr",
        json_schema_extra={"x-category": "Entry"},
    )
    direction: Literal["short", "long", "both"] = Field(
        "short",
        description="Trade short zones (from highs), long zones (from lows) or both",
        json_schema_extra={"x-category": "Entry"},
    )
    max_positions: int = Field(
        1,
        ge=0,
        le=100,
        description="Most open positions and pending entry orders together; 0 for no limit",
        json_schema_extra={"x-category": "Entry"},
    )
    skip_anchor_updates: int = Field(
        0,
        ge=0,
        le=20,
        description="Signals on anchor updates 1 to this number place no order; 0 skips none",
        json_schema_extra={"x-category": "Entry"},
    )
    take_profit: TakeProfit = Field(
        "mz50",
        description="Take profit at the zone's MZ0, MZ50 or MZ100",
        json_schema_extra={"x-category": "Exit"},
    )
    sl_fraction: float = Field(
        0.70,
        ge=0.1,
        le=3.0,
        description="Stop loss beyond E50 by this fraction of the E50 to MZ100 distance",
        json_schema_extra={"x-category": "Exit"},
    )


@dataclass(frozen=True)
class _Order:
    """A pending entry order: its ID, zone, limit price, step placed at and the trades before."""

    id: int
    zone: ZoneVersion
    price: float
    placed: datetime
    trades: int


class AtrZoneE50(Strategy):
    type_id = "atr_zone_e50"
    version = 2
    description = (
        "Zones from an ATR ZigZag on H4; a limit at the zone's E50 after two H1 closes across it"
    )
    Params = AtrZoneE50Params
    timeframe_count = (3, 3)
    required_timeframes = (Timeframe.M1, Timeframe.H1, Timeframe.H4)
    default_datasets = ()
    needs_daily_close = False
    sizes_by_risk = True
    supports_hedging = True  # vd AC-2

    @classmethod
    def chart_elements(cls, params: StrategyParams) -> list[ChartElement]:
        return [
            ChartElement("E50", "line"),
            ChartElement("MZ0", "line"),
            ChartElement("MZ50", "line"),
            ChartElement("MZ100", "line"),
            ChartElement("ZigZag", "line"),
            ChartElement("ATR zone", "zone"),
            ChartElement("Anchor", "marker"),
        ]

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
        if isinstance(params, AtrZoneE50Params) and params.far_atr <= params.near_atr:
            return "params", "far_atr must be above near_atr"  # AC-27
        if (
            isinstance(params, AtrZoneE50Params)
            and params.max_positions != 1
            and account_mode != "hedging"
        ):
            return "params", "max_positions other than 1 needs account.mode hedging"  # vd AC-3
        return None

    def __init__(self, params: AtrZoneE50Params) -> None:
        super().__init__(params)
        self.p = params
        self._zz = AtrZigZag(params.atr_period, params.zz_mult)  # from the run's first H4 bar
        self._zone: ZoneVersion | None = None  # the active zone version
        self._baseline = Baseline()
        self._updates = AnchorUpdates()
        self._orders: list[_Order] = []
        self._point: tuple[datetime, int] | None = None  # the shown ZigZag point: step, swing

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        m1 = [c.bar for c in closed if c.tf is Timeframe.M1]
        for order in list(self._orders):
            self._follow_order(ctx, order, m1)
        for c in closed:
            if c.tf is Timeframe.H4:
                self._h4(ctx, c)
        for c in closed:
            if c.tf is Timeframe.H1:
                self._h1(ctx, c)

    # --- (1) M1: the pending order -----------------------------------------------------------

    def _follow_order(self, ctx: Context, order: _Order, m1: list[Bar]) -> None:
        """A pending order whose bid reached MZ0 is cancelled (AC-17, vd AC-11); an order that
        left is filled, rejected or cancelled by the engine, and a fill on a bar that reached MZ0
        is recorded (AC-19, vd AC-13). Each order is followed alone."""
        zone_ = order.zone
        if any(o.id == order.id for o in ctx.orders):
            if any(b.time_utc >= order.placed and reached_mz0(b, zone_) for b in m1):
                ctx.cancel(order.id)
                ctx.signal("cancelled at MZ0", round(zone_.mz0, ctx.instrument.digits))
                self._orders.remove(order)
            return
        self._orders.remove(order)
        fill = self._fill(ctx, order)
        if fill is None:
            return  # rejected (6.7) or ended with the run
        fill_time, fill_price = fill
        if any(b.time_utc == fill_time and reached_mz0(b, zone_) for b in m1):
            ctx.signal("MZ0 and E50 in one bar", fill_price)  # D-5

    @staticmethod
    def _fill(ctx: Context, order: _Order) -> tuple[datetime, float] | None:
        """The time and price of the order's fill: the open position or closed trade carrying its
        ID (1.3); a netting trade has no position ID, so one closed since the order counts."""
        for pos in ctx.positions:
            if pos.id == order.id and pos.opened >= order.placed:
                return pos.opened, pos.avg_price
        for t in ctx.trades[order.trades :]:
            if t.position_id in (order.id, None):
                return t.entry_time, t.entry_price
        return None

    # --- (2) H4: ZigZag and zones ------------------------------------------------------------

    def _h4(self, ctx: Context, c: ClosedBar) -> None:
        time = ctx.time
        assert time is not None
        made = self._zz.update(c.bar.high, c.bar.low, c.bar.close)
        updates = []
        for cand in made:
            update = self._updates.next(cand.side)
            updates.append(update)
            self._new_zone(ctx, zone(cand, self.p.near_atr, self.p.far_atr, time, update))
        if made:
            self._anchor(ctx, made, updates, time)
        z = self._zone
        if z is not None:  # AC-23
            ctx.record("E50", z.e50)
            ctx.record("MZ0", z.mz0)
            ctx.record("MZ50", z.mz50)
            ctx.record("MZ100", z.mz100)
            ctx.record("ATR zone", Zone(min(z.mz0, z.mz100), max(z.mz0, z.mz100)))

    def _new_zone(self, ctx: Context, made: ZoneVersion) -> None:
        """A new version replaces the active zone, clears the baseline and cancels every
        pending order, whatever its side (AC-8, AC-18, vd AC-12)."""
        self._zone = made
        self._baseline.clear()
        for order in self._orders:
            if any(o.id == order.id for o in ctx.orders):
                ctx.cancel(order.id)
                ctx.signal("cancelled by new zone", order.price)
        self._orders = []

    def _anchor(
        self, ctx: Context, made: list[Candidate], updates: list[int], time: datetime
    ) -> None:
        """One `Anchor` and one `ZigZag` value at the later candidate; a candidate replacing an
        earlier one of its swing removes that one's final value (AC-24, AC-25, 6.13, vd AC-15)."""
        last = made[-1]
        text = ", ".join(f"v{c.version} {c.side} u{u}" for c, u in zip(made, updates, strict=True))
        ctx.record("Anchor", Marker(last.price, text))
        ctx.record("ZigZag", last.price)
        shown = self._point
        if shown is not None and shown[1] == made[0].swing:
            ctx.revise("ZigZag", shown[0], None)
        self._point = (time, last.swing)

    # --- (3) H1: the signal and the entry ----------------------------------------------------

    def _h1(self, ctx: Context, c: ClosedBar) -> None:
        z = self._zone
        if z is None or not allows(self.p.direction, z.side) or c.close_utc <= z.known:
            return  # AC-10, AC-14
        close = c.bar.close
        if self._baseline.on_close(close, z):
            text = f"v{z.version} u{z.update}: {self._enter(ctx, z)}"  # vd AC-6
            ctx.signal("E50 cross", close, text)  # AC-12

    def _enter(self, ctx: Context, z: ZoneVersion) -> str:
        """Place the limit unless the update filter or the position limit blocks it; the outcome's
        text (AC-13, AC-15, AC-16, vd AC-7 to AC-9). The filter comes first (6.3)."""
        skip = self.p.skip_anchor_updates
        if 1 <= z.update <= skip:
            return f"blocked: anchor update {z.update}"
        limit = self.p.max_positions
        positions = ctx.positions
        if limit != 0 and len(positions) + len(ctx.orders) >= limit:
            return "blocked: position open" if positions else "blocked: order pending"
        digits = ctx.instrument.digits
        price, sl, tp = order_prices(z, self.p.sl_fraction, self.p.take_profit, digits)
        sized = ctx.size(price, sl)
        if sized.volume is None:
            return f"entry blocked: {sized.reason}"
        place = ctx.sell_limit if z.side == "short" else ctx.buy_limit
        time = ctx.time
        assert time is not None
        tag = f"v{z.version} u{z.update}"  # vd AC-10
        order_id = place(price, volume=sized.volume, sl=sl, tp=tp, tag=tag)
        self._orders.append(_Order(order_id, z, price, time, len(ctx.trades)))
        return "limit placed"
