"""The simulated broker in `hedging` mode, hand-calculated (B1-independent-positions AC-11–AC-22;
edge cases 6.1–6.3, 6.5–6.7).

Instrument: 5 digits (point 0.00001), contract size 100,000; spread 10 points, so the ask is the
bid + 0.00010. `m(i)` is the open time of M1 bar i; a bar is given as bid (open, high, low, close).
"""

from datetime import UTC, datetime, timedelta

import pytest

from backtester.domain.execution.broker import Broker, PositionInfo, Trade
from backtester.domain.execution.costs import AccountInfo, AccountSettings, CostSettings, Terms
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.instrument import Instrument

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
T0 = datetime(2025, 1, 6, tzinfo=UTC)  # a Monday
FLAT = (1.10000, 1.10010, 1.09990, 1.10000)  # ask 1.10010 / 1.10020 / 1.10000 / 1.10010
HEDGING = AccountSettings(mode="hedging")
UTC_RULE = ServerTimeRule(zone="UTC")
FOREX = Terms(0, 0.0, 0.0, 3, 0, 100_000.0, False)  # margin: lots × 100,000 ÷ leverage
TERMS = Terms(1, -7.5, 2.1, 3, 0, 100_000.0, False)  # swap long −7.5, short +2.1 points
LAST = Bar(T0 + timedelta(minutes=4), 1.10000, 1.10100, 1.09900, 1.10050, 1, 0)
END = T0 + timedelta(days=1)


def m(i: int) -> datetime:
    return T0 + timedelta(minutes=i)


def broker(volume: float = 1.0) -> Broker:
    return Broker(EURUSD, volume, CostSettings(10), account=HEDGING)


def bar(b: Broker, i: int, prices: tuple[float, float, float, float]) -> None:
    b.on_bar(m(i), *prices)


def long_and_short(b: Broker) -> None:
    """Position 1: a long at the ask open 1.10010 with stops; position 2: a short at the bid open
    1.10000 without, both filled on bar 0."""
    b.place("market", "buy", m(0), sl=1.09000, tp=1.11000, tag="z1")
    b.place("market", "sell", m(0), tag="z2")
    bar(b, 0, FLAT)


# AC-11, AC-12, 6.5


def test_ip_ac11_ip_ac12_each_entry_opens_its_own_position_long_and_short_together() -> None:
    b = broker()
    long_and_short(b)
    assert b.positions == [
        PositionInfo("long", 1.0, 1.10010, m(0), 1.09000, 1.11000, 1, "z1"),
        PositionInfo("short", 1.0, 1.10000, m(0), None, None, 2, "z2"),
    ]
    assert not [e for e in b.events if e.event == "rejected"]
    b.place("market", "buy", m(1), volume=0.5, sl=1.09500)
    bar(b, 1, FLAT)
    assert b.positions[0] == PositionInfo("long", 1.0, 1.10010, m(0), 1.09000, 1.11000, 1, "z1")
    # a second long keeps its own stops: no take profit, never position 1's
    assert b.positions[2] == PositionInfo("long", 0.5, 1.10010, m(1), 1.09500, None, 3, None)
    filled = [(e.order_id, e.position_id, e.tag) for e in b.events if e.event == "filled"]
    assert filled == [(1, 1, "z1"), (2, 2, "z2"), (3, 3, None)]
    assert [e.position_id for e in b.events if e.event == "placed"] == [None, None, None]
    assert b.position is None  # the netting view; hedging has `positions`


def test_ip_ac12_a_pending_entry_against_open_positions_fills() -> None:
    b = broker()
    long_and_short(b)
    b.place("limit", "sell", m(1), price=1.10050)
    bar(b, 1, (1.10000, 1.10060, 1.10000, 1.10000))  # bid high reaches 1.10050
    assert [(p.id, p.side, p.avg_price) for p in b.positions] == [
        (1, "long", 1.10010),
        (2, "short", 1.10000),
        (3, "short", 1.10050),
    ]


# AC-13, 6.7


def test_ip_ac13_close_names_one_position_and_changes_no_other() -> None:
    b = broker()
    long_and_short(b)
    part = b.close(m(1), 0.4, position=1)
    whole = b.close(m(1), position=2)
    placed = [e for e in b.events if e.event == "placed"][-2:]
    assert [(e.order_id, e.side, e.volume, e.position_id) for e in placed] == [
        (part, "sell", 0.4, 1),
        (whole, "buy", 1.0, 2),
    ]
    bar(b, 1, (1.10020, 1.10030, 1.10010, 1.10020))  # bid open 1.10020, ask open 1.10030
    fills = [e for e in b.events if e.event == "filled"][-2:]
    assert [(e.order_id, e.fill_price, e.volume, e.position_id) for e in fills] == [
        (part, 1.10020, 0.4, 1),
        (whole, 1.10030, 1.0, 2),
    ]
    # position 1 keeps the rest at its entry price and its stops
    assert b.positions == [PositionInfo("long", 0.6, 1.10010, m(0), 1.09000, 1.11000, 1, "z1")]
    # (1.10030 − 1.10000) × −1 = −30 points, −30 USD on 1 lot
    assert b.trades == [
        Trade(-1, m(0), 1.10000, m(1), 1.10030, 1.0, -30.0, -30.0, "signal",
              position_id=2, tag="z2")
    ]  # fmt: skip


# AC-14, 6.3


def test_ip_ac14_a_close_of_a_position_its_stop_loss_closed_first_is_rejected() -> None:
    b = broker()
    b.place("market", "buy", m(0), sl=1.09900)
    bar(b, 0, FLAT)
    close = b.close(m(1), position=1)
    bar(b, 1, (1.09800, 1.09850, 1.09750, 1.09800))  # the open passes the stop loss
    assert [(e.order_id, e.event, e.reason, e.position_id) for e in b.events[-2:]] == [
        (None, "filled", "stop_loss", 1),
        (close, "rejected", "no_position", 1),
    ]
    assert b.trades[0].exit_price == 1.09800 and b.positions == []


def test_ip_ac14_a_close_above_the_position_volume_is_rejected() -> None:
    b = broker()
    long_and_short(b)
    close = b.close(m(1), 2.0, position=1)
    bar(b, 1, FLAT)
    assert (b.events[-1].order_id, b.events[-1].reason) == (close, "volume_exceeds_position")
    assert [p.volume for p in b.positions] == [1.0, 1.0]


@pytest.mark.parametrize("position", [None, 3, True, "1"])
def test_ip_ac14_close_and_set_stops_need_an_open_position_by_id(position: object) -> None:
    b = broker()
    long_and_short(b)
    with pytest.raises(ValueError, match="position"):
        b.close(m(1), position=position)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="position"):
        b.set_stops(m(1), 1.09000, None, position=position)  # type: ignore[arg-type]
    assert [e.event for e in b.events].count("placed") == 2  # nothing recorded


# AC-15


def test_ip_ac15_set_stops_changes_the_named_position_only() -> None:
    b = broker()
    long_and_short(b)  # last close: bid 1.10000, ask 1.10010
    b.set_stops(m(1), 1.11000, 1.09000, position=2)
    e = b.events[-1]
    assert (e.order_id, e.event, e.type, e.side, e.volume, e.sl, e.tp, e.position_id, e.tag) == (
        None,
        "changed",
        "position",
        "buy",
        1.0,
        1.11000,
        1.09000,
        2,
        "z2",
    )
    assert [(p.sl, p.tp) for p in b.positions] == [(1.09000, 1.11000), (1.11000, 1.09000)]
    b.set_stops(m(1), 1.10050, None, position=1)  # a long's stop above the bid close
    assert (b.events[-1].event, b.events[-1].reason, b.events[-1].position_id) == (
        "rejected",
        "invalid_stops",
        1,
    )
    assert [(p.sl, p.tp) for p in b.positions] == [(1.09000, 1.11000), (1.11000, 1.09000)]


# AC-16


def test_ip_ac16_a_stop_loss_closes_its_own_position_only() -> None:
    b = broker()
    b.place("market", "buy", m(0), sl=1.09950)
    b.place("market", "buy", m(0), sl=1.09800)
    bar(b, 0, FLAT)  # both long at 1.10010
    bar(b, 1, (1.10000, 1.10000, 1.09900, 1.09950))  # the bid low reaches 1.09950 only
    # (1.09950 − 1.10010) = −60 points
    assert b.trades == [
        Trade(1, m(0), 1.10010, m(1), 1.09950, 1.0, -60.0, -60.0, "stop_loss", 1.09950,
              position_id=1)
    ]  # fmt: skip
    e = b.events[-1]
    assert (e.type, e.side, e.volume, e.fill_price, e.position_id) == (
        "position",
        "sell",
        1.0,
        1.09950,
        1,
    )
    assert [(p.id, p.sl) for p in b.positions] == [(2, 1.09800)]


# AC-17, AC-18, 6.1, 6.2


def test_ip_ac17_ip_ac18_stop_losses_in_one_bar_close_in_id_order_unflagged() -> None:
    b = broker()
    b.place("limit", "buy", m(0), price=1.09900, sl=1.09700)  # ID 1, fills on bar 1
    b.place("market", "buy", m(0), sl=1.09800)  # ID 2, fills on bar 0
    bar(b, 0, FLAT)
    bar(b, 1, (1.09900, 1.09900, 1.09850, 1.09850))  # ask low 1.09860 reaches the limit
    assert [p.id for p in b.positions] == [2, 1]  # oldest first
    bar(b, 2, (1.09850, 1.09850, 1.09600, 1.09650))  # both stop losses, inside the bar
    # ID order, not age order: (1.09700 − 1.09900) = −200 and (1.09800 − 1.10010) = −210
    assert [(t.position_id, t.exit_price, t.usd, t.ambiguous) for t in b.trades] == [
        (1, 1.09700, -200.0, False),
        (2, 1.09800, -210.0, False),
    ]


def test_ip_ac17_at_the_open_every_stop_loss_closes_before_any_take_profit() -> None:
    b = broker()
    b.place("market", "buy", m(0), tp=1.10200)  # ID 1, long at the ask 1.10010
    b.place("market", "sell", m(0), sl=1.10200)  # ID 2, short at the bid 1.10000
    bar(b, 0, FLAT)
    # a gap open: bid 1.10300 passes ID 1's take profit, ask 1.10310 ID 2's stop loss; each
    # closes at the worse of its level and the open
    bar(b, 1, (1.10300, 1.10300, 1.10300, 1.10300))
    assert [(t.position_id, t.exit_reason, t.exit_price) for t in b.trades] == [
        (2, "stop_loss", 1.10310),
        (1, "take_profit", 1.10300),
    ]
    assert [(e.position_id, e.reason) for e in b.events if e.order_id is None] == [
        (2, "stop_loss"),
        (1, "take_profit"),
    ]


def test_ip_ac17_a_new_limit_fills_before_an_older_take_profit_in_one_bar() -> None:
    b = broker()
    b.place("market", "buy", m(0), tp=1.10100)  # ID 1 at 1.10010
    limit = b.place("limit", "sell", m(0), price=1.10080)  # not reached on bar 0
    bar(b, 0, FLAT)
    bar(b, 1, (1.10000, 1.10150, 1.10000, 1.10100))
    assert [(e.order_id, e.event, e.reason, e.fill_price) for e in b.events[-2:]] == [
        (limit, "filled", None, 1.10080),
        (None, "filled", "take_profit", 1.10100),
    ]
    assert b.trades[0].ambiguous is False
    assert [(p.id, p.side) for p in b.positions] == [(2, "short")]


def test_ip_ac17_ip_ac18_a_position_opened_inside_takes_its_stop_loss_not_its_take_profit() -> None:
    b = broker()
    b.place("market", "buy", m(0))  # ID 1, no stops
    b.place("limit", "buy", m(0), price=1.09950, sl=1.09900, tp=1.10050)  # ID 2
    b.place("limit", "buy", m(0), price=1.09950, tp=1.10050)  # ID 3
    bar(b, 0, FLAT)
    # ask low 1.09860 fills both limits at 1.09950; the bid low 1.09850 reaches ID 2's stop
    # loss, the bid high 1.10100 both take profits
    bar(b, 1, (1.10000, 1.10100, 1.09850, 1.10000))
    assert [(t.position_id, t.exit_reason, t.exit_price, t.ambiguous) for t in b.trades] == [
        (2, "stop_loss", 1.09900, True)
    ]
    assert [p.id for p in b.positions] == [1, 3]  # ID 3 keeps its take profit for later bars
    b.finish(m(5), LAST, END)
    assert [(t.position_id, t.ambiguous) for t in b.trades] == [(2, True), (1, False), (3, True)]


# AC-18, AC-19


def test_ip_ac18_ip_ac19_a_stop_loss_and_another_entry_in_one_bar_flag_neither() -> None:
    b = broker()
    b.place("market", "buy", m(0), sl=1.09950)  # ID 1 at 1.10010
    b.place("limit", "buy", m(0), price=1.09900)  # ID 2, no stops
    bar(b, 0, FLAT)
    bar(b, 1, (1.10000, 1.10000, 1.09800, 1.09900))  # ID 1's stop loss, then ID 2 fills
    b.finish(m(5), LAST, END)
    assert [(t.position_id, t.exit_reason, t.ambiguous) for t in b.trades] == [
        (1, "stop_loss", False),
        (2, "end_of_run", False),
    ]


def test_ip_ac18_ip_ac19_only_the_position_whose_own_levels_meet_is_flagged() -> None:
    b = broker()
    b.place("market", "buy", m(0), sl=1.09900, tp=1.10100)  # ID 1
    b.place("market", "buy", m(0), sl=1.09000, tp=1.12000)  # ID 2
    bar(b, 0, FLAT)
    bar(b, 1, (1.10000, 1.10200, 1.09800, 1.10000))  # ID 1's stop loss and take profit
    b.finish(m(5), LAST, END)
    assert [(t.position_id, t.exit_reason, t.exit_price, t.ambiguous) for t in b.trades] == [
        (1, "stop_loss", 1.09900, True),
        (2, "end_of_run", 1.10050, False),
    ]


def test_ip_ac18_ip_ac19_an_oco_group_reached_flags_its_own_position_only() -> None:
    b = broker()
    b.place("market", "buy", m(0))  # ID 1
    b.place("limit", "buy", m(0), price=1.09900, oco="g")  # ID 2
    b.place("limit", "sell", m(0), price=1.10100, oco="g")  # ID 3, nearer the open: fills
    bar(b, 0, FLAT)
    bar(b, 1, (1.10000, 1.10200, 1.09800, 1.10000))  # reaches both members
    assert [(e.order_id, e.event, e.reason) for e in b.events[-2:]] == [
        (3, "filled", None),
        (2, "cancelled", "oco"),
    ]
    b.finish(m(5), LAST, END)
    assert [(t.position_id, t.ambiguous) for t in b.trades] == [(1, False), (3, True)]


# AC-20


def test_ip_ac20_finish_closes_every_position_oldest_first() -> None:
    b = broker()
    b.place("limit", "sell", m(0), price=1.10050, tag="late")  # ID 1, fills on bar 1
    b.place("market", "buy", m(0), tag="early")  # ID 2 at 1.10010 on bar 0
    bar(b, 0, FLAT)
    bar(b, 1, (1.10000, 1.10060, 1.10000, 1.10000))
    b.finish(m(5), LAST, END)
    # the long at the bid close 1.10050: +40; the short at the ask close 1.10060: −10
    assert b.trades == [
        Trade(1, m(0), 1.10010, m(4), 1.10050, 1.0, 40.0, 40.0, "end_of_run",
              position_id=2, tag="early"),
        Trade(-1, m(1), 1.10050, m(4), 1.10060, 1.0, -10.0, -10.0, "end_of_run",
              position_id=1, tag="late"),
    ]  # fmt: skip
    ends = [(e.side, e.fill_price, e.position_id, e.tag) for e in b.events[-2:]]
    assert ends == [("sell", 1.10050, 2, "early"), ("buy", 1.10060, 1, "late")]
    assert b.positions == []


# AC-21, 6.6


def margined(balance: float) -> Broker:
    return Broker(
        EURUSD,
        1.0,
        CostSettings(10),
        terms_at=lambda t: FOREX,
        rule=UTC_RULE,
        account=AccountSettings(balance, 100, "hedging"),
    )


def test_ip_ac21_equity_and_margin_count_every_position_in_full() -> None:
    b = margined(10_000.0)
    b.place("market", "buy", m(0))  # 1 lot at 1.10010: margin 1,000
    b.place("market", "sell", m(0), volume=0.5)  # 0.5 lot at 1.10000: margin 500
    bar(b, 0, FLAT)
    # the long at the bid close 1.10000: −10; the short at the ask close 1.10010: −5
    acc = b.account
    assert acc.balance == 10_000.0
    assert acc.equity == pytest.approx(9_985.0)
    assert acc.margin == pytest.approx(1_500.0)
    assert acc.free_margin == pytest.approx(8_485.0)


def test_ip_ac21_an_opposite_entry_beyond_the_free_margin_is_rejected() -> None:
    b = margined(1_500.0)
    b.place("market", "buy", m(0))  # needs 1,000 of 1,500
    b.place("market", "sell", m(0))  # needs 1,000 of the 500 left
    bar(b, 0, FLAT)
    assert [e.reason for e in b.events if e.event == "rejected"] == ["insufficient_margin"]
    assert len(b.positions) == 1
    assert b.account == AccountInfo(1_500.0, pytest.approx(1_490.0), 1_000.0, pytest.approx(490.0))


# AC-22, 6.6


def test_ip_ac22_each_position_pays_its_own_swap_on_its_own_volume() -> None:
    b = Broker(
        EURUSD, 1.0, CostSettings(0), terms_at=lambda t: TERMS, rule=UTC_RULE, account=HEDGING
    )
    tuesday, wednesday = datetime(2025, 1, 7, 12, tzinfo=UTC), datetime(2025, 1, 8, 1, tzinfo=UTC)
    b.place("market", "buy", tuesday)
    b.place("market", "sell", tuesday, volume=0.5)
    b.on_bar(tuesday, *FLAT)
    b.close(tuesday + timedelta(hours=11), position=1)
    b.close(tuesday + timedelta(hours=11), position=2)
    b.on_bar(wednesday, *FLAT)  # Tuesday (2) ends: −7.5 × 1 lot and +2.1 × 0.5 lot
    assert [(t.position_id, t.swap, t.usd) for t in b.trades] == [(1, -7.5, -7.5), (2, 1.05, 1.05)]
