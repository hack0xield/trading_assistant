"""Steps of a live or signal run from M1 bars as they come (B3-live-runner AC-11, D-5).

The reference is the backtest's `steps()` over the bars built from all the M1 bars so far: a live
run's steps, fed in any slices, are exactly the steps it gives up to the newest M1 bar's open time
(each with the same closed bars, timeframes and times). Bars are drawn with gaps of minutes, hours
and days, from a plain Thursday evening and from the eves of both 2025 DST changes in
Europe/Athens.
"""

import random
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backtester.domain.market.bars import BarBuilder
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.live_steps import LiveSteps
from backtester.domain.market.steps import Step, steps
from backtester.domain.market.timeframe import Timeframe

RULE = ServerTimeRule(zone="Europe/Athens")
TFS = list(Timeframe)
ANCHORS = (
    datetime(2025, 1, 9, 20, 30, tzinfo=UTC),  # Thursday 22:30 server: a day and a week end soon
    datetime(2025, 3, 29, 20, 0, tzinfo=UTC),  # the eve of the spring DST change
    datetime(2025, 10, 25, 20, 0, tzinfo=UTC),  # the eve of the autumn DST change
)


def make_m1(anchor: datetime, runs: list[tuple[int, int]], seed: int) -> list[Bar]:
    """Runs of consecutive M1 bars, each followed by a gap of that many minutes; random prices."""
    rng = random.Random(seed)
    out: list[Bar] = []
    t, close = anchor, 110_000
    for length, gap in runs:
        for _ in range(length):
            o = close + rng.randint(-3, 3)
            close = o + rng.randint(-15, 15)
            high, low = max(o, close) + rng.randint(0, 9), min(o, close) - rng.randint(0, 9)
            out.append(Bar(t, o / 1e5, high / 1e5, low / 1e5, close / 1e5, rng.randint(1, 9), 3))
            t += timedelta(minutes=1)
        t += timedelta(minutes=gap)
    return out


def reference(tfs: list[Timeframe], m1: list[Bar]) -> list[Step]:
    """The backtest's steps over `m1`, closed by the last M1 bar's open time."""
    built = {}
    for tf in tfs:
        builder = BarBuilder(tf, RULE)
        builder.add(m1)
        built[tf] = builder.closed()
    return steps(built, m1[-1].time_utc)[1]


def fed(tfs: list[Timeframe], m1: list[Bar], cuts: list[int]) -> list[list[Step]]:
    """What each `add` gives when `m1` comes in the slices that end at `cuts`."""
    live = LiveSteps(tfs, RULE)
    bounds = sorted({c for c in cuts if 0 < c < len(m1)} | {len(m1)})
    out, start = [], 0
    for end in bounds:
        out.append(live.add(m1[start:end]))
        start = end
    return out


def check(tfs: list[Timeframe], m1: list[Bar], cuts: list[int]) -> None:
    got = fed(tfs, m1, cuts)
    whole = reference(tfs, m1)
    assert [s for part in got for s in part] == whole
    # Each `add` gives the steps closed by its newest M1 bar's open time, and no later one.
    bounds = sorted({c for c in cuts if 0 < c < len(m1)} | {len(m1)})
    before = datetime.min.replace(tzinfo=UTC)
    for part, end in zip(got, bounds, strict=True):
        newest = m1[end - 1].time_utc
        assert part == [s for s in whole if before < s.time <= newest]
        before = newest


runs = st.lists(
    st.tuples(
        st.integers(1, 150),
        st.one_of(st.just(0), st.integers(1, 40), st.integers(60, 600), st.integers(1440, 4400)),
    ),
    min_size=1,
    max_size=5,
)


@pytest.mark.slow
@settings(max_examples=150, derandomize=True, deadline=None, database=None)
@given(
    anchor=st.sampled_from(ANCHORS),
    parts=runs,
    seed=st.integers(0, 2**32 - 1),
    tfs=st.lists(st.sampled_from(TFS), min_size=1, max_size=4, unique=True),
    cuts=st.lists(st.integers(0, 800), max_size=12),
)
def test_ac_11_live_steps_fed_in_random_slices_equal_the_backtest_steps(
    anchor: datetime,
    parts: list[tuple[int, int]],
    seed: int,
    tfs: list[Timeframe],
    cuts: list[int],
) -> None:
    check(tfs, make_m1(anchor, parts, seed), cuts)


FIXED = [
    # one bar at a time across a day end and a weekend, every timeframe
    (ANCHORS[0], [(90, 0), (30, 2 * 1440 + 600), (40, 0)], TFS, list(range(160))),
    # the warm-up in one slice, then single bars, across the autumn DST change
    (
        ANCHORS[2],
        [(200, 7), (100, 180), (120, 0)],
        [Timeframe.M5, Timeframe.H1, Timeframe.D1],
        [300, *range(301, 427)],
    ),
    # slices cut inside the open period of each timeframe, across the spring DST change
    (
        ANCHORS[1],
        [(150, 61), (150, 0)],
        [Timeframe.M15, Timeframe.M30, Timeframe.H4],
        [7, 59, 61, 133, 241, 299],
    ),
]


@pytest.mark.parametrize(("anchor", "parts", "tfs", "cuts"), FIXED)
def test_ac_11_live_steps_equal_the_backtest_steps_on_fixed_cases(
    anchor: datetime, parts: list[tuple[int, int]], tfs: list[Timeframe], cuts: list[int]
) -> None:
    check(tfs, make_m1(anchor, parts, 1), cuts)


def test_ac_11_the_step_of_a_bar_comes_with_the_first_m1_bar_at_or_after_its_close() -> None:
    # H1 from 10:00Z: the 10:00 bar closes at 11:00, so it is a step once the 11:00 M1 bar is in.
    h10 = datetime(2025, 1, 6, 10, tzinfo=UTC)
    m1 = [Bar(h10 + timedelta(minutes=i), 1.1, 1.1, 1.1, 1.1, 1, 0) for i in range(61)]
    live = LiveSteps([Timeframe.H1], RULE)

    assert live.add(m1[:60]) == []
    [step] = live.add(m1[60:])

    assert step.time == h10 + timedelta(hours=1)
    [bar] = step.closed
    assert (bar.tf, bar.bar.time_utc, bar.close_utc) == (Timeframe.H1, h10, step.time)
