"""The host memory budget (B4-jobs AC-17, AC-19–AC-21)."""

from datetime import UTC, datetime, timedelta

from hypothesis import given
from hypothesis import strategies as st

from backtester.domain.runs.budget import (
    Admitted,
    Hold,
    Waiting,
    admit,
    too_large_text,
    waiting_line,
)

NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def hold(hold_id: str, mib: int, state: str, age_s: int = 100, renewed_s: int = 1) -> Hold:
    return Hold(
        hold_id, mib, state, NOW - timedelta(seconds=age_s), NOW - timedelta(seconds=renewed_s)
    )


def test_admits_when_nothing_is_held() -> None:
    me = hold("b", 1000, "waiting")
    assert admit([me], me, 2000, NOW) == Admitted()


def test_admits_up_to_the_limit_and_waits_above() -> None:
    held = hold("a", 1200, "held")
    fits = hold("b", 800, "waiting", age_s=10)
    over = hold("c", 801, "waiting", age_s=10)
    assert admit([held, fits], fits, 2000, NOW) == Admitted()
    assert admit([held, over], over, 2000, NOW) == Waiting(1200, 1)


def test_waits_behind_an_earlier_live_waiter_even_when_it_fits() -> None:
    first = hold("a", 5000, "waiting", age_s=50)
    me = hold("b", 100, "waiting", age_s=10)
    assert admit([first, me], me, 2000, NOW) == Waiting(0, 0)


def test_equal_since_goes_by_hold_id() -> None:
    a = hold("a", 100, "waiting", age_s=10)
    b = hold("b", 100, "waiting", age_s=10)
    assert admit([a, b], a, 2000, NOW) == Admitted()
    assert admit([a, b], b, 2000, NOW) == Waiting(0, 0)


def test_stale_rows_are_ignored() -> None:
    stale_held = hold("a", 1900, "held", renewed_s=60)
    stale_waiter = hold("w", 100, "waiting", age_s=500, renewed_s=61)
    live_held = hold("l", 1900, "held", renewed_s=59)
    me = hold("b", 500, "waiting", age_s=10)
    assert admit([stale_held, stale_waiter], me, 2000, NOW) == Admitted()
    assert admit([live_held, stale_waiter], me, 2000, NOW) == Waiting(1900, 1)


def test_over_budget_run_goes_only_when_alone() -> None:
    big = hold("b", 3000, "waiting", age_s=10)
    held = hold("a", 100, "held")
    assert admit([held, big], big, 2000, NOW) == Waiting(100, 1)
    assert admit([big], big, 2000, NOW) == Admitted()


def test_over_budget_run_ignores_a_stale_hold() -> None:
    big = hold("b", 3000, "waiting", age_s=10)
    stale = hold("a", 100, "held", renewed_s=90)
    assert admit([stale, big], big, 2000, NOW) == Admitted()


def test_texts() -> None:
    assert waiting_line(2600, 1900, 2300, 1) == (
        "waiting for memory: this run needs about 2600 MiB; 1900 of 2300 MiB held by 1 other runs"
    )
    assert too_large_text(3620, 2_000_000, 2300) == (
        "this run needs about 3620 MiB for 2000000 M1 bars; RUN_MEMORY_MIB on this target is "
        "2300 MiB"
    )


@st.composite
def hold_sets(draw: st.DrawFn) -> tuple[list[Hold], int]:
    n = draw(st.integers(0, 8))
    limit = draw(st.integers(1, 3000))
    holds = []
    for i in range(n):
        holds.append(
            Hold(
                f"h{i}",
                draw(st.integers(1, 4000)),
                draw(st.sampled_from(["waiting", "held"])),
                NOW - timedelta(seconds=draw(st.integers(0, 1000))),
                NOW - timedelta(seconds=draw(st.integers(0, 120))),
            )
        )
    return holds, limit


@given(hold_sets())
def test_admission_keeps_the_budget_and_the_queue_order(case: tuple[list[Hold], int]) -> None:
    holds, limit = case
    live = [h for h in holds if NOW - h.renewed_utc < timedelta(seconds=60)]
    for me in holds:
        if admit(holds, me, limit, NOW) != Admitted():
            continue
        others = [h for h in live if h.hold_id != me.hold_id]
        held = [h for h in others if h.state == "held"]
        total = sum(h.estimate_mib for h in held) + me.estimate_mib
        assert total <= limit or (me.estimate_mib > limit and not held)
        mine = (me.since_utc, me.hold_id)
        assert not [h for h in others if h.state == "waiting" and (h.since_utc, h.hold_id) < mine]
