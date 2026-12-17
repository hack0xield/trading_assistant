"""`margin_zone_e50` on the engine, on a sparse synthetic EURUSD series (B1-mz-e50-core AC-5,
AC-6, AC-11, AC-15, AC-16, AC-20, AC-22, AC-24, AC-28, AC-42).

One M1 bar every 30 minutes, 8 per H4 bar, 48 per broker day, on weekdays from Monday 2025-01-06
(server time, EET: 17:00 New York is 00:00 server). Each bar is flat (open = high = low = close)
unless a test says otherwise, so every level is a plain number. The dollar numbers:

* H4 bar `i` is the M1 bars `8i..8i+7`; broker day `d` the bars `48d..48d+47`.
* Bars 0..815 rise by 0.000125 a bar, so the H4 bars rise 0.001 each and bar 101 closes the run
  up at H = 1.102, on broker day 16 (Tue 2025-01-28). Bars 816..903 hold 1.1015.
* Margin 1,250 gives dFMZ = 0.01 and dIMZ = 0.011: MZ0 = 1.092, MZ100 = 1.091, E50 = 1.09675.
* H4 bar 113 (bars 904..911, the last of Thursday) drops to F = 1.096 in its last two M1 bars.
  Day 17's close 1.100 and day 18's close 1.096 lie on each side of E50: a `true cross` at the
  step where H4 bar 113 closes, which makes F a ZigZag low and a long zone in the same step.
* The short entry fills at the open of bar 912 (Friday 00:00 server), E = 1.0955: SL =
  2E - MZ100 = 1.100, TP = MZ0 = 1.092 (MZ100 = 1.091 with `take_profit: mz100`).
"""

import random
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from functools import cache

import pytest
from fakes import calendar_rows
from test_engine import FAR, FIXED_SPREAD, RULE, columns

from backtester.app.engine import EngineResult, run_engine
from backtester.domain.indicators.zigzag import zigzag_points
from backtester.domain.market.bars import BarBuilder, ClosedBar
from backtester.domain.market.broker import Bar, DailyClose, run_range
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.steps import steps
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.asof import AsOfDataset
from backtester.domain.refdata.definition import parse_definition
from backtester.domain.strategy.config import config_schema
from backtester.domain.strategy.margin_zone_e50.strategy import MarginZoneE50, MarginZoneE50Params
from backtester.domain.strategy.parts.sizing import Sizing, VolumeRules

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
M1, H4 = Timeframe.M1, Timeframe.H4
DAILY_CLOSE = DailyClose(zone="America/New_York", time="17:00")
MONDAY = date(2025, 1, 6)
PER_DAY = 48
RISE_END = 816  # bars below this rise; the peak H4 bar is 101
H, E50, MZ0, MZ100 = 1.102, 1.09675, 1.092, 1.091
FILL = 912  # first bar of Friday
E = 1.0955
SL = 1.100
PLATEAU = 1.1015  # above bar 101's low, so no plateau bar is ever the 12-bar low

MARGINS = parse_definition(
    {
        "name": "cme_margins",
        "kind": "effective_dated",
        "scope": "global",
        "description": "test",
        "key": ["product"],
        "columns": {"product": "text", "valid_from": "time", "margin": "number"},
    },
    "cme_margins.json",
)
CALENDAR = parse_definition(
    {
        "name": "trading_calendar",
        "kind": "effective_dated",
        "scope": "broker",
        "description": "test",
        "key": ["symbol"],
        "columns": {
            "symbol": "text",
            "valid_from": "time",
            "status": {"type": "text", "values": ["open", "closed", "unknown"]},
            "break_start": "time?",
            "break_end": "time?",
        },
    },
    "trading_calendar.json",
)

OHLC = tuple[float, float, float, float]


def day_date(day: int) -> date:
    """The broker day of the `day`-th weekday from `MONDAY`."""
    return MONDAY + timedelta(days=7 * (day // 5) + day % 5)


def bar_time(m: int) -> datetime:
    server = datetime.combine(day_date(m // PER_DAY), datetime.min.time())
    return RULE.to_utc(server + timedelta(minutes=30 * (m % PER_DAY)))


def level(m: int) -> float:
    """The default price of bar `m`: the rise, then 1.100 to Thursday's last H4 bar, whose last
    two bars are at F = 1.096, then 1.0955 (the entry level) until the test changes it.

    A flat plateau after the rise becomes a new 12-bar low once the pre-peak lows leave the
    window, which kills the zone: keep plateau lows above the last rising bars' lows, and let
    only the E50-crossing bar make a window low."""
    if m < RISE_END:
        return round(1.0 + 0.000125 * (m + 1), 5)
    if m < 904:
        return PLATEAU
    if m < 910:
        return 1.1005  # below the plateau, so H4 bar 113 is no high and its low is F alone
    return 1.096 if m < FILL else E


def build_m1(n_bars: int, bars: Mapping[int, OHLC] | None = None, **moves: float) -> list[Bar]:
    """`n_bars` M1 bars; `bars` sets the OHLC of single bars, `moves` (`from_<m>=price`) sets the
    flat price from bar `m` on."""
    steps_ = sorted((int(k.removeprefix("from_")), v) for k, v in moves.items())
    out = []
    for m in range(n_bars):
        price = level(m)
        for start, to in steps_:
            if m >= start:
                price = to
        o, h, low, c = (bars or {}).get(m, (price, price, price, price))
        out.append(Bar(bar_time(m), o, h, low, c, 1, 0))
    return out


MARGIN_ROW = {
    "product": "EC",
    "valid_from": datetime(2020, 9, 30, 22, tzinfo=UTC),
    "margin": 1250.0,
}


def datasets(last_day: int, margins: list[dict]) -> dict[str, AsOfDataset]:
    first, last = MONDAY, day_date(last_day) + timedelta(days=3)
    weekends = {
        first + timedelta(days=i): "closed"
        for i in range((last - first).days + 1)
        if (first + timedelta(days=i)).weekday() >= 5
    }
    rows = calendar_rows(["EURUSD"], RULE, first, last, weekends)
    return {
        "cme_margins": AsOfDataset(MARGINS, margins),
        "trading_calendar": AsOfDataset(CALENDAR, rows),
    }


def bars_of(m1: list[Bar]) -> dict[Timeframe, list[ClosedBar]]:
    out = {}
    for tf in (M1, H4):
        builder = BarBuilder(tf, RULE)
        builder.add(m1)
        out[tf] = builder.closed()
    return out


def run(
    m1: list[Bar],
    *,
    cut: datetime | None = None,
    last_day: int = 30,
    margins: list[dict] | None = None,
    sizing: Sizing | None = None,
    **params: object,
) -> EngineResult:
    """The strategy on `m1`; with `cut`, only what closed by that time (a run stopped there)."""
    bars = bars_of(m1)
    if cut is not None:
        bars = {tf: [c for c in cs if c.close_utc <= cut] for tf, cs in bars.items()}
        m1 = [b for b in m1 if b.time_utc + M1.bar <= cut]
    kept, run_steps = steps(bars, FAR)
    last = RULE.to_server(m1[-1].time_utc).date()
    return run_engine(
        MarginZoneE50(MarginZoneE50Params(**params)),
        kept,
        run_steps,
        EURUSD,
        sizing or Sizing(),
        FIXED_SPREAD,
        0,
        random.Random,
        datasets(last_day, [MARGIN_ROW] if margins is None else margins),
        MarginZoneE50.chart_elements(MarginZoneE50Params(**params)),
        m1=columns(m1),
        period_end=run_range(RULE, last, last)[1],
        rule=RULE,
        daily_close=DAILY_CLOSE,
        rules_at=lambda _: VolumeRules(100_000.0, 0.01, 0.01),
    )


N = 1100  # bars: through Wednesday 2025-02-05 (broker day 22)
ENTRY_STEP = bar_time(FILL)  # Thursday's last H4 bar closes: 00:00 server on Friday
FRIDAY_STEP = datetime(2025, 1, 31, 22, tzinfo=UTC)  # Friday's last H4 bar closes: T_roll
TUESDAY_STEP = bar_time(1008)  # Monday's close is known when its last H4 bar closes


def rows(r: EngineResult, name: str, view: str = "used") -> list:
    return [x for x in r.elements if x.name == name and x.view == view]


def at(r: EngineResult, name: str, time: datetime, view: str = "used"):
    [row] = [x for x in rows(r, name, view) if x.time == time]
    return row


def events(r: EngineResult, type_: str | None = None) -> list[tuple]:
    return [
        (e.time, e.type, e.event, e.side, e.sl, e.tp, e.fill_price, e.reason)
        for e in r.orders
        if type_ is None or e.type == type_
    ]


def signals(r: EngineResult) -> list[tuple]:
    return [(s.time, s.name, s.price) for s in r.signals]


@cache
def base() -> EngineResult:
    """No move after the entry fill: the position stays at the entry level to the end."""
    return run(build_m1(N))


# AC-5, AC-6


def test_zigzag_used_values_start_with_the_100th_bar_and_follow_each_new_candidate() -> None:
    r = base()
    used = [(x.time, x.value) for x in rows(r, "ZigZag")]
    assert used[:3] == [
        (bar_time(800), 1.1),
        (bar_time(808), 1.101),
        (bar_time(816), 1.102),
    ]
    assert not any(t < bar_time(800) for t, _ in used)  # nothing under 100 bars (AC-3)


def test_a_point_moved_or_removed_later_is_revised_at_its_own_step() -> None:
    r = base()
    final = {x.time: x.value for x in rows(r, "ZigZag", "final")}
    assert final[bar_time(800)] is None  # bar 99's high, replaced by a higher one
    assert final[bar_time(808)] is None
    assert bar_time(816) not in final  # bar 101's high stays the final point (H = 1.102)
    # bar 113's low 1.096 is replaced by bar 114's lower one: removed from the final view
    assert final[ENTRY_STEP] is None
    assert at(r, "ZigZag", ENTRY_STEP).value == 1.096


def test_the_final_zigzag_view_equals_a_full_recalculation_over_all_h4_bars() -> None:
    # AC-6: the used values with the final revisions laid over them, as the elements store them
    params = MarginZoneE50Params()
    scenarios = [
        build_m1(N),
        build_m1(N, bars={FILL: (1.0915,) * 4}, from_913=1.100, from_990=1.096),
        build_m1(N, from_913=1.0985, from_960=1.096),
    ]
    for m1 in scenarios:
        r = run(m1)
        view = {x.time: x.value for x in rows(r, "ZigZag")}
        for x in rows(r, "ZigZag", "final"):
            if x.value is None:
                view.pop(x.time, None)
            else:
                view[x.time] = x.value
        h4 = bars_of(m1)[H4]
        points = zigzag_points(
            [c.bar.high for c in h4],
            [c.bar.low for c in h4],
            params.zigzag_depth,
            params.zigzag_deviation * EURUSD.point,
            params.zigzag_backstep,
        )
        assert view == {h4[p.index].close_utc: p.price for p in points}


# AC-16


def test_lines_and_zone_follow_the_newest_zone_every_h4_close() -> None:
    r = base()
    assert min(x.time for x in rows(r, "E50")) == bar_time(800)  # no zone before the candidate
    step = bar_time(816)
    assert at(r, "E50", step).value == pytest.approx(E50)
    assert at(r, "MZ0", step).value == pytest.approx(MZ0)
    assert at(r, "MZ100", step).value == pytest.approx(MZ100)
    zone = at(r, "Margin zone", step)
    assert (zone.low, zone.high) == (pytest.approx(MZ100), pytest.approx(MZ0))
    later = bar_time(840)  # three H4 bars on, no new candidate
    assert at(r, "E50", later).value == pytest.approx(E50)
    assert {x.time for x in rows(r, "E50")} == {x.time for x in rows(r, "Margin zone")}


def test_a_margin_change_alone_makes_no_zone_version() -> None:
    # AC-15, D-3: the margin doubles on the plateau day; the zone and its lines stay.
    later = {**MARGIN_ROW, "valid_from": bar_time(850), "margin": 2500.0}
    r = run(build_m1(N), margins=[MARGIN_ROW, later])
    assert at(r, "E50", bar_time(864)).value == pytest.approx(E50)
    assert at(r, "MZ0", bar_time(864)).value == pytest.approx(MZ0)
    assert signals(r) == [(ENTRY_STEP, "true cross", 1.096)]


def test_a_zone_made_after_a_margin_change_uses_the_new_margin() -> None:
    # AC-12, AC-15: the margin doubles inside H4 bar 101, after the version of bar 100 is made
    # and before that of bar 101. dFMZ = MM / 125,000: 0.01 before, 0.02 after.
    later = {**MARGIN_ROW, "valid_from": bar_time(812), "margin": 2500.0}
    r = run(build_m1(N), margins=[MARGIN_ROW, later])
    old, new = bar_time(808), bar_time(816)  # anchors 1.101 and 1.102, both short zones
    expected = {
        old: (1.101 - 0.01, 1.101 - 0.011, (1.101 + (1.091 + 1.090) / 2) / 2),
        new: (1.102 - 0.02, 1.102 - 0.022, (1.102 + (1.082 + 1.080) / 2) / 2),
    }
    for step, (mz0, mz100, e50) in expected.items():
        assert at(r, "MZ0", step).value == pytest.approx(mz0)
        assert at(r, "MZ100", step).value == pytest.approx(mz100)
        assert at(r, "E50", step).value == pytest.approx(e50)
    assert at(r, "E50", new).value == pytest.approx(1.0915)
    # no new version without a new candidate: the lines stay at the new zone
    assert at(r, "E50", bar_time(864)).value == pytest.approx(1.0915)
    assert at(r, "MZ0", bar_time(864)).value == pytest.approx(1.082)


def test_no_margin_gives_no_zone_and_so_no_entry() -> None:
    # AC-14
    r = run(build_m1(N), margins=[])
    assert rows(r, "E50") == [] and rows(r, "Margin zone") == []
    assert r.orders == [] and r.signals == [] and r.trades == []
    assert rows(r, "ZigZag") != []  # the ZigZag itself still runs


# AC-11


def test_each_valid_daily_close_is_a_marker_and_a_crossing_adds_its_text() -> None:
    r = base()
    day16 = at(r, "Daily close", bar_time(816))  # known with the zone: no crossing yet
    assert (day16.value, day16.text) == (H, None)
    day17 = at(r, "Daily close", bar_time(864))
    assert (day17.value, day17.text) == (PLATEAU, None)
    day18 = at(r, "Daily close", ENTRY_STEP)
    assert (day18.value, day18.text) == (1.096, "True")
    assert (
        len(rows(r, "Daily close")) == 22
    )  # one per weekday, Monday 6 January to Tuesday 4 February


def test_a_move_away_from_the_zone_is_a_false_cross_with_its_marker_text() -> None:
    # AC-11, AC-17: the entry is rejected; the closes of Friday (1.100) and Monday (1.096) lie
    # across the long zone's E50, away from it.
    r = run(build_m1(N, bars={FILL: (1.0915,) * 4}, from_913=1.100, from_990=1.096))
    assert signals(r) == [
        (ENTRY_STEP, "true cross", 1.096),
        (bar_time(1008), "false cross", 1.096),
    ]
    assert at(r, "Daily close", ENTRY_STEP).text == "True"
    assert at(r, "Daily close", bar_time(1008)).text == "False"


# AC-17, AC-18, AC-21, AC-24


def test_a_true_cross_enters_at_market_with_the_zone_known_before_the_step() -> None:
    r = base()
    assert signals(r) == [(ENTRY_STEP, "true cross", 1.096)]
    placed, filled = (e for e in r.orders if e.type == "market")
    assert (placed.event, placed.side, placed.sl, placed.tp) == ("placed", "sell", None, MZ0)
    assert (filled.event, filled.fill_price, placed.time) == ("filled", E, ENTRY_STEP)
    # The same step's H4 close made F a ZigZag low and so a long zone, after the entry (AC-24).
    long_e50 = at(r, "E50", ENTRY_STEP).value
    assert long_e50 == pytest.approx((1.096 + (1.106 + 1.107) / 2) / 2)


def test_the_stops_are_set_at_the_step_after_the_fill() -> None:
    r = base()
    [stops] = [e for e in r.orders if e.type == "position" and e.event == "changed"]
    assert (stops.time, stops.sl, stops.tp) == (ENTRY_STEP + M1.bar, SL, MZ0)


def test_take_profit_mz100_changes_only_the_target() -> None:
    # AC-21, source 13.2
    r = run(build_m1(N, bars={913: (E, E, 1.0905, 1.0905)}), take_profit="mz100")
    [stops] = [e for e in r.orders if e.type == "position" and e.event == "changed"]
    assert (stops.sl, stops.tp) == (SL, MZ100)
    placed = next(e for e in r.orders if e.type == "market")
    assert placed.tp == MZ0  # the entry order carries MZ0 in every variant (AC-18)
    [trade] = r.trades
    assert (trade.exit_reason, trade.exit_price) == ("take_profit", MZ100)


def test_a_trade_that_reaches_mz0_exits_at_its_take_profit() -> None:
    [trade] = run(build_m1(N, bars={913: (E, E, 1.0915, 1.0915)})).trades
    assert (trade.direction, trade.entry_price) == (-1, E)
    assert (trade.exit_reason, trade.exit_price) == ("take_profit", MZ0)


def test_a_trade_that_reaches_the_stop_exits_at_it() -> None:
    [trade] = run(build_m1(N, bars={913: (E, 1.1005, E, E)})).trades
    assert (trade.exit_reason, trade.exit_price) == ("stop_loss", SL)


# AC-20, 6.8


def test_an_entry_filling_beyond_mz0_is_rejected_and_makes_no_position() -> None:
    r = run(build_m1(N, bars={FILL: (1.0915, 1.0915, 1.0915, 1.0915)}))
    market = [e for e in r.orders if e.type == "market"]
    assert [(e.event, e.reason) for e in market] == [
        ("placed", None),
        ("rejected", "invalid_stops"),
    ]
    assert r.trades == [] and [e for e in r.orders if e.type == "position"] == []


def test_a_rejected_entry_leaves_the_zone_unused_and_a_later_true_cross_enters() -> None:
    # 6.8: the short entry fills beyond MZ0 and is rejected; Monday's close crosses the newest
    # (long) zone upward and enters, after the rejection took nothing from the gate.
    r = run(
        build_m1(N, bars={FILL: (1.0915,) * 4}, from_913=1.096, from_1000=1.102, from_1008=1.098)
    )
    assert [s[:2] for s in signals(r)] == [
        (ENTRY_STEP, "true cross"),
        (bar_time(1008), "true cross"),
    ]
    market = [(e.event, e.side, e.reason) for e in r.orders if e.type == "market"]
    assert market == [
        ("placed", "sell", None),
        ("rejected", "sell", "invalid_stops"),
        ("placed", "buy", None),
        ("filled", "buy", None),
    ]
    assert [t.direction for t in r.trades] == [1]


# AC-22


def test_stops_the_broker_refuses_close_the_position_and_say_so() -> None:
    # The fill bar closes at 1.1005, so the ask (1.1006) is already past the stop 1.100.
    r = run(build_m1(N, bars={FILL: (E, E, E, 1.1005)}, from_913=1.1005))
    assert ("invalid trade geometry", E) in [(s.name, s.price) for s in r.signals]
    [rejected] = [e for e in r.orders if e.type == "position" and e.event == "rejected"]
    assert (rejected.time, rejected.reason) == (ENTRY_STEP + M1.bar, "invalid_stops")
    [trade] = r.trades
    assert trade.exit_reason == "signal" and trade.exit_time == bar_time(FILL + 1)


# AC-25 to AC-28


def adverse() -> list[Bar]:
    """From the bar after the fill the price is 1.0985: above E50, below the stop."""
    return build_m1(N, from_913=1.0985)


def test_two_adverse_daily_closes_close_the_position() -> None:
    r = run(adverse())
    assert signals(r) == [
        (ENTRY_STEP, "true cross", 1.096),
        (FRIDAY_STEP, "warning", 1.0985),
        (TUESDAY_STEP, "early exit", 1.0985),
    ]
    [trade] = r.trades
    assert (trade.exit_reason, trade.exit_time, trade.exit_price) == (
        "signal",
        TUESDAY_STEP,
        pytest.approx(1.0985 + 0.0001),
    )


def test_a_close_back_below_e50_clears_the_warning() -> None:
    r = run(build_m1(N, from_913=1.0985, from_960=1.096))
    assert [s.name for s in r.signals] == ["true cross", "warning", "warning reset"]
    [trade] = r.trades
    assert trade.exit_reason == "end_of_run"


def test_without_early_exit_only_the_stops_or_the_end_close_a_position() -> None:
    r = run(adverse(), early_exit=False)
    assert [s.name for s in r.signals] == ["true cross"]
    [trade] = r.trades
    assert trade.exit_reason == "end_of_run"


# AC-42


def made_by(r: EngineResult, cut: datetime) -> tuple[list, list, list]:
    """What a run did by `cut`: its orders without the end-of-run ones, its signals and its used
    chart values. A fill at `cut` itself is on a bar the cut run has not seen close."""
    orders = [
        (e.time, e.type, e.event, e.side, e.sl, e.tp, e.fill_price, e.reason)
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
@pytest.mark.parametrize("params", [{}, {"early_exit": False}, {"take_profit": "mz100"}])
def test_a_run_cut_at_a_step_time_equals_the_full_run_up_to_it(params: dict) -> None:
    m1 = build_m1(N, from_913=1.0985)
    full = run(m1, **params)
    for cut in (
        bar_time(800),
        bar_time(816),
        bar_time(900),
        ENTRY_STEP,
        ENTRY_STEP + M1.bar,
        bar_time(930),
        FRIDAY_STEP,
        TUESDAY_STEP,
        TUESDAY_STEP + 2 * M1.bar,
    ):
        cut_run = run(m1, cut=cut, **params)
        assert made_by(cut_run, cut) == made_by(full, cut), cut


# AC-29


def test_the_parameter_schema_names_types_ranges_defaults_and_categories() -> None:
    schema = config_schema(MarginZoneE50)
    ref = schema["properties"]["params"]["$ref"].removeprefix("#/$defs/")
    params = schema["$defs"][ref]["properties"]
    assert set(params) == {
        "take_profit",
        "early_exit",
        "zigzag_depth",
        "zigzag_deviation",
        "zigzag_backstep",
        "chain",
    }
    assert params["chain"]["type"] == "boolean" and params["chain"]["default"] is False
    assert params["take_profit"]["enum"] == ["mz0", "mz100"]
    assert params["take_profit"]["default"] == "mz0"
    assert params["early_exit"]["type"] == "boolean" and params["early_exit"]["default"] is True
    for name, (default, low, high) in {
        "zigzag_depth": (12, 2, 100),
        "zigzag_deviation": (5, 0, 10_000),
        "zigzag_backstep": (3, 1, 50),
    }.items():
        p = params[name]
        assert p["type"] == "integer"
        assert (p["default"], p["minimum"], p["maximum"]) == (default, low, high)
    for name, category in {
        "take_profit": "Exit",
        "early_exit": "Exit",
        "zigzag_depth": "Entry",
        "zigzag_deviation": "Entry",
        "zigzag_backstep": "Entry",
        "chain": "Entry",
    }.items():
        assert params[name]["x-category"] == category
        assert params[name]["description"]


# AC-17, AC-33, AC-34, AC-35


def test_a_money_risk_sizes_the_entry_against_the_stop_of_the_crossing_close() -> None:
    # Crossing close 1.096, MZ100 1.091: stop 2 x 1.096 - 1.091 = 1.101, 0.005 away.
    # 1000 / (0.005 x 100000) = 2.0 lots.
    r = run(build_m1(N), sizing=Sizing("money", None, None, 1000.0))
    [placed, _] = [e for e in r.orders if e.type == "market"]
    assert placed.volume == pytest.approx(2.0)


def test_an_entry_the_size_refuses_is_blocked_with_the_reason_and_places_no_order() -> None:
    r = run(build_m1(N), sizing=Sizing("money", None, None, 1.0))  # 0.002 lots, below the minimum
    assert [(s.time, s.name, s.price) for s in r.signals][:2] == [
        (ENTRY_STEP, "true cross", 1.096),
        (ENTRY_STEP, "entry blocked", 1.096),
    ]
    assert [s.text for s in r.signals if s.name == "entry blocked"][0] == "below min volume"
    assert not [e for e in r.orders if e.type == "market"]


def test_percent_or_money_with_chain_is_a_config_error_on_risk() -> None:
    for mode in ("percent", "money"):
        problem = MarginZoneE50.config_problem(
            ["EURUSD"],
            ["cme_margins", "trading_calendar"],
            risk_mode=mode,
            account_mode="netting",
            params=MarginZoneE50Params(chain=True),
        )
        assert problem == ("risk", f"{mode} needs chain false")
    ok = MarginZoneE50.config_problem(
        ["EURUSD"],
        ["cme_margins", "trading_calendar"],
        risk_mode="money",
        account_mode="netting",
        params=MarginZoneE50Params(chain=False),
    )
    assert ok is None
