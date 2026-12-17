"""The simulated broker on M1 bid bars, hand-calculated (B1-execution AC-3, AC-6, AC-10–AC-31,
AC-33–AC-35, AC-40, AC-61; edge cases 6.1–6.8, 6.10).

Instrument: 5 digits (point 0.00001), contract size 100,000; spread 10 points, so the ask is the
bid + 0.00010. `m(i)` is the open time of M1 bar i; a bar is given as bid (open, high, low, close).
"""

import math
from datetime import UTC, datetime, timedelta

import pytest

from backtester.domain.execution.broker import Broker, OrderEvent, PositionInfo, Trade
from backtester.domain.execution.costs import CostSettings
from backtester.domain.market.broker import Bar
from backtester.domain.market.instrument import Instrument

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
T0 = datetime(2025, 1, 6, tzinfo=UTC)
FLAT = (1.10000, 1.10010, 1.09990, 1.10000)  # ask 1.10010 / 1.10020 / 1.10000 / 1.10010


def m(i: int) -> datetime:
    return T0 + timedelta(minutes=i)


def broker(volume: float = 1.0) -> Broker:
    return Broker(EURUSD, volume, CostSettings(10))


def bar(b: Broker, i: int, prices: tuple[float, float, float, float]) -> None:
    b.on_bar(m(i), *prices)


def long_at_1_10010(b: Broker, **stops: float) -> None:
    """A market buy at m(0), filled at the ask open 1.10000 + 0.00010."""
    b.place("market", "buy", m(0), **stops)
    bar(b, 0, FLAT)


def short_at_1_10000(b: Broker, **stops: float) -> None:
    """A market sell at m(0), filled at the bid open 1.10000."""
    b.place("market", "sell", m(0), **stops)
    bar(b, 0, FLAT)


def kinds(b: Broker) -> list[tuple[int | None, str, str | None]]:
    return [(e.order_id, e.event, e.reason) for e in b.events]


# AC-6, AC-3


def test_order_ids_count_from_1_in_placement_order() -> None:
    b = broker()
    ids = [
        b.place("market", "buy", m(0)),
        b.place("limit", "buy", m(0), price=1.09000),
        b.close(m(0)),
        b.place("stop", "sell", m(1), price=1.09000),
    ]
    assert ids == [1, 2, 3, 4]


def test_an_order_without_volume_takes_the_run_volume() -> None:
    b = broker(0.3)
    long_at_1_10010(b)
    assert b.position is not None and b.position.volume == 0.3


def test_an_order_with_volume_keeps_it() -> None:
    b = broker(0.3)
    b.place("market", "buy", m(0), volume=0.7)
    bar(b, 0, FLAT)
    assert b.position is not None and b.position.volume == 0.7


# AC-10, AC-8 on the broker, 6.1


def test_market_buy_fills_at_the_ask_open() -> None:
    b = broker()
    long_at_1_10010(b)
    assert b.position == PositionInfo("long", 1.0, 1.10010, m(0), None, None, 1)


def test_market_sell_fills_at_the_bid_open() -> None:
    b = broker()
    short_at_1_10000(b)
    assert b.position == PositionInfo("short", 1.0, 1.10000, m(0), None, None, 1)


def test_an_order_waits_for_a_bar_opening_at_or_after_its_time() -> None:
    b = broker()
    b.place("market", "buy", m(1))
    bar(b, 0, FLAT)
    assert b.position is None
    bar(b, 1, (1.10100, 1.10110, 1.10090, 1.10100))
    assert b.position == PositionInfo(
        "long", 1.0, 1.10110, m(1), None, None, 1
    )  # 1.10100 + 0.00010


def test_an_order_of_fridays_last_step_fills_at_mondays_first_bar() -> None:
    friday = datetime(2025, 1, 10, 21, 59, tzinfo=UTC)
    monday = datetime(2025, 1, 13, 0, 0, tzinfo=UTC)
    b = broker()
    b.place("market", "sell", friday)
    b.on_bar(monday, 1.10300, 1.10310, 1.10290, 1.10300)
    assert b.position == PositionInfo("short", 1.0, 1.10300, monday, None, None, 1)


# AC-11, AC-12, 6.2: (kind, side, price, bid bar, fill price or None)
PENDING = [
    # ask low 1.09900 + 0.00010 = 1.09910 ≤ 1.09950 → inside, at the limit
    ("limit", "buy", 1.09950, (1.10000, 1.10020, 1.09900, 1.09950), 1.09950),
    # ask low 1.09910 > 1.09900 → no fill
    ("limit", "buy", 1.09900, (1.10000, 1.10020, 1.09900, 1.09950), None),
    # 6.2: ask open 1.10010 ≤ 1.10100 → at the open, better than the limit
    ("limit", "buy", 1.10100, (1.10000, 1.10020, 1.09900, 1.09950), 1.10010),
    # bid high 1.10060 ≥ 1.10050 → at the limit
    ("limit", "sell", 1.10050, (1.10000, 1.10060, 1.09990, 1.10000), 1.10050),
    ("limit", "sell", 1.10070, (1.10000, 1.10060, 1.09990, 1.10000), None),
    # bid open 1.10000 ≥ 1.09950 → at the open
    ("limit", "sell", 1.09950, (1.10000, 1.10060, 1.09990, 1.10000), 1.10000),
    # ask high 1.10040 + 0.00010 = 1.10050 ≥ 1.10050 → at the stop
    ("stop", "buy", 1.10050, (1.10000, 1.10040, 1.09990, 1.10000), 1.10050),
    ("stop", "buy", 1.10060, (1.10000, 1.10040, 1.09990, 1.10000), None),
    # gap: ask open 1.10010 ≥ 1.09990 → at the open, worse than the stop
    ("stop", "buy", 1.09990, (1.10000, 1.10040, 1.09990, 1.10000), 1.10010),
    # bid low 1.09950 ≤ 1.09950 → at the stop
    ("stop", "sell", 1.09950, (1.10000, 1.10010, 1.09950, 1.10000), 1.09950),
    ("stop", "sell", 1.09940, (1.10000, 1.10010, 1.09950, 1.10000), None),
    # gap: bid open 1.10000 ≤ 1.10020 → at the open
    ("stop", "sell", 1.10020, (1.10000, 1.10010, 1.09950, 1.10000), 1.10000),
]


@pytest.mark.parametrize(("kind", "side", "price", "prices", "fill"), PENDING)
def test_pending_order_fills_by_the_bid_or_ask_of_the_bar(
    kind: str, side: str, price: float, prices: tuple, fill: float | None
) -> None:
    b = broker()
    oid = b.place(kind, side, m(0), price=price)  # type: ignore[arg-type]
    bar(b, 0, prices)
    if fill is None:
        assert b.position is None
        assert [o.id for o in b.pending] == [oid]
    else:
        assert b.position == PositionInfo(
            "long" if side == "buy" else "short", 1.0, fill, m(0), None, None, oid
        )
        assert b.pending == []
        assert b.events[-1].fill_price == fill


# AC-14


def test_fill_prices_are_rounded_to_the_instrument_digits() -> None:
    b = broker()
    b.place("limit", "buy", m(0), price=1.099504)
    bar(b, 0, (1.10000, 1.10020, 1.09900, 1.09950))  # ask low 1.09910 ≤ 1.099504
    assert b.position is not None and b.position.avg_price == 1.09950


def test_the_ask_is_rounded_to_the_instrument_digits() -> None:
    b = broker()
    b.place("market", "buy", m(0))
    bar(b, 0, (1.12345, 1.12345, 1.12345, 1.12345))
    assert b.position is not None and b.position.avg_price == 1.12355


# AC-13, AC-23, 6.1: (bid bar after the fill, exit price, reason, points, usd)
LONG_EXITS = [
    # bid low 1.09850 ≤ SL 1.09900; (1.09900 − 1.10010) / 0.00001 = −110; × 100,000 × 1 = −110
    ((1.10000, 1.10050, 1.09850, 1.09900), 1.09900, "stop_loss", -110.0, -110.0),
    # bid high 1.10250 ≥ TP 1.10200; +190
    ((1.10000, 1.10250, 1.09950, 1.10200), 1.10200, "take_profit", 190.0, 190.0),
    # 6.1: gap below SL, the bid open 1.09800 → (1.09800 − 1.10010) = −210
    ((1.09800, 1.09850, 1.09700, 1.09800), 1.09800, "stop_loss", -210.0, -210.0),
    # gap above TP, the bid open 1.10300 → +290
    ((1.10300, 1.10350, 1.10250, 1.10300), 1.10300, "take_profit", 290.0, 290.0),
]


@pytest.mark.parametrize(("prices", "exit_", "reason", "points", "usd"), LONG_EXITS)
def test_long_stop_loss_and_take_profit_on_the_bid(
    prices: tuple, exit_: float, reason: str, points: float, usd: float
) -> None:
    b = broker()
    long_at_1_10010(b, sl=1.09900, tp=1.10200)
    bar(b, 1, prices)
    assert b.position is None
    assert b.trades == [
        Trade(1, m(0), 1.10010, m(1), exit_, 1.0, points, usd, reason, 1.09900, 1.10200, False)  # type: ignore[arg-type]
    ]


SHORT_EXITS = [
    # ask high 1.10095 + 0.00010 = 1.10105 ≥ SL 1.10100; (1.10100 − 1.10000) × −1 = −100
    ((1.10000, 1.10095, 1.09950, 1.10000), 1.10100, "stop_loss", -100.0, -100.0),
    # ask low 1.09790 + 0.00010 = 1.09800 ≤ TP 1.09800; +200
    ((1.10000, 1.10020, 1.09790, 1.09800), 1.09800, "take_profit", 200.0, 200.0),
    # gap: ask open 1.10210 ≥ SL → (1.10210 − 1.10000) × −1 = −210
    ((1.10200, 1.10250, 1.10150, 1.10200), 1.10210, "stop_loss", -210.0, -210.0),
    # gap: ask open 1.09710 ≤ TP → +290
    ((1.09700, 1.09750, 1.09650, 1.09700), 1.09710, "take_profit", 290.0, 290.0),
]


@pytest.mark.parametrize(("prices", "exit_", "reason", "points", "usd"), SHORT_EXITS)
def test_short_stop_loss_and_take_profit_on_the_ask(
    prices: tuple, exit_: float, reason: str, points: float, usd: float
) -> None:
    b = broker()
    short_at_1_10000(b, sl=1.10100, tp=1.09800)
    bar(b, 1, prices)
    assert b.position is None
    assert b.trades == [
        Trade(-1, m(0), 1.10000, m(1), exit_, 1.0, points, usd, reason, 1.10100, 1.09800, False)  # type: ignore[arg-type]
    ]


def test_a_long_stop_loss_the_bid_open_passed_fills_at_the_bid_open() -> None:
    # Buy at the ask open 1.10010 with sl 1.10005, which the bid open 1.10000 already passed
    # (the spread). The bar's bid low 1.09990 reaches it: lower of SL and bid open = 1.10000.
    # Points (1.10000 - 1.10010) / 0.00001 = -10.0; USD -0.0001 × 100,000 = -10.0.
    b = broker()
    long_at_1_10010(b, sl=1.10005)
    assert b.position is None
    assert b.trades == [
        Trade(1, m(0), 1.10010, m(0), 1.10000, 1.0, -10.0, -10.0, "stop_loss", 1.10005, None, False)
    ]


def test_a_short_stop_loss_the_ask_open_passed_fills_at_the_ask_open() -> None:
    # Sell at the bid open 1.10000 with sl 1.10005, which the ask open 1.10010 already passed.
    # The bar's ask high 1.10020 reaches it: higher of SL and ask open = 1.10010.
    # Points (1.10010 - 1.10000) × -1 / 0.00001 = -10.0; USD -10.0.
    b = broker()
    short_at_1_10000(b, sl=1.10005)
    assert b.position is None
    assert b.trades == [
        Trade(
            -1, m(0), 1.10000, m(0), 1.10010, 1.0, -10.0, -10.0, "stop_loss", 1.10005, None, False
        )
    ]


# AC-18, AC-19, AC-20, AC-40


def test_scale_in_partial_close_and_the_trade_row() -> None:
    b = broker()
    long_at_1_10010(b)
    b.place("market", "buy", m(1), volume=0.5)
    bar(b, 1, (1.10100, 1.10110, 1.10090, 1.10100))  # ask open 1.10110
    # average entry (1.10010 × 1 + 1.10110 × 0.5) / 1.5 = 1.65065 / 1.5
    avg = 1.65065 / 1.5
    assert b.position is not None
    assert (b.position.volume, b.position.opened) == (1.5, m(0))
    assert b.position.avg_price == pytest.approx(avg, abs=1e-12)

    b.close(m(2), volume=0.5)
    bar(b, 2, (1.10200, 1.10210, 1.10190, 1.10200))  # 0.5 closed at the bid open 1.10200
    assert b.position is not None and b.position.volume == 1.0
    assert b.position.avg_price == pytest.approx(avg, abs=1e-12)
    assert b.trades == []

    b.close(m(3))
    bar(b, 3, (1.10300, 1.10310, 1.10290, 1.10300))  # the rest, 1.0, at 1.10300
    assert b.position is None
    [trade] = b.trades
    # average exit (1.10200 × 0.5 + 1.10300 × 1.0) / 1.5 = 1.654 / 1.5
    # USD Σ (exit − avg) × 100,000 × vol = (1.654 − 1.65065) × 100,000 = 335.00
    # points (1.654 − 1.65065) / 1.5 / 0.00001 = 223.33 → 223.3
    assert (trade.direction, trade.entry_time, trade.exit_time) == (1, m(0), m(3))
    assert trade.volume == 1.5
    assert trade.entry_price == pytest.approx(avg, abs=1e-12)
    assert trade.exit_price == pytest.approx(1.654 / 1.5, abs=1e-12)
    assert (trade.points, trade.usd, trade.exit_reason) == (223.3, 335.0, "signal")
    assert (trade.initial_sl, trade.initial_tp, trade.ambiguous) == (None, None, False)


def test_short_partial_close_at_the_ask_open() -> None:
    b = broker()
    short_at_1_10000(b)
    b.close(m(1), volume=0.4)
    bar(b, 1, (1.09900, 1.09910, 1.09890, 1.09900))  # ask open 1.09910
    assert b.position is not None and b.position.volume == 0.6
    assert b.events[-1].fill_price == 1.09910
    assert (b.events[-1].type, b.events[-1].side, b.events[-1].volume) == ("close", "buy", 0.4)


def test_close_of_the_whole_volume_closes_the_position_by_signal() -> None:
    b = broker()
    long_at_1_10010(b)
    b.close(m(1), volume=1.0)
    bar(b, 1, (1.10100, 1.10110, 1.10090, 1.10100))
    # (1.10100 − 1.10010) / 0.00001 = 90
    assert b.trades == [Trade(1, m(0), 1.10010, m(1), 1.10100, 1.0, 90.0, 90.0, "signal")]


# AC-21, AC-22, AC-35


def test_entry_stops_set_the_position_and_an_entry_without_them_keeps_them() -> None:
    b = broker()
    long_at_1_10010(b, sl=1.09000, tp=1.12000)
    assert b.position is not None and (b.position.sl, b.position.tp) == (1.09000, 1.12000)
    b.place("market", "buy", m(1))
    bar(b, 1, FLAT)
    assert (b.position.sl, b.position.tp) == (1.09000, 1.12000)
    b.place("market", "buy", m(2), tp=1.13000)
    bar(b, 2, FLAT)
    assert (b.position.volume, b.position.sl, b.position.tp) == (3.0, 1.09000, 1.13000)


def test_set_stops_replaces_them_and_none_removes_one() -> None:
    b = broker()
    long_at_1_10010(b, sl=1.09000, tp=1.12000)
    b.set_stops(m(1), 1.09500, None)
    assert b.position is not None and (b.position.sl, b.position.tp) == (1.09500, None)
    assert b.events[-1] == OrderEvent(
        None, m(1), "changed", "position", "sell", 1.0, None, 1.09500, None
    )


# AC-24, AC-25


def test_an_entry_against_the_position_is_rejected() -> None:
    b = broker()
    long_at_1_10010(b)
    oid = b.place("market", "sell", m(1))
    bar(b, 1, FLAT)
    assert b.position is not None and b.position.side == "long"
    assert b.events[-1] == OrderEvent(
        oid, m(1), "rejected", "market", "sell", 1.0, reason="opposite_position"
    )


def test_a_pending_entry_against_the_position_is_rejected_when_reached() -> None:
    b = broker()
    long_at_1_10010(b)
    oid = b.place("limit", "sell", m(1), price=1.10050)
    bar(b, 1, (1.10000, 1.10060, 1.09990, 1.10000))  # bid high reaches 1.10050
    assert (b.events[-1].order_id, b.events[-1].event) == (oid, "rejected")
    assert b.events[-1].reason == "opposite_position"
    assert b.pending == []


def test_close_without_a_position_is_rejected() -> None:
    b = broker()
    oid = b.close(m(0))
    bar(b, 0, FLAT)
    assert kinds(b) == [(oid, "placed", None), (oid, "rejected", "no_position")]


def test_close_above_the_position_volume_is_rejected() -> None:
    b = broker()
    long_at_1_10010(b)
    oid = b.close(m(1), volume=2.0)
    bar(b, 1, FLAT)
    assert b.events[-1].order_id == oid
    assert b.events[-1].reason == "volume_exceeds_position"
    assert b.position is not None and b.position.volume == 1.0


# AC-26: a buy's sl at or above its price or tp at or below it; a sell's mirrored
BAD_PENDING = [
    ("limit", "buy", 1.09950, {"sl": 1.09950}),
    ("limit", "buy", 1.09950, {"tp": 1.09900}),
    ("stop", "buy", 1.10050, {"sl": 1.10060}),
    ("limit", "sell", 1.10050, {"sl": 1.10050}),
    ("stop", "sell", 1.09950, {"tp": 1.09950}),
    ("stop", "sell", 1.09950, {"tp": 1.10000}),
]


@pytest.mark.parametrize(("kind", "side", "price", "stops"), BAD_PENDING)
def test_a_pending_order_with_wrong_stops_is_rejected_at_once(
    kind: str, side: str, price: float, stops: dict
) -> None:
    b = broker()
    oid = b.place(kind, side, m(0), price=price, **stops)  # type: ignore[arg-type]
    assert kinds(b) == [(oid, "placed", None), (oid, "rejected", "invalid_stops")]
    assert b.events[-1].time == m(0)
    assert b.pending == []
    bar(b, 0, (1.10000, 1.10100, 1.09900, 1.10000))  # reaches every price above
    assert b.position is None


# AC-27


def test_a_market_entry_filling_beyond_its_stop_loss_is_rejected() -> None:
    b = broker()
    oid = b.place("market", "buy", m(0), sl=1.10010)  # fills at 1.10010: SL at the fill
    bar(b, 0, FLAT)
    assert b.position is None
    assert b.events[-1] == OrderEvent(
        oid, m(0), "rejected", "market", "buy", 1.0, None, 1.10010, reason="invalid_stops"
    )


def test_a_sell_filling_beyond_its_take_profit_is_rejected() -> None:
    b = broker()
    b.place("market", "sell", m(0), tp=1.10000)  # fills at the bid open 1.10000
    bar(b, 0, FLAT)
    assert b.position is None
    assert b.events[-1].reason == "invalid_stops"


def test_a_scale_in_beyond_the_position_take_profit_is_rejected() -> None:
    b = broker()
    long_at_1_10010(b, tp=1.10200)
    b.place("market", "buy", m(1))
    # bid open 1.10195 < TP (no take profit), ask open 1.10205 ≥ TP → rejected
    bar(b, 1, (1.10195, 1.10198, 1.10190, 1.10195))
    assert b.events[-1].reason == "invalid_stops"
    assert b.position == PositionInfo("long", 1.0, 1.10010, m(0), None, 1.10200, 1)


# AC-28: against the bid (long) or ask (short) of the last processed M1 close


@pytest.mark.parametrize(("sl", "tp"), [(1.10000, None), (None, 1.10000), (1.10050, 1.10300)])
def test_set_stops_beyond_the_last_close_is_rejected_for_a_long(
    sl: float | None, tp: float | None
) -> None:
    b = broker()
    long_at_1_10010(b, sl=1.09000, tp=1.12000)  # last bid close 1.10000
    b.set_stops(m(1), sl, tp)
    assert b.position is not None and (b.position.sl, b.position.tp) == (1.09000, 1.12000)
    assert b.events[-1] == OrderEvent(
        None, m(1), "rejected", "position", "sell", 1.0, None, sl, tp, reason="invalid_stops"
    )


@pytest.mark.parametrize(("sl", "tp"), [(1.10010, None), (None, 1.10010)])
def test_set_stops_beyond_the_last_close_is_rejected_for_a_short(
    sl: float | None, tp: float | None
) -> None:
    b = broker()
    short_at_1_10000(b)  # last ask close 1.10000 + 0.00010 = 1.10010
    b.set_stops(m(1), sl, tp)
    assert b.position is not None and (b.position.sl, b.position.tp) == (None, None)
    assert b.events[-1].event == "rejected"


def test_set_stops_inside_the_last_close_is_accepted_for_a_short() -> None:
    b = broker()
    short_at_1_10000(b)
    b.set_stops(m(1), 1.10020, 1.10000)  # SL above the ask 1.10010, TP below it
    assert b.position is not None and (b.position.sl, b.position.tp) == (1.10020, 1.10000)


# AC-34, AC-61


def test_order_and_position_events() -> None:
    b = broker()
    b.place("market", "buy", m(0), sl=1.09900, tp=1.10200)
    bar(b, 0, FLAT)
    oid = b.place("limit", "buy", m(0), volume=0.5, price=1.09000, oco="g")
    bar(b, 1, (1.10000, 1.10050, 1.09850, 1.09900))  # SL 1.09900 inside
    assert b.events == [
        OrderEvent(1, m(0), "placed", "market", "buy", 1.0, None, 1.09900, 1.10200),
        OrderEvent(
            1, m(0), "filled", "market", "buy", 1.0, None, 1.09900, 1.10200, fill_price=1.10010
        ),  # fmt: skip
        OrderEvent(oid, m(0), "placed", "limit", "buy", 0.5, 1.09000, oco="g"),
        OrderEvent(
            None,
            m(1),
            "filled",
            "position",
            "sell",
            1.0,
            None,
            1.09900,
            1.10200,
            fill_price=1.09900,
            reason="stop_loss",
        ),  # fmt: skip
    ]


def test_close_events_carry_the_closing_side_and_volume() -> None:
    b = broker()
    short_at_1_10000(b)
    oid = b.close(m(1))
    bar(b, 1, FLAT)  # ask open 1.10010
    assert b.events[-2:] == [
        OrderEvent(oid, m(1), "placed", "close", "buy", 1.0),
        OrderEvent(oid, m(1), "filled", "close", "buy", 1.0, fill_price=1.10010),
    ]


# AC-4: argument checks raise ValueError (the engine turns it into a failed run)
NAN, INF = math.nan, math.inf
BAD_CALLS = [
    ("market", "buy", {"volume": 0}),
    ("market", "buy", {"volume": -1.0}),
    ("market", "buy", {"volume": NAN}),
    ("market", "buy", {"volume": INF}),
    ("market", "buy", {"sl": 0.0}),
    ("market", "buy", {"tp": NAN}),
    ("market", "buy", {"price": 1.1}),
    ("market", "buy", {"oco": "g"}),
    ("market", "buy", {"expires": m(5)}),
    ("limit", "buy", {}),
    ("limit", "buy", {"price": -1.0}),
    ("stop", "sell", {"price": INF}),
    ("limit", "buy", {"price": 1.09, "expires": m(0)}),
    ("limit", "buy", {"price": 1.09, "expires": m(-1)}),
    ("ioc", "buy", {"price": 1.09}),
    ("limit", "hold", {"price": 1.09}),
]


@pytest.mark.parametrize(("kind", "side", "kwargs"), BAD_CALLS)
def test_wrong_order_arguments_raise(kind: str, side: str, kwargs: dict) -> None:
    b = broker()
    with pytest.raises(ValueError):
        b.place(kind, side, m(0), **kwargs)  # type: ignore[arg-type]
    assert b.events == []


@pytest.mark.parametrize("volume", [0.0, -0.5, NAN, INF])
def test_wrong_close_volume_raises(volume: float) -> None:
    with pytest.raises(ValueError):
        broker().close(m(0), volume=volume)


def test_set_stops_without_a_position_raises() -> None:
    with pytest.raises(ValueError):
        broker().set_stops(m(0), 1.09, None)


def test_set_stops_with_a_wrong_number_raises() -> None:
    b = broker()
    long_at_1_10010(b)
    with pytest.raises(ValueError):
        b.set_stops(m(1), NAN, None)


# AC-15, 6.7: expiry on the first M1 bar opening at or after `expires`, recorded at `expires`


def test_a_pending_order_fills_on_a_bar_opening_before_it_expires() -> None:
    b = broker()
    b.place("limit", "sell", m(0), price=1.10050, expires=m(2))
    bar(b, 1, (1.10000, 1.10060, 1.09990, 1.10000))  # bid high reaches 1.10050
    assert b.position is not None and b.position.avg_price == 1.10050


def test_a_pending_order_expires_on_the_bar_opening_at_its_expiry() -> None:
    b = broker()
    oid = b.place("limit", "sell", m(0), price=1.10050, expires=m(2))
    bar(b, 0, FLAT)
    bar(b, 2, (1.10000, 1.10060, 1.09990, 1.10000))  # reaches it, but opens at `expires`
    assert b.position is None and b.pending == []
    assert b.events[-1] == OrderEvent(
        oid, m(2), "expired", "limit", "sell", 1.0, 1.10050, expires=m(2)
    )


def test_an_expiry_inside_a_weekend_is_recorded_at_its_time() -> None:
    friday = datetime(2025, 1, 10, 20, 0, tzinfo=UTC)
    saturday = datetime(2025, 1, 11, 12, 0, tzinfo=UTC)
    monday = datetime(2025, 1, 13, 0, 0, tzinfo=UTC)
    b = broker()
    oid = b.place("limit", "sell", friday, price=1.10050, expires=saturday)
    b.on_bar(monday, 1.10000, 1.10060, 1.09990, 1.10000)
    assert b.position is None
    assert (b.events[-1].order_id, b.events[-1].event, b.events[-1].time) == (
        oid,
        "expired",
        saturday,
    )


# AC-16


def test_a_fill_cancels_the_rest_of_its_oco_group() -> None:
    b = broker()
    up = b.place("stop", "buy", m(0), price=1.10050, oco="g")
    down = b.place("stop", "sell", m(0), price=1.09900, oco="g")
    other = b.place("limit", "buy", m(0), price=1.09000, oco="h")
    # ask high 1.10060 + 0.00010 ≥ 1.10050; bid low 1.09990 > 1.09900
    bar(b, 0, (1.10000, 1.10060, 1.09990, 1.10050))
    assert b.position is not None and b.position.avg_price == 1.10050
    assert kinds(b)[3:] == [(up, "filled", None), (down, "cancelled", "oco")]
    assert b.events[-1].time == m(0)
    assert [o.id for o in b.pending] == [other]


# AC-17, 6.8, AC-4 on cancel and change


def test_an_order_cancelled_at_its_step_never_fills() -> None:
    b = broker()
    oid = b.place("limit", "buy", m(0), price=1.09950)
    b.cancel(oid, m(0))
    bar(b, 0, (1.10000, 1.10020, 1.09900, 1.09950))  # would reach it
    assert b.position is None and b.pending == []
    assert [(e.event, e.time) for e in b.events] == [("placed", m(0)), ("cancelled", m(0))]
    assert b.events[-1].reason == "strategy"


def test_a_change_applies_before_the_next_bar() -> None:
    b = broker()
    oid = b.place("limit", "buy", m(0), price=1.09800, sl=1.09000)
    bar(b, 0, FLAT)
    b.change(oid, m(1), price=1.09950, sl=None, tp=1.11000)
    assert b.events[-1] == OrderEvent(
        oid, m(1), "changed", "limit", "buy", 1.0, 1.09950, None, 1.11000
    )
    bar(b, 1, (1.10000, 1.10020, 1.09900, 1.09950))  # ask low 1.09910 ≤ 1.09950
    assert b.position == PositionInfo("long", 1.0, 1.09950, m(1), None, 1.11000, oid)


def test_a_change_keeps_what_it_does_not_name() -> None:
    b = broker()
    oid = b.place("stop", "sell", m(0), price=1.09000, sl=1.09500, expires=m(9), oco="g")
    b.change(oid, m(0), tp=1.08000)
    assert b.pending[0].price == 1.09000
    assert (b.pending[0].sl, b.pending[0].tp, b.pending[0].expires) == (1.09500, 1.08000, m(9))
    assert b.pending[0].oco == "g"


def test_a_change_to_wrong_stops_rejects_the_order() -> None:
    b = broker()
    oid = b.place("limit", "buy", m(0), price=1.09950)
    b.change(oid, m(0), sl=1.09990)  # a buy's SL above its price
    assert kinds(b)[-1] == (oid, "rejected", "invalid_stops")
    assert b.events[-1].sl == 1.09990
    assert b.pending == []


def test_cancel_or_change_of_an_id_that_is_not_pending_raises() -> None:
    b = broker()
    filled = b.place("market", "buy", m(0))
    bar(b, 0, FLAT)
    gone = b.place("limit", "buy", m(1), price=1.09)
    b.cancel(gone, m(1))
    for oid in (filled, gone, 99):
        with pytest.raises(ValueError):
            b.cancel(oid, m(1))
        with pytest.raises(ValueError):
            b.change(oid, m(1), sl=1.08)


BAD_CHANGES = [
    ("limit", {"price": 0.0}),
    ("limit", {"price": None}),
    ("limit", {"sl": NAN}),
    ("limit", {"expires": m(1)}),
    ("market", {"price": 1.1}),
    ("market", {"expires": m(5)}),
    ("close", {"sl": 1.08}),
]


@pytest.mark.parametrize(("kind", "kwargs"), BAD_CHANGES)
def test_wrong_change_arguments_raise(kind: str, kwargs: dict) -> None:
    b = broker()
    oid = (
        b.close(m(1))
        if kind == "close"
        else b.place(
            kind,
            "buy",
            m(1),
            price=1.09 if kind == "limit" else None,  # type: ignore[arg-type]
        )
    )
    with pytest.raises(ValueError):
        b.change(oid, m(1), **kwargs)


# AC-29: the fixed order within one M1 bar; 6.4–6.6


def test_close_then_buy_with_a_short_open_fill_at_one_open() -> None:
    b = broker()
    short_at_1_10000(b)
    b.close(m(1))
    b.place("market", "buy", m(1))
    bar(b, 1, FLAT)  # ask open 1.10010; (1.10010 − 1.10000) × −1 = −10
    assert b.trades == [Trade(-1, m(0), 1.10000, m(1), 1.10010, 1.0, -10.0, -10.0, "signal")]
    assert b.position == PositionInfo("long", 1.0, 1.10010, m(1), None, None, 3)


def test_two_closes_above_the_position_the_second_is_rejected() -> None:
    b = broker()
    long_at_1_10010(b)
    first, second = b.close(m(1), volume=0.6), b.close(m(1), volume=0.6)
    bar(b, 1, FLAT)
    assert kinds(b)[-2:] == [
        (first, "filled", None),
        (second, "rejected", "volume_exceeds_position"),
    ]
    assert b.position is not None and b.position.volume == 0.4


def test_a_stop_loss_at_the_open_comes_before_a_close() -> None:
    b = broker()
    long_at_1_10010(b, sl=1.09900)
    oid = b.close(m(1))
    bar(b, 1, (1.09800, 1.09850, 1.09700, 1.09800))  # opens below the SL
    assert [t.exit_reason for t in b.trades] == ["stop_loss"]
    assert b.trades[0].exit_price == 1.09800
    assert kinds(b)[-2:] == [(None, "filled", "stop_loss"), (oid, "rejected", "no_position")]


def test_pending_orders_at_the_open_go_in_the_order_placed() -> None:
    b = broker()
    sell = b.place("limit", "sell", m(0), price=1.09950)  # bid open 1.10000 ≥ 1.09950
    buy = b.place("limit", "buy", m(0), price=1.10100)  # ask open 1.10010 ≤ 1.10100
    bar(b, 0, FLAT)
    assert b.position == PositionInfo("short", 1.0, 1.10000, m(0), None, None, sell)
    assert kinds(b)[2:] == [(sell, "filled", None), (buy, "rejected", "opposite_position")]


def test_pending_orders_inside_the_bar_go_nearest_the_open_first() -> None:
    b = broker()
    buy = b.place("limit", "buy", m(0), price=1.09900)  # 0.00110 below the ask open 1.10010
    sell = b.place("limit", "sell", m(0), price=1.10050)  # 0.00050 above the bid open 1.10000
    bar(b, 0, (1.10000, 1.10060, 1.09790, 1.10000))  # both reached inside
    assert b.position == PositionInfo("short", 1.0, 1.10050, m(0), None, None, sell)
    assert kinds(b)[2:] == [(sell, "filled", None), (buy, "rejected", "opposite_position")]


def test_pending_orders_at_the_same_distance_go_in_the_order_placed() -> None:
    b = broker()
    first = b.place("limit", "sell", m(0), price=1.10050, volume=0.3)
    second = b.place("limit", "sell", m(0), price=1.10050, volume=0.7)
    bar(b, 0, (1.10000, 1.10060, 1.09990, 1.10000))
    assert [(e.order_id, e.event) for e in b.events[2:]] == [(first, "filled"), (second, "filled")]
    assert b.position is not None and b.position.volume == 1.0


# AC-30, AC-31, 6.3


def test_an_entry_inside_a_bar_takes_its_stop_loss_in_that_bar() -> None:
    b = broker()
    b.place("limit", "buy", m(0), price=1.09950, sl=1.09900)
    # ask low 1.09860 ≤ 1.09950 → fill; bid low 1.09850 ≤ SL 1.09900 → closed; −50 points
    bar(b, 0, (1.10000, 1.10020, 1.09850, 1.09990))
    assert b.position is None
    assert b.trades == [
        Trade(1, m(0), 1.09950, m(0), 1.09900, 1.0, -50.0, -50.0, "stop_loss", 1.09900, None, True)
    ]


def test_a_scale_in_inside_a_bar_skips_the_take_profit_in_that_bar() -> None:
    b = broker()
    long_at_1_10010(b, sl=1.09000, tp=1.10200)
    b.place("limit", "buy", m(1), volume=0.5, price=1.10000)
    # bid open 1.10050 < TP; ask open 1.10060 > 1.10000, ask low 1.09900 ≤ 1.10000 → inside fill;
    # bid high 1.10250 reaches TP, not filled in this bar
    bar(b, 1, (1.10050, 1.10250, 1.09890, 1.10200))
    assert b.position is not None and b.position.volume == 1.5
    bar(b, 2, (1.10100, 1.10210, 1.10090, 1.10200))  # TP 1.10200 inside
    # entries 1.10010 × 1 + 1.10000 × 0.5 = 1.6501; exit 1.10200 × 1.5 = 1.653
    # USD (1.653 − 1.6501) × 100,000 = 290.00; points 0.0029 / 1.5 / 0.00001 = 193.33 → 193.3
    [trade] = b.trades
    assert (trade.exit_reason, trade.exit_time, trade.exit_price) == ("take_profit", m(2), 1.102)
    assert (trade.points, trade.usd, trade.volume, trade.ambiguous) == (193.3, 290.0, 1.5, True)


def test_stop_loss_and_scale_in_limit_in_one_bar_flag_both_trades() -> None:
    b = broker()
    long_at_1_10010(b, sl=1.09900, tp=1.10500)
    b.place("limit", "buy", m(0), volume=0.5, price=1.09850, sl=1.09800)
    # SL 1.09900 first (bid low 1.09750); then the limit (ask low 1.09760 ≤ 1.09850) opens a new
    # long, whose SL 1.09800 the bar reaches too: (1.09800 − 1.09850) = −50 points, × 50,000 = −25
    bar(b, 1, (1.10000, 1.10050, 1.09750, 1.09800))
    assert b.trades == [
        Trade(
            1, m(0), 1.10010, m(1), 1.09900, 1.0, -110.0, -110.0, "stop_loss", 1.099, 1.105, True
        ),
        Trade(1, m(1), 1.09850, m(1), 1.09800, 0.5, -50.0, -25.0, "stop_loss", 1.098, None, True),
    ]


def test_stop_loss_and_take_profit_in_one_bar_take_the_stop_and_flag_it() -> None:
    b = broker()
    long_at_1_10010(b, sl=1.09900, tp=1.10200)
    bar(b, 1, (1.10000, 1.10250, 1.09850, 1.10000))
    assert b.trades == [
        Trade(1, m(0), 1.10010, m(1), 1.099, 1.0, -110.0, -110.0, "stop_loss", 1.099, 1.102, True)
    ]


def test_an_entry_at_the_open_is_not_ambiguous() -> None:
    b = broker()
    long_at_1_10010(b, sl=1.09900)
    bar(b, 1, (1.10000, 1.10050, 1.09850, 1.09900))
    assert b.trades[0].ambiguous is False


LAST = Bar(m(0), 1.10000, 1.10040, 1.09940, 1.10000, 1, 0)
END = m(24 * 60)  # the run's period end (`run_range` end), after every bar of these tests


def test_two_oco_orders_reached_inside_one_bar_flag_the_trade() -> None:
    b = broker()
    up = b.place("stop", "buy", m(0), price=1.10040, oco="g")  # 0.00030 from the ask open
    down = b.place("stop", "sell", m(0), price=1.09950, oco="g")  # 0.00050 from the bid open
    bar(b, 0, (1.10000, 1.10040, 1.09940, 1.10000))  # ask high 1.10050, bid low 1.09940
    assert kinds(b)[2:] == [(up, "filled", None), (down, "cancelled", "oco")]
    b.finish(m(1), LAST, END)
    assert b.trades[0].ambiguous is True


def test_two_oco_orders_reached_at_the_open_flag_the_trade() -> None:
    b = broker()
    b.place("limit", "buy", m(0), price=1.10100, oco="g")
    b.place("limit", "sell", m(0), price=1.09950, oco="g")
    bar(b, 0, FLAT)
    b.finish(m(1), LAST, END)
    assert b.trades[0].ambiguous is True


def test_an_oco_order_reached_only_after_the_open_fill_is_not_ambiguous() -> None:
    b = broker()
    b.place("limit", "buy", m(0), price=1.10100, oco="g")  # at the open
    b.place("stop", "sell", m(0), price=1.09950, oco="g")  # only inside (bid low 1.09940)
    bar(b, 0, (1.10000, 1.10040, 1.09940, 1.10000))
    b.finish(m(1), LAST, END)
    assert b.trades[0].ambiguous is False


# AC-33, 6.10


def test_finish_cancels_pending_orders_and_closes_a_short_at_the_ask_close() -> None:
    b = broker()
    short_at_1_10000(b)
    limit = b.place("limit", "sell", m(4), price=1.11000)
    close = b.close(m(5))
    b.finish(m(5), Bar(m(4), 1.10000, 1.10100, 1.09900, 1.10050, 1, 0), END)
    assert b.pending == [] and b.position is None
    # ask close 1.10050 + 0.00010 = 1.10060; (1.10060 − 1.10000) × −1 = −60
    assert b.trades == [Trade(-1, m(0), 1.10000, m(4), 1.10060, 1.0, -60.0, -60.0, "end_of_run")]
    assert [(e.order_id, e.time, e.event, e.reason) for e in b.events[-3:]] == [
        (limit, m(5), "cancelled", "end_of_run"),
        (close, m(5), "cancelled", "end_of_run"),
        (None, m(4), "filled", "end_of_run"),
    ]
    assert (b.events[-1].side, b.events[-1].fill_price) == ("buy", 1.10060)


def test_finish_closes_a_long_at_the_bid_close() -> None:
    b = broker()
    long_at_1_10010(b)
    b.finish(m(5), Bar(m(4), 1.10000, 1.10100, 1.09900, 1.10050, 1, 0), END)
    # (1.10050 − 1.10010) = +40
    assert b.trades == [Trade(1, m(0), 1.10010, m(4), 1.10050, 1.0, 40.0, 40.0, "end_of_run")]


def test_finish_expires_orders_that_expire_by_the_period_end_and_cancels_the_rest() -> None:
    """6.7, D-11, plan 1.15: the last M1 bar opens at m(4), the last step is m(5) and the period
    ends at m(60); no bar is left before m(60), so an expiry up to it is known."""
    b = broker()
    long_at_1_10010(b)
    bar(b, 4, FLAT)
    gap = b.place("limit", "buy", m(5), price=1.09000, expires=m(30))  # before the period end
    edge = b.place("limit", "buy", m(5), price=1.09000, expires=m(60))  # exactly at it
    late = b.place("limit", "buy", m(5), price=1.09000, expires=m(90))  # after it
    b.finish(m(5), Bar(m(4), *FLAT, 1, 0), m(60))
    assert b.pending == [] and b.position is None
    assert [(e.order_id, e.time, e.event, e.reason) for e in b.events[-4:]] == [
        (gap, m(30), "expired", None),
        (edge, m(60), "expired", None),
        (late, m(5), "cancelled", "end_of_run"),
        (None, m(4), "filled", "end_of_run"),
    ]
    # bid close 1.10000 − entry 1.10010 = −10 points, −10 USD
    assert b.trades == [Trade(1, m(0), 1.10010, m(4), 1.10000, 1.0, -10.0, -10.0, "end_of_run")]


def test_finish_with_nothing_open_records_nothing() -> None:
    b = broker()
    b.finish(m(5), LAST, END)
    assert b.events == [] and b.trades == []


# B1-independent-positions AC-5, AC-6, D-3: a position's ID and tag in netting


def test_ip_ac5_a_position_has_the_id_of_the_entry_order_whose_fill_opened_it() -> None:
    b = broker()
    assert b.positions == []
    b.place("limit", "buy", m(0), price=1.00000)  # order 1: never reached
    oid = b.place("market", "buy", m(0))
    bar(b, 0, FLAT)
    assert oid == 2
    assert b.positions == [PositionInfo("long", 1.0, 1.10010, m(0), None, None, 2)]
    assert b.positions == [b.position] and b.account_mode == "netting"


def test_ip_ac5_a_scale_in_keeps_the_id_and_tag_of_the_first_fill() -> None:
    b = broker()
    first = b.place("market", "buy", m(0), tag="a")
    bar(b, 0, FLAT)
    b.place("market", "buy", m(1), tag="b")
    bar(b, 1, FLAT)
    [pos] = b.positions
    assert (pos.id, pos.tag, pos.volume) == (first, "a", 2.0)
    bar(b, 2, FLAT)
    b.close(m(3))
    bar(b, 3, FLAT)
    assert [(t.tag, t.position_id) for t in b.trades] == [("a", None)]


def test_ip_ac6_an_orders_tag_is_the_tag_of_the_position_its_fill_opens() -> None:
    b = broker()
    oid = b.place("limit", "buy", m(0), price=1.09000, sl=1.08000, tag="zone 3")
    assert b.pending[0].tag == "zone 3"
    b.change(oid, m(0), price=1.10000)
    bar(b, 0, FLAT)
    assert b.position is not None and b.position.tag == "zone 3"
    b.set_stops(m(1), 1.08500, None)
    b.close(m(1))
    bar(b, 1, FLAT)
    assert [(e.event, e.type, e.tag, e.position_id) for e in b.events] == [
        ("placed", "limit", "zone 3", None),
        ("changed", "limit", "zone 3", None),
        ("filled", "limit", "zone 3", None),
        ("changed", "position", "zone 3", None),
        ("placed", "close", None, None),
        ("filled", "close", None, None),
    ]
    assert [(t.tag, t.position_id) for t in b.trades] == [("zone 3", None)]


@pytest.mark.parametrize("tag", ["", "x" * 41, "a\tb", 3])
def test_ip_ac7_a_bad_tag_raises_and_places_nothing(tag: object) -> None:
    b = broker()
    with pytest.raises(ValueError, match="tag"):
        b.place("market", "buy", m(0), tag=tag)  # type: ignore[arg-type]
    assert b.pending == [] and b.events == []
