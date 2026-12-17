"""`LiveBroker` on an in-memory hedging account (B3-live-runner AC-14–AC-22, AC-25–AC-27, D-3, D-6,
spec 6.4, 6.5, 6.10)."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

import pytest
from fakes import DEAL_REASON_SL, Clock, FakeOrderTerminal

from backtester.adapters.mt5.client import Mt5Error
from backtester.app.engine import Engine, OrderBroker
from backtester.app.live_broker import NOT_TRIED, Left, LiveBroker
from backtester.domain.execution.broker import OrderEvent, PositionInfo, Trade
from backtester.domain.execution.costs import AccountInfo, AccountSettings, CostSettings
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.steps import Step
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.parts.sizing import Sizing
from strategies import StepScript

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
RUN_ID = "01JFQ2X3V4W5Y6Z7A8B9C0D1E2"
OTHER_RUN = "01JFQ2X3V4W5Y6Z7A8B9C0D1E3"
T0 = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)


def make(
    fake: FakeOrderTerminal | None = None,
    magic: int = 7,
    run_id: str = RUN_ID,
    clock: Clock | None = None,
) -> tuple[FakeOrderTerminal, LiveBroker]:
    fake = fake or FakeOrderTerminal()
    clock = clock or Clock(T0)
    broker = LiveBroker(fake, EURUSD, magic, run_id, AccountSettings(10_000.0, 100), volume=0.1,
                        now=clock.now, sleep=clock.sleep)  # fmt: skip
    return fake, broker


def at(fake: FakeOrderTerminal, minutes: int) -> datetime:
    """Move the account's clock to `minutes` after T0 and return that time."""
    fake.time = T0 + minutes * MINUTE
    return fake.time


def events(broker: LiveBroker) -> list[tuple]:
    return [(e.order_id, e.event, e.type, e.fill_price, e.reason) for e in broker.events]


def test_live_broker_is_an_order_broker() -> None:
    broker: OrderBroker = make()[1]
    assert broker.position is None and broker.pending == [] and broker.trades == []


def test_the_engine_steps_a_strategy_on_the_live_broker() -> None:
    fake, b = make()
    t1, t2 = T0 + MINUTE, T0 + 2 * MINUTE
    strategy = StepScript(script={t1: ["buy"], t2: ["close"]})
    engine = Engine(strategy, EURUSD, Sizing(volume=0.1), CostSettings(None), 0, random.Random,
                    {}, broker=b, rule=None, daily_close=None, rules_at=None,
                    timeframes=[Timeframe.M1])  # fmt: skip
    engine.setup()
    for t in (t1, t2):
        bar = Bar(t - MINUTE, 1.1, 1.1, 1.1, 1.1, 1, 2)
        engine.step(Step(t, (ClosedBar(Timeframe.M1, bar, t),)), [bar], trade=True)
        b.sync(at(fake, (t - T0) // MINUTE))
    assert [s[2] for s in strategy.seen] == [None, "long"]
    assert [(t.volume, t.entry_time, t.exit_time) for t in engine.result().trades] == [
        (0.1, t1, t2)
    ]


# AC-14


def test_ac_14_market_order_opens_an_mt5_position_of_its_side_volume_and_stops() -> None:
    fake, b = make(FakeOrderTerminal(position_offset=500))
    oid = b.place("market", "buy", T0, volume=0.2, sl=1.09, tp=1.12)
    assert fake.calls == []  # nothing goes out inside the step
    assert [o.id for o in b.pending] == [oid]

    b.sync(T0)

    [p] = fake.open_positions
    assert (p["side"], p["volume"], p["sl"], p["tp"]) == ("buy", 0.2, 1.09, 1.12)
    assert b.position == PositionInfo("long", 0.2, 1.1002, T0, 1.09, 1.12, oid)
    assert b.pending == []
    assert events(b) == [
        (oid, "placed", "market", None, None),
        (oid, "filled", "market", 1.1002, None),
    ]


def test_ac_14_market_sell_opens_a_short_at_the_bid_with_the_default_volume() -> None:
    fake, b = make()
    b.place("market", "sell", T0)
    b.sync(T0)
    [p] = fake.open_positions
    assert (p["side"], p["volume"], p["sl"], p["tp"]) == ("sell", 0.1, 0.0, 0.0)
    assert b.position == PositionInfo("short", 0.1, 1.1, T0, None, None, 1)


# AC-15


def test_ac_15_limit_and_stop_orders_become_mt5_pending_orders() -> None:
    fake, b = make()
    expires = T0 + timedelta(hours=4)
    lim = b.place("limit", "buy", T0, volume=0.2, price=1.095, sl=1.09, tp=1.11, expires=expires)
    stp = b.place("stop", "sell", T0, volume=0.3, price=1.09, sl=1.1)
    b.sync(T0)

    shown = [
        (o["type"], o["side"], o["price"], o["volume"], o["expires_utc"], o["sl"], o["tp"])
        for o in fake.pending_orders
    ]
    assert shown == [
        ("limit", "buy", 1.095, 0.2, expires, 1.09, 1.11),
        ("stop", "sell", 1.09, 0.3, None, 1.1, 0.0),
    ]
    assert [(o.id, o.type, o.price) for o in b.pending] == [
        (lim, "limit", 1.095),
        (stp, "stop", 1.09),
    ]
    assert b.position is None

    t5 = at(fake, 5)
    fake.fill(fake.pending_orders[0]["ticket"])
    b.sync(t5)
    assert b.position == PositionInfo("long", 0.2, 1.095, t5, 1.09, 1.11, lim)
    assert [o.id for o in b.pending] == [stp]
    assert events(b)[-1] == (lim, "filled", "limit", 1.095, None)


def test_a_pending_order_with_its_stops_beyond_its_price_is_rejected_before_mt5() -> None:
    fake, b = make()
    oid = b.place("limit", "buy", T0, price=1.095, sl=1.096)
    b.sync(T0)
    assert fake.writes() == []
    assert events(b) == [
        (oid, "placed", "limit", None, None),
        (oid, "rejected", "limit", None, "invalid_stops"),
    ]


# AC-16


def test_ac_16_change_and_cancel_reach_the_mt5_orders() -> None:
    fake, b = make()
    expires = T0 + timedelta(hours=4)
    lim = b.place("limit", "buy", T0, price=1.095, sl=1.09, expires=expires)
    stp = b.place("stop", "buy", T0, price=1.105)
    b.sync(T0)
    lim_ticket, stp_ticket = (o["ticket"] for o in fake.pending_orders)

    t1 = at(fake, 1)
    b.change(lim, t1, price=1.094, sl=None, tp=1.12)
    b.cancel(stp, t1)
    assert [o.price for o in b.pending] == [1.094]  # the strategy sees it at once
    b.sync(t1)

    [o] = fake.pending_orders
    assert (o["ticket"], o["price"], o["sl"], o["tp"], o["expires_utc"]) == (
        lim_ticket,
        1.094,
        0.0,
        1.12,
        expires,
    )
    assert ("cancel", stp_ticket) in fake.calls
    assert events(b)[-2:] == [
        (lim, "changed", "limit", None, None),
        (stp, "cancelled", "stop", None, "strategy"),
    ]


def test_ac_16_set_stops_sets_the_new_levels_on_every_mt5_position_of_the_run() -> None:
    fake, b = make()
    b.place("market", "buy", T0, sl=1.09)
    b.sync(T0)
    b.place("market", "buy", at(fake, 1))
    b.sync(at(fake, 1))
    b.on_bar(at(fake, 1), 1.1, 1.1, 1.1, 1.1, 2)

    b.set_stops(at(fake, 2), 1.095, 1.115)
    b.sync(at(fake, 2))

    assert [(p["sl"], p["tp"]) for p in fake.open_positions] == [(1.095, 1.115)] * 2
    assert (b.position.sl, b.position.tp) == (1.095, 1.115)  # type: ignore[union-attr]
    last = b.events[-1]
    assert (last.order_id, last.event, last.type, last.sl, last.tp) == (
        None,
        "changed",
        "position",
        1.095,
        1.115,
    )


def test_set_stops_without_a_position_raises_as_in_a_backtest() -> None:
    _, b = make()
    with pytest.raises(ValueError, match="needs an open position"):
        b.set_stops(T0, 1.09, None)


# AC-17


def test_ac_17_adding_opens_another_mt5_position_with_the_run_stops() -> None:
    fake, b = make()
    b.place("market", "buy", T0, volume=0.1, sl=1.09, tp=1.12)
    b.sync(T0)
    fake.ask = 1.1012
    b.place("market", "buy", at(fake, 1), volume=0.2)
    b.sync(at(fake, 1))

    assert [(p["volume"], p["price_open"], p["sl"], p["tp"]) for p in fake.open_positions] == [
        (0.1, 1.1002, 1.09, 1.12),
        (0.2, 1.1012, 1.09, 1.12),
    ]
    pos = b.position
    assert pos is not None
    assert (pos.side, pos.volume, pos.opened, pos.sl, pos.tp) == ("long", 0.3, T0, 1.09, 1.12)
    assert pos.avg_price == pytest.approx((0.1 * 1.1002 + 0.2 * 1.1012) / 0.3)


def test_a_filled_pending_order_with_no_stops_gets_the_run_stops() -> None:
    fake, b = make()
    b.place("market", "buy", T0, sl=1.09, tp=1.12)
    b.place("limit", "buy", T0, price=1.098)
    b.sync(T0)
    fake.fill(fake.pending_orders[0]["ticket"])
    b.sync(at(fake, 1))
    assert [(p["sl"], p["tp"]) for p in fake.open_positions] == [(1.09, 1.12)] * 2


# AC-18


def test_ac_18_a_partial_close_takes_the_oldest_mt5_positions_first() -> None:
    fake, b = make()
    for minute, volume in ((0, 0.1), (1, 0.2), (2, 0.3)):
        b.place("market", "buy", at(fake, minute), volume=volume)
        b.sync(at(fake, minute))
    first, second, third = (p["ticket"] for p in fake.open_positions)

    cid = b.close(at(fake, 3), volume=0.25)
    b.sync(at(fake, 3))

    assert [c for c in fake.writes() if c[0] == "close"] == [
        ("close", first, None),
        ("close", second, 0.15),
    ]
    assert [(p["ticket"], p["volume"]) for p in fake.open_positions] == [
        (second, 0.05),
        (third, 0.3),
    ]
    assert b.position is not None and b.position.volume == 0.35
    assert events(b)[-1] == (cid, "filled", "close", 1.1, None)
    assert b.events[-1].volume == 0.25
    assert b.trades == []


def test_a_close_without_a_position_or_beyond_its_volume_is_rejected_before_mt5() -> None:
    fake, b = make()
    none = b.close(T0)
    b.sync(T0)
    b.place("market", "buy", at(fake, 1), volume=0.1)
    b.sync(at(fake, 1))
    beyond = b.close(at(fake, 2), volume=0.2)
    b.sync(at(fake, 2))
    assert [c[0] for c in fake.writes()] == ["open"]
    rejected = [(e.order_id, e.reason) for e in b.events if e.event == "rejected"]
    assert rejected == [(none, "no_position"), (beyond, "volume_exceeds_position")]


def test_a_close_then_a_buy_in_one_step_reverses() -> None:
    fake, b = make()
    b.place("market", "sell", T0)
    b.sync(T0)
    b.close(at(fake, 1))
    b.place("market", "buy", at(fake, 1))
    b.sync(at(fake, 1))
    assert [p["side"] for p in fake.open_positions] == ["buy"]
    assert b.position is not None and b.position.side == "long"
    assert len(b.trades) == 1


# AC-19


def test_ac_19_a_fill_of_a_one_cancels_other_group_cancels_the_rest_of_it() -> None:
    fake, b = make()
    up = b.place("stop", "buy", T0, price=1.102, oco="range")
    down = b.place("stop", "sell", T0, price=1.098, oco="range")
    other = b.place("limit", "buy", T0, price=1.09)
    b.sync(T0)
    up_ticket, down_ticket, other_ticket = (o["ticket"] for o in fake.pending_orders)

    fake.fill(up_ticket)
    b.sync(at(fake, 1))

    assert ("cancel", down_ticket) in fake.calls
    assert [o["ticket"] for o in fake.pending_orders] == [other_ticket]
    assert [o.id for o in b.pending] == [other]
    assert events(b)[-2:] == [
        (up, "filled", "stop", 1.102, None),
        (down, "cancelled", "stop", None, "oco"),
    ]


def test_an_mt5_fill_against_the_position_is_closed_at_once_and_rejected() -> None:
    fake, b = make()
    b.place("market", "buy", T0, volume=0.1)
    sell = b.place("limit", "sell", T0, price=1.1005, volume=0.1)
    b.sync(T0)
    filled = fake.fill(fake.pending_orders[0]["ticket"])
    b.sync(at(fake, 1))

    assert ("close", filled["ticket"], None) in fake.calls
    assert [p["side"] for p in fake.open_positions] == ["buy"]
    assert (sell, "rejected", "limit", None, "opposite_position") in events(b)
    assert b.position is not None and b.position.volume == 0.1


# Spec 6.5


def test_an_entry_against_the_position_is_refused_before_mt5() -> None:
    fake, b = make()
    b.place("market", "buy", T0)
    b.sync(T0)
    sell = b.place("market", "sell", at(fake, 1))
    b.sync(at(fake, 1))
    assert [c[0] for c in fake.writes()] == ["open"]
    assert events(b)[-1] == (sell, "rejected", "market", None, "opposite_position")


def test_a_market_order_with_stops_beyond_the_last_price_is_refused_before_mt5() -> None:
    fake, b = make()
    b.on_bar(T0 - MINUTE, 1.1, 1.1, 1.1, 1.1, 2)
    oid = b.place("market", "buy", T0, sl=1.1003)
    b.sync(T0)
    assert fake.writes() == []
    assert events(b)[-1] == (oid, "rejected", "market", None, "invalid_stops")


def test_a_wrong_argument_raises_as_in_a_backtest() -> None:
    _, b = make()
    with pytest.raises(ValueError, match="volume"):
        b.place("market", "buy", T0, volume=-1)
    with pytest.raises(ValueError, match="not a pending order"):
        b.cancel(99, T0)


# AC-20, spec 6.4


def test_ac_20_a_flat_position_records_one_trade_from_the_mt5_deals() -> None:
    fake, b = make()
    b.place("market", "buy", T0, volume=0.2, sl=1.09)
    b.sync(T0)
    fake.open_positions[0]["swap"] = -1.25
    fake.bid = 1.105
    b.close(at(fake, 30))
    b.sync(at(fake, 30))

    assert b.position is None
    assert b.trades == [
        Trade(
            direction=1,
            entry_time=T0,
            entry_price=1.1002,
            exit_time=at(fake, 30),
            exit_price=1.105,
            volume=0.2,
            points=480.0,
            usd=93.55,  # MT5's profit 96.00, commission 2 x -0.60, swap -1.25
            exit_reason="signal",
            initial_sl=1.09,
            initial_tp=None,
            commission=-1.2,
            swap=-1.25,
        )
    ]


def test_ac_20_a_stop_loss_mt5_hit_is_recorded_with_its_price() -> None:
    fake, b = make()
    b.place("market", "buy", T0, sl=1.09, tp=1.12)
    b.place("market", "buy", T0)
    b.sync(T0)
    t9 = at(fake, 9)
    for p in list(fake.open_positions):
        fake.hit(p["ticket"], "sl")
    b.sync(t9)

    [trade] = b.trades
    assert (trade.volume, trade.exit_reason) == (0.2, "stop_loss")
    assert trade.exit_price == pytest.approx(1.09)
    assert trade.usd == -205.2  # MT5's profit 2 x -102.00, commission 4 x -0.30
    stops = [e for e in b.events if e.type == "position"]
    assert [(e.event, e.fill_price, e.reason, e.time) for e in stops] == [
        ("filled", 1.09, "stop_loss", at(fake, 9))
    ] * 2
    assert fake.history[-1]["reason"] == DEAL_REASON_SL


def test_ac_20_a_position_closed_by_hand_is_recorded_with_the_mt5_price_and_never_reopened() -> (
    None
):
    fake, b = make()
    b.place("market", "buy", T0)
    b.sync(T0)
    t3 = at(fake, 3)
    fake.close_by_hand(fake.open_positions[0]["ticket"], price=1.101)
    b.sync(t3)
    b.sync(at(fake, 4))

    [trade] = b.trades
    assert (trade.exit_price, trade.exit_time) == (1.101, t3)
    assert b.position is None
    assert [c[0] for c in fake.writes()] == ["open"]


def test_an_order_cancelled_by_hand_or_expired_on_mt5_leaves_the_run() -> None:
    fake, b = make()
    expires = T0 + 10 * MINUTE
    hand = b.place("limit", "buy", T0, price=1.09)
    timed = b.place("limit", "buy", T0, price=1.08, expires=expires)
    b.sync(T0)
    fake.pending_orders.clear()  # one cancelled by hand, one expired
    b.sync(at(fake, 11))

    assert b.pending == []
    assert [(e.order_id, e.event, e.time, e.reason) for e in b.events[-2:]] == [
        (hand, "cancelled", at(fake, 11), "external"),
        (timed, "expired", expires, None),
    ]


# AC-21


def test_ac_21_a_refused_order_is_recorded_with_the_mt5_return_code_and_comment() -> None:
    fake, b = make()
    fake.refuse["open"] = (10019, "No money")
    oid = b.place("market", "buy", T0)
    b.sync(T0)
    assert events(b)[-1] == (oid, "rejected", "market", None, "MT5 10019: No money")
    assert b.position is None and b.pending == []

    again = b.place("market", "buy", at(fake, 1))  # the run goes on
    b.sync(at(fake, 1))
    assert events(b)[-1] == (again, "filled", "market", 1.1002, None)


def test_ac_21_refused_pending_change_and_stops_keep_the_mt5_state() -> None:
    fake, b = make()
    lim = b.place("limit", "buy", T0, price=1.095)
    b.place("market", "buy", T0, sl=1.09)
    b.sync(T0)
    fake.refuse["modify"] = (10015, "Invalid price")
    fake.refuse["stops"] = (10016, "Invalid stops")
    b.on_bar(T0, 1.1, 1.1, 1.1, 1.1, 2)
    b.change(lim, at(fake, 1), price=1.094)
    b.set_stops(at(fake, 1), 1.095, None)
    b.sync(at(fake, 1))

    assert [o.price for o in b.pending] == [1.095]
    assert b.position is not None and b.position.sl == 1.09
    assert [(e.order_id, e.event, e.reason) for e in b.events[-2:]] == [
        (lim, "rejected", "MT5 10015: Invalid price"),
        (None, "rejected", "MT5 10016: Invalid stops"),
    ]


def test_an_unreachable_terminal_drops_the_step_orders_and_raises() -> None:
    fake, b = make()
    fake.fail["open"] = Mt5Error("MT5 bridge unavailable at mt5:18812")
    first = b.place("market", "buy", T0)
    second = b.place("limit", "buy", T0, price=1.09)
    with pytest.raises(Mt5Error):
        b.sync(T0)
    assert b.pending == []
    reason = "not sent: MT5 bridge unavailable at mt5:18812"
    assert events(b)[-2:] == [
        (first, "rejected", "market", None, reason),
        (second, "rejected", "limit", None, reason),
    ]
    b.sync(at(fake, 1))  # nothing is sent later
    assert [c[0] for c in fake.writes()] == ["open"]


# AC-22


def test_ac_22_the_account_is_the_config_balance_plus_the_run_pnl() -> None:
    fake, b = make()
    fake.info["balance"] = 50_000.0  # the demo account's own money is never read
    assert b.account == AccountInfo(10_000.0, 10_000.0, 0.0, 10_000.0)

    b.place("market", "buy", T0, volume=0.2)
    b.sync(T0)
    fake.bid = 1.1012
    b.sync(at(fake, 1))
    acc = b.account
    assert acc.balance == 10_000.0
    assert acc.equity == pytest.approx(10_000.0 + 20.0 - 0.6)  # floating profit, commission

    b.close(at(fake, 2))
    b.sync(at(fake, 2))
    assert b.account.balance == pytest.approx(10_000.0 + 20.0 - 1.2)
    assert b.account.equity == b.account.balance


# AC-25


def test_ac_25_every_mt5_order_and_position_has_the_run_magic_and_its_id() -> None:
    fake, b = make(magic=4242)
    b.place("market", "buy", T0)
    b.place("limit", "buy", T0, price=1.09)
    b.sync(T0)
    marks = [(x["magic"], x["comment"]) for x in fake.open_positions + fake.pending_orders]
    assert marks == [(4242, RUN_ID)] * 2


# AC-26


def test_ac_26_orders_and_positions_of_others_are_never_read_as_the_run_or_changed() -> None:
    fake, b = make()
    hand = fake.open_by_hand("sell", 0.5)
    other_pos = fake.open_by_hand("buy", 0.3, magic=8)
    other_order = fake.place_by_hand("buy", 1.08, magic=8)
    hand_order = fake.place_by_hand("sell", 1.2)
    foreign = {hand["ticket"], other_pos["ticket"], other_order["ticket"], hand_order["ticket"]}
    before = [dict(x) for x in fake.open_positions + fake.pending_orders]

    b.place("market", "buy", T0, sl=1.09)
    lim = b.place("limit", "buy", T0, price=1.095)
    b.sync(T0)
    assert b.position is not None and b.position.volume == 0.1
    assert [o.id for o in b.pending] == [lim]
    b.on_bar(T0, 1.1, 1.1, 1.1, 1.1, 2)
    b.set_stops(at(fake, 1), 1.095, None)
    b.cancel(lim, at(fake, 1))
    b.close(at(fake, 1))
    b.sync(at(fake, 1))
    b.close_out(keep_positions=False)

    touched = {c[1] for c in fake.writes() if c[0] != "open"}
    assert not touched & foreign
    assert [x for x in fake.open_positions + fake.pending_orders] == before
    assert len(b.trades) == 1


# AC-27


def test_ac_27_two_runs_on_one_symbol_hold_only_their_own() -> None:
    fake = FakeOrderTerminal()
    _, a = make(fake, magic=7)
    _, c = make(fake, magic=8, run_id=OTHER_RUN)
    a.place("market", "buy", T0, volume=0.1)
    c.place("market", "buy", T0, volume=0.4)
    c.place("limit", "sell", T0, price=1.12)
    a.sync(T0)
    c.sync(T0)

    assert a.position is not None and a.position.volume == 0.1
    assert c.position is not None and c.position.volume == 0.4
    assert a.pending == [] and len(c.pending) == 1

    a.close(at(fake, 1))
    a.sync(at(fake, 1))
    c.sync(at(fake, 1))
    assert a.position is None and [t.volume for t in a.trades] == [0.1]
    assert c.position is not None and c.position.volume == 0.4 and c.trades == []
    assert {(p["magic"], p["volume"]) for p in fake.open_positions} == {(8, 0.4)}


# Spec 6.10


def test_orders_and_positions_of_the_run_it_has_no_record_of_are_adopted() -> None:
    fake = FakeOrderTerminal()
    fake.open("EURUSD", "buy", 0.2, 7, RUN_ID, 1.09, None)  # sent, answer lost
    fake.place("EURUSD", "limit", "buy", 0.1, 1.095, None, None, None, 7, RUN_ID)
    _, b = make(fake)
    b.sync(at(fake, 1))

    assert b.position == PositionInfo("long", 0.2, 1.1002, T0, 1.09, None, 1)
    [order] = b.pending
    assert (order.type, order.side, order.price, order.volume) == ("limit", "buy", 1.095, 0.1)
    assert all(e.reason == "adopted" for e in b.events if e.event == "placed")

    b.close(at(fake, 2))
    b.sync(at(fake, 2))
    assert [t.volume for t in b.trades] == [0.2]


NOISY = 1.0737700000000001  # a double MT5 sent for 1.07377 (server, 2026-12-15)


def test_mt5_fill_prices_off_the_symbol_digits_are_recorded_at_its_digits() -> None:
    fake, b = make()
    fake.ask = fake.bid = NOISY
    oid = b.place("market", "buy", T0)
    b.sync(T0)
    b.close(at(fake, 1))
    b.sync(at(fake, 1))

    fills = [e.fill_price for e in b.events if e.event == "filled"]
    assert [repr(p) for p in fills] == ["1.07377", "1.07377"]
    assert (oid, "filled") in [(e.order_id, e.event) for e in b.events]
    [t] = b.trades
    assert (repr(t.entry_price), repr(t.exit_price)) == ("1.07377", "1.07377")


def test_an_adopted_position_off_the_symbol_digits_is_recorded_at_its_digits() -> None:
    fake = FakeOrderTerminal()
    fake.ask = NOISY
    fake.time = T0 - timedelta(hours=2)  # its deal is older than the broker's first deal window
    fake.open("EURUSD", "buy", 0.2, 7, RUN_ID, None, None)  # sent, answer lost
    _, b = make(fake)
    b.sync(at(fake, 1))

    assert b.position is not None
    assert repr(b.position.avg_price) == "1.07377"
    [filled] = [e for e in b.events if e.event == "filled"]
    assert repr(filled.fill_price) == "1.07377"


# close_out, for stopping a run (AC-28, AC-29, AC-32 in 2.6)


def test_close_out_cancels_the_orders_and_closes_the_positions() -> None:
    fake, b = make()
    lim = b.place("limit", "buy", T0, price=1.09)
    b.place("market", "buy", T0, sl=1.08)
    b.sync(T0)
    queued = b.place("stop", "buy", at(fake, 1), price=1.11)

    assert b.close_out(keep_positions=False) == []

    assert fake.open_positions == [] and fake.pending_orders == []
    assert b.position is None and b.pending == []
    [trade] = b.trades
    assert trade.exit_reason == "end_of_run"
    cancelled = [(e.order_id, e.reason) for e in b.events if e.event == "cancelled"]
    assert sorted(cancelled) == [(lim, "end_of_run"), (queued, "end_of_run")]


def test_close_out_keeping_positions_leaves_them_with_their_stops() -> None:
    fake, b = make()
    b.place("limit", "buy", T0, price=1.09)
    b.place("market", "sell", T0, volume=0.3, sl=1.11, tp=1.09)
    b.sync(T0)
    ticket = fake.open_positions[0]["ticket"]

    left = b.close_out(keep_positions=True)

    assert left == [Left("position", ticket, "sell", 0.3, 1.1, 1.11, 1.09)]
    assert fake.pending_orders == []
    assert [(p["ticket"], p["sl"], p["tp"]) for p in fake.open_positions] == [(ticket, 1.11, 1.09)]
    assert b.trades == []


def test_close_out_reports_what_mt5_refused_and_retries_only_that() -> None:
    fake, b = make()
    b.place("limit", "buy", T0, price=1.09)
    b.place("market", "buy", T0)
    b.sync(T0)
    order, position = fake.pending_orders[0]["ticket"], fake.open_positions[0]["ticket"]
    fake.refuse["cancel"] = (10018, "Market closed")
    fake.fail["close"] = Mt5Error("MT5 bridge timeout: close after 30 s")

    left = b.close_out(keep_positions=False)
    assert left == [
        Left("order", order, "buy", 0.1, 1.09, None, None, "MT5 10018: Market closed"),
        Left("position", position, "buy", 0.1, 1.1002, None, None,
             "MT5 bridge timeout: close after 30 s"),
    ]  # fmt: skip

    assert b.close_out(keep_positions=False) == []
    assert fake.open_positions == [] and fake.pending_orders == []
    assert [e.event for e in b.events if e.order_id is not None][-1] == "cancelled"
    assert len(b.trades) == 1


def test_close_out_sends_nothing_once_the_stop_ran_out_of_time() -> None:
    fake, b = make()
    b.place("limit", "buy", T0, price=1.09)
    b.place("market", "buy", T0)
    b.sync(T0)
    order, position = fake.pending_orders[0]["ticket"], fake.open_positions[0]["ticket"]
    fake.refuse["cancel"] = (10018, "Market closed")
    writes = len(fake.writes())

    left = b.close_out(keep_positions=False, expired=iter([False, True, True]).__next__)

    assert fake.writes()[writes:] == [("cancel", order)]
    assert left == [
        Left("order", order, "buy", 0.1, 1.09, None, None, "MT5 10018: Market closed"),
        Left("position", position, "buy", 0.1, 1.1002, None, None, NOT_TRIED),
    ]
    assert b.close_out(keep_positions=False, expired=lambda: True) == left  # last errors kept
    assert len(fake.writes()) == writes + 1


def test_ac_26_a_stray_fill_mt5_does_not_close_is_retried_and_left_named_at_a_stop() -> None:
    """A fill of the run's magic against its position is the run's (AC-26): a close that raises
    or is refused is tried again at the next sync and at a stop, which names it when MT5 still
    refuses (AC-32)."""
    fake, b = make()
    b.place("market", "buy", T0, volume=0.1)
    b.place("limit", "sell", T0, price=1.1005, volume=0.1)
    b.sync(T0)
    buy = fake.open_positions[0]["ticket"]
    fake.fail["close"] = Mt5Error("MT5 bridge timeout: close after 30 s")
    stray = fake.fill(fake.pending_orders[0]["ticket"])["ticket"]
    b.sync(at(fake, 1))  # the close raises: the read goes on
    assert b.position is not None and b.open_strays == [stray]
    fake.refuse["close"] = (10018, "Market closed")
    b.sync(at(fake, 2))
    assert [c for c in fake.calls if c[0] == "close"] == [("close", stray, None)] * 2
    fake.refuse_ticket[stray] = (10018, "Market closed")

    left = b.close_out(keep_positions=True)
    refused = "MT5 10018: Market closed"
    assert Left("position", stray, "sell", 0.1, 1.1005, None, None, refused) in left
    del fake.refuse_ticket[stray]
    assert [x.ticket for x in b.close_out(keep_positions=True)] == [buy]  # kept, not the stray
    assert [p["side"] for p in fake.open_positions] == ["buy"]
    b.sync(at(fake, 3))
    assert b.open_strays == [] and len(b.strays) == 2  # its entry and its close count


def test_ac_28_a_stop_close_mt5_made_though_the_bridge_timed_out_is_an_end_of_run_close() -> None:
    fake, b = make()
    b.place("market", "buy", T0)
    b.sync(T0)
    made = fake.close

    def timed_out(ticket: int, volume: float | None = None) -> dict:
        made(ticket, volume)
        raise Mt5Error("MT5 bridge timeout: close after 30 s")

    fake.close = timed_out  # type: ignore[method-assign]
    (left,) = b.close_out(keep_positions=False)
    assert left.error == "MT5 bridge timeout: close after 30 s"
    fake.close = made  # type: ignore[method-assign]
    b.sync(at(fake, 1))
    assert b.close_out(keep_positions=False) == []
    [trade] = b.trades
    assert trade.exit_reason == "end_of_run"
    assert [e.reason for e in b.events if e.type == "position"] == ["end_of_run"]


def test_events_are_order_events() -> None:
    _, b = make()
    b.place("market", "buy", T0)
    assert all(isinstance(e, OrderEvent) for e in b.events)


# A resumed run's broker (B3-live-runner AC-22, AC-37, D-5)


def test_ac_22_a_resumed_broker_counts_the_trades_stored_before_the_restart() -> None:
    fake, first = make()
    first.place("market", "buy", T0)
    first.sync(T0)
    first.close(at(fake, 1))
    first.sync(at(fake, 1))
    (trade,) = first.trades
    cut = T0 + 2 * MINUTE

    _, near = make(fake)  # resumed within the deal lookback: the trade's deals are read again
    near.resume_from(first.trades, first.events, cut)
    near.sync(at(fake, 3))
    assert near.account.balance == pytest.approx(10_000.0 + trade.usd)

    _, far = make(fake)  # resumed after it: they are not
    far.resume_from(first.trades, first.events, cut)
    assert far.account.balance == 10_000.0  # a replayed step before the trade closed
    far.on_bar(T0 + MINUTE, 1.1, 1.1, 1.1, 1.1, 2)  # the bar the trade closed in
    assert far.account.balance == pytest.approx(10_000.0 + trade.usd)
    far.sync(at(fake, 180))
    assert far.account.balance == pytest.approx(10_000.0 + trade.usd)


def test_a_resumed_position_keeps_the_initial_stops_of_its_stored_entry() -> None:
    fake, first = make()
    first.place("market", "buy", T0, sl=1.09, tp=1.12)
    first.sync(T0)
    first.on_bar(T0, 1.1, 1.1, 1.1, 1.1, 2)
    first.set_stops(at(fake, 1), 1.095, None)
    first.sync(at(fake, 1))
    assert (fake.open_positions[0]["sl"], fake.open_positions[0]["tp"]) == (1.095, 0.0)

    _, resumed = make(fake)
    resumed.resume_from([], first.events, at(fake, 2))
    resumed.sync(at(fake, 3))
    assert resumed.position is not None and resumed.position.sl == 1.095
    resumed.close(at(fake, 4))
    resumed.sync(at(fake, 4))
    (trade,) = resumed.trades
    assert (trade.initial_sl, trade.initial_tp) == (1.09, 1.12)


def test_an_order_changed_into_bad_stops_stays_tracked_while_mt5_refuses_its_cancel() -> None:
    fake, b = make()
    lim = b.place("limit", "buy", T0, price=1.095)
    b.sync(T0)
    [ticket] = [o["ticket"] for o in fake.pending_orders]
    fake.refuse["cancel"] = (10018, "Market closed")
    b.change(lim, at(fake, 1), sl=1.096)
    b.sync(at(fake, 1))
    assert [o["ticket"] for o in fake.pending_orders] == [ticket]
    assert [(o.id, o.price, o.sl) for o in b.pending] == [(lim, 1.095, None)]  # still on MT5

    assert b.close_out(keep_positions=False) == []
    assert fake.pending_orders == []
    assert events(b)[-1] == (lim, "cancelled", "limit", None, "end_of_run")


def test_close_out_cancels_an_order_changed_into_bad_stops_before_its_cancel_was_sent() -> None:
    fake, b = make()
    lim = b.place("limit", "buy", T0, price=1.095)
    b.sync(T0)
    b.change(lim, at(fake, 1), sl=1.096)
    assert b.close_out(keep_positions=False) == []
    assert fake.pending_orders == []


# Every MT5 write changes what the run holds only once MT5 did it, and each read repairs where
# MT5 differs from it (AC-16, AC-17, AC-19, AC-29, AC-32)


def test_ac_19_an_oco_cancel_that_raised_is_sent_again_at_the_next_read() -> None:
    fake, b = make()
    b.place("stop", "buy", T0, price=1.102, oco="range")
    down = b.place("stop", "sell", T0, price=1.098, oco="range")
    b.sync(T0)
    up_ticket = fake.pending_orders[0]["ticket"]
    fake.fail["cancel"] = Mt5Error("MT5 bridge timeout: cancel after 30 s")
    fake.fill(up_ticket)
    b.sync(at(fake, 1))
    assert [o.id for o in b.pending] == [down]  # still pending on MT5

    b.sync(at(fake, 2))
    assert fake.pending_orders == []
    assert b.pending == []
    assert events(b)[-1] == (down, "cancelled", "stop", None, "oco")
    assert b.close_out(keep_positions=False) == []
    assert fake.pending_orders == []


def test_ac_32_an_oco_order_mt5_never_cancels_is_left_named_at_a_stop() -> None:
    fake, b = make()
    b.place("stop", "buy", T0, price=1.102, oco="range")
    b.place("stop", "sell", T0, price=1.098, oco="range")
    b.sync(T0)
    up_ticket, down_ticket = (o["ticket"] for o in fake.pending_orders)
    fake.refuse_all["cancel"] = (10018, "Market closed")
    fake.fill(up_ticket)
    b.sync(at(fake, 1))
    b.sync(at(fake, 2))
    assert [c for c in fake.calls if c[0] == "cancel"] == [("cancel", down_ticket)] * 2

    left = b.close_out(keep_positions=False)
    assert (
        Left("order", down_ticket, "sell", 0.1, 1.098, None, None, "MT5 10018: Market closed")
        in left
    )


def test_ac_17_a_new_leg_whose_stops_raised_gets_the_run_stops_at_a_later_read() -> None:
    fake, b = make()
    b.place("market", "buy", T0, sl=1.09)
    b.place("limit", "buy", T0, price=1.098)
    b.sync(T0)
    fake.fail["stops"] = Mt5Error("MT5 bridge timeout: stops after 30 s")
    fake.fill(fake.pending_orders[0]["ticket"])
    b.sync(at(fake, 1))
    b.sync(at(fake, 2))
    b.sync(at(fake, 3))
    assert [(p["sl"], p["tp"]) for p in fake.open_positions] == [(1.09, 0.0)] * 2
    assert b.position is not None and b.position.sl == 1.09


def test_ac_16_stops_mt5_refuses_on_one_leg_leave_the_legs_and_the_strategy_agreeing() -> None:
    fake, b = make()
    b.place("market", "buy", T0, sl=1.09)
    b.sync(T0)
    b.place("market", "buy", at(fake, 1))
    b.sync(at(fake, 1))
    second = fake.open_positions[1]["ticket"]
    b.on_bar(at(fake, 1), 1.1, 1.1, 1.1, 1.1, 2)
    fake.refuse_ticket[second] = (10016, "Invalid stops")

    b.set_stops(at(fake, 2), 1.095, 1.115)
    b.sync(at(fake, 2))

    assert [(p["sl"], p["tp"]) for p in fake.open_positions] == [(1.09, 0.0)] * 2
    assert b.position is not None and (b.position.sl, b.position.tp) == (1.09, None)
    rejected = [e for e in b.events if e.event == "rejected"]
    assert [(e.type, e.sl, e.tp, e.reason) for e in rejected] == [
        ("position", 1.095, 1.115, "MT5 10016: Invalid stops")
    ]
    b.sync(at(fake, 3))  # agreeing, so nothing more is sent
    assert len([c for c in fake.calls if c[0] == "stops"]) == 3


def test_a_read_puts_back_the_run_stops_mt5_lost_on_a_leg() -> None:
    fake, b = make()
    b.place("market", "buy", T0, sl=1.09, tp=1.12)
    b.sync(T0)
    seen = len(b.events)
    fake.open_positions[0].update(sl=0.0, tp=0.0)
    b.sync(at(fake, 1))
    assert [(p["sl"], p["tp"]) for p in fake.open_positions] == [(1.09, 1.12)]
    assert b.position is not None and (b.position.sl, b.position.tp) == (1.09, 1.12)
    assert len(b.events) == seen
    b.sync(at(fake, 2))
    assert [c[0] for c in fake.writes()] == ["open", "stops"]


def test_a_read_takes_the_price_and_stops_mt5_holds_for_a_pending_order() -> None:
    fake, b = make()
    lim = b.place("limit", "buy", T0, price=1.095, sl=1.09)
    b.sync(T0)
    ticket = fake.pending_orders[0]["ticket"]
    fake.pending_orders[0].update(price=1.094, sl=0.0, tp=1.11)
    b.sync(at(fake, 1))
    assert [(o.id, o.price, o.sl, o.tp) for o in b.pending] == [(lim, 1.094, None, 1.11)]
    assert events(b)[-1] == (lim, "changed", "limit", None, "external")
    fake.refuse["cancel"] = (10018, "Market closed")
    assert b.close_out(keep_positions=False) == [
        Left("order", ticket, "buy", 0.1, 1.094, None, 1.11, "MT5 10018: Market closed")
    ]


def test_ac_40_a_change_dropped_by_the_close_out_leaves_the_price_mt5_holds() -> None:
    fake, b = make()
    lim = b.place("limit", "buy", T0, price=1.095)
    b.sync(T0)
    ticket = fake.pending_orders[0]["ticket"]
    b.change(lim, at(fake, 1), price=1.09)
    fake.refuse["cancel"] = (10018, "Market closed")
    assert b.close_out(keep_positions=False) == [
        Left("order", ticket, "buy", 0.1, 1.095, None, None, "MT5 10018: Market closed")
    ]
    assert b.close_out(keep_positions=False) == []
    assert events(b)[-1] == (lim, "cancelled", "limit", None, "end_of_run")
    assert b.events[-1].price == 1.095
    assert [c[0] for c in fake.writes()] == ["place", "cancel", "cancel"]


def test_ac_21_two_stop_changes_mt5_refuses_leave_the_stops_it_holds() -> None:
    fake, b = make()
    b.place("market", "buy", T0, sl=1.09)
    b.sync(T0)
    b.on_bar(T0, 1.1, 1.1, 1.1, 1.1, 2)
    fake.refuse_all["stops"] = (10016, "Invalid stops")
    b.set_stops(at(fake, 1), 1.092, None)
    b.set_stops(at(fake, 1), 1.093, None)
    b.sync(at(fake, 1))
    assert [p["sl"] for p in fake.open_positions] == [1.09]
    assert b.position is not None and b.position.sl == 1.09
    assert [e.event for e in b.events if e.type == "position"] == ["rejected"] * 2


# A sent order changed, then filled or gone from MT5, is what MT5 held (AC-15, AC-16, spec 6.4)


def test_ac_16_a_sent_order_changed_then_filled_keeps_the_changed_price_and_stops() -> None:
    fake, b = make()
    lim = b.place("limit", "buy", T0, price=1.095, sl=1.09)
    b.sync(T0)
    ticket = fake.pending_orders[0]["ticket"]
    b.change(lim, at(fake, 1), price=1.096, sl=1.085)
    b.sync(at(fake, 1))
    at(fake, 2)
    fake.fill(ticket)
    b.sync(at(fake, 2))
    b.sync(at(fake, 3))

    [p] = fake.open_positions
    assert p["sl"] == 1.085
    assert b.position is not None and b.position.sl == 1.085
    [filled] = [e for e in b.events if e.event == "filled"]
    assert (filled.order_id, filled.price, filled.sl, filled.fill_price) == (
        lim,
        1.096,
        1.085,
        1.096,
    )
    assert [c[0] for c in fake.writes()] == ["place", "modify"]
    fake.close_by_hand(p["ticket"])
    b.sync(at(fake, 4))
    [trade] = b.trades
    assert trade.initial_sl == 1.085


def test_a_pending_order_changed_on_mt5_fills_with_the_stops_mt5_holds() -> None:
    fake, b = make()
    lim = b.place("limit", "buy", T0, price=1.095, sl=1.09)
    b.sync(T0)
    ticket = fake.pending_orders[0]["ticket"]
    fake.pending_orders[0].update(sl=1.085, tp=1.11)
    b.sync(at(fake, 1))
    at(fake, 2)
    fake.fill(ticket)
    b.sync(at(fake, 2))
    b.sync(at(fake, 3))

    assert [(p["sl"], p["tp"]) for p in fake.open_positions] == [(1.085, 1.11)]
    assert b.position is not None and (b.position.sl, b.position.tp) == (1.085, 1.11)
    [filled] = [e for e in b.events if e.event == "filled"]
    assert (filled.order_id, filled.sl, filled.tp) == (lim, 1.085, 1.11)
    assert [c[0] for c in fake.writes()] == ["place"]


def test_an_expiry_changed_on_a_sent_order_decides_whether_it_expired_or_was_cancelled() -> None:
    fake, b = make()
    longer = b.place("limit", "buy", T0, price=1.09, expires=T0 + 10 * MINUTE)
    added = b.place("limit", "buy", T0, price=1.08)
    b.sync(T0)
    b.change(longer, at(fake, 1), expires=T0 + 60 * MINUTE)
    b.change(added, at(fake, 1), expires=T0 + 10 * MINUTE)
    b.sync(at(fake, 1))
    fake.pending_orders.clear()  # `longer` cancelled by hand, `added` expired
    b.sync(at(fake, 20))

    assert b.pending == []
    assert [(e.order_id, e.event, e.time, e.reason) for e in b.events[-2:]] == [
        (longer, "cancelled", T0 + 20 * MINUTE, "external"),
        (added, "expired", T0 + 10 * MINUTE, None),
    ]


# The run's stops are those every leg holds on MT5 (AC-16, AC-17, AC-21)


def test_ac_16_stops_refused_on_an_older_leg_after_an_add_bring_the_legs_back_together() -> None:
    fake, b = make()
    b.place("market", "buy", T0, sl=1.09)
    b.sync(T0)
    first = fake.open_positions[0]["ticket"]
    b.on_bar(T0, 1.1, 1.1, 1.1, 1.1, 2)
    fake.refuse_ticket[first] = (10016, "Invalid stops")
    b.place("market", "buy", at(fake, 1))
    b.set_stops(at(fake, 1), 1.095, None)
    b.sync(at(fake, 1))
    second = fake.open_positions[1]["ticket"]
    b.sync(at(fake, 2))
    b.sync(at(fake, 3))

    assert [p["sl"] for p in fake.open_positions] == [1.09, 1.09]
    assert b.position is not None and b.position.sl == 1.09
    rejected = [e for e in b.events if e.event == "rejected"]
    assert [(e.type, e.sl, e.reason) for e in rejected] == [
        ("position", 1.095, "MT5 10016: Invalid stops")
    ]
    assert [c for c in fake.calls if c[0] == "stops"] == [
        ("stops", first, 1.095, None),
        ("stops", second, 1.09, None),
    ]


def test_ac_17_stops_of_a_filled_order_refused_on_an_older_leg_leave_the_stops_it_holds() -> None:
    fake, b = make()
    b.place("market", "buy", T0, sl=1.09)
    b.place("limit", "buy", T0, price=1.098, sl=1.085)
    b.sync(T0)
    first = fake.open_positions[0]["ticket"]
    fake.refuse_ticket[first] = (10016, "Invalid stops")
    at(fake, 1)
    second = fake.fill(fake.pending_orders[0]["ticket"])["ticket"]
    b.sync(at(fake, 1))
    b.sync(at(fake, 2))
    b.sync(at(fake, 3))

    assert [p["sl"] for p in fake.open_positions] == [1.09, 1.09]
    assert b.position is not None and b.position.sl == 1.09
    rejected = [e for e in b.events if e.event == "rejected"]
    assert [(e.type, e.sl, e.reason) for e in rejected] == [
        ("position", 1.085, "MT5 10016: Invalid stops")
    ]
    assert [c for c in fake.calls if c[0] == "stops"] == [
        ("stops", first, 1.085, None),
        ("stops", second, 1.09, None),
    ]


# AC-18, AC-21: a strategy close MT5 does not make in full


def test_a_close_that_raises_on_its_first_leg_is_rejected_as_not_sent_and_keeps_the_position() -> (
    None
):
    fake, b = make()
    b.place("market", "buy", T0)
    b.sync(T0)
    fake.fail["close"] = Mt5Error("MT5 bridge timeout: close after 30 s")
    cid = b.close(at(fake, 1))
    with pytest.raises(Mt5Error):
        b.sync(at(fake, 1))
    b.sync(at(fake, 2))

    mine = [(e.event, e.reason) for e in b.events if e.order_id == cid]
    assert mine == [
        ("placed", None),
        ("rejected", "not sent: MT5 bridge timeout: close after 30 s"),
    ]
    assert b.position is not None and b.position.volume == 0.1
    assert len(fake.open_positions) == 1
    assert b.trades == [] and b.pending == []


@pytest.mark.parametrize("how", ["raises", "refused"])
def test_ac_18_a_close_that_fails_after_some_legs_fills_what_mt5_closed_and_rejects_the_rest(
    how: str,
) -> None:
    fake, b = make()
    b.place("market", "buy", T0, volume=0.1)
    b.sync(T0)
    b.place("market", "buy", at(fake, 1), volume=0.2)
    b.sync(at(fake, 1))
    first, second = (p["ticket"] for p in fake.open_positions)
    cid = b.close(at(fake, 2))
    if how == "raises":
        fake.fail_ticket[second] = Mt5Error("MT5 bridge timeout: close after 30 s")
        reason = "not sent: MT5 bridge timeout: close after 30 s"
        with pytest.raises(Mt5Error):
            b.sync(at(fake, 2))
    else:
        fake.refuse_ticket[second] = (10018, "Market closed")
        reason = "MT5 10018: Market closed"
        b.sync(at(fake, 2))
    b.sync(at(fake, 3))

    assert [c for c in fake.writes() if c[0] == "close"] == [
        ("close", first, None),
        ("close", second, None),
    ]
    mine = [(e.event, e.volume, e.fill_price, e.reason) for e in b.events if e.order_id == cid]
    assert mine == [
        ("placed", 0.3, None, None),
        ("rejected", 0.2, None, reason),
        ("filled", 0.1, 1.1, None),
    ]
    assert [p["ticket"] for p in fake.open_positions] == [second]
    assert b.position is not None and b.position.volume == 0.2
    assert b.trades == [] and b.pending == []


@pytest.mark.parametrize("touch", ["cancel", "change"])
def test_a_cancel_or_change_dropped_after_its_order_filled_in_the_sync_records_nothing(
    touch: str,
) -> None:
    """The order fills at the read after the step's market order, before the place that raises:
    its cancel or change, never sent, leaves no event, as the order is no longer pending."""
    fake, b = make()
    lim = b.place("limit", "buy", T0, price=1.095)
    b.sync(T0)
    fake.fill(fake.pending_orders[0]["ticket"])
    fake.fail["place"] = Mt5Error("MT5 bridge unavailable at mt5:18812")
    t = at(fake, 1)
    b.place("market", "buy", t)
    other = b.place("limit", "buy", t, price=1.09)
    if touch == "cancel":
        b.cancel(lim, t)
    else:
        b.change(lim, t, price=1.094)
    with pytest.raises(Mt5Error):
        b.sync(t)
    b.sync(at(fake, 2))

    assert [e.event for e in b.events if e.order_id == lim] == ["placed", "filled"]
    assert [(e.event, e.reason) for e in b.events if e.order_id == other] == [
        ("placed", None),
        ("rejected", "not sent: MT5 bridge unavailable at mt5:18812"),
    ]
    assert b.pending == [] and b.position is not None and b.position.volume == 0.2


@pytest.mark.parametrize("then", ["change", "cancel"])
def test_ac_21_a_refused_change_then_a_refused_change_or_cancel_leave_what_mt5_holds(
    then: str,
) -> None:
    """Each refusal puts back the order MT5 holds, not the one the step queued before it."""
    fake, b = make()
    lim = b.place("limit", "buy", T0, price=1.095, sl=1.09)
    b.sync(T0)
    fake.refuse_all["modify"] = (10015, "Invalid price")
    fake.refuse["cancel"] = (10018, "Market closed")
    t = at(fake, 1)
    b.change(lim, t, price=1.094, sl=1.085)
    if then == "change":
        b.change(lim, t, price=1.093)
    else:
        b.cancel(lim, t)
    b.sync(t)

    [held] = fake.pending_orders
    assert (held["price"], held["sl"]) == (1.095, 1.09)
    assert [(o.id, o.price, o.sl) for o in b.pending] == [(lim, 1.095, 1.09)]
    refused = ["rejected"] * (2 if then == "change" else 1)  # a cancel drops the change
    assert [e.event for e in b.events if e.order_id == lim] == ["placed", *refused]
    del fake.refuse_all["modify"]
    b.change(lim, at(fake, 2), tp=1.11)  # a change keeps what MT5 holds
    b.sync(at(fake, 2))
    assert (held["price"], held["sl"], held["tp"]) == (1.095, 1.09, 1.11)


# B3-live-events AC-1–AC-4: requoted market orders and closes are sent again (D-4)

REQUOTE = (10004, "Requote")
CHANGED = (10020, "Prices changed")
OFF = (10021, "Off quotes")


class SlowClock(Clock):
    """Each pause and try takes 4 s."""

    def sleep(self, seconds: float) -> None:
        super().sleep(4 * seconds)


def requotes(b: LiveBroker) -> list[tuple]:
    return [(r.time, r.order_id, r.retcode, r.comment, r.attempt) for r in b.requotes]


def test_events_ac_1_requote_is_sent_again() -> None:
    clock = Clock(T0)
    fake, b = make(clock=clock)
    fake.refuse_seq["open"] = [REQUOTE, CHANGED, OFF]
    oid = b.place("market", "buy", T0, sl=1.09)
    b.sync(T0)

    opens = [c for c in fake.calls if c[0] == "open"]
    assert opens == [("open", "EURUSD", "buy", 0.1, 7, RUN_ID, 1.09, None)] * 4
    assert clock.t == T0 + timedelta(seconds=3)  # a 1 s pause before each try again
    second = timedelta(seconds=1)
    assert requotes(b) == [
        (T0, oid, 10004, "Requote", 1),
        (T0 + second, oid, 10020, "Prices changed", 2),
        (T0 + 2 * second, oid, 10021, "Off quotes", 3),
    ]
    assert b.position is not None and b.position.volume == 0.1


def test_events_ac_1_a_close_and_a_stop_close_out_are_sent_again() -> None:
    clock = Clock(T0)
    fake, b = make(clock=clock)
    b.place("market", "buy", T0, volume=0.2)
    b.sync(T0)
    fake.refuse_seq["close"] = [REQUOTE]
    cid = b.close(at(fake, 1), volume=0.1)
    b.sync(at(fake, 1))
    assert [c[0] for c in fake.writes()] == ["open", "close", "close"]
    assert events(b)[-1] == (cid, "filled", "close", 1.1, None)
    assert b.position is not None and b.position.volume == 0.1

    fake.refuse_seq["close"] = [OFF, OFF]
    assert b.close_out(keep_positions=False) == []
    assert [c[0] for c in fake.writes()][3:] == ["close"] * 3
    assert fake.open_positions == []
    assert [r.order_id for r in b.requotes] == [cid, None, None]  # a stop's close has no order


def test_events_ac_1_a_stray_close_is_sent_again() -> None:
    fake, b = make()
    b.place("market", "buy", T0)
    b.place("limit", "sell", T0, price=1.1005)
    b.sync(T0)
    fake.refuse_seq["close"] = [REQUOTE]
    stray = fake.fill(fake.pending_orders[0]["ticket"])["ticket"]
    b.sync(at(fake, 1))
    assert [c for c in fake.calls if c[0] == "close"] == [("close", stray, None)] * 2
    assert b.open_strays == []


def test_events_ac_1_tries_stop_after_three_more_or_after_ten_seconds() -> None:
    clock = Clock(T0)
    fake, b = make(clock=clock)
    fake.refuse_seq["open"] = [REQUOTE] * 5
    b.place("market", "buy", T0)
    b.sync(T0)
    assert fake.ops().count("open") == 4  # the first and 3 more
    assert [r.attempt for r in b.requotes] == [1, 2, 3, 4]

    fake, b = make(clock=SlowClock(T0))
    fake.refuse_seq["open"] = [REQUOTE] * 5
    b.place("market", "buy", T0)
    b.sync(T0)
    assert fake.ops().count("open") == 3  # at 0, 4 and 8 s; 12 s is past the window


def test_events_ac_1_pending_orders_changes_cancels_and_stops_are_not_sent_again() -> None:
    clock = Clock(T0)
    fake, b = make(clock=clock)
    lim = b.place("limit", "buy", T0, price=1.095)
    b.place("market", "buy", T0)
    b.sync(T0)
    for op in ("place", "modify", "cancel", "stops"):
        fake.refuse_seq[op] = [REQUOTE]
    b.place("stop", "buy", at(fake, 1), price=1.105)
    b.change(lim, at(fake, 1), price=1.094)
    b.on_bar(T0, 1.1, 1.1, 1.1, 1.1, 2)
    b.set_stops(at(fake, 1), 1.09, None)
    b.sync(at(fake, 1))
    b.cancel(lim, at(fake, 2))
    b.sync(at(fake, 2))

    assert [fake.ops().count(op) for op in ("place", "modify", "cancel", "stops")] == [2, 1, 1, 1]
    assert clock.t == T0  # no pause
    assert [r.retcode for r in b.requotes] == [10004] * 4  # each requote is kept
    assert [e.reason for e in b.events if e.event == "rejected"] == ["MT5 10004: Requote"] * 4


def test_events_ac_2_a_retried_order_is_filled_once_with_no_rejected_row() -> None:
    fake, b = make()
    fake.refuse_seq["open"] = [REQUOTE, REQUOTE]
    oid = b.place("market", "buy", T0)
    b.sync(T0)
    b.sync(at(fake, 1))
    assert events(b) == [
        (oid, "placed", "market", None, None),
        (oid, "filled", "market", 1.1002, None),
    ]
    assert len(fake.open_positions) == 1


def test_events_ac_3_the_last_try_refused_rejects_the_order() -> None:
    fake, b = make()
    fake.refuse_seq["open"] = [REQUOTE, REQUOTE, REQUOTE, OFF]
    oid = b.place("market", "buy", T0)
    b.sync(T0)
    assert events(b)[-1] == (oid, "rejected", "market", None, "MT5 10021: Off quotes")
    assert b.position is None and b.pending == [] and fake.open_positions == []

    again = b.place("market", "buy", at(fake, 1))  # the strategy sees it refused and goes on
    b.sync(at(fake, 1))
    assert events(b)[-1] == (again, "filled", "market", 1.1002, None)


def test_events_ac_3_another_return_code_is_not_sent_again() -> None:
    clock = Clock(T0)
    fake, b = make(clock=clock)
    fake.refuse_seq["open"] = [(10019, "No money")]
    oid = b.place("market", "buy", T0)
    b.sync(T0)
    assert fake.ops().count("open") == 1 and clock.t == T0
    assert events(b)[-1] == (oid, "rejected", "market", None, "MT5 10019: No money")
    assert b.requotes == []


def test_events_ac_4_a_lost_answer_is_not_sent_again() -> None:
    clock = Clock(T0)
    fake, b = make(clock=clock)
    fake.refuse_seq["open"] = [REQUOTE]
    fake.fail["open"] = Mt5Error("MT5 bridge timeout: open after 30 s")
    oid = b.place("market", "buy", T0)
    with pytest.raises(Mt5Error):
        b.sync(T0)
    assert fake.ops().count("open") == 1 and clock.t == T0
    assert events(b)[-1] == (
        oid, "rejected", "market", None, "not sent: MT5 bridge timeout: open after 30 s"
    )  # fmt: skip
    b.sync(at(fake, 1))
    assert fake.ops().count("open") == 1


def test_events_ac_4_a_retry_whose_answer_is_lost_is_not_sent_again() -> None:
    fake, b = make()
    fake.refuse_seq["close"] = [REQUOTE]
    b.place("market", "buy", T0)
    b.sync(T0)
    made = fake.close
    tries: list[int] = []

    def lost(ticket: int, volume: float | None = None) -> dict:
        tries.append(ticket)
        answer = made(ticket, volume)
        if len(tries) == 2:  # MT5 closed it, but the answer never came
            raise Mt5Error("MT5 bridge timeout: close after 30 s")
        return answer

    fake.close = lost  # type: ignore[method-assign]
    (left,) = b.close_out(keep_positions=False)
    assert len(tries) == 2 and left.error == "MT5 bridge timeout: close after 30 s"
    fake.close = made  # type: ignore[method-assign]
    b.sync(at(fake, 1))
    assert b.close_out(keep_positions=False) == []
    assert [t.exit_reason for t in b.trades] == ["end_of_run"]


# B1-independent-positions AC-5, AC-6, D-3: a position's ID and tag in netting


def test_ip_ac5_ip_ac6_the_position_has_the_id_and_tag_of_the_entry_that_opened_it() -> None:
    fake, b = make(FakeOrderTerminal(position_offset=500))
    b.place("limit", "buy", T0, price=1.0, tag="far")
    first = b.place("market", "buy", T0, tag="a")
    b.sync(T0)
    second = b.place("market", "buy", T0 + MINUTE, tag="b")
    b.sync(at(fake, 1))
    assert b.positions == [b.position] and b.position is not None
    assert (b.position.id, b.position.tag, b.position.volume) == (first, "a", 0.2)
    assert second != first and b.account_mode == "netting"
    filled = [e for e in b.events if e.event == "filled"]
    assert [(e.order_id, e.tag, e.position_id) for e in filled] == [
        (first, "a", None),
        (second, "b", None),
    ]
    b.close(at(fake, 2))
    b.sync(at(fake, 2))
    assert [(t.tag, t.position_id) for t in b.trades] == [("a", None)]


def test_ip_ac7_a_bad_tag_raises_and_sends_nothing() -> None:
    fake, b = make()
    with pytest.raises(ValueError, match="tag"):
        b.place("market", "buy", T0, tag="x" * 41)
    assert fake.calls == [] and b.events == [] and b.pending == []
