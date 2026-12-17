"""The exit parts: time stop, partial close, break-even and trailing stop (B1-shared-parts
AC-20–AC-28, 6.3–6.8), on hand-made M1 bars.

Instrument: 5 digits (point 0.00001), spread 10 points (0.0001) unless a test says so. Step `i` is
the close of bar `i`: minute `i + 1`. An order at that step fills at the open of bar `i + 1`: a buy
at its open plus the spread, a sell at its open. A position placed at minute 1 counts bars 1, 2, …
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine import run_full

from backtester.domain.execution.costs import AccountSettings, CostSettings
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.parts.exits import Exits
from backtester.domain.strategy.parts.params import ExitParams
from backtester.domain.strategy.parts.sizing import VolumeRules
from strategies import PartsProbe, PartsProbeParams

M1 = Timeframe.M1
MINUTE = timedelta(minutes=1)
T0 = datetime(2025, 1, 6, tzinfo=UTC)
RULES = VolumeRules(100_000.0, 0.01, 0.01)


def minute(i: int) -> datetime:
    return T0 + i * MINUTE


class Exiting(Strategy):
    """Runs the exits first; `script[minute]` is `(side, volume, sl, tp)`, ordered at that step."""

    type_id = "exiting"
    version = 1
    Params = ExitParams

    def __init__(self, params: ExitParams, script: dict[datetime, tuple]) -> None:
        super().__init__(params)
        self.exits = Exits(params)
        self.script = script
        self.closed_by_exits: list[tuple[datetime, bool]] = []

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        gone = self.exits.on_step(ctx)
        if gone:
            self.closed_by_exits.append((ctx.time, gone))  # type: ignore[arg-type]
        order = self.script.get(ctx.time)  # type: ignore[arg-type]
        if order is not None:
            side, volume, sl, tp = order
            getattr(ctx, side)(volume=volume, sl=sl, tp=tp)


def bar(i: int, high: float, low: float, close: float, open_: float | None = None) -> Bar:
    """Opens at 1.1000 for bar 1 (the entry) and mid-bar after, so no gap hits a stop."""
    if open_ is None:
        open_ = 1.1000 if i <= 1 else round((high + low) / 2, 5)
    return Bar(minute(i), open_, high, low, close, 1, 0)


def flat(i: int) -> Bar:
    return bar(i, 1.1001, 1.0999, 1.1000)


def run(
    bars: list[Bar],
    *,
    side: str = "buy",
    volume: float = 0.04,
    sl: float | None = None,
    tp: float | None = None,
    script: dict[datetime, tuple] | None = None,
    spread: int = 10,
    **params: int,
):
    """Enters at minute 1 (the fill is bar 1's open) unless `script` says otherwise."""
    script = script or {minute(1): (side, volume, sl, tp)}
    strategy = Exiting(ExitParams(**params), script)
    result = run_full(
        strategy, bars, tf=M1, rules_at=lambda _: RULES, costs=CostSettings(spread), volume=0.01
    )
    return result


def signals(result) -> list[tuple[int, str, float | None]]:
    return [(int((s.time - T0) / MINUTE), s.name, s.price) for s in result.signals if s.name != "x"]


def stops(result) -> list[tuple[int, str, float | None]]:
    """The position events that change or reject the stops: (minute, event, sl)."""
    return [
        (int((e.time - T0) / MINUTE), e.event, e.sl)
        for e in result.orders
        if e.type == "position" and e.event in ("changed", "rejected")
    ]


def closes(result) -> list[tuple[int, float | None]]:
    return [
        (int((e.time - T0) / MINUTE), e.volume)
        for e in result.orders
        if e.type == "close" and e.event == "placed"
    ]


# AC-21, 6.7, 6.8: the time stop


def test_the_time_stop_closes_the_position_after_max_bars_and_records_the_signal() -> None:
    result = run([flat(i) for i in range(8)], max_bars=3)
    # Bars 1, 2 and 3 are counted at the steps of minutes 2, 3 and 4; it closes at bar 4's open.
    assert signals(result) == [(4, "time stop", 1.1000)]
    [trade] = result.trades
    assert (trade.exit_time, trade.exit_reason) == (minute(4), "signal")


def test_the_time_stop_returns_true_and_counts_nothing_before_the_fill() -> None:
    strategy = Exiting(ExitParams(max_bars=2), {minute(2): ("buy", 0.04, None, None)})
    run_full(strategy, [flat(i) for i in range(8)], tf=M1, rules_at=lambda _: RULES, volume=0.01)
    # Filled at bar 2's open; bars 2 and 3 close at minutes 3 and 4.
    assert strategy.closed_by_exits == [(minute(4), True)]


def test_a_fill_on_the_last_bar_never_reaches_the_time_stop() -> None:
    bars = [flat(i) for i in range(6)]
    result = run(bars, script={minute(5): ("buy", 0.04, None, None)}, max_bars=2)
    # Bar 5 is the last: one bar counted, then the end-of-run close (6.7).
    assert [s for s in signals(result) if s[1] == "time stop"] == []
    assert [t.exit_reason for t in result.trades] == ["end_of_run"]


def test_a_weekend_gap_has_no_bars_so_the_time_stop_does_not_count_it() -> None:
    friday = datetime(2025, 1, 3, 23, 57, tzinfo=UTC)
    monday = datetime(2025, 1, 6, 0, 0, tzinfo=UTC)
    times = [
        friday,
        friday + MINUTE,
        friday + 2 * MINUTE,
        monday,
        monday + MINUTE,
        monday + 2 * MINUTE,
    ]
    bars = [Bar(t, 1.1, 1.1001, 1.0999, 1.1, 1, 0) for t in times]
    strategy = Exiting(ExitParams(max_bars=3), {friday + MINUTE: ("buy", 0.04, None, None)})
    result = run_full(strategy, bars, tf=M1, rules_at=lambda _: RULES, volume=0.01)
    # Fills at the open of the 23:59 bar; bars 23:59, Monday 00:00 are the three.
    [stop] = [s for s in result.signals if s.name == "time stop"]
    assert stop.time == monday + MINUTE


# AC-22, AC-23, 6.6: the partial close


def test_the_partial_close_closes_a_part_once() -> None:
    bars = [flat(0), bar(1, 1.1012, 1.1000, 1.1005)] + [
        bar(i, 1.1020, 1.1002, 1.1010) for i in (2, 3, 4)
    ]
    result = run(bars, partial_at_points=100, partial_percent=50)
    # Entry 1.1001 (ask); best high 1.1012: 110 points at the step of minute 2.
    assert closes(result) == [(2, 0.02)]
    assert [s[:2] for s in signals(result)] == [(2, "partial close")]


def test_the_partial_close_waits_for_the_move() -> None:
    bars = [flat(0), bar(1, 1.1010, 1.1000, 1.1005), bar(2, 1.1010, 1.1000, 1.1005)]
    assert closes(run(bars + [flat(3)], partial_at_points=100)) == []


def test_a_partial_below_volume_min_closes_nothing() -> None:
    bars = [flat(0), bar(1, 1.1020, 1.1000, 1.1005), bar(2, 1.1020, 1.1000, 1.1005), flat(3)]
    result = run(bars, volume=0.01, partial_at_points=100, partial_percent=50)
    assert closes(result) == []
    assert [s for s in signals(result) if s[1] == "partial close"] == []


def test_a_rest_below_volume_min_closes_the_whole_position() -> None:
    bars = [flat(0), bar(1, 1.1020, 1.1000, 1.1005)] + [
        bar(i, 1.1020, 1.1000, 1.1005) for i in (2, 3)
    ]
    strategy = Exiting(
        ExitParams(partial_at_points=100, partial_percent=70),
        {minute(1): ("buy", 0.03, None, None)},
    )
    rules = VolumeRules(100_000.0, 0.02, 0.01)
    result = run_full(strategy, bars, tf=M1, rules_at=lambda _: rules, volume=0.01)
    # 70 % of 0.03 = 0.021 -> 0.02, the rest 0.01 is below 0.02: the whole 0.03 closes.
    assert closes(result) == [(2, 0.03)]
    assert [s[1] for s in signals(result)] == ["partial close"]
    assert strategy.closed_by_exits == [(minute(2), True)]


def test_a_partial_close_stays_done_after_a_scale_in() -> None:
    bars = [flat(0), bar(1, 1.1012, 1.1000, 1.1005)] + [
        bar(i, 1.1020, 1.1002, 1.1010) for i in (2, 3, 4, 5)
    ]
    script = {minute(1): ("buy", 0.04, None, None), minute(3): ("buy", 0.02, None, None)}
    result = run(bars, script=script, partial_at_points=100)
    assert closes(result) == [(2, 0.02)]


def test_the_move_after_a_scale_in_uses_the_new_average_entry() -> None:
    # Buys of 0.02 at 1.1001 (minute 1) and at bar 2's open 1.1010 + 0.0001: average 1.1006.
    bars = [flat(0), flat(1), bar(2, 1.1012, 1.1008, 1.1010, 1.1010)]
    bars += [bar(i, 1.1060, 1.1020, 1.1030, 1.1030) for i in (3, 4)]
    script = {minute(1): ("buy", 0.02, None, None), minute(2): ("buy", 0.02, None, None)}
    result = run(bars, script=script, breakeven_at_points=50)
    [(m, event, sl)] = stops(result)
    assert (m, event) == (3, "changed") and abs(sl - 1.1006) < 1e-9


# AC-24, 6.5: break-even


def test_break_even_sets_the_stop_once_at_the_entry_plus_the_offset() -> None:
    bars = [flat(0)] + [bar(i, 1.1020, 1.1010, 1.1015) for i in (1, 2, 3, 4)]
    result = run(bars, breakeven_at_points=50, breakeven_offset_points=20, tp=1.2)
    assert stops(result) == [(2, "changed", 1.1003)]
    assert [s[1:] for s in signals(result)] == [("break-even", 1.1003)]
    changed = [e for e in result.orders if e.event == "changed"]
    assert changed[0].tp == 1.2  # the take profit stays


def test_break_even_of_a_short_sits_below_the_entry() -> None:
    bars = [flat(0)] + [bar(i, 1.0995, 1.0980, 1.0985) for i in (1, 2, 3)]
    result = run(bars, side="sell", breakeven_at_points=100, breakeven_offset_points=20)
    # A short fills at the bid open 1.1000; its best low 1.0980 is 200 points; sl 1.1000 - 0.0002.
    assert stops(result) == [(2, "changed", 1.0998)]


def test_a_break_even_the_broker_rejects_is_not_tried_again() -> None:
    bars = [flat(0), bar(1, 1.0996, 1.0985, 1.0993)] + [
        bar(i, 1.0996, 1.0985, 1.0993) for i in (2, 3, 4)
    ]
    result = run(bars, side="sell", spread=30, breakeven_at_points=100, breakeven_offset_points=50)
    # Level 1.1000 - 0.0005 = 1.0995 is above the close 1.0993 but not above the ask 1.0996.
    assert stops(result) == [(2, "rejected", 1.0995)]
    assert [s[1] for s in signals(result)] == ["break-even"]


def test_a_level_beyond_the_close_leaves_the_stop_and_waits() -> None:
    bars = [flat(0), bar(1, 1.1008, 1.1000, 1.1008), bar(2, 1.1030, 1.1020, 1.1025)]
    result = run(
        bars + [bar(3, 1.1030, 1.1020, 1.1025)], breakeven_at_points=50, breakeven_offset_points=100
    )
    # Level 1.1011 is above step 2's close 1.1008 (no signal), below step 3's close 1.1025.
    assert stops(result) == [(3, "changed", 1.1011)]
    assert [s[1:] for s in signals(result)] == [("break-even", 1.1011)]


# AC-25, 6.3, 6.5: trailing


def test_trailing_starts_at_the_start_move_and_signals_only_the_first_stop() -> None:
    bars = [
        flat(0),
        bar(1, 1.1010, 1.1005, 1.1008),
        bar(2, 1.1025, 1.1018, 1.1022),
        bar(3, 1.1030, 1.1019, 1.1028),
    ]
    result = run(bars + [bar(4, 1.1030, 1.1022, 1.1025)], trail_points=100, trail_start_points=200)
    # Move 90 at minute 2 (no trail); 240 at minute 3: sl 1.1015; minute 4: 1.1020.
    assert stops(result) == [(3, "changed", 1.1015), (4, "changed", 1.1020)]
    assert [s[1:] for s in signals(result)] == [("trailing stop", 1.1015)]


def test_trailing_from_0_trails_whatever_the_move() -> None:
    bars = [flat(0), bar(1, 1.1002, 1.1000, 1.1001), flat(2)]
    result = run(bars, trail_points=100)
    # The move is 1 point (long fills at the ask); sl = best high 1.1002 - 0.0010.
    assert stops(result) == [(2, "changed", 1.0992)]


def test_trailing_from_0_waits_for_the_first_counted_bar() -> None:
    # H1 steps over M1 bars; the M1 bars of 01:00-01:29 are missing, so the fill is at 01:30 and
    # the H1 bar of 01:00, which opens before it, is not counted (AC-20).
    hour = timedelta(hours=1)
    h1 = [Bar(T0 + i * hour, 1.1000, 1.1020, 1.0990, 1.1015, 1, 0) for i in range(5)]
    m1 = [
        Bar(T0 + i * MINUTE, 1.1015, 1.1020, 1.0990, 1.1015, 1, 0)
        for i in range(300)
        if not 60 <= i < 90
    ]
    strategy = Exiting(ExitParams(trail_points=100), {T0 + hour: ("buy", 0.04, None, None)})
    result = run_full(strategy, h1, tf=Timeframe.H1, m1=m1, rules_at=lambda _: RULES, volume=0.01)
    # Step 02:00 counts no bar; at 03:00 the bar of 02:00 gives best 1.1020 and sl 1.1010.
    assert [
        (e.time, e.sl) for e in result.orders if e.type == "position" and e.event == "changed"
    ] == [(T0 + 3 * hour, 1.1010)]


def test_trailing_retries_after_a_rejected_stop_with_no_new_signal() -> None:
    bars = [
        flat(0),
        bar(1, 1.1000, 1.0990, 1.0993),
        bar(2, 1.0995, 1.0980, 1.0970),
        bar(3, 1.0975, 1.0968, 1.0970),
    ]
    result = run(bars, side="sell", spread=30, trail_points=50)
    # Minute 2: 1.0990 + 0.0005 = 1.0995 is above the close 1.0993 but not the ask 1.0996.
    # Minute 3: best low 1.0980: 1.0985, above the ask 1.0973.
    assert stops(result)[:2] == [(2, "rejected", 1.0995), (3, "changed", 1.0985)]
    assert [s[1] for s in signals(result)] == ["trailing stop"]


def test_a_stop_not_tighter_than_the_current_one_stays() -> None:
    bars = [flat(0), bar(1, 1.1030, 1.1005, 1.1025)] + [
        bar(i, 1.1030, 1.1020, 1.1025) for i in (2, 3)
    ]
    result = run(bars, sl=1.0990, trail_points=100)
    # Trailing: 1.1030 - 0.0010 = 1.1020, tighter than 1.0990.
    assert stops(result) == [(2, "changed", 1.1020)]
    # 1.1030 - 0.0100 = 1.0930 is not tighter than 1.0990: no change, no signal.
    result = run(bars, sl=1.0990, trail_points=1000)
    assert stops(result) == [] and signals(result) == []


# AC-27, 6.4: the order at one step


def test_break_even_then_trailing_at_one_step() -> None:
    bars = [flat(0), bar(1, 1.1020, 1.1012, 1.1018), bar(2, 1.1020, 1.1012, 1.1018), flat(3)]
    result = run(bars, breakeven_at_points=50, breakeven_offset_points=20, trail_points=100)
    # Break-even 1.1003 first, then trailing 1.1020 - 0.0010 = 1.1010, tighter.
    assert stops(result) == [(2, "changed", 1.1003), (2, "changed", 1.1010)]
    assert [s[1] for s in signals(result)] == ["break-even", "trailing stop"]


def test_all_parts_act_in_the_order_partial_break_even_trailing() -> None:
    bars = [flat(0), bar(1, 1.1030, 1.1015, 1.1025), bar(2, 1.1030, 1.1015, 1.1025), flat(3)]
    result = run(bars, partial_at_points=100, breakeven_at_points=100, trail_points=100, max_bars=9)
    assert [s[1] for s in signals(result)] == ["partial close", "break-even", "trailing stop"]
    assert closes(result) == [(2, 0.02)]


def test_nothing_acts_after_the_time_stop() -> None:
    bars = [flat(0), bar(1, 1.1030, 1.1015, 1.1025), bar(2, 1.1030, 1.1015, 1.1025), flat(3)]
    result = run(bars, max_bars=1, partial_at_points=100, breakeven_at_points=100, trail_points=100)
    assert [s[1] for s in signals(result)] == ["time stop"]
    assert stops(result) == []
    assert closes(result) == [(2, 0.04)]


def test_a_probe_type_runs_the_exits_first() -> None:
    bars = [flat(0)] + [bar(i, 1.1020, 1.1010, 1.1015) for i in (1, 2, 3)]
    strategy = PartsProbe(PartsProbeParams(breakeven_at_points=50), {minute(1): "buy"})
    result = run_full(strategy, bars, tf=M1)
    assert [s.name for s in result.signals] == ["probe entry", "break-even"]


def test_the_exits_all_off_do_nothing() -> None:
    result = run([flat(i) for i in range(5)])
    assert stops(result) == [] and closes(result) == []


# B1-independent-positions AC-23: in hedging mode, each position on its own


def hedged(bars: list[Bar], script: dict[datetime, tuple], **params: int) -> tuple:
    strategy = Exiting(ExitParams(**params), script)
    result = run_full(
        strategy,
        bars,
        tf=M1,
        rules_at=lambda _: RULES,
        costs=CostSettings(10),
        volume=0.01,
        account=AccountSettings(mode="hedging"),
    )
    return strategy, result


def named(result, kind: str) -> list[tuple[int, float | None, int | None]]:
    """Events placing a `close` or changing stops: (minute, volume or sl, position ID)."""
    if kind == "close":
        rows = [e for e in result.orders if e.type == "close" and e.event == "placed"]
        return [(int((e.time - T0) / MINUTE), e.volume, e.position_id) for e in rows]
    rows = [e for e in result.orders if e.type == "position" and e.event == "changed"]
    return [(int((e.time - T0) / MINUTE), e.sl, e.position_id) for e in rows]


def test_ip_ac23_the_time_stop_counts_each_position_from_its_own_fill() -> None:
    script = {minute(1): ("buy", 0.04, None, None), minute(3): ("buy", 0.04, None, None)}
    strategy, result = hedged([flat(i) for i in range(9)], script, max_bars=3)
    # ID 1 counts bars 1-3 (steps 2-4), ID 2 bars 3-5 (steps 4-6)
    assert named(result, "close") == [(4, 0.04, 1), (6, 0.04, 2)]
    assert [s[:2] for s in signals(result)] == [(4, "time stop"), (6, "time stop")]
    # True only when no position is left: at step 4 ID 2 is still open
    assert strategy.closed_by_exits == [(minute(6), True)]
    assert [(t.position_id, t.exit_time) for t in result.trades] == [(1, minute(4)), (2, minute(6))]


def test_ip_ac23_break_even_moves_each_position_from_its_own_entry() -> None:
    # ID 1 buys at 1.1001 (bar 1); ID 2 at bar 2's open 1.1003 + 0.0001 = 1.1004
    bars = [flat(0), flat(1), bar(2, 1.1005, 1.1001, 1.1003, 1.1003)]
    bars += [bar(3, 1.1008, 1.1004, 1.1006), bar(4, 1.1010, 1.1006, 1.1008)]
    bars += [bar(5, 1.1010, 1.1006, 1.1008)]
    script = {minute(1): ("buy", 0.04, None, None), minute(2): ("buy", 0.04, None, None)}
    _, result = hedged(bars, script, breakeven_at_points=50)
    # bar 3's high 1.1008 is 70 points from ID 1's entry, 40 from ID 2's; bar 4's 1.1010 is 60
    # from ID 2's: each stop goes to its own entry, once
    assert named(result, "stops") == [(4, 1.1001, 1), (5, 1.1004, 2)]
    assert [s[:2] for s in signals(result)] == [(4, "break-even"), (5, "break-even")]


def test_ip_ac23_the_partial_close_acts_once_per_position() -> None:
    # ID 1 buys at 1.1001, ID 2 at 1.1004 (as above)
    bars = [flat(0), flat(1), bar(2, 1.1005, 1.1001, 1.1003, 1.1003)]
    bars += [bar(3, 1.1012, 1.1004, 1.1008), bar(4, 1.1016, 1.1008, 1.1012)]
    bars += [bar(i, 1.1020, 1.1012, 1.1016) for i in (5, 6)]
    script = {minute(1): ("buy", 0.04, None, None), minute(2): ("buy", 0.04, None, None)}
    _, result = hedged(bars, script, partial_at_points=100, partial_percent=50)
    # ID 1 moves 110 points by bar 3, ID 2 120 by bar 4: half of each position, never again
    assert named(result, "close") == [(4, 0.02, 1), (5, 0.02, 2)]
    assert [(t.position_id, t.volume) for t in result.trades] == [(1, 0.04), (2, 0.04)]


def test_ip_ac23_trailing_follows_each_position_from_its_own_fill() -> None:
    # ID 1 fills at bar 1, ID 2 at bar 3: ID 2's best counts only bars from bar 3
    bars = [flat(0), bar(1, 1.1070, 1.1000, 1.1065), bar(2, 1.1066, 1.1061, 1.1063)]
    bars += [bar(i, 1.1064, 1.1061, 1.1063) for i in (3, 4)]
    script = {minute(1): ("buy", 0.04, None, None), minute(3): ("buy", 0.04, None, None)}
    _, result = hedged(bars, script, trail_points=100)
    # ID 1 at step 2: best 1.1070 - 0.0010; ID 2 at step 4: best 1.1064 - 0.0010, not ID 1's
    assert named(result, "stops") == [(2, 1.1060, 1), (4, 1.1054, 2)]


# AC-26, AC-28: a stop only ever tightens and stays behind the close


@st.composite
def paths(draw) -> list[Bar]:
    price = 1.1
    out = []
    for i in range(draw(st.integers(3, 25))):
        close = round(price + draw(st.integers(-300, 300)) * 1e-5, 5)
        high = round(max(price, close) + draw(st.integers(0, 300)) * 1e-5, 5)
        low = round(min(price, close) - draw(st.integers(0, 300)) * 1e-5, 5)
        out.append(Bar(minute(i), price, high, low, close, 1, 0))
        price = close
    return out


@pytest.mark.slow
@settings(max_examples=120, derandomize=True, deadline=None, database=None)
@given(
    bars=paths(),
    side=st.sampled_from(["buy", "sell"]),
    trail=st.sampled_from([0, 20, 150]),
    trail_start=st.sampled_from([0, 100]),
    be=st.sampled_from([0, 50]),
    offset=st.sampled_from([-30, 0, 30]),
    partial=st.sampled_from([0, 80]),
    spread=st.sampled_from([0, 10, 40]),
)
def test_a_stop_only_tightens_and_never_reaches_the_close(
    bars, side, trail, trail_start, be, offset, partial, spread
) -> None:
    result = run(
        bars,
        side=side,
        spread=spread,
        trail_points=trail,
        trail_start_points=trail_start,
        breakeven_at_points=be,
        breakeven_offset_points=offset,
        partial_at_points=partial,
    )
    closes_at = {minute(i + 1): b.close for i, b in enumerate(bars)}
    previous = None
    for event in result.orders:
        if event.type != "position" or event.event != "changed":
            continue
        close = closes_at[event.time]
        if side == "buy":
            assert event.sl < close
            assert previous is None or event.sl >= previous
        else:
            assert event.sl > close
            assert previous is None or event.sl <= previous
        previous = event.sl
