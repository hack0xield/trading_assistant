"""The rules of `atr_zone_e50` (B1-atr-zone-e50 AC-7, AC-11, AC-12, AC-14, AC-15, AC-17).

Expected zone values: the first row of the source's signals CSV (version 4, README section 3).
Hand zones: anchor 100, ATR 2, near 2, far 2.5: a short zone has MZ0 96, MZ50 95.5, MZ100 95
and E50 97.75; a long zone mirrors it at 104, 104.5, 105 and 102.25.
"""

from datetime import UTC, datetime

import pytest

from backtester.domain.indicators.atr_zigzag import Candidate
from backtester.domain.market.broker import Bar
from backtester.domain.strategy.atr_zone_e50.rules import (
    AnchorUpdates,
    Baseline,
    allows,
    order_prices,
    reached_mz0,
    zone,
)

KNOWN = datetime(2026, 1, 13, 4, tzinfo=UTC)


def short_zone():
    return zone(Candidate(1, "short", 100.0, 2.0, 1), 2.0, 2.5, KNOWN, 1)


def long_zone():
    return zone(Candidate(2, "long", 100.0, 2.0, 2), 2.0, 2.5, KNOWN, 1)


def test_ac_7_the_first_row_of_the_sources_signals_csv() -> None:
    z = zone(Candidate(4, "short", 4630.19, 35.14874446510083, 2), 2.0, 2.5, KNOWN, 1)
    assert (z.version, z.side, z.known) == (4, "short", KNOWN)
    assert z.anchor == 4630.19 and z.atr == 35.14874446510083
    assert z.e50 == pytest.approx(4590.647662476762, abs=1e-6)
    assert z.mz0 == pytest.approx(4559.892511069798, abs=1e-6)
    assert z.mz100 == pytest.approx(4542.318138837248, abs=1e-6)
    assert z.mz50 == pytest.approx((z.mz0 + z.mz100) / 2, abs=1e-9)


def test_ac_7_short_and_long_zones_mirror_each_other_and_are_not_rounded() -> None:
    s, lo = short_zone(), long_zone()
    assert (s.mz0, s.mz50, s.mz100, s.e50) == (96.0, 95.5, 95.0, 97.75)
    assert (lo.mz0, lo.mz50, lo.mz100, lo.e50) == (104.0, 104.5, 105.0, 102.25)
    noisy = zone(Candidate(3, "short", 1.1, 0.1234567, 1), 2.0, 2.5, KNOWN, 1)
    assert noisy.mz0 == 1.1 - 2.0 * 0.1234567


def test_ac_11_a_cross_toward_a_short_zone_clears_the_baseline() -> None:
    z, b = short_zone(), Baseline()
    assert not b.on_close(99.0, z)  # the first close only sets the baseline
    assert b.on_close(97.0, z)  # above E50 97.75 to below it
    assert not b.on_close(96.5, z)  # cleared: a new pair starts
    assert not b.on_close(97.0, z)  # still below
    assert not b.on_close(98.0, z)  # a move away is no signal
    assert b.on_close(97.5, z)


def test_ac_12_a_long_zone_crosses_upward_and_a_short_zone_ignores_that() -> None:
    lo, b = long_zone(), Baseline()
    assert not b.on_close(100.0, lo)
    assert b.on_close(103.0, lo)  # E50 102.25
    s, b2 = short_zone(), Baseline()
    assert not b2.on_close(96.0, s)
    assert not b2.on_close(99.0, s)  # an upward cross is no signal for a short zone


def test_ac_12_a_close_exactly_at_e50_is_no_cross_and_becomes_the_baseline() -> None:
    z, b = short_zone(), Baseline()
    b.on_close(99.0, z)
    assert not b.on_close(z.e50, z)
    assert not b.on_close(96.0, z)  # the baseline was E50, not strictly above it
    b.clear()
    b.on_close(99.0, z)
    assert not b.on_close(z.e50, z)
    assert not b.on_close(z.e50 - 1, z)


def test_ac_11_clear_forgets_the_baseline() -> None:
    z, b = short_zone(), Baseline()
    b.on_close(99.0, z)
    b.clear()
    assert not b.on_close(97.0, z)


@pytest.mark.parametrize(
    ("direction", "side", "expected"),
    [
        ("short", "short", True),
        ("short", "long", False),
        ("long", "long", True),
        ("long", "short", False),
        ("both", "short", True),
        ("both", "long", True),
    ],
)
def test_ac_12_ac_14_direction_allows_a_side(direction: str, side: str, expected: bool) -> None:
    assert allows(direction, side) is expected


def test_ac_15_prices_of_a_short_zone_by_take_profit_are_rounded() -> None:
    z = short_zone()
    assert order_prices(z, 0.7, "mz50", 1) == (97.8, 99.7, 95.5)  # 99.675 and 97.75
    assert order_prices(z, 0.7, "mz0", 2)[2] == 96.0
    assert order_prices(z, 0.7, "mz100", 2)[2] == 95.0


def test_ac_15_prices_of_a_long_zone_mirror() -> None:
    z = long_zone()
    assert order_prices(z, 0.7, "mz50", 2) == (102.25, 100.33, 104.5)  # 100.325
    assert order_prices(z, 0.7, "mz0", 1) == (102.2, 100.3, 104.0)
    assert order_prices(z, 0.7, "mz100", 2)[2] == 105.0


def test_ac_15_sl_fraction_one_gives_twice_e50_minus_mz100() -> None:
    z = short_zone()
    assert order_prices(z, 1.0, "mz0", 2)[1] == 2 * z.e50 - z.mz100 == 100.5
    lo = long_zone()
    assert order_prices(lo, 1.0, "mz0", 2)[1] == 2 * lo.e50 - lo.mz100 == 99.5


def test_ac_15_digits_round_the_noise_of_real_levels() -> None:
    z = zone(Candidate(4, "short", 4630.19, 35.14874446510083, 2), 2.0, 2.5, KNOWN, 1)
    assert order_prices(z, 0.7, "mz50", 2) == (4590.65, 4624.48, 4551.11)


def bar(high: float, low: float) -> Bar:
    return Bar(KNOWN, (high + low) / 2, high, low, (high + low) / 2, 1, 0)


def test_ac_17_a_short_zone_reaches_mz0_with_a_bid_low_at_or_below_it() -> None:
    z = short_zone()
    assert reached_mz0(bar(98.0, 96.0), z)
    assert reached_mz0(bar(98.0, 95.0), z)
    assert not reached_mz0(bar(110.0, 96.01), z)  # a high above MZ0 does not matter


def test_ac_17_a_long_zone_reaches_mz0_with_a_bid_high_at_or_above_it() -> None:
    z = long_zone()
    assert reached_mz0(bar(104.0, 100.0), z)
    assert not reached_mz0(bar(103.99, 90.0), z)


def test_vd_ac5_a_version_counts_its_own_side_and_zeroes_the_other() -> None:
    u = AnchorUpdates()
    assert [u.next("short") for _ in range(3)] == [1, 2, 3]
    assert u.next("long") == 1  # the short count was reset
    assert u.next("long") == 2
    assert u.next("short") == 1  # the long count was reset
    assert u.next("short") == 2


def test_vd_ac5_the_first_version_of_either_side_is_update_1() -> None:
    assert AnchorUpdates().next("long") == 1
    assert AnchorUpdates().next("short") == 1


def test_vd_ac5_a_zone_version_carries_its_update_number() -> None:
    assert zone(Candidate(1, "short", 100.0, 2.0, 1), 2.0, 2.5, KNOWN, 3).update == 3
