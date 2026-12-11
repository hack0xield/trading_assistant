"""The chart timeframe rule, higher-timeframe bars and snapping (B2-run-viewer AC-9, AC-53, 6.8)."""

from __future__ import annotations

from datetime import UTC, datetime

import pyarrow as pa
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from backtester.domain.market.bars import BarBuilder
from backtester.domain.market.broker import Bar, ServerTimeRule, to_ms
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.chart import (
    CHART_TIMEFRAMES,
    MAX_BARS,
    bar_opens,
    build_bars,
    chart_timeframe,
    snap,
)

RULE = ServerTimeRule(zone="Europe/Athens")
M1, M5, M15, M30, H1, H4, D1 = (Timeframe(x) for x in ("M1", "M5", "M15", "M30", "H1", "H4", "D1"))


def ms(*args: int) -> int:
    return to_ms(datetime(*args, tzinfo=UTC))


def test_timeframe_rule_boundaries_of_the_lowest_timeframe() -> None:
    assert MAX_BARS == 20_000
    assert CHART_TIMEFRAMES == (M5, M15, M30, H1, H4, D1)
    assert chart_timeframe(M1, 20_000 * 60) is M1
    assert chart_timeframe(M1, 20_000 * 60 + 1) is M5
    assert chart_timeframe(M1, 20_000 * 300) is M5
    assert chart_timeframe(M1, 20_000 * 300 + 1) is M15
    assert chart_timeframe(M1, 20_000 * 900 + 1) is M30
    assert chart_timeframe(M1, 20_000 * 1800 + 1) is H1
    assert chart_timeframe(M1, 20_000 * 3600 + 1) is H4
    assert chart_timeframe(M1, 20_000 * 14400 + 1) is D1


def test_timeframe_rule_for_an_h1_run_starts_above_it() -> None:
    assert chart_timeframe(H1, 20_000 * 3600) is H1
    assert chart_timeframe(H1, 20_000 * 3600 + 1) is H4
    assert chart_timeframe(H1, 20_000 * 14400 + 1) is D1


def test_timeframe_rule_too_long_is_none_past_d1() -> None:
    assert chart_timeframe(M1, 20_000 * 86400) is D1
    assert chart_timeframe(M1, 20_000 * 86400 + 1) is None
    assert chart_timeframe(D1, 20_000 * 86400 + 1) is None


def m1_table(rows: list[tuple[int, float, float, float, float]]) -> pa.Table:
    return pa.table(
        {
            "time": pa.array([r[0] for r in rows], pa.timestamp("ms", tz="UTC")),
            "open": [r[1] for r in rows],
            "high": [r[2] for r in rows],
            "low": [r[3] for r in rows],
            "close": [r[4] for r in rows],
        }
    )


def test_build_m5_bars_by_hand() -> None:
    # Winter: server = UTC + 2 h, so UTC 08:00 is server 10:00.
    t = ms(2025, 1, 15, 8)
    table = m1_table(
        [
            (t, 1.0, 1.5, 0.9, 1.1),
            (t + 60_000, 1.1, 2.0, 1.0, 1.2),
            (t + 4 * 60_000, 1.2, 1.3, 0.5, 1.25),
            (t + 5 * 60_000, 2.0, 2.1, 1.9, 2.05),
        ]
    )
    out = build_bars(table, M5, RULE).to_pydict()
    assert out == {
        "time": [t, t + 300_000],
        "open": [1.0, 2.0],
        "high": [2.0, 2.1],
        "low": [0.5, 1.9],
        "close": [1.25, 2.05],
    }


def test_build_h4_and_d1_bars_open_at_server_midnight_in_utc() -> None:
    mid = ms(2025, 1, 14, 22)  # server 2025-01-15 00:00
    table = m1_table(
        [
            (mid + 30 * 60_000, 1.0, 1.4, 0.8, 1.2),
            (mid + 3 * 3_600_000, 1.2, 1.9, 1.1, 1.5),  # server 03:00
            (mid + 4 * 3_600_000, 1.5, 1.6, 1.0, 1.1),  # server 04:00
            (mid + 24 * 3_600_000, 3.0, 3.1, 2.9, 3.05),  # next day
        ]
    )
    h4 = build_bars(table, H4, RULE).to_pydict()
    assert h4["time"] == [mid, mid + 4 * 3_600_000, mid + 24 * 3_600_000]
    assert h4["open"] == [1.0, 1.5, 3.0]
    assert h4["high"] == [1.9, 1.6, 3.1]
    assert h4["low"] == [0.8, 1.0, 2.9]
    assert h4["close"] == [1.5, 1.1, 3.05]
    d1 = build_bars(table, D1, RULE).to_pydict()
    assert d1["time"] == [mid, mid + 24 * 3_600_000]
    assert (d1["open"], d1["high"], d1["low"], d1["close"]) == (
        [1.0, 3.0],
        [1.9, 3.1],
        [0.8, 2.9],
        [1.1, 3.05],
    )


def test_bar_opens_follow_the_dst_change_of_the_day() -> None:
    # 2025-03-30: server clocks jump 03:00 -> 04:00 at 01:00 UTC; the D1 period opens at
    # the winter midnight, 22:00 UTC on the 29th, for times before and after the jump.
    mid = ms(2025, 3, 29, 22)
    times = pa.array([mid, ms(2025, 3, 30, 0, 59), ms(2025, 3, 30, 12)], pa.int64())
    assert bar_opens(times, D1, RULE).to_pylist() == [mid] * 3
    # The next day opens at 21:00 UTC (summer, +3 h).
    assert bar_opens(pa.array([ms(2025, 3, 30, 21)]), D1, RULE).to_pylist() == [ms(2025, 3, 30, 21)]


def reference(rows: list[tuple[int, float, float, float, float]], tf: Timeframe) -> list[tuple]:
    builder = BarBuilder(tf, RULE)
    builder.add(
        Bar(datetime.fromtimestamp(r[0] / 1000, UTC), r[1], r[2], r[3], r[4], 1, 0) for r in rows
    )
    return [(to_ms(b.time_utc), b.open, b.high, b.low, b.close) for b in builder.bars()]


# The two Europe/Athens changes of 2025: forward at 01:00 UTC on 03-30, back at 01:00 UTC on 10-26.
CHANGES = [ms(2025, 3, 30, 1), ms(2025, 10, 26, 1)]


@st.composite
def series(draw: st.DrawFn) -> list[tuple[int, float, float, float, float]]:
    start = draw(st.sampled_from(CHANGES)) + draw(st.integers(-1500, 1500)) * 60_000
    span = draw(st.integers(10, 2500))
    minutes = sorted(draw(st.sets(st.integers(0, span), min_size=1, max_size=400)))
    rows = []
    for m in minutes:
        t = start + m * 60_000
        # The repeated server hour of the fall-back (01:00-01:59 UTC) is skipped: `BarBuilder`
        # opens a second bar there for a sub-hour timeframe (backtester/INSIGHTS.md 2026-12-08).
        if CHANGES[1] <= t < CHANGES[1] + _HOUR:
            continue
        o, h, lo, c = (draw(st.integers(1, 1000)) / 100 for _ in range(4))
        rows.append((t, o, h, lo, c))
    return rows


_HOUR = 3_600_000


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(rows=series(), tf=st.sampled_from(CHART_TIMEFRAMES))
def test_build_bars_equals_bar_builder_for_every_timeframe(
    rows: list[tuple[int, float, float, float, float]], tf: Timeframe
) -> None:
    if not rows:
        return
    got = build_bars(m1_table(rows), tf, RULE).to_pydict()
    assert list(zip(*got.values(), strict=True)) == reference(rows, tf)


def test_snap_keeps_the_last_line_value_and_every_marker() -> None:
    t = ms(2025, 1, 14, 22)  # an H1 bar at server 00:00
    values = pa.table(
        {
            "name": ["A", "A", "A", "A", "M", "M"],
            "view": ["used", "used", "final", "used", "used", "used"],
            "time": [t, t + 60_000, t + 120_000, t + 3_600_000, t + 1000, t + 2000],
            "value": [1.0, 2.0, None, 4.0, 7.0, 8.0],
        }
    )
    lines = snap(values.slice(0, 4), H1, RULE, True).to_pydict()
    assert lines == {
        "name": ["A", "A", "A"],
        "view": ["used", "final", "used"],
        "time": [t, t, t + 3_600_000],
        "value": [2.0, None, 4.0],
    }
    markers = snap(values.slice(4), H1, RULE, False).to_pydict()
    assert markers["time"] == [t, t]
    assert markers["value"] == [7.0, 8.0]


def test_snap_keeps_one_line_value_per_m30_bar_over_the_dst_fall_back() -> None:
    # 2025-10-26: server clocks go back 04:00 -> 03:00 at 01:00 UTC, so 01:00-01:59 UTC falls
    # in the M30 periods of 00:00 and 00:30 UTC again; 02:00 UTC is server 04:00.
    start = ms(2025, 10, 26)
    values = pa.table(
        {
            "name": ["A"] * 15,
            "view": ["used"] * 15,
            "time": [start + m * 60_000 for m in range(0, 150, 10)],
            "value": [float(i) for i in range(15)],
        }
    )
    lines = snap(values, M30, RULE, True).to_pydict()
    assert lines["time"] == [start, start + 1_800_000, start + 7_200_000]
    assert lines["value"] == [8.0, 11.0, 14.0]


def test_snap_to_an_empty_table_stays_empty() -> None:
    empty = pa.table({"name": ["x"], "time": [0]}).slice(0, 0)
    assert snap(empty, H1, RULE, True).num_rows == 0
    assert build_bars(m1_table([]), H1, RULE).num_rows == 0
