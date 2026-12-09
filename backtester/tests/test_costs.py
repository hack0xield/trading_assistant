"""Costs of the simulated broker, hand-calculated (B1-costs-margin AC-4, AC-6–AC-11, edge cases
6.1, 6.3, 6.5, 6.7, 6.11, 6.12).

Instrument: 5 digits (point 0.00001), contract size 100,000. `m(i)` is the open time of M1 bar i
on Monday 2025-01-06; a bar is given as bid (open, high, low, close).
"""

from datetime import UTC, datetime, timedelta

import pytest

from backtester.domain.execution.broker import Broker
from backtester.domain.execution.costs import (
    AccountInfo,
    AccountSettings,
    CostSettings,
    Terms,
    commission,
    day_ends,
    margin,
    swap,
    unsupported,
)
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.instrument import Instrument

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
T0 = datetime(2025, 1, 6, tzinfo=UTC)
FLAT = (1.10000, 1.10010, 1.09990, 1.10000)
UTC_RULE = ServerTimeRule(zone="UTC")
TERMS = Terms(1, -7.5, 2.1, 3, 0, 100_000.0, False)


def m(i: int) -> datetime:
    return T0 + timedelta(minutes=i)


def at(day: int, hour: int = 0) -> datetime:
    """January 2025 day `day` (Wednesday the 8th) at `hour` UTC."""
    return datetime(2025, 1, day, hour, tzinfo=UTC)


def fill_prices(b: Broker) -> list[float]:
    return [e.fill_price for e in b.events if e.event == "filled"]  # type: ignore[misc]


# day_ends


def test_day_ends_are_the_server_midnights_with_the_weekday_that_ends() -> None:
    ends = day_ends(UTC_RULE, at(6, 12), at(9, 0))
    # Tue, Wed and Thu 00:00 end Monday (1), Tuesday (2) and Wednesday (3); `until` is included.
    assert ends == [(at(7), 1), (at(8), 2), (at(9), 3)]


def test_day_ends_exclude_after_and_use_the_broker_zone() -> None:
    athens = ServerTimeRule(zone="Europe/Athens")  # UTC+2 in January: midnight is 22:00 UTC
    ends = day_ends(athens, at(5, 22), at(7, 23))
    assert ends == [(at(6, 22), 1), (at(7, 22), 2)]  # 5 Jan 22:00 is `after`: left out


def test_day_ends_name_sunday_as_0_and_saturday_as_6() -> None:
    ends = day_ends(UTC_RULE, at(10, 12), at(13, 1))  # Friday noon to Monday 01:00
    assert ends == [(at(11), 5), (at(12), 6), (at(13), 0)]


def test_no_day_end_in_an_empty_range() -> None:
    assert day_ends(UTC_RULE, at(6, 1), at(6, 23)) == []


# commission (AC-6)


def test_commission_is_minus_the_rate_times_the_lots_rounded_to_cents() -> None:
    costs = CostSettings(10, commission_per_lot=3.5)
    assert commission(costs, 0.1) == -0.35
    assert commission(costs, 1.234) == -4.32  # 4.319
    assert commission(CostSettings(10), 5.0) == 0.0


# swap (AC-9–AC-11)


def test_swap_is_rate_times_point_times_contract_size_times_volume() -> None:
    assert swap(TERMS, 1, 1.0, 1e-5, 1) == -7.5
    assert swap(TERMS, -1, 1.0, 1e-5, 1) == 2.1
    assert swap(TERMS, 1, 0.1, 1e-5, 2) == -0.75


def test_swap_is_tripled_on_the_rollover_day_and_none_on_weekends() -> None:
    assert swap(TERMS, 1, 1.0, 1e-5, 3) == -22.5
    assert swap(TERMS, 1, 1.0, 1e-5, 6) == 0.0
    assert swap(TERMS, 1, 1.0, 1e-5, 0) == 0.0


def test_swap_mode_0_charges_nothing_and_another_mode_is_refused() -> None:
    assert swap(Terms(0, -7.5, 2.1, 3, 0, 100_000.0, False), 1, 1.0, 1e-5, 3) == 0.0
    with pytest.raises(ValueError, match="swap mode 2"):
        swap(Terms(2, -7.5, 2.1, 3, 0, 100_000.0, False), 1, 1.0, 1e-5, 3)


# the spread of the bars (AC-4)


def test_bar_spread_is_the_larger_of_the_bar_and_the_floor() -> None:
    b = Broker(EURUSD, 1.0, CostSettings(None, min_spread_points=5))
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT, spread=20)  # ask open 1.10000 + 0.00020
    b.close(m(0))
    b.on_bar(m(1), *FLAT, spread=2)  # the long closes on the bid
    s = Broker(EURUSD, 1.0, CostSettings(None, min_spread_points=5))
    s.place("market", "sell", m(0))
    s.on_bar(m(0), *FLAT, spread=2)
    s.close(m(0))
    s.on_bar(m(1), *FLAT, spread=2)  # the short closes at the ask: 1.10000 + 0.00005 (the floor)
    assert fill_prices(b) == [1.10020, 1.10000]
    assert fill_prices(s) == [1.10000, 1.10005]


def test_a_fixed_spread_ignores_the_spread_of_the_bars() -> None:
    b = Broker(EURUSD, 1.0, CostSettings(10))
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT, spread=99)
    assert fill_prices(b) == [1.10010]


def test_a_bar_spread_of_0_and_no_floor_gives_ask_equal_to_bid() -> None:
    b = Broker(EURUSD, 1.0, CostSettings(None))
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT, spread=0)
    assert fill_prices(b) == [1.10000]


def test_the_end_of_run_short_closes_at_the_ask_of_the_last_spread() -> None:
    b = Broker(EURUSD, 1.0, CostSettings(None))
    b.place("market", "sell", m(0))
    b.on_bar(m(0), *FLAT, spread=3)
    b.finish(m(1), Bar(m(0), *FLAT, 1, 3), m(600), last_spread=12)
    [trade] = b.trades
    assert trade.exit_price == 1.10012  # bid close 1.10000 + 12 points
    assert (trade.points, trade.usd) == (-12.0, -12.0)


# commission (AC-6, 6.11)


def test_commission_is_charged_on_every_fill_of_the_trade() -> None:
    b = Broker(EURUSD, 2.0, CostSettings(0, commission_per_lot=3.5))
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)  # entry 2 lots: -7.0
    b.close(m(0), 1.0)
    b.on_bar(m(1), 1.10100, 1.10100, 1.10100, 1.10100)  # exit 1 lot at 1.10100: -3.5
    b.finish(m(2), Bar(m(1), 1.10100, 1.10100, 1.10100, 1.10200, 1, 0), m(600))  # -3.5
    [trade] = b.trades
    # Price result: 1 lot x 0.00100 + 1 lot x 0.00200 = 100 + 200 USD; commission -14.0.
    assert (trade.commission, trade.swap, trade.usd, trade.points) == (-14.0, 0.0, 286.0, 150.0)


def test_no_commission_on_a_rejected_order() -> None:
    b = Broker(EURUSD, 1.0, CostSettings(0, commission_per_lot=3.5))
    b.place("market", "buy", m(0), tp=1.10000)  # tp at or below the ask open: rejected
    b.on_bar(m(0), *FLAT)
    assert b.trades == [] and b.position is None


# slippage (AC-7, AC-8, 6.7, 6.12)


def slipped(points: int, **costs: float) -> Broker:
    return Broker(EURUSD, 1.0, CostSettings(10, slippage_points=points, **costs))  # type: ignore[arg-type]


def test_a_market_order_slips_against_the_account() -> None:
    b = slipped(3)
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)  # ask open 1.10010 + 0.00003
    b.close(m(0))
    b.on_bar(m(1), *FLAT)  # a close slips too: the bid open 1.10000 - 0.00003
    assert fill_prices(b) == [1.10013, 1.09997]
    s = slipped(3)
    s.place("market", "sell", m(0))
    s.on_bar(m(0), *FLAT)  # bid open 1.10000 - 0.00003
    s.close(m(0))
    s.on_bar(m(1), *FLAT)  # ask open 1.10010 + 0.00003
    assert fill_prices(s) == [1.09997, 1.10013]


def test_slippage_is_capped_at_the_ask_high_or_the_bid_low() -> None:
    b = slipped(100)
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)  # 1.10110 capped at the ask high 1.10020
    s = slipped(100)
    s.place("market", "sell", m(0))
    s.on_bar(m(0), *FLAT)  # 1.09900 capped at the bid low 1.09990
    assert (fill_prices(b), fill_prices(s)) == ([1.10020], [1.09990])


def test_a_stop_entry_slips_and_a_limit_entry_does_not() -> None:
    b = slipped(3)
    b.place("stop", "buy", m(0), price=1.10015)
    b.on_bar(m(0), *FLAT)  # the ask high 1.10020 reaches 1.10015: 1.10018
    assert fill_prices(b) == [1.10018]
    limit = slipped(3)
    limit.place("limit", "buy", m(0), price=1.10000)
    limit.on_bar(m(0), *FLAT)  # the ask low 1.10000 reaches it: exactly 1.10000
    assert fill_prices(limit) == [1.10000]


def test_a_stop_loss_slips_but_a_take_profit_does_not() -> None:
    b = slipped(3)
    b.place("market", "buy", m(0), sl=1.09950)
    b.on_bar(m(0), *FLAT)  # filled 1.10013
    b.on_bar(m(1), 1.10000, 1.10010, 1.09900, 1.09950)  # sl 1.09950 - 0.00003
    assert fill_prices(b) == [1.10013, 1.09947]
    t = slipped(3)
    t.place("market", "buy", m(0), tp=1.10100)
    t.on_bar(m(0), *FLAT)
    t.on_bar(m(1), 1.10000, 1.10150, 1.09990, 1.10100)  # tp exactly 1.10100
    assert fill_prices(t) == [1.10013, 1.10100]


def test_a_short_stop_loss_slips_up_capped_at_the_ask_high() -> None:
    b = slipped(3)
    b.place("market", "sell", m(0), sl=1.10050)
    b.on_bar(m(0), *FLAT)  # sell at the bid open 1.10000 - 0.00003 = 1.09997
    b.on_bar(m(1), 1.10000, 1.10060, 1.09990, 1.10000)  # ask high 1.10070; sl 1.10050 + 0.00003
    assert fill_prices(b) == [1.09997, 1.10053]
    c = slipped(100)
    c.place("market", "sell", m(0), sl=1.10050)
    c.on_bar(m(0), *FLAT)
    c.on_bar(m(1), 1.10000, 1.10060, 1.09990, 1.10000)  # capped at the ask high 1.10070
    assert fill_prices(c)[1] == 1.10070


def test_the_end_of_run_close_has_no_slippage() -> None:
    b = slipped(3)
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)
    b.finish(m(1), Bar(m(0), *FLAT, 1, 0), m(600))
    assert fill_prices(b) == [1.10013, 1.10000]


def test_an_entry_moved_by_slippage_beyond_its_take_profit_is_rejected() -> None:
    b = slipped(3)
    b.place("market", "buy", m(0), tp=1.10012)  # above the ask 1.10010, below 1.10013
    b.on_bar(m(0), *FLAT)
    assert [(e.event, e.reason) for e in b.events] == [
        ("placed", None),
        ("rejected", "invalid_stops"),
    ]


# swaps (AC-9–AC-11, 6.1, 6.3, 6.5)


def swapping(terms_at=lambda t: TERMS) -> Broker:
    return Broker(EURUSD, 1.0, CostSettings(0), terms_at=terms_at, rule=UTC_RULE)


def hold(b: Broker, start: datetime, end: datetime) -> None:
    """Buy at `start` and close at the bar of `end`, all bars at 1.10000."""
    b.place("market", "buy", start)
    b.on_bar(start, *FLAT)
    b.close(end - timedelta(minutes=1))
    b.on_bar(end, *FLAT)


def test_a_long_over_the_triple_swap_day_pays_three_swaps() -> None:
    b = swapping()
    hold(b, at(8, 23), at(9, 1))  # Wednesday 23:00 to Thursday 01:00: Wednesday (3) ends
    [trade] = b.trades
    assert (trade.swap, trade.commission, trade.usd, trade.points) == (-22.5, 0.0, -22.5, 0.0)


def test_a_short_pays_swap_short() -> None:
    b = swapping()
    b.place("market", "sell", at(7, 12))
    b.on_bar(at(7, 12), *FLAT)
    b.close(at(7, 23))
    b.on_bar(at(8, 1), *FLAT)  # Tuesday (2) ends at Wednesday 00:00: 2.1 x 1 lot
    assert b.trades[0].swap == 2.1


def test_friday_into_monday_charges_friday_only() -> None:
    b = swapping()
    hold(b, at(10, 22), at(13, 1))  # Sat 00:00 ends Fri (5); Sat and Sun end no swap day
    assert b.trades[0].swap == -7.5


def test_a_partial_close_before_the_day_ends_leaves_the_open_volume_to_pay() -> None:
    b = Broker(EURUSD, 2.0, CostSettings(0), terms_at=lambda t: TERMS, rule=UTC_RULE)
    b.place("market", "buy", at(7, 10))
    b.on_bar(at(7, 10), *FLAT)
    b.close(at(7, 11), 1.0)
    b.on_bar(at(7, 12), *FLAT)  # 1 lot left when Tuesday (2) ends
    b.close(at(8, 1))
    b.on_bar(at(8, 2), *FLAT)
    assert b.trades[0].swap == -7.5


def test_each_day_uses_the_terms_valid_then() -> None:
    asked: list[datetime] = []

    def terms_at(t: datetime) -> Terms:
        asked.append(t)
        return TERMS if t < at(8) else Terms(1, -1.0, 2.1, 3, 0, 100_000.0, False)

    b = swapping(terms_at)
    hold(b, at(6, 12), at(8, 12))  # Monday (1) ends at Tue 00:00, Tuesday (2) at Wed 00:00
    assert asked == [at(6, 12), at(7), at(8)]  # the entry's margin check, then each day end
    assert b.trades[0].swap == -8.5  # -7.5 then -1.0


def test_swap_mode_0_and_no_terms_charge_no_swap() -> None:
    zero = Terms(0, -7.5, 2.1, 3, 0, 100_000.0, False)
    for b in (swapping(lambda t: zero), Broker(EURUSD, 1.0, CostSettings(0))):
        hold(b, at(8, 23), at(9, 1))
        assert b.trades[0].swap == 0.0


def test_a_position_opened_at_the_day_end_does_not_pay_for_it() -> None:
    b = swapping()
    b.place("market", "buy", at(9, 0))
    b.on_bar(at(9, 0), *FLAT)  # fills at Thursday 00:00: not before the day end
    b.close(at(9, 1))
    b.on_bar(at(9, 2), *FLAT)
    assert b.trades[0].swap == 0.0


def test_swap_and_commission_are_part_of_usd() -> None:
    b = Broker(
        EURUSD,
        1.0,
        CostSettings(0, commission_per_lot=3.5),
        terms_at=lambda t: TERMS,
        rule=UTC_RULE,
    )
    b.place("market", "buy", at(7, 10))
    b.on_bar(at(7, 10), *FLAT)
    b.close(at(8, 1))
    b.on_bar(at(8, 2), 1.10100, 1.10100, 1.10100, 1.10100)  # +90 points; Tuesday (2): -7.5
    [trade] = b.trades
    assert (trade.points, trade.commission, trade.swap, trade.usd) == (100.0, -7.0, -7.5, 85.5)


# margin (AC-13)

FOREX = Terms(0, 0.0, 0.0, 3, 0, 100_000.0, False)
CFD = Terms(0, 0.0, 0.0, 3, 4, 100.0, False)


def test_margin_of_mode_0_is_lots_times_contract_size_over_leverage() -> None:
    assert margin(FOREX, 1.0, 1.1, 100) == 1000.0
    assert margin(FOREX, 0.5, 1.1, 30) == pytest.approx(1666.6666666667)
    assert margin(Terms(0, 0.0, 0.0, 3, 0, 100_000.0, True), 1.0, 1.1, 100) == pytest.approx(1100.0)


def test_margin_of_mode_4_follows_the_price() -> None:
    assert margin(CFD, 2.0, 2000.0, 100) == 4000.0  # 2 x 100 x 2000 / 100


# the account and the margin check (AC-14–AC-16, AC-18)


def margined(balance: float, leverage: int = 100, spread: int = 0, commission_: float = 0.0):
    return Broker(
        EURUSD,
        1.0,
        CostSettings(spread, commission_per_lot=commission_),
        terms_at=lambda t: FOREX,
        rule=UTC_RULE,
        account=AccountSettings(balance, leverage),
    )


def rejections(b: Broker) -> list[str | None]:
    return [e.reason for e in b.events if e.event == "rejected"]


def test_account_of_a_flat_broker_is_the_balance() -> None:
    assert margined(10_000.0).account == AccountInfo(10_000.0, 10_000.0, 0.0, 10_000.0)


def test_account_of_an_open_long_uses_the_bid_close_and_the_commission() -> None:
    b = margined(10_000.0, commission_=3.5)
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)
    b.on_bar(m(1), 1.10100, 1.10100, 1.10100, 1.10100)  # bid close +100 points = +100 USD
    acc = b.account
    assert acc.balance == 10_000.0
    assert acc.equity == pytest.approx(10_096.5)  # +100 less the 3.5 entry commission
    assert acc.margin == pytest.approx(1000.0)
    assert acc.free_margin == pytest.approx(9096.5)


def test_account_of_an_open_short_uses_the_ask_close() -> None:
    b = margined(10_000.0, spread=10)
    b.place("market", "sell", m(0))
    b.on_bar(m(0), *FLAT)  # sold at the bid open 1.10000
    # last close 1.10000 on the bid, 1.10010 on the ask: -10 points on 1 lot
    assert b.account.equity == pytest.approx(9990.0)
    assert b.account.free_margin == pytest.approx(8990.0)


def test_account_balance_adds_the_usd_of_closed_trades() -> None:
    b = margined(10_000.0)
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)
    b.close(m(0))
    b.on_bar(m(1), 1.10200, 1.10200, 1.10200, 1.10200)  # long closes at 1.10200: +200 USD
    assert b.account == AccountInfo(10_200.0, 10_200.0, 0.0, 10_200.0)


def test_account_counts_swaps_and_the_result_of_a_partial_close() -> None:
    b = Broker(
        EURUSD,
        2.0,
        CostSettings(0),
        terms_at=lambda t: TERMS,
        rule=UTC_RULE,
        account=AccountSettings(10_000.0, 100),
    )
    b.place("market", "buy", at(7, 10))
    b.on_bar(at(7, 10), *FLAT)
    b.close(at(7, 11), 1.0)
    b.on_bar(at(7, 11), 1.10100, 1.10100, 1.10100, 1.10100)  # 1 lot closed at +100 USD
    b.on_bar(at(8, 1), 1.10100, 1.10100, 1.10100, 1.10100)  # Tuesday (2) ended: -7.5 on 1 lot
    acc = b.account
    assert acc.balance == 10_000.0  # the position is not a closed trade yet
    assert acc.equity == pytest.approx(10_000.0 + 100.0 + 100.0 - 7.5)  # exit + floating + swap
    assert acc.margin == pytest.approx(1000.0)


def test_an_entry_needing_exactly_the_free_margin_fills() -> None:
    b = margined(1000.0)  # 1 lot at 1:100 needs 1000
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)
    assert b.position is not None
    assert rejections(b) == []


def test_an_entry_above_the_free_margin_is_rejected_and_not_retried() -> None:
    b = margined(999.0)
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)
    b.on_bar(m(1), *FLAT)
    assert b.position is None and b.pending == []
    assert rejections(b) == ["insufficient_margin"]


def test_leverage_1_rejects_every_entry_of_a_small_account() -> None:
    b = margined(50_000.0, leverage=1)  # 1 lot needs 100,000
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)
    assert rejections(b) == ["insufficient_margin"] and b.trades == []


def test_a_scale_in_is_checked_against_the_free_margin_after_the_first_fill() -> None:
    b = margined(1500.0)
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)  # used 1000, free 500
    b.place("market", "buy", m(1), volume=0.6)  # needs 600
    b.place("market", "buy", m(1), volume=0.5)  # needs exactly 500
    b.on_bar(m(1), *FLAT)
    assert rejections(b) == ["insufficient_margin"]
    assert b.position is not None and b.position.volume == 1.5


def test_a_pending_entry_refused_for_margin_leaves_its_oco_group() -> None:
    b = margined(500.0)
    b.place("limit", "buy", m(0), price=1.09999, oco="g")
    other = b.place("limit", "buy", m(0), price=1.0, oco="g")
    b.on_bar(m(0), *FLAT)
    assert rejections(b) == ["insufficient_margin"]
    assert [o.id for o in b.pending] == [other]


def test_exits_are_never_refused_for_margin() -> None:
    b = margined(1000.0)
    b.place("market", "buy", m(0), sl=1.09500)
    b.on_bar(m(0), *FLAT)
    b.on_bar(m(1), 1.09400, 1.09400, 1.09400, 1.09400)  # the stop loss fills at the open
    [trade] = b.trades
    assert (trade.exit_reason, trade.exit_price, trade.usd) == ("stop_loss", 1.09400, -600.0)
    c = margined(1000.0)
    c.place("market", "buy", m(0))
    c.on_bar(m(0), *FLAT)
    c.on_bar(m(1), 1.08000, 1.08000, 1.08000, 1.08000)  # equity 1000 - 2000: free margin < 0
    assert c.account.free_margin < 0
    c.close(m(1))
    c.on_bar(m(2), 1.08000, 1.08000, 1.08000, 1.08000)
    assert [t.exit_reason for t in c.trades] == ["signal"] and rejections(c) == []


def test_the_balance_may_go_below_0_and_later_entries_are_rejected() -> None:
    b = margined(1000.0)
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)
    b.close(m(0))
    b.on_bar(m(1), 1.09000, 1.09000, 1.09000, 1.09000)  # -1000 USD
    assert b.account.balance == 0.0
    b.place("market", "buy", m(2))
    b.on_bar(m(2), 1.09000, 1.09000, 1.09000, 1.09000)
    assert rejections(b) == ["insufficient_margin"]


def test_without_terms_no_margin_is_checked() -> None:
    b = Broker(EURUSD, 1.0, CostSettings(0), account=AccountSettings(1.0, 1))
    b.place("market", "buy", m(0))
    b.on_bar(m(0), *FLAT)
    assert b.position is not None
    assert b.account.margin == 0.0


def test_a_mode_4_entry_checks_the_margin_at_its_fill_price() -> None:
    b = Broker(
        Instrument("XAUUSD", 2, 100.0, "USD"),
        1.0,
        CostSettings(0),
        terms_at=lambda t: CFD,
        rule=UTC_RULE,
        account=AccountSettings(1999.0, 100),  # 1 lot at 2000 needs 100 x 2000 / 100 = 2000
    )
    b.place("market", "buy", m(0))
    b.on_bar(m(0), 2000.0, 2000.0, 2000.0, 2000.0)
    assert rejections(b) == ["insufficient_margin"]


# AC-12, AC-17: the first row valid in the run's period with a mode not supported yet

SYMBOL = "EURUSD"
START, END = datetime(2025, 1, 1, tzinfo=UTC), datetime(2025, 7, 1, tzinfo=UTC)


def row(valid_from: datetime, **values: object) -> dict:
    return {
        "symbol": SYMBOL,
        "valid_from": valid_from,
        "swap_mode": 1,
        "calc_mode": 0,
        "margin_initial": 0.0,
        "currency_base": "EUR",
        "currency_profit": "USD",
        "currency_margin": "EUR",
    } | values


def test_supported_rows_give_no_text() -> None:
    rows = [
        row(at(1)),
        row(at(2), swap_mode=0, calc_mode=4, currency_margin="USD", currency_base="XAU"),
        row(at(3), currency_margin="USD"),
    ]
    assert unsupported(SYMBOL, rows, START, END) is None
    assert unsupported(SYMBOL, [], START, END) is None


@pytest.mark.parametrize(
    ("values", "text"),
    [
        ({"swap_mode": 2}, "EURUSD: swap mode 2 is not supported yet"),
        ({"swap_mode": 5}, "EURUSD: swap mode 5 is not supported yet"),
        ({"calc_mode": 1}, "EURUSD: margin calc mode 1 is not supported yet"),
        ({"calc_mode": 3}, "EURUSD: margin calc mode 3 is not supported yet"),
        ({"margin_initial": 0.5}, "EURUSD: fixed margin per lot is not supported yet"),
        ({"currency_margin": "GBP"}, "EURUSD: margin in GBP is not supported yet"),
        # the base currency counts only with calc mode 0 and profit in USD
        (
            {"calc_mode": 4, "currency_margin": "EUR"},
            "EURUSD: margin in EUR is not supported yet",
        ),
        (
            {"currency_profit": "GBP", "currency_margin": "EUR"},
            "EURUSD: margin in EUR is not supported yet",
        ),
    ],
)
def test_each_unsupported_value_is_named(values: dict, text: str) -> None:
    assert unsupported(SYMBOL, [row(at(1), **values)], START, END) == text


def test_the_checks_run_in_the_order_swap_calc_fixed_currency() -> None:
    every = {"swap_mode": 2, "calc_mode": 1, "margin_initial": 1.0, "currency_margin": "GBP"}
    assert unsupported(SYMBOL, [row(at(1), **every)], START, END) == (
        "EURUSD: swap mode 2 is not supported yet"
    )
    del every["swap_mode"]
    assert unsupported(SYMBOL, [row(at(1), **every)], START, END) == (
        "EURUSD: margin calc mode 1 is not supported yet"
    )
    del every["calc_mode"]
    assert unsupported(SYMBOL, [row(at(1), **every)], START, END) == (
        "EURUSD: fixed margin per lot is not supported yet"
    )


def test_a_row_counts_only_while_it_is_valid_in_the_period() -> None:
    bad = row(datetime(2025, 3, 1, tzinfo=UTC), swap_mode=2)
    good_before = row(datetime(2024, 1, 1, tzinfo=UTC))
    good_after = row(datetime(2025, 4, 1, tzinfo=UTC))
    # valid 2025-03-01 .. 2025-04-01, inside the period
    assert unsupported(SYMBOL, [good_before, bad, good_after], START, END) is not None
    # replaced before the period starts
    assert (
        unsupported(SYMBOL, [good_before, bad, good_after], datetime(2025, 4, 1, tzinfo=UTC), END)
        is None
    )
    # valid from the period's end: not in the period (the end is excluded)
    assert unsupported(SYMBOL, [good_before, bad], START, datetime(2025, 3, 1, tzinfo=UTC)) is None
    # the last row's validity has no end
    assert (
        unsupported(
            SYMBOL,
            [good_before, bad],
            datetime(2030, 1, 1, tzinfo=UTC),
            datetime(2030, 2, 1, tzinfo=UTC),
        )
        is not None
    )


def test_the_earliest_row_also_covers_the_time_before_it() -> None:
    bad = row(datetime(2026, 1, 1, tzinfo=UTC), swap_mode=2)
    assert unsupported(SYMBOL, [bad], START, END) is not None
    # but a later good row ends it
    later = row(datetime(2024, 6, 1, tzinfo=UTC))
    assert unsupported(SYMBOL, [later, bad], START, END) is None


def test_the_first_row_by_valid_from_is_named_whatever_the_input_order() -> None:
    early = row(datetime(2024, 1, 1, tzinfo=UTC), swap_mode=2)
    late = row(datetime(2025, 3, 1, tzinfo=UTC), calc_mode=1)
    expected = "EURUSD: swap mode 2 is not supported yet"
    assert unsupported(SYMBOL, [late, early], START, END) == expected


def test_terms_takes_the_swap_and_contract_fields_and_flags_a_base_currency_margin() -> None:
    from backtester.app.specs import terms

    row = {
        "swap_mode": 1,
        "swap_long": -7.5,
        "swap_short": 2.1,
        "swap_rollover3days": 3,
        "calc_mode": 0,
        "contract_size": 100_000.0,
        "currency_base": "EUR",
        "currency_margin": "EUR",
    }
    assert terms(row) == Terms(1, -7.5, 2.1, 3, 0, 100_000.0, True)
    assert terms(row | {"currency_margin": "USD"}).margin_in_base is False
    usd_base = row | {"currency_base": "USD", "currency_margin": "USD"}
    assert terms(usd_base).margin_in_base is False
