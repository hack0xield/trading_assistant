"""MT5's ZigZag (B1-mz-e50-core AC-1 to AC-4, D-1, 6.12).

Hand series: a rising ramp of 1 per bar, bars with high = path + 0.2 and low = path - 0.2.
Depth 3, deviation 0, backstep 2 unless said otherwise.
"""

import random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backtester.domain.indicators.zigzag import Point, ZigZag, zigzag_points

HALF = 0.2


def bars(path: list[float]) -> tuple[list[float], list[float]]:
    return [p + HALF for p in path], [p - HALF for p in path]


def up(start: float, end: float) -> list[float]:
    return [float(v) for v in range(int(start), int(end) + 1)]


def down(start: float, end: float) -> list[float]:
    return [float(v) for v in range(int(start), int(end) - 1, -1)]


def run(path: list[float], depth: int = 3, backstep: int = 2) -> ZigZag:
    zz = ZigZag(depth, 0.0, backstep)
    for high, low in zip(*bars(path), strict=True):
        zz.update(high, low)
    return zz


TOP = up(0, 60) + down(59, 21)  # 100 bars: a high at bar 60, then a fall to bar 99


def test_first_extremum_is_the_top_of_the_first_leg() -> None:
    highs, lows = bars(TOP)

    points = zigzag_points(highs, lows, 3, 0.0, 2)

    assert points == [Point(60, 60 + HALF, "high"), Point(99, 21 - HALF, "low")]
    assert run(TOP).candidate == Point(99, 21 - HALF, "low")


def test_a_new_swing_starts_with_the_opposite_extreme_and_a_more_extreme_mark_replaces_it() -> None:
    zz = run(TOP)
    seen = []
    for p in (21.0, 22.0, 23.0, 24.0):
        zz.update(p + HALF, p - HALF)
        seen.append(zz.candidate)

    assert seen == [
        Point(99, 21 - HALF, "low"),  # a bar with the same low marks nothing new
        Point(99, 21 - HALF, "low"),  # a high equal to the window's last high marks nothing
        Point(102, 23 + HALF, "high"),  # the opposite extreme: a new swing, a new version
        Point(103, 24 + HALF, "high"),  # a strictly higher mark replaces the candidate
    ]
    assert [p.kind for p in zz.points] == ["high", "low", "high"]


def test_a_lower_low_replaces_the_candidate_low() -> None:
    zz = run(TOP)

    zz.update(20 + HALF, 20 - HALF)

    assert zz.candidate == Point(100, 20 - HALF, "low")
    assert [p.index for p in zz.points] == [60, 100]


def test_an_equal_extreme_changes_nothing() -> None:
    zz = run(TOP + [21.0, 22.0, 23.0, 24.0])
    before = zz.points

    zz.update(24 + HALF, 24 - HALF)  # the same bar again: an equal high

    assert zz.points == before
    assert zz.candidate == Point(103, 24 + HALF, "high")

    low = run(TOP)
    low.update(21 + HALF, 21 - HALF)  # and an equal low
    assert low.candidate == Point(99, 21 - HALF, "low")


def tail_series(tail: list[tuple[float, float]]) -> tuple[list[float], list[float]]:
    highs, lows = bars(up(0, 95))
    return highs + [h for h, _ in tail], lows + [low for _, low in tail]


def test_backstep_removes_an_earlier_mark_within_its_reach() -> None:
    # A ramp to bar 97, a low at 98, then a high at 100 and a low at 101 that bar 102's higher
    # high only removes when its backstep reaches back two bars.
    path = up(0, 97) + [90.0, 90.0, 93.0, 93.0, 95.0]
    highs, lows = bars(path)

    short = zigzag_points(highs, lows, 2, 0.0, 1)
    long = zigzag_points(highs, lows, 2, 0.0, 3)

    assert [(p.index, p.kind) for p in short] == [
        (97, "high"),
        (98, "low"),
        (100, "high"),
        (101, "low"),
        (102, "high"),
    ]
    assert [(p.index, p.kind) for p in long] == [(97, "high"), (98, "low"), (102, "high")]


def test_an_outside_bar_starts_no_swing() -> None:
    # Bar 99 is the lowest low and the highest high of its window: marked both ways.
    outside = [(88.0, 84.0), (88.0, 84.0), (88.0, 86.0), (90.0, 86.0)]
    inside = [(88.0, 84.0), (88.0, 84.0), (88.0, 86.0), (87.0, 85.0)]

    with_outside = zigzag_points(*tail_series(outside), 2, 0.0, 1)
    without = zigzag_points(*tail_series(inside), 2, 0.0, 1)

    assert [(p.index, p.kind) for p in with_outside] == [(95, "high"), (96, "low"), (97, "high")]
    assert with_outside[:3] == without[:3]
    assert without[-1].index == 99
    assert len(without) == 4


def test_nothing_under_100_bars() -> None:
    highs, lows = bars(TOP)
    zz = ZigZag(3, 0.0, 2)

    candidates = []
    for high, low in zip(highs, lows, strict=True):
        zz.update(high, low)
        candidates.append(zz.candidate)

    assert zigzag_points(highs[:99], lows[:99], 3, 0.0, 2) == []
    assert candidates[:99] == [None] * 99
    assert candidates[99] == Point(99, 21 - HALF, "low")
    assert len(zigzag_points(highs, lows, 3, 0.0, 2)) == 2


class Spy(list):
    """A list that notes which indexes were read."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: set[int] = set()

    def __getitem__(self, key):
        if isinstance(key, slice):
            self.seen.update(range(*key.indices(len(self))))
        else:
            self.seen.add(key if key >= 0 else len(self) + key)
        return super().__getitem__(key)


def walk(seed: int, count: int) -> tuple[list[float], list[float]]:
    rng = random.Random(seed)
    price, highs, lows = 100.0, [], []
    for _ in range(count):
        price += rng.gauss(0, 1.0)
        highs.append(round(price + abs(rng.gauss(0, 0.5)), 2))
        lows.append(round(price - abs(rng.gauss(0, 0.5)), 2))
    return highs, lows


@pytest.mark.slow
@given(
    seed=st.integers(0, 2**32),
    count=st.integers(100, 400),
    depth=st.sampled_from([2, 5, 12, 30]),
    backstep=st.sampled_from([1, 3, 10]),
    deviation=st.sampled_from([0.0, 0.05, 0.5]),
)
@settings(max_examples=25, deadline=None)
def test_each_update_equals_the_full_recalculation(
    seed: int, count: int, depth: int, backstep: int, deviation: float
) -> None:
    highs, lows = walk(seed, count)
    zz = ZigZag(depth, deviation, backstep)
    spy_high, spy_low = Spy(), Spy()
    zz._high, zz._low = spy_high, spy_low  # observe the reads from outside
    for i in range(count):
        old = zz.points
        spy_high.seen.clear()
        spy_low.seen.clear()
        zz.update(highs[i], lows[i])
        n = i + 1

        assert zz.points == zigzag_points(highs[:n], lows[:n], depth, deviation, backstep)
        # An update recalculates from one of the points it had, no later than the third newest,
        # and reads that span plus the depth and backstep windows (7.1).
        if n > 100 and len(old) >= 3 and zz.recalc_start != depth:
            assert zz.recalc_start <= old[-3].index
            read = spy_high.seen | spy_low.seen
            assert len(read) <= depth + backstep + (n - zz.recalc_start)
            assert min(read) >= zz.recalc_start - depth
