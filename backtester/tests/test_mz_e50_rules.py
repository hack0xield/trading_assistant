"""Zone, crossing, entry gate and early exit of `margin_zone_e50` (B1-mz-e50-core AC-12 to AC-27,
AC-41). Numbers are source §10's: SHORT H=100, dFMZ=10, dIMZ=20; LONG L=100, same distances."""

from datetime import UTC, date, datetime, timedelta

import pytest

from backtester.domain.indicators.zigzag import Point
from backtester.domain.market.daily_close import Close
from backtester.domain.strategy.margin_zone_e50.rules import (
    PRODUCTS,
    EarlyExit,
    EntryGate,
    ZoneVersion,
    build_zone,
    chain_mode,
    child_zone,
    cross,
    stops,
    target,
    zone,
)

T0 = datetime(2026, 1, 12, 12, 0, tzinfo=UTC)
SHORT = build_zone(1, "short", 100.0, 10.0, 20.0, T0)
LONG = build_zone(1, "long", 100.0, 10.0, 20.0, T0)


def close(day: int, price: float | None, *, valid: bool = True, consecutive: bool = True) -> Close:
    """The daily close of January `day`, known the next midnight, after `T0`."""
    known = datetime(2026, 1, day, tzinfo=UTC) + timedelta(days=1)
    return Close(date(2026, 1, day), known, price, valid, consecutive)


def test_products_and_units() -> None:
    assert PRODUCTS == {"EURUSD": ("EC", 125_000), "GBPUSD": ("BP", 62_500), "XAUUSD": ("GC", 100)}


def test_short_zone_from_a_high_is_not_rounded() -> None:
    # dFMZ = 3,000 / 125,000 = 0.024 and dIMZ = 1.1 x 0.024.
    z = zone(7, Point(40, 1.1, "high"), 3_000.0, 125_000, T0)

    assert z is not None
    assert (z.version, z.direction, z.known, z.anchor) == (7, "short", T0, 1.1)
    assert z.mz0 == pytest.approx(1.1 - 0.024, abs=1e-15)
    assert z.mz100 == pytest.approx(1.1 - 0.0264, abs=1e-15)
    assert z.mz50 == pytest.approx((z.mz0 + z.mz100) / 2, abs=1e-15)
    assert z.e50 == pytest.approx((1.1 + z.mz50) / 2, abs=1e-15)


def test_long_zone_from_a_low_is_the_mirror() -> None:
    z = zone(2, Point(40, 1.1, "low"), 3_000.0, 125_000, T0)

    assert z is not None
    assert z.direction == "long"
    assert z.mz0 == pytest.approx(1.1 + 0.024, abs=1e-15)
    assert z.mz100 == pytest.approx(1.1 + 0.0264, abs=1e-15)
    assert z.e50 == pytest.approx((1.1 + (z.mz0 + z.mz100) / 2) / 2, abs=1e-15)


def test_gold_distance_is_the_margin_per_ounce() -> None:
    z = zone(1, Point(0, 2_000.0, "high"), 9_300.0, 100, T0)

    assert z is not None
    assert z.mz0 == pytest.approx(2_000.0 - 93.0)


def test_no_margin_gives_no_zone() -> None:
    assert zone(1, Point(0, 1.1, "high"), None, 125_000, T0) is None


def test_source_numbers_short() -> None:
    assert (SHORT.mz0, SHORT.mz50, SHORT.mz100, SHORT.e50) == (90.0, 85.0, 80.0, 92.5)
    assert stops(92.0, SHORT, "mz0", 2) == (104.0, 90.0)
    assert stops(92.0, SHORT, "mz100", 2) == (104.0, 80.0)


def test_source_numbers_long() -> None:
    assert (LONG.mz0, LONG.mz50, LONG.mz100, LONG.e50) == (110.0, 115.0, 120.0, 107.5)
    assert stops(108.0, LONG, "mz0", 2) == (96.0, 110.0)


def test_the_stop_is_the_same_for_mz0_and_mz100() -> None:
    for z, entry in ((SHORT, 92.0), (LONG, 108.0)):
        assert stops(entry, z, "mz0", 2)[0] == stops(entry, z, "mz100", 2)[0]


def test_stops_and_target_are_rounded_to_digits() -> None:
    z = build_zone(1, "short", 1.12345, 0.02432, 0.026752, T0)

    sl, tp = stops(1.10001, z, "mz0", 5)

    assert tp == target(z, "mz0", 5) == round(1.12345 - 0.02432, 5)
    assert sl == round(2 * 1.10001 - z.mz100, 5)


@pytest.mark.parametrize(
    ("z", "prev", "now", "kind"),
    [
        (SHORT, 94.0, 92.0, "true cross"),  # source §10: down toward a short zone
        (SHORT, 92.0, 94.0, "false cross"),
        (LONG, 106.0, 108.0, "true cross"),
        (LONG, 108.0, 106.0, "false cross"),
        (SHORT, 93.0, 94.0, None),  # both above E50
        (SHORT, 93.0, 92.5, None),  # equal to E50 is neutral (6.4)
        (SHORT, 92.5, 91.0, None),
        (LONG, 107.5, 109.0, None),
    ],
)
def test_crossing(z: ZoneVersion, prev: float, now: float, kind: str | None) -> None:
    assert cross(close(12, prev), close(13, now), z) == kind


def test_crossing_needs_both_closes_known_after_the_zone() -> None:
    early = Close(date(2026, 1, 12), T0 - timedelta(hours=1), 94.0, True, True)
    at_zone = Close(date(2026, 1, 12), T0, 94.0, True, True)

    assert cross(early, close(13, 92.0), SHORT) is None  # 6.5: the first is older than the zone
    assert cross(at_zone, close(13, 92.0), SHORT) is None  # strictly after
    assert cross(close(12, 94.0), close(13, 92.0), SHORT) == "true cross"


def test_crossing_needs_valid_consecutive_closes() -> None:
    assert cross(close(12, 94.0, valid=False), close(13, 92.0), SHORT) is None
    assert cross(close(12, 94.0), close(13, 92.0, valid=False), SHORT) is None
    assert cross(close(12, 94.0), close(13, 92.0, consecutive=False), SHORT) is None
    assert cross(close(12, 94.0), close(13, None), SHORT) is None


def test_entry_gate_needs_flat_nothing_pending_and_an_unused_version() -> None:
    gate = EntryGate()
    prev, cur = close(12, 94.0), close(13, 92.0)

    assert gate.allows(SHORT, prev, cur, flat=True, pending=False)
    assert not gate.allows(SHORT, prev, cur, flat=False, pending=False)
    assert not gate.allows(SHORT, prev, cur, flat=True, pending=True)
    gate.filled(SHORT)
    assert gate.zone is SHORT
    assert not gate.allows(SHORT, prev, cur, flat=True, pending=False)
    assert gate.allows(
        build_zone(2, "short", 100.0, 10.0, 20.0, T0), prev, cur, flat=True, pending=False
    )


def test_an_unfilled_entry_leaves_the_version_unused() -> None:
    gate = EntryGate()  # 6.8: a rejected order is no `filled` call

    assert gate.allows(SHORT, close(12, 94.0), close(13, 92.0), flat=True, pending=False)
    assert gate.zone is None


def test_entry_gate_wants_two_new_closes_after_the_last_exit() -> None:
    gate = EntryGate()
    gate.filled(SHORT)
    gate.exited(close(13, 93.0).known)  # exited at the second close's step
    newer = build_zone(2, "short", 100.0, 10.0, 20.0, T0)

    assert gate.zone is None
    assert not gate.allows(newer, close(12, 94.0), close(13, 92.0), flat=True, pending=False)
    assert not gate.allows(newer, close(13, 94.0), close(14, 92.0), flat=True, pending=False)
    assert gate.allows(newer, close(14, 94.0), close(15, 92.0), flat=True, pending=False)


def test_a_filled_entry_keeps_its_zone_levels() -> None:
    gate = EntryGate()
    gate.filled(SHORT)

    # A later zone version is another object: the gate's zone stays the trade's (AC-23).
    assert gate.zone is SHORT
    assert gate.zone.e50 == 92.5
    assert stops(92.0, gate.zone, "mz0", 2) == (104.0, 90.0)


def run_closes(
    ee: EarlyExit, prices: list[float], valid: list[bool] | None = None
) -> list[str | None]:
    """The events of closes on January 13, 14, ...; a close is consecutive to a valid one."""
    ok = valid or [True] * len(prices)
    return [
        ee.on_close(close(13 + i, p, valid=ok[i], consecutive=i > 0 and ok[i] and ok[i - 1]))
        for i, p in enumerate(prices)
    ]


@pytest.mark.parametrize(
    ("z", "prices", "events"),
    [
        (SHORT, [93.0, 94.0], ["warning", "early exit"]),
        (SHORT, [93.0, 92.0], ["warning", "warning reset"]),
        (SHORT, [93.0, 92.0, 94.0, 95.0], ["warning", "warning reset", "warning", "early exit"]),
        (SHORT, [93.0, 92.5], ["warning", "warning reset"]),  # equal to E50 resets
        (SHORT, [92.5, 92.0, 92.5], [None, None, None]),  # nothing adverse
        (LONG, [107.0, 106.0], ["warning", "early exit"]),
        (LONG, [107.0, 107.5], ["warning", "warning reset"]),
    ],
)
def test_early_exit_sequences_of_the_source(
    z: ZoneVersion, prices: list[float], events: list
) -> None:
    ee = EarlyExit(z.e50, z.direction, T0)

    assert run_closes(ee, prices) == events


def test_an_invalid_close_resets_and_the_next_adverse_one_warns_again() -> None:
    ee = EarlyExit(SHORT.e50, "short", T0)

    events = run_closes(ee, [93.0, 94.0, 94.5], valid=[True, False, True])

    assert events == ["warning", "warning reset", "warning"]
    assert ee.warned


def test_a_close_that_is_not_consecutive_resets_and_may_warn() -> None:
    ee = EarlyExit(SHORT.e50, "short", T0)

    assert ee.on_close(close(13, 93.0)) == "warning"
    assert ee.on_close(close(15, 94.0, consecutive=False)) == "warning reset"
    assert ee.warned  # the reset close is adverse itself: a new warning
    assert ee.on_close(close(16, 95.0)) == "early exit"


def test_closes_known_before_the_entry_do_not_count() -> None:
    filled = close(14, 0.0).known
    ee = EarlyExit(SHORT.e50, "short", filled)

    assert ee.on_close(close(13, 94.0)) is None
    assert ee.on_close(close(14, 94.0)) is None  # known at the fill: not after
    assert ee.on_close(close(15, 94.0)) == "warning"


def test_no_event_after_the_exit_is_confirmed() -> None:
    ee = EarlyExit(SHORT.e50, "short", T0)
    run_closes(ee, [93.0, 94.0])

    assert ee.on_close(close(20, 95.0)) is None


# B1-mz-e50-chain AC-4, AC-5, AC-7, AC-20: source §14.5's parent has dFMZ 10 and dIMZ 11.

PARENT_SHORT = build_zone(1, "short", 100.0, 10.0, 11.0, T0)
PARENT_LONG = build_zone(1, "long", 100.0, 10.0, 11.0, T0)
KNOWN = T0 + timedelta(hours=4)


def levels(z: ZoneVersion) -> tuple[float, ...]:
    return (z.anchor, z.mz0, z.mz50, z.mz100, z.e50)


def test_the_short_child_has_the_levels_of_the_source_example() -> None:
    child = child_zone(PARENT_SHORT, KNOWN)

    assert levels(child) == pytest.approx((94.75, 84.75, 84.25, 83.75, 89.5))
    assert (child.direction, child.depth, child.known) == ("short", 1, KNOWN)
    assert chain_mode(child, 90.0) == "daily"
    assert chain_mode(child, 89.0) == "limit"
    assert round(child.e50, 2) == 89.5
    assert stops(89.5, child, "mz0", 2) == (95.25, 84.75)


def test_the_long_child_is_the_mirror() -> None:
    child = child_zone(PARENT_LONG, KNOWN)

    assert levels(child) == pytest.approx((105.25, 115.25, 115.75, 116.25, 110.5))
    assert child.direction == "long"
    assert chain_mode(child, 111.0) == "limit"
    assert chain_mode(child, 110.0) == "daily"
    assert stops(110.5, child, "mz0", 2) == (104.75, 115.25)


def test_the_depth_is_one_from_a_regular_parent_and_grows_from_a_child() -> None:
    first = child_zone(PARENT_SHORT, KNOWN)
    second = child_zone(first, KNOWN)

    assert (PARENT_SHORT.depth, first.depth, second.depth) == (0, 1, 2)
    # The distances are inherited: the second child's MZ0 is dFMZ below its E50 anchor.
    assert second.anchor == first.e50
    assert second.anchor - second.mz0 == pytest.approx(10.0)
    assert second.anchor - second.mz100 == pytest.approx(11.0)


@pytest.mark.parametrize(
    ("p", "mode"),
    [(89.5, "daily"), (95.0, "daily"), (89.4, "limit"), (84.76, "limit"), (84.75, "ended")]
    + [(80.0, "ended")],
)
def test_the_mode_at_the_boundaries_and_beyond_mz0(p: float, mode: str) -> None:
    child = child_zone(PARENT_SHORT, KNOWN)

    assert (child.e50, child.mz0) == pytest.approx((89.5, 84.75))
    assert chain_mode(child, p) == mode


@pytest.mark.parametrize(
    ("p", "mode"),
    [(110.5, "daily"), (100.0, "daily"), (110.6, "limit"), (115.25, "ended")] + [(120.0, "ended")],
)
def test_the_long_mode_at_the_boundaries(p: float, mode: str) -> None:
    assert chain_mode(child_zone(PARENT_LONG, KNOWN), p) == mode


def test_a_child_fill_does_not_use_up_a_regular_version() -> None:
    gate = EntryGate()
    child = child_zone(PARENT_SHORT, KNOWN)
    prev, cur = close(12, 94.0), close(13, 92.0)

    gate.filled(child)

    assert gate.zone is child
    assert gate.allows(PARENT_SHORT, prev, cur, flat=True, pending=False)


def test_the_child_levels_of_the_synthetic_parent_carry_no_float_noise() -> None:
    # The strategy series' short zone (H 1.102, dFMZ 0.01, dIMZ 0.011): unrounded, its child E50
    # is 1.0915000000000001. Rounded to 10 decimals the levels equal the price grid (AC-7).
    parent = build_zone(1, "short", 1.102, 0.01, 0.011, T0)
    child = child_zone(parent, KNOWN)

    assert (child.anchor, child.e50, child.mz0, child.mz50, child.mz100) == (
        1.09675,
        1.0915,
        1.08675,
        1.08625,
        1.08575,
    )
    assert chain_mode(child, 1.0915) == "daily"
    assert chain_mode(child, 1.08675) == "ended"
    assert chain_mode(child_zone(child, KNOWN), 1.08625) == "daily"
