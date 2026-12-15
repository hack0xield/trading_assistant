"""Property tests of the drift comparison (B3-drift-check AC-23, AC-28).

Hypothesis draws two sides of trades whose entry orders share a few steps, sides and types, with
random USD results (not always whole cents), costs, exits after the cut-off and end-of-run closes,
plus rejected, cancelled and pending orders and down spans. The oracles: each trade is in exactly
one row and at most one pair, and the parts of the net difference add up to it within 0.01 USD.
"""

from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from backtester.domain.execution.broker import OrderEvent
from backtester.domain.runs.drift import DriftSide, compare

T0 = datetime(2026, 12, 1, 9, tzinfo=UTC)
TYPES = ("market", "limit", "stop")


def at(minutes: int) -> datetime:
    return T0 + timedelta(minutes=minutes)


@st.composite
def sides(draw: st.DrawFn) -> DriftSide:
    trades: list[dict] = []
    orders: list[OrderEvent] = []
    oid = 0
    for _ in range(draw(st.integers(0, 8))):
        step = draw(st.integers(0, 4)) * 10
        direction = draw(st.sampled_from(("long", "short")))
        side = "buy" if direction == "long" else "sell"
        entry = step + draw(st.integers(0, 9))
        exit_ = entry + draw(st.integers(0, 40))
        price = draw(st.sampled_from((1.1, 1.10003, 1.0999)))
        if draw(st.booleans()):  # else a trade with no order of the side (an adopted one)
            oid += 1
            kind = draw(st.sampled_from(TYPES))
            orders.append(OrderEvent(oid, at(step), "placed", kind, side, 0.1, None))
            orders.append(
                OrderEvent(oid, at(entry), "filled", kind, side, 0.1, None, fill_price=price)
            )
        trades.append(
            {
                "direction": direction,
                "entry_time": at(entry),
                "entry_price": price,
                "exit_time": at(exit_),
                "exit_price": draw(st.sampled_from((1.1, 1.1001, 1.0998))),
                "volume": 0.1,
                "points": 0.0,
                "usd": draw(st.floats(-5000, 5000, allow_nan=False)),
                "exit_reason": draw(st.sampled_from(("signal", "stop_loss", "end_of_run"))),
                "commission": -draw(st.integers(0, 500)) / 100,
                "swap": draw(st.floats(-50, 50, allow_nan=False)),
            }
        )
    for _ in range(draw(st.integers(0, 4))):  # orders that never filled
        oid += 1
        step = at(draw(st.integers(0, 4)) * 10)
        kind = draw(st.sampled_from(TYPES))
        side = draw(st.sampled_from(("buy", "sell")))
        event = draw(st.sampled_from(("rejected", "cancelled", "expired", "placed")))
        if event != "rejected":
            orders.append(OrderEvent(oid, step, "placed", kind, side, 0.1, None))
        if event != "placed":
            later = step + timedelta(minutes=1)
            orders.append(OrderEvent(oid, later, event, kind, side, 0.1, None))
    return DriftSide(trades, [asdict(o) for o in orders])


@settings(max_examples=40, derandomize=True, deadline=None, database=None)
@given(
    run=sides(),
    replay=sides(),
    cutoff=st.integers(20, 90),
    down=st.lists(st.tuples(st.integers(0, 40), st.integers(0, 10)), max_size=2),
)
def test_ac_28_ac_23_parts_add_up_and_each_trade_is_in_one_row(run, replay, cutoff, down):
    untraded = [(at(a), at(a + n)) for a, n in down]
    drift = compare(run, replay, cutoff=at(cutoff), untraded=untraded, point=0.00001)
    s = drift.summary

    # AC-23: every compared trade is in exactly one row, and so in at most one pair.
    ours = Counter(r.run.trade for r in drift.rows if r.run is not None)
    theirs = Counter(r.replay.trade for r in drift.rows if r.replay is not None)
    assert all(n == 1 for n in ours.values()) and all(n == 1 for n in theirs.values())
    assert set(theirs) == {i for i, t in enumerate(replay.trades) if t["entry_time"] <= at(cutoff)}
    assert {i for i in ours if i is not None} == {
        i for i, t in enumerate(run.trades) if t["entry_time"] <= at(cutoff)
    }
    assert s.paired + s.extra == s.run_trades and s.paired + s.missed == s.replay_trades
    assert sum(s.missed_reasons.values()) == s.missed
    assert sum(s.extra_reasons.values()) == s.extra

    # AC-28: the parts add up to the net difference, which is the run's net minus the replay's.
    assert abs(s.paired_usd + s.missed_usd + s.extra_usd - s.net_difference_usd) < 0.01
    assert abs(s.run_net_usd - s.replay_net_usd - s.net_difference_usd) < 0.01
    rows = [r.net_difference_usd for r in drift.rows if r.net_difference_usd is not None]
    assert abs(sum(rows) - s.net_difference_usd) < 0.01 * max(1, len(rows))
    entries = [(r.run or r.replay).entry_time for r in drift.rows]
    assert entries == sorted(entries, reverse=True)
