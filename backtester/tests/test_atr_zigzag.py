"""The ATR ZigZag (B1-atr-zone-e50 AC-2 to AC-6, D-2, D-3).

Hand series: ATR period 2 and multiplier 1.5. A bar is `close +- 1`, and closes that move by
at most 1 keep the Wilder ATR at 2, so the threshold is 3.
"""

import csv
from collections import deque
from pathlib import Path

import pytest

from backtester.domain.indicators.atr_zigzag import AtrZigZag, Candidate

SOURCE = (
    Path(__file__).resolve().parents[2] / "docs/strategies/atr_zone_e50/source/E50_H1_MZ50_SL70_v2"
)
Bar = tuple[float, float, float]


def ramp(closes: list[float]) -> list[Bar]:
    return [(c + 1, c - 1, c) for c in closes]


def feed(zz: AtrZigZag, bars: list[Bar]) -> list[list[Candidate]]:
    return [zz.update(h, lo, c) for h, lo, c in bars]


def test_ac_3_seed_is_the_close_of_the_bar_after_the_first_atr_value() -> None:
    # bar 0 and 1: no value or the first one; bar 2 is the seed (close 10), no event
    out = feed(AtrZigZag(2, 1.5), ramp([10, 10, 10]))
    assert out == [[], [], []]


def test_ac_3_threshold_equality_starts_the_swing_and_just_below_does_not() -> None:
    below = feed(AtrZigZag(2, 1.5), ramp([10, 10, 10, 11, 12, 12.9]))
    assert all(r == [] for r in below)
    at = feed(AtrZigZag(2, 1.5), ramp([10, 10, 10, 11, 12, 13]))
    assert at[:5] == [[]] * 5
    assert at[5] == [Candidate(1, "short", 14, 2.0, 1)]  # the bar's high


def test_ac_3_down_swing_starts_with_the_bars_low() -> None:
    out = feed(AtrZigZag(2, 1.5), ramp([10, 10, 10, 9, 8, 7]))
    assert out[5] == [Candidate(1, "long", 6, 2.0, 1)]


def test_ac_3_extend_needs_a_strictly_higher_high_and_reverse_a_close_at_the_threshold() -> None:
    closes = [10, 10, 10, 11, 12, 13, 14, 14, 15, 14, 13]
    out = feed(AtrZigZag(2, 1.5), ramp(closes))
    assert out[5] == [Candidate(1, "short", 14, 2.0, 1)]
    assert out[6] == [Candidate(2, "short", 15, 2.0, 1)]  # high 15 > 14
    assert out[7] == []  # high 15 is not above 15
    assert out[8] == [Candidate(3, "short", 16, 2.0, 1)]
    assert out[9] == []  # close 14 > 16 - 3
    assert out[10] == [Candidate(4, "long", 12, 2.0, 2)]  # close 13 <= 16 - 3, the bar's low


def test_ac_3_reversal_uses_the_atr_of_the_candidates_bar() -> None:
    # the candidate bar's ATR is 2 (threshold 3); later bars raise the ATR, which must not move it
    bars = ramp([10, 10, 10, 11, 12, 13])
    bars += [(14, 11, 13), (14, 11, 13)]  # wider bars: TR 3, ATR above 2, no new high
    zz = AtrZigZag(2, 1.5)
    out = feed(zz, bars)
    assert out[5] == [Candidate(1, "short", 14, 2.0, 1)]
    assert out[6] == [] and out[7] == []  # 13 > 14 - 3 = 11 still holds
    assert zz.update(13.5, 10.5, 11) == [Candidate(2, "long", 10.5, pytest.approx(2.875), 2)]


def test_ac_4_a_bar_that_sets_a_candidate_and_reverses_gives_two_versions() -> None:
    bars = ramp([10, 10, 10, 11, 12, 13])
    zz = AtrZigZag(2, 1.5)
    feed(zz, bars)
    # TR = 7, ATR = 2 + (7 - 2) / 2 = 4.5; new high 20, close 13 <= 20 - 1.5 * 4.5 = 13.25
    got = zz.update(20, 13, 13)
    assert got == [
        Candidate(2, "short", 20, 4.5, 1),
        Candidate(3, "long", 13, 4.5, 2),
    ]


def test_ac_4_sides_follow_the_extreme() -> None:
    got = feed(AtrZigZag(2, 1.5), ramp([10, 10, 10, 11, 12, 13]))[5]
    assert got[0].side == "short"


def test_ac_5_a_bar_without_an_atr_or_with_a_zero_atr_is_skipped() -> None:
    flat = [(10.0, 10.0, 10.0)] * 4  # ATR 0 from the start
    zz = AtrZigZag(2, 1.5)
    assert feed(zz, flat) == [[]] * 4
    assert zz.update(11, 9, 10) == []  # ATR 1: this bar is the seed
    # TR = 4, ATR = 2.5, 14 >= 10 + 3.75
    assert zz.update(14, 10, 14) == [Candidate(1, "short", 14, 2.5, 1)]


def test_ac_6_the_indicator_lives_outside_the_strategy_package() -> None:
    assert AtrZigZag.__module__ == "backtester.domain.indicators.atr_zigzag"


def test_ac_2_state_is_scalars_after_2000_updates() -> None:
    zz = AtrZigZag(14, 2.0)
    price = 100.0
    for i in range(2000):
        price += 3 if (i // 40) % 2 == 0 else -3
        zz.update(price + 2, price - 2, price)
    assert zz._version > 1
    containers = (list, dict, set, tuple, deque, bytearray)
    assert not any(isinstance(v, containers) for v in vars(zz).values())
    assert not any(isinstance(v, containers) for v in vars(zz._atr).values())


@pytest.fixture(scope="module")
def reference() -> dict[int, Candidate]:
    zz = AtrZigZag(14, 2.0)
    made: dict[int, Candidate] = {}
    with open(SOURCE / "XAUUSDb_H4_20260102_20261215_backtester.csv", newline="") as f:
        for row in csv.DictReader(f):
            for c in zz.update(float(row["high"]), float(row["low"]), float(row["close"])):
                made[c.version] = c
    return made


def test_reference_the_founders_h4_bars_give_540_versions(reference) -> None:
    assert len(reference) == 540
    assert sorted(reference) == list(range(1, 541))


def test_reference_each_version_of_the_signals_csv_has_its_anchor_and_atr(reference) -> None:
    path = SOURCE / "E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_signals.csv"
    seen: set[int] = set()
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            version = int(row["zone_version"])
            seen.add(version)
            c = reference[version]
            assert c.side == "short"
            assert c.price == pytest.approx(float(row["anchor"]), abs=1e-6)
            assert c.atr == pytest.approx(float(row["atr"]), abs=1e-6)
    assert seen
