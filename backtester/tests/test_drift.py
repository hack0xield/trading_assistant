"""The trade-by-trade comparison of a run with its replay (B3-drift-check AC-23–AC-26, D-3)."""

from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from backtester.domain.execution.broker import OrderEvent
from backtester.domain.runs.drift import Drift, DriftSide, compare

T0 = datetime(2026, 12, 1, 9, tzinfo=UTC)
CUTOFF_MINUTES = 600
CUTOFF = T0 + timedelta(minutes=CUTOFF_MINUTES)
POINT = 0.00001


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def trade(
    direction: str,
    entry: float,
    entry_price: float,
    exit_: float,
    exit_price: float,
    usd: float,
    *,
    reason: str = "signal",
    volume: float = 0.1,
    commission: float = 0.0,
    swap: float = 0.0,
) -> dict:
    """A `trades.parquet` row; times in minutes after T0."""
    return {
        "direction": direction,
        "entry_time": at(entry),
        "entry_price": entry_price,
        "exit_time": at(exit_),
        "exit_price": exit_price,
        "volume": volume,
        "points": 0.0,
        "usd": usd,
        "exit_reason": reason,
        "initial_sl": None,
        "initial_tp": None,
        "ambiguous": False,
        "commission": commission,
        "swap": swap,
    }


def order(oid: int, step: float, side: str, kind: str, *events: tuple) -> list[dict]:
    """`orders.parquet` rows of one order placed at `step`, then `events`: `(event, minutes)` or
    `("filled", minutes, price)`."""
    rows = [OrderEvent(oid, at(step), "placed", kind, side, 0.1, None)]
    for e in events:
        fill = e[2] if len(e) > 2 else None
        reason = e[2] if e[0] == "cancelled" and len(e) > 2 else None
        rows.append(
            OrderEvent(
                oid,
                at(e[1]),
                e[0],
                kind,
                side,
                0.1,
                None,
                fill_price=None if reason else fill,
                reason=reason,
            )  # fmt: skip
        )
    return [asdict(r) for r in rows]


def rejected(oid: int, step: float, side: str, kind: str) -> list[dict]:
    return [asdict(OrderEvent(oid, at(step), "rejected", kind, side, 0.1, None, reason="x"))]


def side(trades: list[dict], *orders: list[dict]) -> DriftSide:
    return DriftSide(trades, [row for o in orders for row in o])


def run_compare(
    run: DriftSide, replay: DriftSide, *, untraded=(), cutoff: datetime = CUTOFF
) -> Drift:
    return compare(run, replay, cutoff=cutoff, untraded=list(untraded), point=POINT)


def test_ac_23_trades_pair_by_the_step_side_and_type_of_their_entry_orders():
    # A limit placed at step 10 fills at 30 in the run and at 12 in the replay: still a pair.
    run = side(
        [trade("long", 30, 1.1, 60, 1.2, 100.0), trade("short", 70, 1.3, 80, 1.2, 50.0)],
        order(1, 10, "buy", "limit", ("filled", 30, 1.1)),
        order(2, 70, "sell", "market", ("filled", 70, 1.3)),
    )
    replay = side(
        [trade("long", 12, 1.1, 60, 1.2, 100.0), trade("short", 71, 1.3, 80, 1.2, 50.0)],
        order(7, 10, "buy", "limit", ("filled", 12, 1.1)),
        order(8, 70, "sell", "stop", ("filled", 71, 1.3)),  # same step, another type
    )
    drift = run_compare(run, replay)
    s = drift.summary
    assert (s.paired, s.missed, s.extra) == (1, 1, 1)
    paired = [r for r in drift.rows if r.result == "paired"]
    assert paired[0].run.trade == 0 and paired[0].replay.trade == 0
    assert paired[0].step_utc == at(10)


def test_ac_23_the_earliest_entry_fills_pair_first_and_each_trade_once():
    # Two run trades and one replay trade share a step key: the earlier run trade pairs.
    run = side(
        [trade("long", 20, 1.1, 25, 1.2, 10.0), trade("long", 40, 1.1, 45, 1.2, 10.0)],
        order(1, 5, "buy", "limit", ("filled", 20, 1.1)),
        order(2, 5, "buy", "limit", ("filled", 40, 1.1)),
    )
    replay = side(
        [trade("long", 22, 1.1, 25, 1.2, 10.0)],
        order(1, 5, "buy", "limit", ("filled", 22, 1.1)),
    )
    drift = run_compare(run, replay)
    paired = [r for r in drift.rows if r.result == "paired"]
    extra = [r for r in drift.rows if r.result == "extra"]
    assert [(r.run.trade, r.replay.trade) for r in paired] == [(0, 0)]
    assert [r.run.trade for r in extra] == [1]


def test_ac_23_a_short_never_pairs_with_a_long():
    run = side(
        [trade("long", 0, 1.1, 5, 1.2, 1.0)], order(1, 0, "buy", "market", ("filled", 0, 1.1))
    )
    replay = side(
        [trade("short", 0, 1.1, 5, 1.0, 1.0)], order(1, 0, "sell", "market", ("filled", 0, 1.1))
    )
    s = run_compare(run, replay).summary
    assert (s.paired, s.missed, s.extra) == (0, 1, 1)


def test_ac_24_missed_and_extra_reasons_from_the_other_sides_orders():
    replay = side(
        [
            trade("long", 10, 1.1, 15, 1.2, 1.0),  # the run's order was rejected
            trade("long", 20, 1.1, 25, 1.2, 1.0),  # the run's order was cancelled
            trade("long", 30, 1.1, 35, 1.2, 1.0),  # the run's order expired
            trade("long", 40, 1.1, 45, 1.2, 1.0),  # still pending at the cut-off
            trade("long", 50, 1.1, 55, 1.2, 1.0),  # no order, step in a down span
            trade("long", 60, 1.1, 65, 1.2, 1.0),  # no order, step outside it
        ],
        *(order(i, i * 10, "buy", "limit", ("filled", i * 10, 1.1)) for i in range(1, 7)),
    )
    run = side(
        [],
        rejected(1, 10, "buy", "limit"),
        order(2, 20, "buy", "limit", ("cancelled", 22)),
        order(3, 30, "buy", "limit", ("expired", 33)),
        order(4, 40, "buy", "limit", ("filled", CUTOFF_MINUTES + 1, 1.1)),  # after the cut-off
    )
    drift = run_compare(run, replay, untraded=[(at(48), at(52))])
    reasons = {r.replay.trade: r.reason for r in drift.rows}
    assert reasons == {
        0: "rejected",
        1: "not_filled",
        2: "not_filled",
        3: "not_filled",
        4: "run_down",
        5: "no_order",
    }
    s = drift.summary
    assert s.missed_reasons == {"rejected": 1, "not_filled": 3, "run_down": 1, "no_order": 1}
    assert s.extra_reasons == {"rejected": 0, "not_filled": 0, "run_down": 0, "no_order": 0}


def test_ac_24_a_replay_order_cancelled_at_its_end_of_run_is_not_filled():
    # The run's limit filled after the replay's last step; the replay cancelled it `end_of_run`.
    run = side(
        [trade("long", 590, 1.1, 595, 1.2, 1.0)],
        order(1, 580, "buy", "limit", ("filled", 590, 1.1)),
    )
    replay = side([], order(1, 580, "buy", "limit", ("cancelled", 599, "end_of_run")))
    drift = run_compare(run, replay)
    assert [(r.result, r.reason) for r in drift.rows] == [("extra", "not_filled")]


def test_ac_24_a_trade_with_no_entry_order_has_reason_no_order():
    run = side([trade("long", 10, 1.1, 15, 1.2, 1.0)])  # adopted: no order of the run
    replay = side([], order(1, 10, "buy", "market", ("filled", 10, 1.1)))
    drift = run_compare(run, replay, untraded=[(at(0), at(20))])
    assert [(r.result, r.reason) for r in drift.rows] == [("extra", "no_order")]


def test_ac_25_slippage_extra_costs_and_net_difference_of_a_pair():
    run = side(
        [
            trade("long", 0, 1.10003, 10, 1.10098, 9.5, commission=-0.7, swap=-0.2),
            trade("short", 20, 1.10000, 30, 1.09905, 9.5, commission=-0.7),
        ],
        order(1, 0, "buy", "market", ("filled", 0, 1.10003)),
        order(2, 20, "sell", "market", ("filled", 20, 1.10000)),
    )
    replay = side(
        [
            trade("long", 0, 1.10000, 10, 1.10100, 10.0, commission=-0.5),
            trade("short", 20, 1.10002, 30, 1.09900, 10.2, commission=-0.5),
        ],
        order(1, 0, "buy", "market", ("filled", 0, 1.10000)),
        order(2, 20, "sell", "market", ("filled", 20, 1.10002)),
    )
    drift = run_compare(run, replay)
    short, long_ = drift.rows  # newest entry first
    assert long_.direction == "long"
    assert long_.entry_slippage_points == 3.0  # the run bought higher
    assert long_.exit_slippage_points == 2.0  # and sold lower
    assert long_.extra_costs_usd == 0.4
    assert long_.net_difference_usd == -0.5
    assert short.direction == "short"
    assert short.entry_slippage_points == 2.0  # the run sold lower
    assert short.exit_slippage_points == 5.0  # and bought back higher
    assert short.extra_costs_usd == 0.2
    assert short.net_difference_usd == -0.7
    s = drift.summary
    assert (s.run_net_usd, s.replay_net_usd, s.net_difference_usd) == (19.0, 20.2, -1.2)
    assert (s.paired_usd, s.missed_usd, s.extra_usd) == (-1.2, 0.0, 0.0)
    assert (s.entry_slippage_points, s.exit_slippage_points, s.extra_costs_usd) == (2.5, 3.5, 0.6)


def test_ac_25_missed_and_extra_trades_split_the_difference():
    run = side(
        [trade("long", 0, 1.1, 5, 1.2, 4.0), trade("long", 30, 1.1, 35, 1.2, -3.0)],
        order(1, 0, "buy", "market", ("filled", 0, 1.1)),
        order(2, 30, "buy", "market", ("filled", 30, 1.1)),
    )
    replay = side(
        [trade("long", 0, 1.1, 5, 1.2, 5.0), trade("short", 20, 1.1, 25, 1.2, 7.25)],
        order(1, 0, "buy", "market", ("filled", 0, 1.1)),
        order(2, 20, "sell", "market", ("filled", 20, 1.1)),
    )
    s = run_compare(run, replay).summary
    assert (s.run_net_usd, s.replay_net_usd, s.net_difference_usd) == (1.0, 12.25, -11.25)
    assert (s.paired_usd, s.missed_usd, s.extra_usd) == (-1.0, -7.25, -3.0)


def close(minutes: float, side: str, price: float) -> list[dict]:
    """A stop loss fill of the position (type `position`, no order ID)."""
    return [
        asdict(
            OrderEvent(
                None,
                at(minutes),
                "filled",
                "position",
                side,
                0.1,
                None,
                fill_price=price,
                reason="stop_loss",
            )  # fmt: skip
        )
    ]


def test_ac_26_a_held_position_paired_with_an_end_of_run_trade_is_out_of_the_sums():
    # The run still holds a long at the cut-off, with no trade row yet; the replay closed the
    # same entry at its end of run.
    run = side(
        [trade("long", 0, 1.1, 5, 1.2, 2.0)],
        order(1, 0, "buy", "market", ("filled", 0, 1.1)),
        close(5, "sell", 1.2),
        order(2, 400, "buy", "market", ("filled", 401, 1.10002)),
    )
    replay = side(
        [
            trade("long", 0, 1.1, 5, 1.2, 2.5),
            trade("long", 400, 1.1, 599, 1.15, 30.0, reason="end_of_run"),
        ],
        order(1, 0, "buy", "market", ("filled", 0, 1.1)),
        order(2, 400, "buy", "market", ("filled", 400, 1.1)),
    )
    drift = run_compare(run, replay)
    held, first = drift.rows
    assert held.result == "paired" and held.run.trade is None and held.replay.trade == 1
    assert (held.run.entry_time, held.run.entry_price, held.run.volume) == (at(401), 1.10002, 0.1)
    assert held.run.exit_reason == "open" and held.replay.exit_reason == "open"
    assert held.replay.exit_time is None and held.replay.net_usd is None
    assert held.exit_slippage_points is None and held.net_difference_usd is None
    assert held.extra_costs_usd is None
    assert held.entry_slippage_points == 2.0
    assert first.run.trade == 0
    s = drift.summary
    assert (s.run_trades, s.replay_trades, s.paired) == (2, 2, 2)
    assert (s.run_net_usd, s.replay_net_usd, s.net_difference_usd) == (2.0, 2.5, -0.5)
    assert (s.paired_usd, s.missed_usd, s.extra_usd) == (-0.5, 0.0, 0.0)
    assert (s.entry_slippage_points, s.exit_slippage_points) == (1.0, 0.0)


def test_ac_26_a_run_trade_closed_after_the_cut_off_is_open_and_later_entries_are_left_out():
    run = side(
        [
            trade("long", 0, 1.1, 5, 1.2, 2.0),
            trade("short", 100, 1.2, 700, 1.1, 50.0),  # still held at the cut-off
            trade("long", 710, 1.1, 720, 1.2, 9.0),  # entered after the cut-off
        ],
        order(1, 0, "buy", "market", ("filled", 0, 1.1)),
        close(5, "sell", 1.2),
        order(2, 100, "sell", "market", ("filled", 100, 1.2)),
        order(3, 700, "buy", "close", ("filled", 700, 1.1)),
        order(4, 710, "buy", "market", ("filled", 710, 1.1)),
    )
    replay = side(
        [trade("long", 0, 1.1, 5, 1.2, 2.5)], order(1, 0, "buy", "market", ("filled", 0, 1.1))
    )
    drift = run_compare(run, replay)
    short, first = drift.rows
    assert (short.result, short.reason) == ("extra", "no_order")
    assert short.run.exit_reason == "open" and short.run.exit_time is None
    assert short.net_difference_usd is None
    s = drift.summary
    assert (s.run_trades, s.extra, s.extra_reasons["no_order"]) == (2, 1, 1)
    assert (s.run_net_usd, s.net_difference_usd, s.extra_usd) == (2.0, -0.5, 0.0)


def test_ac_26_rows_come_newest_entry_first():
    run = side(
        [trade("long", 5, 1.1, 6, 1.2, 1.0), trade("long", 50, 1.1, 51, 1.2, 1.0)],
        order(1, 5, "buy", "market", ("filled", 5, 1.1)),
        order(2, 50, "buy", "market", ("filled", 50, 1.1)),
    )
    replay = side(
        [trade("long", 20, 1.1, 21, 1.2, 1.0)], order(1, 20, "buy", "market", ("filled", 20, 1.1))
    )
    rows = run_compare(run, replay).rows
    assert [(r.run or r.replay).entry_time for r in rows] == [at(50), at(20), at(5)]


# B1-independent-positions AC-45


def hedged_fill(oid: int, step: float, filled: float, price: float, pid: int) -> list[dict]:
    """A hedging entry: placed at `step`, filled at `filled`, opening position `pid`."""
    rows = [
        OrderEvent(oid, at(step), "placed", "market", "buy", 0.1, None),
        OrderEvent(oid, at(filled), "filled", "market", "buy", 0.1, None, fill_price=price,
                   position_id=pid),
    ]  # fmt: skip
    return [asdict(r) for r in rows]


def test_ip_ac45_every_position_open_at_the_cut_off_is_open_and_out_of_the_sums():
    # The run holds positions 1 and 3 at the cut-off; position 2 closed by a `close` of order 9
    # (no volume: the whole position) with its trade row. The replay closed 1 and 3 at its end.
    run = side(
        [trade("long", 402, 1.2, 410, 1.3, 5.0)],
        hedged_fill(1, 400, 401, 1.10002, 1),
        hedged_fill(2, 400, 402, 1.2, 2),
        hedged_fill(3, 420, 421, 1.3, 3),
        [asdict(OrderEvent(9, at(410), "filled", "close", "sell", None, position_id=2))],
    )
    replay = side(
        [
            trade("long", 400, 1.1, 599, 1.15, 30.0, reason="end_of_run"),
            trade("long", 400, 1.2, 410, 1.3, 7.0),
            trade("long", 420, 1.3, 599, 1.35, 20.0, reason="end_of_run"),
        ],
        hedged_fill(1, 400, 400, 1.1, 1),
        hedged_fill(2, 400, 400, 1.2, 2),
        hedged_fill(3, 420, 420, 1.3, 3),
    )
    drift = run_compare(run, replay)
    held = [r for r in drift.rows if r.run is not None and r.run.trade is None]
    assert sorted((r.run.entry_time, r.run.entry_price) for r in held) == [
        (at(401), 1.10002),
        (at(421), 1.3),
    ]
    assert all(r.run.exit_reason == "open" and r.run.net_usd is None for r in held)
    assert all(r.result == "paired" and r.replay.exit_reason == "open" for r in held)
    s = drift.summary
    assert (s.paired, s.missed, s.extra) == (3, 0, 0)
    assert (s.run_net_usd, s.replay_net_usd) == (5.0, 7.0)


def test_ip_ac45_a_netting_run_holds_at_most_one_position_as_before():
    run = side(
        [],
        order(1, 400, "buy", "market", ("filled", 401, 1.1)),
        order(2, 410, "buy", "market", ("filled", 411, 1.1)),
    )
    drift = run_compare(run, side([]))
    assert len([r for r in drift.rows if r.run.exit_reason == "open"]) == 1
