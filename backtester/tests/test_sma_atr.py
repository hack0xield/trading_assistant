"""The shared SMA and ATR on hand values (B1-shared-parts AC-1, AC-2, AC-3, D-5)."""

import pytest

from backtester.domain.indicators.atr import Atr
from backtester.domain.indicators.sma import Sma


def test_sma_of_three_closes() -> None:
    sma = Sma(3)
    assert [sma.update(c) for c in (1.0, 2.0, 6.0, 7.0)] == [None, None, 3.0, 5.0]
    assert sma.value == 5.0


def test_sma_has_no_value_before_n_bars() -> None:
    sma = Sma(5)
    for i in range(4):
        assert sma.update(float(i)) is None
        assert sma.value is None
    assert sma.update(4.0) == 2.0


def test_sma_of_one_bar_window() -> None:
    sma = Sma(1)
    assert sma.update(1.5) == 1.5
    assert sma.update(2.5) == 2.5


def test_atr_of_three_bars_first_value_at_bar_four() -> None:
    atr = Atr(3)
    # (high, low, close); true ranges after the first bar: 2.0, 3.0, 1.0, then 4.0
    bars = [
        (10.0, 8.0, 9.0),
        (11.0, 9.0, 10.0),  # max(11, 9) - min(9, 9) = 2
        (12.0, 9.0, 11.0),  # max(12, 10) - min(9, 10) = 3
        (11.5, 10.5, 11.0),  # max(11.5, 11) - min(10.5, 11) = 1
        (13.0, 9.0, 12.0),  # max(13, 11) - min(9, 11) = 4
    ]
    got = [atr.update(*b) for b in bars]
    assert got[:3] == [None, None, None]
    assert got[3] == pytest.approx((2 + 3 + 1) / 3)
    assert got[4] == pytest.approx((3 + 1 + 4) / 3)
    assert atr.value == got[4]


def test_atr_gap_up_uses_the_previous_close() -> None:
    atr = Atr(1)
    atr.update(10.0, 9.0, 9.5)
    # the bar is 11.0-10.5 but opens above the previous close 9.5: true range 11.0 - 9.5
    assert atr.update(11.0, 10.5, 10.8) == pytest.approx(1.5)


def test_atr_gap_down_uses_the_previous_close() -> None:
    atr = Atr(1)
    atr.update(10.0, 9.0, 9.5)
    # the bar is 8.5-8.0 below the previous close 9.5: true range 9.5 - 8.0
    assert atr.update(8.5, 8.0, 8.2) == pytest.approx(1.5)


def test_atr_has_no_value_before_n_plus_one_bars() -> None:
    atr = Atr(4)
    for i in range(4):
        assert atr.update(2.0 + i, 1.0 + i, 1.5 + i) is None
    assert atr.value is None
    assert atr.update(6.0, 5.0, 5.5) is not None


def test_each_holds_at_most_n_values() -> None:
    sma, atr = Sma(7), Atr(7)
    for i in range(10_000):
        c = 1.0 + (i % 13) * 0.01
        sma.update(c)
        atr.update(c + 0.02, c - 0.02, c)
    assert len(sma._closes) == 7
    assert len(atr._ranges) == 7
    assert sma.value == pytest.approx(sum(1.0 + (i % 13) * 0.01 for i in range(9_993, 10_000)) / 7)
    assert atr.value == pytest.approx(
        sum(
            max(1.0 + (i % 13) * 0.01 + 0.02, 1.0 + ((i - 1) % 13) * 0.01)
            - min(1.0 + (i % 13) * 0.01 - 0.02, 1.0 + ((i - 1) % 13) * 0.01)
            for i in range(9_993, 10_000)
        )
        / 7
    )
