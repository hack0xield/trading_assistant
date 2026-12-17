"""`atr_zone_e50` on the engine, on a sparse synthetic XAUUSD series (B1-atr-zone-e50 AC-8 to
AC-10, AC-12 to AC-29, AC-34, 6.2 to 6.9, 6.13, D-4, D-5).

Server time is UTC. One M1 bar opens each hour from Monday 2026-01-05 00:00 (hour `h` is the
bar at `T0 + h` hours), so each H1 bar is one M1 bar and closes at the next hour; a test adds M1
bars inside an hour with `extra`. H4 bar `k` is hours `4k..4k+3` and closes at hour `4k + 4`.
The run uses `atr_period` 4 and no spread. The dollar numbers:

* H4 bars 0 to 4 span 2000 to 2008 and close at 2004, bar 5 spans 2004 to 2012, bar 6 2012 to
  2020 and closes at 2020: each true range is 8, so the Wilder ATR stays 8. Bar 4 is the first
  with index 4 or above and an ATR: its close 2004 is the seed. Bar 6 closes 16 = 2 × 8 above
  it: an up swing, candidate A = 2020 with ATR 8, version 1, a short zone known at hour 28.
* Zone v1: MZ0 = 2020 − 2 × 8 = 2004, MZ100 = 2020 − 2.5 × 8 = 2000, MZ50 = 2002,
  E50 = 2011. With `sl_fraction` 0.7 the stop is 2011 + 0.7 × 11 = 2018.7; take profit MZ50 2002.
* A close at or below 2004 reverses the swing (2020 − 2 × 8), the same price as MZ0.
* `mirror` reflects every price around 2010 (p → 4020 − p): a long zone with A = 2000,
  MZ0 = 2016, MZ100 = 2020, MZ50 = 2018, E50 = 2009, stop 2001.3, take profit 2018.
"""

import random
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from functools import cache

import pytest

from backtester.app.engine import EngineResult, run_engine
from backtester.domain.execution.costs import AccountSettings, CostSettings
from backtester.domain.market.bars import BarBuilder, ClosedBar
from backtester.domain.market.broker import Bar, ServerTimeRule, run_range
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.m1 import M1Columns
from backtester.domain.market.steps import steps
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.atr_zone_e50.strategy import AtrZoneE50, AtrZoneE50Params
from backtester.domain.strategy.config import config_schema
from backtester.domain.strategy.elements import ChartElement
from backtester.domain.strategy.parts.sizing import Sizing, VolumeRules

RULE = ServerTimeRule(zone="UTC")
XAU = Instrument("XAUUSD", 2, 100.0, "USD")
M1, H1, H4 = Timeframe.M1, Timeframe.H1, Timeframe.H4
T0 = datetime(2026, 1, 5, tzinfo=UTC)  # a Monday
FAR = datetime(2030, 1, 1, tzinfo=UTC)
NO_SPREAD = CostSettings(0)
A, MZ0, MZ50, MZ100, E50, SL = 2020.0, 2004.0, 2002.0, 2000.0, 2011.0, 2018.7
ZONE_KNOWN = 28  # the hour H4 bar 6 closes

OHLC = tuple[float, float, float, float]
Price = float | OHLC | None


def at(hour: int, minute: int = 0) -> datetime:
    return T0 + timedelta(hours=hour, minutes=minute)


def _prelude() -> dict[int, OHLC]:
    out: dict[int, OHLC] = {}
    for k in range(5):  # H4 bars 0..4: 2000..2008, close 2004
        out[4 * k] = (2004, 2008, 2000, 2004)
        for h in range(4 * k + 1, 4 * k + 4):
            out[h] = (2004,) * 4
    out[20] = (2004, 2012, 2004, 2008)  # H4 bar 5: 2004..2012, close 2012
    for h in (21, 22, 23):
        out[h] = (2012,) * 4
    out[24] = (2012, 2020, 2012, 2016)  # H4 bar 6: 2012..2020, close 2020
    out[25], out[26], out[27] = (2018,) * 4, (2019,) * 4, (2020,) * 4
    return out


PRELUDE = _prelude()


def series(
    after: Mapping[int, Price],
    extra: Mapping[tuple[int, int], OHLC] | None = None,
    *,
    end: int = 48,
    mirror: bool = False,
) -> list[Bar]:
    """The prelude, then from hour 28 to `end` one bar an hour: `after[h]` a flat price, an OHLC,
    or None for no bar; an hour not given repeats the last hourly close, flat. `extra` adds M1
    bars at `(hour, minute)`."""
    bars: dict[datetime, OHLC] = {at(h): v for h, v in PRELUDE.items()}
    level = 2020.0
    for h in range(28, end):
        v = after.get(h, level)
        if v is None:
            continue
        ohlc = (v,) * 4 if isinstance(v, float | int) else v
        bars[at(h)] = ohlc  # type: ignore[assignment]
        level = ohlc[3]  # type: ignore[index]
    for (h, m), v in (extra or {}).items():
        bars[at(h, m)] = v
    out = []
    for t in sorted(bars):
        o, hi, lo, c = bars[t]
        if mirror:
            o, hi, lo, c = 4020 - o, 4020 - lo, 4020 - hi, 4020 - c
        out.append(Bar(t, float(o), float(hi), float(lo), float(c), 1, 0))
    return out


def bars_of(m1: list[Bar]) -> dict[Timeframe, list[ClosedBar]]:
    out = {}
    for tf in (M1, H1, H4):
        builder = BarBuilder(tf, RULE)
        builder.add(m1)
        out[tf] = builder.closed()
    return out


def run(
    m1: list[Bar],
    *,
    cut: datetime | None = None,
    sizing: Sizing | None = None,
    mode: str = "netting",
    **params: object,
) -> EngineResult:
    """The strategy on `m1` with no dataset and no daily close (AC-29); with `cut`, only what
    closed by that time (a run stopped there)."""
    params = {"atr_period": 4, **params}
    bars = bars_of(m1)
    if cut is not None:
        bars = {tf: [c for c in cs if c.close_utc <= cut] for tf, cs in bars.items()}
        m1 = [b for b in m1 if b.time_utc + M1.bar <= cut]
    kept, run_steps = steps(bars, FAR)
    columns = M1Columns(RULE)
    columns.add(m1)
    last = RULE.to_server(m1[-1].time_utc).date()
    p = AtrZoneE50Params(**params)  # type: ignore[arg-type]
    return run_engine(
        AtrZoneE50(p),
        kept,
        run_steps,
        XAU,
        sizing or Sizing(),
        NO_SPREAD,
        0,
        random.Random,
        {},
        AtrZoneE50.chart_elements(p),
        m1=columns,
        period_end=run_range(RULE, last, last)[1],
        rule=RULE,
        rules_at=lambda _: VolumeRules(100.0, 0.01, 0.01),
        account=AccountSettings(mode=mode),  # type: ignore[arg-type]
    )


def rows(r: EngineResult, name: str, view: str = "used") -> list:
    return [x for x in r.elements if x.name == name and x.view == view]


def value_at(r: EngineResult, name: str, time: datetime, view: str = "used"):
    [row] = [x for x in rows(r, name, view) if x.time == time]
    return row


def signals(r: EngineResult) -> list[tuple]:
    return [(s.time, s.name, s.price, s.text) for s in r.signals]


def limits(r: EngineResult) -> list[tuple]:
    return [
        (e.time, e.event, e.side, e.price, e.sl, e.tp, e.fill_price, e.reason)
        for e in r.orders
        if e.type == "limit"
    ]


CROSS = (at(30), "E50 cross", 2010.0, "v1 u1: limit placed")

# Hour 28 closes at 2016 (the baseline), hour 29 at 2010, below E50: the cross at hour 30.
SIGNAL = {28: 2016.0, 29: 2010.0}
# Then a bar at 30:30 reaches 2011.5 and fills the limit at 2011; hour 32 reaches 2001 and the
# take profit 2002.
FILL = {(30, 30): (2010.0, 2011.5, 2010.0, 2011.0)}
BASE = {**SIGNAL, 30: 2010.0, 31: 2008.0, 32: (2008.0, 2008.0, 2001.0, 2005.0), 33: 2006.0}


@cache
def base() -> EngineResult:
    return run(series(BASE, FILL))


# AC-22, AC-26 to AC-29


def test_the_type_declares_its_lines_zone_and_marker() -> None:
    assert AtrZoneE50.chart_elements(AtrZoneE50Params()) == [
        ChartElement("E50", "line"),
        ChartElement("MZ0", "line"),
        ChartElement("MZ50", "line"),
        ChartElement("MZ100", "line"),
        ChartElement("ZigZag", "line"),
        ChartElement("ATR zone", "zone"),
        ChartElement("Anchor", "marker"),
    ]


def test_the_parameter_schema_names_types_ranges_defaults_and_categories() -> None:
    schema = config_schema(AtrZoneE50)
    ref = schema["properties"]["params"]["$ref"].removeprefix("#/$defs/")
    params = schema["$defs"][ref]["properties"]
    assert set(params) == {
        "atr_period",
        "zz_mult",
        "near_atr",
        "far_atr",
        "direction",
        "max_positions",
        "skip_anchor_updates",
        "take_profit",
        "sl_fraction",
    }
    assert params["atr_period"]["type"] == "integer"
    for name, (default, low, high) in {
        "atr_period": (14, 2, 200),
        "zz_mult": (2.0, 0.5, 10),
        "near_atr": (2.0, 0.1, 10),
        "far_atr": (2.5, 0.1, 10),
        "sl_fraction": (0.70, 0.1, 3.0),
    }.items():
        p = params[name]
        assert (p["default"], p["minimum"], p["maximum"]) == (default, low, high), name
    assert params["direction"]["enum"] == ["short", "long", "both"]
    assert params["direction"]["default"] == "short"
    assert params["take_profit"]["enum"] == ["mz0", "mz50", "mz100"]
    assert params["take_profit"]["default"] == "mz50"
    for name in (
        "atr_period",
        "zz_mult",
        "near_atr",
        "far_atr",
        "direction",
        "max_positions",
        "skip_anchor_updates",
    ):
        assert params[name]["x-category"] == "Entry"
    for name in ("take_profit", "sl_fraction"):
        assert params[name]["x-category"] == "Exit"
    assert all(p["description"] for p in params.values())


def test_far_atr_not_above_near_atr_is_a_params_problem() -> None:
    def problem(**params: float) -> tuple[str, str] | None:
        return AtrZoneE50.config_problem(
            ["XAUUSD"],
            [],
            risk_mode="fixed",
            account_mode="netting",
            params=AtrZoneE50Params(**params),
        )

    assert problem(near_atr=2.5, far_atr=2.5) == ("params", "far_atr must be above near_atr")
    assert problem(near_atr=3.0, far_atr=2.5) == ("params", "far_atr must be above near_atr")
    assert problem() is None
    assert (
        AtrZoneE50.config_problem(
            ["EURUSD"],
            [],
            risk_mode="money",
            account_mode="netting",
            params=AtrZoneE50Params(),
        )
        is None
    )  # any symbol, sizing by risk


def test_the_type_needs_m1_h1_h4_and_no_dataset_or_daily_close() -> None:
    assert AtrZoneE50.required_timeframes == (M1, H1, H4)
    assert AtrZoneE50.timeframe_count == (3, 3)
    assert AtrZoneE50.default_datasets == ()
    assert AtrZoneE50.needs_daily_close is False
    assert AtrZoneE50.sizes_by_risk is True
    assert (AtrZoneE50.type_id, AtrZoneE50.version) == ("atr_zone_e50", 2)


# AC-23, AC-24


def test_lines_and_zone_follow_the_active_zone_at_each_h4_close() -> None:
    r = base()
    known = at(ZONE_KNOWN)
    assert min(x.time for x in rows(r, "E50")) == known  # no zone before the first version
    for name, want in {"E50": E50, "MZ0": MZ0, "MZ50": MZ50, "MZ100": MZ100}.items():
        assert value_at(r, name, known).value == pytest.approx(want), name
    zone = value_at(r, "ATR zone", known)
    assert (zone.low, zone.high) == (pytest.approx(MZ100), pytest.approx(MZ0))
    h4_closes = {at(h) for h in range(ZONE_KNOWN, 49, 4)}
    for name in ("E50", "MZ0", "MZ50", "MZ100", "ATR zone"):
        assert {x.time for x in rows(r, name)} == h4_closes, name
    assert value_at(r, "E50", at(44)).value == pytest.approx(E50)


def test_a_new_version_records_one_anchor_and_one_zigzag_value_at_its_price() -> None:
    r = base()
    [anchor] = rows(r, "Anchor")
    assert (anchor.time, anchor.value, anchor.text) == (at(ZONE_KNOWN), A, "v1 short u1")
    assert [(x.time, x.value) for x in rows(r, "ZigZag")] == [(at(ZONE_KNOWN), A)]
    assert rows(r, "ZigZag", "final") == []


# AC-12, AC-13, AC-15, AC-20, D-4


def test_a_cross_places_a_sell_limit_at_e50_carrying_its_stops() -> None:
    r = base()
    assert signals(r) == [CROSS]
    assert limits(r) == [
        (at(30), "placed", "sell", E50, SL, MZ50, None, None),
        (at(30, 30), "filled", "sell", E50, SL, MZ50, E50, None),
    ]
    [trade] = r.trades
    assert (trade.direction, trade.entry_time, trade.entry_price) == (-1, at(30, 30), E50)
    assert (trade.exit_time, trade.exit_reason, trade.exit_price) == (at(32), "take_profit", MZ50)
    assert (trade.initial_sl, trade.initial_tp) == (SL, MZ50)


@pytest.mark.parametrize(
    ("take_profit", "sl_fraction", "tp", "sl"),
    [("mz0", 1.0, MZ0, 2022.0), ("mz100", 0.7, MZ100, SL), ("mz50", 0.5, MZ50, 2016.5)],
)
def test_take_profit_and_sl_fraction_set_the_limits_stops(
    take_profit: str, sl_fraction: float, tp: float, sl: float
) -> None:
    r = run(series(SIGNAL, end=31), take_profit=take_profit, sl_fraction=sl_fraction)
    assert limits(r)[0] == (at(30), "placed", "sell", E50, sl, tp, None, None)


def test_without_a_target_reached_the_position_closes_only_at_the_end_of_the_run() -> None:
    r = run(series({**SIGNAL, 30: 2010.0, 31: 2008.0}, FILL))
    [trade] = r.trades
    assert trade.exit_reason == "end_of_run"
    assert [e for e in r.orders if e.type == "position" and e.event == "changed"] == []


def test_the_baseline_clears_after_a_cross_and_a_cross_with_a_position_open_is_blocked() -> None:
    # After the fill, hour 31 closes at 2016 (the new baseline) and hour 32 at 2010.
    r = run(series({**SIGNAL, 30: 2010.0, 31: 2016.0, 32: 2010.0}, FILL))
    assert signals(r) == [CROSS, (at(33), "E50 cross", 2010.0, "v1 u1: blocked: position open")]
    assert len([e for e in r.orders if e.event == "placed"]) == 1


def test_a_cross_with_the_order_still_pending_is_blocked() -> None:
    # far_atr 2.5005 puts E50 at 2010.999 and the limit, rounded, at 2011.00: a close at
    # 2010.9995 lies above E50 without filling the limit.
    after = {28: 2016.0, 29: 2010.5, 30: 2010.9995, 31: 2010.5}
    r = run(series(after), far_atr=2.5005)
    assert [s[1:] for s in signals(r)] == [
        ("E50 cross", 2010.5, "v1 u1: limit placed"),
        ("E50 cross", 2010.5, "v1 u1: blocked: order pending"),
    ]
    assert [s[0] for s in signals(r)] == [at(30), at(32)]
    assert limits(r)[0][3] == 2011.0
    assert [e[1] for e in limits(r)] == ["placed", "cancelled"]  # by the end of the run


# AC-16


def test_a_money_risk_sizes_the_limit_against_e50_and_its_stop() -> None:
    # 1,540 / ((2018.7 - 2011) x 100) = 2.0 lots
    r = run(series(SIGNAL, end=31), sizing=Sizing("money", None, None, 1540.0))
    [placed] = [e for e in r.orders if e.event == "placed"]
    assert placed.volume == pytest.approx(2.0)


def test_a_size_with_no_volume_places_no_order_and_says_why() -> None:
    r = run(series(SIGNAL, end=31), sizing=Sizing("money", None, None, 1.0))
    assert signals(r) == [(at(30), "E50 cross", 2010.0, "v1 u1: entry blocked: below min volume")]
    assert r.orders == []


# AC-10, AC-11, 6.2 to 6.4


def test_the_h1_close_at_the_zones_own_time_does_not_count() -> None:
    # Hour 27's close 2020 is known at hour 28 with the zone; counted, it would make hour 28's
    # close 2010 a cross at hour 29.
    r = run(series({28: 2010.0, 29: 2016.0, 30: 2010.0}, end=32))
    assert [s[:2] for s in signals(r)] == [(at(31), "E50 cross")]


def test_a_gap_between_h1_closes_keeps_the_pair() -> None:
    # No bar from hour 29 to hour 40: the baseline 2016 of hour 29 pairs with hour 41's close.
    after: dict[int, Price] = {28: 2016.0, **dict.fromkeys(range(29, 41)), 41: 2010.0}
    r = run(series(after, end=43))
    assert [s[:3] for s in signals(r)] == [(at(42), "E50 cross", 2010.0)]


def test_a_close_exactly_at_e50_is_no_cross_and_becomes_the_baseline() -> None:
    r = run(series({28: 2016.0, 29: E50, 30: 2010.0, 31: 2016.0, 32: 2010.0}, end=34))
    assert [s[:2] for s in signals(r)] == [(at(33), "E50 cross")]


# AC-17, AC-19, D-5, 6.7


def test_a_bid_low_at_mz0_cancels_the_pending_order() -> None:
    r = run(series({**SIGNAL, 30: (2010.0, 2010.0, MZ0, 2006.0), 31: 2006.0}, end=33))
    assert signals(r)[1:] == [(at(30, 1), "cancelled at MZ0", MZ0, None)]
    assert limits(r)[1][:2] == (at(30, 1), "cancelled")
    assert limits(r)[1][-1] == "strategy"


def test_a_bid_low_just_above_mz0_leaves_the_order_pending() -> None:
    r = run(series({**SIGNAL, 30: (2010.0, 2010.0, 2004.01, 2006.0), 31: 2006.0}, end=33))
    assert signals(r) == [CROSS]
    assert [e[1] for e in limits(r)] == ["placed", "cancelled"]
    assert limits(r)[1][-1] == "end_of_run"


def test_a_long_zone_mirrors_the_short_one() -> None:
    # 6.6 of the README: a buy limit at E50 2009, stop 2001.3, target 2018; a bid high at MZ0
    # 2016 cancels it.
    after = {**SIGNAL, 30: (2010.0, 2010.0, MZ0, 2006.0), 31: 2006.0}
    r = run(series(after, end=33, mirror=True), direction="long")
    assert signals(r) == [
        (at(30), "E50 cross", 2010.0, "v1 u1: limit placed"),
        (at(30, 1), "cancelled at MZ0", 2016.0, None),
    ]
    assert limits(r)[0] == (at(30), "placed", "buy", 2009.0, 2001.3, 2018.0, None, None)
    assert value_at(r, "Anchor", at(ZONE_KNOWN)).text == "v1 long u1"
    assert value_at(r, "ATR zone", at(ZONE_KNOWN)).low == pytest.approx(2016.0)


def test_a_fill_on_a_bar_that_also_reached_mz0_is_kept_and_recorded() -> None:
    fill_and_mz0 = {(30, 30): (2010.0, E50, MZ0, 2005.0)}
    after = {**SIGNAL, 30: 2010.0, 31: 2005.0, 32: (2005.0, 2005.0, 2001.0, 2003.0)}
    r = run(series(after, fill_and_mz0, end=34))
    assert signals(r) == [CROSS, (at(30, 31), "MZ0 and E50 in one bar", E50, None)]
    assert [e[1] for e in limits(r)] == ["placed", "filled"]
    [trade] = r.trades
    assert (trade.entry_time, trade.exit_reason) == (at(30, 30), "take_profit")


def test_a_fill_closed_by_its_stop_in_a_bar_that_also_reached_mz0_is_recorded() -> None:
    # The bar at 30:30 fills the limit at E50 2011, reaches the stop 2018.7 and MZ0 2004 but
    # not the take profit 2002: the position is gone when the strategy sees the bar.
    fill_stop_and_mz0 = {(30, 30): (2010.0, 2019.0, MZ0, 2015.0)}
    r = run(series({**SIGNAL, 30: 2010.0, 31: 2015.0}, fill_stop_and_mz0, end=33))
    assert signals(r) == [CROSS, (at(30, 31), "MZ0 and E50 in one bar", E50, None)]
    assert [e[1] for e in limits(r)] == ["placed", "filled"]
    [trade] = r.trades
    assert (trade.entry_time, trade.entry_price) == (at(30, 30), E50)
    assert (trade.exit_time, trade.exit_reason) == (at(30, 30), "stop_loss")


def test_a_gap_open_above_the_stop_is_rejected_and_the_next_cross_places_again() -> None:
    gap = {(30, 30): (2020.0, 2020.0, 2016.0, 2016.0)}
    r = run(series({**SIGNAL, 30: 2010.0, 31: 2010.0}, gap, end=34))
    assert limits(r)[1] == (at(30, 30), "rejected", "sell", E50, SL, MZ50, None, "invalid_stops")
    assert signals(r) == [CROSS, (at(32), "E50 cross", 2010.0, "v1 u1: limit placed")]
    assert r.trades == []


def test_a_cross_at_the_last_step_places_a_limit_the_run_end_cancels() -> None:
    # 6.6: the last step is hour 32, where H1 bar 31 and H4 bar 7 close; hour 31 closes at 2010.
    r = run(series({28: 2016.0, 31: 2010.0}, end=32))
    assert signals(r) == [(at(32), "E50 cross", 2010.0, "v1 u1: limit placed")]
    assert [(e[0], e[1], e[-1]) for e in limits(r)] == [
        (at(32), "placed", None),
        (at(32), "cancelled", "end_of_run"),
    ]


# AC-8, AC-18, AC-20, AC-25, 6.8, 6.9


def test_a_new_version_cancels_the_pending_order_and_replaces_its_swings_point() -> None:
    # Hour 28 reaches 2023 before the cross: H4 bar 7 (hours 28 to 31) closes at hour 32 with
    # a new high, version 2 of the same swing, after the limit was placed at hour 30.
    # Its ATR: TR = 2023 - 2010 = 13, so 8 + (13 - 8) / 4 = 9.25.
    after = {28: (2016.0, 2023.0, 2016.0, 2016.0), 29: 2010.0, 30: 2010.0, 31: 2010.0}
    r = run(series(after, end=36))
    assert signals(r) == [CROSS, (at(32), "cancelled by new zone", E50, None)]
    assert limits(r)[1][:2] == (at(32), "cancelled")
    anchor = value_at(r, "Anchor", at(32))
    assert (anchor.value, anchor.text) == (2023.0, "v2 short u2")
    assert value_at(r, "ZigZag", at(32)).value == 2023.0
    assert value_at(r, "ZigZag", at(ZONE_KNOWN), "final").value is None
    mz50 = 2023 - 2.25 * 9.25
    assert value_at(r, "E50", at(32)).value == pytest.approx((2023 + mz50) / 2)


def test_a_zone_of_the_other_side_cancels_a_pending_order_and_trades_nothing() -> None:
    # 6.9: near_atr 2.2 puts MZ0 at 2002.4 and E50 at 2010.2, so H4 bar 7 can close at 2003,
    # reversing the swing (2020 - 16 = 2004), without the bid reaching MZ0 first.
    after = {**SIGNAL, 30: 2010.0, 31: (2010.0, 2010.0, 2003.0, 2003.0), 34: 2012.0, 35: 2016.0}
    r = run(series(after, end=40), near_atr=2.2, far_atr=2.7)
    assert signals(r) == [
        (at(30), "E50 cross", 2010.0, "v1 u1: limit placed"),
        (at(32), "cancelled by new zone", 2010.2, None),
    ]
    assert value_at(r, "Anchor", at(32)).text == "v2 long u1"
    assert [e[1] for e in limits(r)] == ["placed", "cancelled"]


def test_an_open_position_keeps_its_stops_when_a_zone_of_the_other_side_comes() -> None:
    # 6.8, direction both: H4 bar 8 (hours 32 to 35) closes at 2003, a long version 2 with
    # A = 2003 and ATR 9 + (5 - 9) / 4 = 8: E50 = 2003 + 9 = 2012. Its cross at hour 38 is
    # blocked by the short position, which then exits at its own take profit.
    after = {
        **SIGNAL,
        30: 2010.0,
        31: 2008.0,
        32: (2008.0, 2008.0, 2003.0, 2003.0),
        37: 2013.0,
        38: (2013.0, 2013.0, 2001.0, 2001.0),
    }
    r = run(series(after, FILL, end=44), direction="both")
    assert value_at(r, "Anchor", at(36)).text == "v2 long u1"
    assert value_at(r, "E50", at(36)).value == pytest.approx(2012.0)
    assert signals(r) == [CROSS, (at(38), "E50 cross", 2013.0, "v2 u1: blocked: position open")]
    assert [e for e in r.orders if e.type == "position" and e.event == "changed"] == []
    [trade] = r.trades
    assert (trade.exit_time, trade.exit_reason, trade.exit_price) == (at(38), "take_profit", MZ50)


# AC-14


@pytest.mark.parametrize(("direction", "mirror"), [("long", False), ("short", True)])
def test_a_direction_that_excludes_the_zones_side_gives_no_signal(
    direction: str, mirror: bool
) -> None:
    r = run(series(BASE, FILL, mirror=mirror), direction=direction)
    assert r.signals == [] and r.orders == [] and r.trades == []
    assert rows(r, "E50") != []  # the zone itself is still drawn


@pytest.mark.parametrize("mirror", [False, True])
def test_direction_both_trades_either_side(mirror: bool) -> None:
    r = run(series(BASE, FILL, mirror=mirror), direction="both")
    assert [s[:2] for s in signals(r)] == [(at(30), "E50 cross")]
    [trade] = r.trades
    assert trade.direction == (1 if mirror else -1)


# AC-21


def test_in_one_step_the_m1_cancel_comes_first_then_the_zone_then_the_h1_close() -> None:
    # The M1 bar 31:59 reaches MZ0 and closes H4 bar 7 at 2004, which reverses the swing: the
    # order is cancelled at MZ0, not by the new zone, and the H1 close at that time is skipped.
    reach = {(31, 59): (2010.0, 2010.0, MZ0, MZ0)}
    r = run(series({**SIGNAL, 30: 2010.0, 31: 2010.0, 32: 2010.0}, reach, end=36))
    assert signals(r) == [CROSS, (at(32), "cancelled at MZ0", MZ0, None)]
    assert value_at(r, "Anchor", at(32)).text == "v2 long u1"


# 6.13, AC-24, AC-25


def test_one_h4_bar_with_two_versions_records_one_anchor_naming_both() -> None:
    # H4 bar 7 reaches 2045 (TR 35, ATR 8 + 27 / 4 = 14.75) and closes at 2010, at or below
    # 2045 - 2 x 14.75: a new high, then a reversal with A = 2010.
    after = {28: (2020.0, 2045.0, 2020.0, 2030.0), 29: 2020.0, 30: 2015.0, 31: 2010.0}
    r = run(series(after, end=36))
    anchor = value_at(r, "Anchor", at(32))
    assert (anchor.value, anchor.text) == (2010.0, "v2 short u2, v3 long u1")
    assert [(x.time, x.value) for x in rows(r, "ZigZag")] == [(at(28), A), (at(32), 2010.0)]
    assert [(x.time, x.value) for x in rows(r, "ZigZag", "final")] == [(at(28), None)]
    assert value_at(r, "MZ0", at(32)).value == pytest.approx(2010 + 2 * 14.75)
    assert r.signals == []  # the hour-31 close comes with the zone (AC-10)


def test_each_swing_start_keeps_the_point_of_the_swing_before() -> None:
    r = run(series({**SIGNAL, 30: 2010.0, 31: (2010.0, 2010.0, 2003.0, 2003.0)}, end=36))
    assert [(x.time, x.value) for x in rows(r, "ZigZag")] == [(at(28), A), (at(32), 2003.0)]
    assert rows(r, "ZigZag", "final") == []
    assert [x.value for x in rows(r, "Anchor")] == [A, 2003.0]


# AC-9


def test_a_later_start_gives_other_zones() -> None:
    m1 = series(BASE, FILL)
    later = [b for b in m1 if b.time_utc >= at(4)]  # starts at H4 bar 1: the seed is 2012
    full, cut = run(m1), run(later)
    assert value_at(full, "E50", at(ZONE_KNOWN)).value == pytest.approx(E50)
    assert rows(cut, "E50") == [] and rows(cut, "Anchor") == []
    assert cut.signals == [] and cut.orders == []


# AC-34


# Two crosses (hours 30 and 32) leave two pending orders: far_atr 2.5005 puts E50 at 2010.999,
# so the limits sit at 2011.00 and the closes at 2010.9995 and 2010.5 fill neither.
TWO = {28: 2016.0, 29: 2010.5, 30: 2010.9995, 31: 2010.5}
THREE = {**TWO, 32: 2010.9995, 33: 2010.5}  # a third cross at hour 34
TWO_FILL = {(33, 30): (2010.5, 2011.5, MZ0, 2005.0)}  # fills both limits and reaches MZ0
HEDGED = {"mode": "hedging", "max_positions": 0, "far_atr": 2.5005}


def made_by(r: EngineResult, cut: datetime) -> tuple[list, list, list]:
    """What a run did by `cut`: its orders without the end-of-run ones, its signals and its used
    chart values. A fill at `cut` itself is on a bar the cut run has not seen close."""
    orders = [
        (e.time, e.type, e.event, e.side, e.price, e.sl, e.tp, e.fill_price, e.reason)
        for e in r.orders
        if (e.time < cut or (e.time == cut and e.event in ("placed", "changed")))
        and e.reason != "end_of_run"
    ]
    sigs = [(s.time, s.name, s.price, s.text) for s in r.signals if s.time <= cut]
    used = [
        (x.name, x.time, x.value, x.low, x.high, x.text)
        for x in r.elements
        if x.view == "used" and x.time <= cut
    ]
    return orders, sigs, used


@pytest.mark.slow
@pytest.mark.parametrize(
    ("after", "extra", "cuts", "hedged"),
    [
        (BASE, FILL, [at(28), at(30), at(30, 31), at(32), at(33)], False),  # cross, fill
        (
            {**SIGNAL, 30: (2010.0, 2010.0, MZ0, 2006.0)},
            {},
            [at(30, 1), at(31)],
            False,
        ),  # MZ0 cancel
        (
            {28: (2016.0, 2023.0, 2016.0, 2016.0), 29: 2010.0, 30: 2010.0, 31: 2010.0},
            {},
            [at(31), at(32), at(33)],
            False,
        ),  # a zone change
        (TWO, TWO_FILL, [at(30), at(32), at(33), at(33, 31), at(34)], True),  # two fills
    ],
)
def test_vd_ac21_a_run_cut_at_a_step_time_equals_the_full_run_up_to_it(
    after: dict, extra: dict, cuts: list[datetime], hedged: bool
) -> None:
    m1 = series(after, extra, end=40)
    kw = {"mode": "hedging", "max_positions": 0} if hedged else {}
    full = run(m1, **kw)
    for cut in cuts:
        assert made_by(run(m1, cut=cut, **kw), cut) == made_by(full, cut), cut


def test_vd_ac1_the_two_new_parameters_have_their_defaults_and_limits() -> None:
    schema = config_schema(AtrZoneE50)
    ref = schema["properties"]["params"]["$ref"].removeprefix("#/$defs/")
    params = schema["$defs"][ref]["properties"]
    for name, (default, low, high) in {
        "max_positions": (1, 0, 100),
        "skip_anchor_updates": (0, 0, 20),
    }.items():
        p = params[name]
        assert p["type"] == "integer", name
        assert (p["default"], p["minimum"], p["maximum"]) == (default, low, high), name
        assert p["x-category"] == "Entry", name
    for bad in ({"max_positions": 101}, {"max_positions": -1}, {"skip_anchor_updates": 21}):
        with pytest.raises(ValueError):
            AtrZoneE50Params(**bad)


def test_vd_ac3_max_positions_other_than_1_needs_hedging() -> None:
    def problem(mode: str, **params: int) -> tuple[str, str] | None:
        return AtrZoneE50.config_problem(
            ["XAUUSD"], [], risk_mode="fixed", account_mode=mode, params=AtrZoneE50Params(**params)
        )

    message = "max_positions other than 1 needs account.mode hedging"
    assert problem("netting", max_positions=2) == ("params", message)
    assert problem("netting", max_positions=0) == ("params", message)
    assert problem("netting", max_positions=1) is None
    assert problem("hedging", max_positions=2) is None
    assert problem("hedging", max_positions=0) is None


def test_vd_ac5_the_strategy_numbers_versions_in_order_two_from_one_bar_included() -> None:
    from types import SimpleNamespace

    from backtester.domain.indicators.atr_zigzag import Candidate

    def cand(version: int, side: str) -> Candidate:
        return Candidate(version, side, 100.0, 2.0, version)  # type: ignore[arg-type]

    # H4 bar 1 makes one short, bar 2 two shorts, bar 3 a long and a short, bar 4 a short.
    script = [
        [cand(1, "short")],
        [cand(2, "short"), cand(3, "short")],
        [cand(4, "long"), cand(5, "short")],
        [cand(6, "short")],
    ]
    strat = AtrZoneE50(AtrZoneE50Params())
    strat._zz = SimpleNamespace(update=lambda *_: script.pop(0))  # type: ignore[assignment]
    ctx = SimpleNamespace(
        time=T0, orders=[], record=lambda *_: None, revise=lambda *_: None, signal=lambda *_: None
    )
    closed = SimpleNamespace(bar=Bar(T0, 1.0, 1.0, 1.0, 1.0, 1, 0))
    seen = []
    for _ in range(4):
        strat._h4(ctx, closed)  # type: ignore[arg-type]
        seen.append(strat._zone.update)  # type: ignore[union-attr]
    assert seen == [1, 3, 1, 2]


# Variant D: version 2 (vd AC-2, AC-6 to AC-15)


def test_vd_ac2_the_type_is_version_2_and_declares_hedging() -> None:
    assert AtrZoneE50.version == 2
    assert AtrZoneE50.supports_hedging is True


def test_vd_ac6_vd_ac7_the_filter_blocks_updates_1_to_n_before_anything_else() -> None:
    # Hour 28 reaches 2023: H4 bar 7 closes at hour 32 with version 2 of the swing, update 2
    # (E50 2012.6 by the ATR 9.25). Hour 32 closes at 2018, hour 33 at 2010: its cross.
    after = {28: (2016.0, 2023.0, 2016.0, 2016.0), 29: 2010.0, 32: 2018.0, 33: 2010.0}
    texts = {
        skip: [
            s[3]
            for s in signals(run(series(after, end=36), skip_anchor_updates=skip))
            if s[1] == "E50 cross"
        ]
        for skip in (0, 1, 2)
    }
    assert texts[0] == ["v1 u1: limit placed", "v2 u2: limit placed"]
    assert texts[1] == ["v1 u1: blocked: anchor update 1", "v2 u2: limit placed"]
    assert texts[2] == ["v1 u1: blocked: anchor update 1", "v2 u2: blocked: anchor update 2"]
    r = run(series(after, end=36), skip_anchor_updates=2)
    assert [e for e in r.orders if e.event == "placed"] == []


def test_vd_ac8_vd_ac10_a_cross_places_its_limit_whatever_else_is_open_and_tags_it() -> None:
    r = run(
        series({**SIGNAL, 30: 2010.0, 31: 2016.0, 32: 2010.0}, FILL),
        mode="hedging",
        max_positions=0,
    )
    assert [s[3] for s in signals(r)] == ["v1 u1: limit placed", "v1 u1: limit placed"]
    placed = [e for e in r.orders if e.type == "limit" and e.event == "placed"]
    assert [e.time for e in placed] == [at(30), at(33)]
    assert {e.tag for e in placed} == {"v1 u1"}
    assert r.trades[0].tag == "v1 u1"
    two = run(series(TWO, end=36), far_atr=2.5005, mode="hedging", max_positions=0)
    assert [s[3] for s in signals(two)] == ["v1 u1: limit placed"] * 2
    assert len([e for e in two.orders if e.event == "placed"]) == 2


def test_vd_ac10_a_netting_order_carries_the_tag_too() -> None:
    r = base()
    assert {e.tag for e in r.orders if e.type == "limit"} == {"v1 u1"}
    assert r.trades[0].tag == "v1 u1"


def test_vd_ac9_the_limit_counts_positions_and_pending_orders_together() -> None:
    three = run(series(THREE, end=38), far_atr=2.5005, mode="hedging", max_positions=2)
    assert [s[3] for s in signals(three)] == [
        "v1 u1: limit placed",
        "v1 u1: limit placed",
        "v1 u1: blocked: order pending",
    ]
    one = run(series({**SIGNAL, 30: 2010.0, 31: 2016.0, 32: 2010.0}, FILL), mode="hedging")
    assert [s[3] for s in signals(one)] == ["v1 u1: limit placed", "v1 u1: blocked: position open"]
    # a position and a pending order together reach 2
    mixed = {**SIGNAL, 30: 2010.0, 31: 2016.0, 32: 2010.0, 33: 2016.0, 34: 2010.0}
    r = run(series(mixed, FILL, end=38), mode="hedging", max_positions=2)
    assert [s[3] for s in signals(r)] == [
        "v1 u1: limit placed",
        "v1 u1: limit placed",
        "v1 u1: blocked: position open",
    ]


def test_vd_ac11_a_bar_reaching_mz0_cancels_each_pending_order_with_its_own_signal() -> None:
    after = {**TWO, 33: (2010.5, 2010.5, MZ0, 2006.0)}
    r = run(series(after, end=36), far_atr=2.5005, mode="hedging", max_positions=0)
    assert [(s.time, s.text) for s in r.signals if s.name == "cancelled at MZ0"] == [
        (at(33, 1), None),
        (at(33, 1), None),
    ]
    assert [e.event for e in r.orders if e.type == "limit"].count("cancelled") == 2


def test_vd_ac12_a_new_zone_cancels_every_pending_order_and_keeps_positions_stops() -> None:
    # zz_mult 1.5: H4 bar 8 (hours 32 to 35) closes at 2007.5 below 2020 - 1.5 x ATR 6.875: a
    # long version 2 at hour 36, while both limits (2011) are pending and never reached.
    after = {
        **TWO,
        32: (2010.5, 2010.5, 2007.0, 2007.5),
        33: 2007.5,
        34: 2007.5,
        35: 2007.5,
    }
    r = run(series(after, end=40), far_atr=2.5005, zz_mult=1.5, mode="hedging", max_positions=0)
    assert [(s.time, s.price) for s in r.signals if s.name == "cancelled by new zone"] == [
        (at(36), 2011.0),
        (at(36), 2011.0),
    ]
    assert value_at(r, "Anchor", at(36)).text.endswith("long u1")


def test_vd_ac14_vd_ac12_a_hedging_position_is_never_closed_or_changed_by_the_strategy() -> None:
    after = {
        **SIGNAL,
        30: 2010.0,
        31: 2008.0,
        32: (2008.0, 2008.0, 2003.0, 2003.0),
        37: 2013.0,
        38: (2013.0, 2013.0, 2001.0, 2001.0),
    }
    r = run(series(after, FILL, end=44), direction="both", mode="hedging", max_positions=0)
    assert [e for e in r.orders if e.type == "position" and e.event == "changed"] == []
    [first] = [t for t in r.trades if t.direction == -1]
    assert (first.direction, first.exit_time, first.exit_reason) == (-1, at(38), "take_profit")
    assert (first.initial_sl, first.initial_tp) == (SL, MZ50)


def test_vd_ac13_two_fills_on_one_bar_that_reaches_mz0_are_kept_and_each_recorded() -> None:
    r = run(series(TWO, TWO_FILL, end=36), far_atr=2.5005, mode="hedging", max_positions=0)
    assert [(s.time, s.price) for s in r.signals if s.name == "MZ0 and E50 in one bar"] == [
        (at(33, 31), 2011.0),
        (at(33, 31), 2011.0),
    ]
    assert sorted(t.entry_time for t in r.trades) == [at(33, 30)] * 2


def test_vd_ac13_a_fill_is_matched_by_its_own_position_id_not_a_trade_closed_since() -> None:
    # Direction both: short position B (v1 u1, sold at 2011 at 30:30, stop 2018.7) stays open
    # when H4 bar 8 closes at 2003: a long v2 u1 at hour 36, A = 2003, ATR 8, so MZ0 2019,
    # E50 2012, stop 2012 - 0.7 x 11 = 2004.3, target 2021. Its cross at hour 38 places buy
    # limit A. Hour 38 reaches 2018.8: B stops out at 2018.7, while A is pending (MZ0 not
    # reached). Hour 39 fills A at 2012, stops it at 2004.3 and reaches MZ0 2019: the strategy
    # must take A's trade, not B's, which closed after A was placed (IP AC-5).
    after = {
        **SIGNAL,
        30: 2010.0,
        31: 2008.0,
        32: (2008.0, 2008.0, 2003.0, 2003.0),
        37: 2013.0,
        38: (2013.0, 2018.8, 2013.0, 2015.0),
        39: (2015.0, 2019.0, 2004.0, 2008.0),
    }
    r = run(series(after, FILL, end=40), direction="both", mode="hedging", max_positions=0)
    assert value_at(r, "Anchor", at(36)).text == "v2 long u1"
    assert signals(r) == [
        CROSS,
        (at(38), "E50 cross", 2013.0, "v2 u1: limit placed"),
        (at(39, 1), "MZ0 and E50 in one bar", 2012.0, None),
    ]
    assert [(t.tag, t.entry_time, t.exit_time, t.exit_reason) for t in r.trades] == [
        ("v1 u1", at(30, 30), at(38), "stop_loss"),
        ("v2 u1", at(39), at(39), "stop_loss"),
    ]


def test_vd_ac7_the_filter_blocks_before_the_limit_with_a_position_open() -> None:
    # 6.3, skip_anchor_updates 1, max_positions 1, direction both. Hour 28 reaches 2023: H4 bar
    # 7 closes at hour 32 with short v2 u2 (A 2023, ATR 9.25: MZ0 2004.5, E50 2012.59375, stop
    # 2021.5, target 2002.19). Its cross at hour 34 places the limit, which hour 34 fills. H4
    # bar 8 (high 2013, low 2004, close 2004; TR 9, ATR 9.1875) closes at 2004 <= 2023 - 18.375:
    # long v3 u1 at hour 36 (A 2004, E50 2014.34), while the short position stays open above
    # its target. The cross at hour 38 is v3's update 1: the filter's outcome, not the limit's.
    after = {
        28: (2016.0, 2023.0, 2016.0, 2016.0),
        29: 2010.0,
        30: 2010.0,
        31: 2010.0,
        32: 2013.0,
        33: 2010.0,
        34: (2010.0, 2013.0, 2010.0, 2011.0),
        35: (2011.0, 2011.0, 2004.0, 2004.0),
        37: 2015.0,
    }
    r = run(
        series(after, end=40),
        direction="both",
        mode="hedging",
        max_positions=1,
        skip_anchor_updates=1,
    )
    assert value_at(r, "Anchor", at(32)).text == "v2 short u2"
    assert value_at(r, "Anchor", at(36)).text == "v3 long u1"
    assert signals(r) == [
        (at(30), "E50 cross", 2010.0, "v1 u1: blocked: anchor update 1"),
        (at(34), "E50 cross", 2010.0, "v2 u2: limit placed"),
        (at(38), "E50 cross", 2015.0, "v3 u1: blocked: anchor update 1"),
    ]
    [trade] = r.trades  # open at hour 38, closed only by the run's end
    assert (trade.tag, trade.entry_time, trade.entry_price) == ("v2 u2", at(34), 2012.59)
    assert trade.exit_time > at(38)


def test_vd_ac15_the_anchor_marker_names_each_version_with_its_update() -> None:
    after = {28: (2020.0, 2045.0, 2020.0, 2030.0), 29: 2020.0, 30: 2015.0, 31: 2010.0}
    anchor = value_at(run(series(after, end=36)), "Anchor", at(32))
    assert anchor.text == "v2 short u2, v3 long u1"
