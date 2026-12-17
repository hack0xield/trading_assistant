"""The Wilder ATR (B1-atr-zone-e50 AC-1, AC-2)."""

import random
from collections import deque

import pytest

from backtester.domain.indicators.wilder_atr import WilderAtr

CONTAINERS = (list, dict, set, tuple, deque, bytearray)


def test_ac_1_hand_series_wilder_smoothing_and_no_value_before_the_nth_bar() -> None:
    atr = WilderAtr(3)
    assert atr.update(10, 8, 9) is None  # TR0 = high - low = 2, ATR0 = 2
    assert atr.value is None
    assert atr.update(11, 9, 10) is None  # TR = 2
    got = atr.update(13, 10, 12)  # TR = max(3, 3, 0) = 3, ATR = 2 + (3 - 2) / 3
    assert got == pytest.approx(2 + 1 / 3)
    assert atr.value == got
    # TR = max(3, |12 - 12|, |9 - 12|) = 3
    assert atr.update(12, 9, 10) == pytest.approx(2 + 1 / 3 + (3 - (2 + 1 / 3)) / 3)


def test_ac_1_true_range_uses_the_gap_to_the_previous_close() -> None:
    atr = WilderAtr(1)
    atr.update(10, 9, 9.5)
    assert atr.update(15, 14, 14.5) == pytest.approx(5.5)
    assert atr.update(13, 12, 12.5) == pytest.approx(2.5)  # |12 - 14.5|


def test_ac_1_matches_the_recursive_definition_on_random_bars() -> None:
    rnd = random.Random(7)
    n, close, expected, prev = 14, 100.0, 0.0, None
    atr = WilderAtr(n)
    for i in range(300):
        high = close + rnd.uniform(0, 3)
        low = close - rnd.uniform(0, 3)
        new_close = rnd.uniform(low, high)
        tr = high - low if prev is None else max(high - low, abs(high - prev), abs(low - prev))
        expected = tr if prev is None else expected + (tr - expected) / n
        got = atr.update(high, low, new_close)
        assert (got is None) == (i < n - 1)
        if got is not None:
            assert got == pytest.approx(expected, rel=1e-12)
        prev, close = new_close, new_close


def test_ac_2_state_is_scalars_after_2000_updates() -> None:
    atr = WilderAtr(14)
    rnd = random.Random(1)
    for _ in range(2000):
        c = rnd.uniform(90, 110)
        atr.update(c + 1, c - 1, c)
    assert not any(isinstance(v, CONTAINERS) for v in vars(atr).values())
