"""The discipline rules over one account's stored trades (`A2-discipline` AC-1–AC-14)."""

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal as D
from zoneinfo import ZoneInfo

import pytest

from assistant.domain import discipline
from assistant.domain.accounts import ClosedTrade, Position, Transfer
from assistant.domain.discipline import (
    RULES,
    AccountHistory,
    DayClock,
    Evaluation,
    Setting,
    StoredPosition,
    StoredTrade,
    balance_at,
    evaluate,
    net_result,
    seen_stops,
    with_seen_stops,
)

BROKER_DAYS = DayClock(profile=ZoneInfo("UTC"), broker=None)


def at(hhmm: str, day: int = 2) -> datetime:
    """A naive broker time on 2026-03-<day>, as stored."""
    hours, minutes = hhmm.split(":")
    return datetime(2026, 3, day, int(hours), int(minutes))


def trade(
    opened: str,
    closed: str,
    profit: str = "10",
    *,
    day: int = 2,
    reviewed: bool = True,
    symbol: str = "EURUSD",
    side: str = "buy",
    volume: str = "1",
    open_price: str = "1.1000",
    close_price: str = "1.1010",
    stop_loss: str | None = "1.0990",
    take_profit: str | None = "1.1020",
    commission: str = "0",
    swap: str = "0",
) -> StoredTrade:
    return StoredTrade(
        ClosedTrade(
            symbol=symbol,
            side=side,  # type: ignore[arg-type]
            volume=D(volume),
            opened=at(opened, day),
            closed=at(closed, day),
            open_price=D(open_price),
            close_price=D(close_price),
            profit=D(profit),
            commission=D(commission),
            swap=D(swap),
            stop_loss=None if stop_loss is None else D(stop_loss),
            take_profit=None if take_profit is None else D(take_profit),
        ),
        reviewed=reviewed,
    )


def position(
    opened: str,
    last_seen: datetime,
    *,
    reviewed: bool = True,
    stop_loss: str | None = "1.0990",
    symbol: str = "EURUSD",
    volume: str = "1",
    open_price: str = "1.1000",
) -> StoredPosition:
    return StoredPosition(
        Position(
            symbol=symbol,
            side="buy",
            volume=D(volume),
            opened=at(opened),
            open_price=D(open_price),
            stop_loss=None if stop_loss is None else D(stop_loss),
        ),
        first_seen=last_seen,
        last_seen=last_seen,
        reviewed=reviewed,
    )


def history(
    *items: StoredTrade | StoredPosition,
    balance: str = "10000",
    transfers: tuple[Transfer, ...] = (),
) -> AccountHistory:
    return AccountHistory(
        trades=tuple(i for i in items if isinstance(i, StoredTrade)),
        positions=tuple(i for i in items if isinstance(i, StoredPosition)),
        transfers=transfers,
        balance=D(balance),
    )


def unknown_result(stored: StoredTrade) -> StoredTrade:
    """The same trade with its profit not provided, so its net result is not either."""
    return without(stored, profit=None)


def without(stored: StoredTrade, **values: object) -> StoredTrade:
    """The same trade with these fields changed, e.g. to `None` for not provided."""
    return StoredTrade(replace(stored.trade, **values), stored.reviewed)  # type: ignore[arg-type]


def lacks(result: Evaluation) -> list[tuple[str, StoredTrade | StoredPosition, str]]:
    return [(u.rule, u.subject, u.missing) for u in result.unchecked]


def only(
    rule: str, account: AccountHistory, threshold: str | None = None, days: DayClock = BROKER_DAYS
) -> Evaluation:
    """The evaluation with every rule but `rule` turned off."""
    settings = {r: Setting(on=r == rule, threshold=None) for r in RULES}
    settings[rule] = Setting(on=True, threshold=None if threshold is None else D(threshold))
    return evaluate(account, settings, days)


# AC-1 -----------------------------------------------------------------------------------


def test_dc_ac1_a_trade_losing_only_by_its_costs_counts_as_losing() -> None:
    # closed at its open price: Myfxbook's profit −0.06 is its commission (guide 4.3), a loss,
    # so the trade 5 minutes later is a revenge entry
    loss = trade("09:00", "10:00", "-0.06", commission="-0.06", reviewed=False)
    later = trade("10:05", "11:00")

    (flag,) = only("revenge_entry", history(loss, later)).flags

    assert flag.subject == later and flag.used == (loss,)


# AC-2 -----------------------------------------------------------------------------------


def test_dc_ac2_risk_is_the_stop_distance_times_money_per_price_unit() -> None:
    # money per unit |−250 ÷ (1.0950 − 1.1000)| = 50,000; risk 0.0020 × 50,000 = 100;
    # balance at open 9,750 − (−250) = 10,000 → 1 %
    buy = trade("09:00", "10:00", "-250", close_price="1.0950", stop_loss="1.0980")

    (flag,) = only("risk_per_trade", history(buy, balance="9750"), "0.5").flags

    assert flag.measured == D("1")


def test_dc_ac2_a_sell_risks_a_stop_above_its_open() -> None:
    # |100 ÷ (1.1990 − 1.2000)| = 100,000; risk 0.0030 × 100,000 = 300;
    # balance at open 10,100 − 100 = 10,000 → 3 %
    sell = trade(
        "09:00", "10:00", "100", side="sell", open_price="1.2000", close_price="1.1990",
        stop_loss="1.2030", take_profit="1.1900",
    )  # fmt: skip

    (flag,) = only("risk_per_trade", history(sell, balance="10100"), "2").flags

    assert flag.measured == D("3")


def test_dc_ac2_a_stop_at_or_past_the_open_risks_nothing() -> None:
    # spec 6.1: a stop moved to break-even or into profit → risk 0, no flag
    at_open = trade("09:00", "10:00", stop_loss="1.1000")
    in_profit = trade("11:00", "12:00", stop_loss="1.1005")

    result = only("risk_per_trade", history(at_open, in_profit), "0.1")

    assert result.flags == () and result.unchecked == ()


# AC-3 -----------------------------------------------------------------------------------


def test_dc_ac3_the_balance_at_a_time_takes_back_later_trades_and_transfers() -> None:
    # |−100 ÷ (1.0980 − 1.1000)| = 50,000; risk 0.0010 × 50,000 = 50.
    # Balance at 09:00 = 5,950 − (−100) − 300 − 1,000 − (−250) = 5,000 → risk 1 %;
    # the trade and the deposit before 09:00 are already in it.
    reviewed = trade("09:00", "12:00", "-100", close_price="1.0980", stop_loss="1.0990")
    before = trade("07:00", "08:30", "-40", reviewed=False)
    after = trade("08:00", "10:00", "300", reviewed=False)
    transfers = (
        Transfer("deposit", at("08:00"), D("200")),
        Transfer("deposit", at("10:30"), D("1000")),
        Transfer("withdrawal", at("11:00"), D("-250")),
    )
    account = history(reviewed, before, after, balance="5950", transfers=transfers)

    (flag,) = only("risk_per_trade", account, "0.5").flags

    assert flag.measured == D("1")


def test_dc_ac3_a_transfer_of_amount_not_provided_before_the_moment_leaves_the_balance_known() -> (
    None
):
    # a deposit of amount not provided the day before is already in the latest balance:
    # |−400 ÷ (1.0960 − 1.1000)| = 100,000; risk 0.0010 × 100,000 = 100;
    # balance at 09:00 and at the day's start = 10,000 − (−400) = 10,400;
    # risk 100 ÷ 10,400 > 0.5 %, day's loss 400 ÷ 10,400 > 3 %
    loss = trade("09:00", "10:00", "-400", close_price="1.0960", stop_loss="1.0990")
    deposit = (Transfer("deposit", at("07:00", day=1), None),)
    account = history(loss, transfers=deposit)

    risk = only("risk_per_trade", account, "0.5")
    daily = only("daily_loss", account)

    assert ([f.measured for f in risk.flags], lacks(risk)) == ([D(100) / D(10400) * 100], [])
    assert ([f.measured for f in daily.flags], lacks(daily)) == ([D(400) / D(10400) * 100], [])


# AC-4-----------------------------------------------------------------------------------


def test_dc_ac4_days_are_profile_days_for_an_account_with_a_broker_zone() -> None:
    # broker Athens (UTC+2), profile New York (UTC−5): broker 03-02 20:00 is NY 03-02 13:00
    # and broker 03-03 05:00 is NY 03-02 22:00, so both open on one profile day
    days = DayClock(profile=ZoneInfo("America/New_York"), broker=ZoneInfo("Europe/Athens"))
    first = trade("20:00", "20:30", reviewed=False)
    second = trade("05:00", "05:30", day=3)

    (flag,) = only("overtrading", history(first, second), "1", days).flags

    assert flag.subject == second and flag.day == date(2026, 3, 2)
    assert days.start(date(2026, 3, 3)) == datetime(2026, 3, 3, 7, 0)  # NY 00:00 = 05:00 UTC


def test_dc_ac4_days_are_broker_days_for_an_account_without_a_broker_zone() -> None:
    # spec 6.5: the same two trades fall on two broker days, so neither day passes 1
    first = trade("20:00", "20:30", reviewed=False)
    second = trade("05:00", "05:30", day=3)

    assert only("overtrading", history(first, second), "1").flags == ()


# AC-5 -----------------------------------------------------------------------------------


def test_dc_ac5_a_stop_loss_not_provided_leaves_its_rules_unchecked() -> None:
    no_value = trade("09:00", "10:00", stop_loss=None)

    result = evaluate(history(no_value), {}, BROKER_DAYS)

    assert result.flags == ()
    unchecked = {(u.rule, u.missing) for u in result.unchecked if u.subject == no_value}
    assert ("no_stop_loss", "stop loss") in unchecked
    assert ("risk_per_trade", "stop loss") in unchecked
    assert ("risk_reward", "stop loss") in unchecked


def test_dc_ac5_a_close_at_the_open_price_leaves_risk_unchecked() -> None:
    flat = trade("09:00", "10:00", "0", close_price="1.1000")

    result = only("risk_per_trade", history(flat))

    assert result.flags == ()
    assert [(u.rule, u.missing) for u in result.unchecked] == [
        ("risk_per_trade", "close price equals open price")
    ]


def test_dc_ac5_a_take_profit_not_provided_leaves_risk_reward_unchecked() -> None:
    result = only("risk_reward", history(trade("09:00", "10:00", take_profit=None)))

    assert result.flags == () and [u.missing for u in result.unchecked] == ["take profit"]


def test_dc_ac5_a_risk_without_the_balance_at_the_open_is_not_checked() -> None:
    # a deposit of amount not provided after the open, or a balance at the open of
    # −100 − 10 = −110: no balance to take a share of
    buy = trade("09:00", "10:00")
    unknown_deposit = (Transfer("deposit", at("09:30"), None),)

    for account in (history(buy, transfers=unknown_deposit), history(buy, balance="-100")):
        result = only("risk_per_trade", account)
        assert (result.flags, lacks(result)) == ((), [("risk_per_trade", buy, "balance")])


def test_dc_ac5_revenge_entry_is_not_checked_after_a_trade_of_unknown_result() -> None:
    # the trade closed at 10:00 has its profit not provided: 10 minutes after it, it may have
    # been a loss within the 15-minute threshold; 20 minutes after, a loss would not count
    unknown = unknown_result(trade("09:00", "10:00", "-50", reviewed=False))
    soon = trade("10:10", "10:40")
    late = trade("10:20", "10:50")

    result = only("revenge_entry", history(unknown, soon, late))

    assert result.flags == ()  # a trade of unknown result never counts as losing
    assert lacks(result) == [("revenge_entry", soon, "profit of an earlier trade")]


def test_dc_ac5_size_after_loss_is_not_checked_when_its_reference_may_be_of_unknown_result() -> (
    None
):
    # the trade closed last before `following` opened (10:20 ≤ 10:30) has its profit not
    # provided and nothing opened after it: it may be the reference loss. With a trade opened
    # at 10:25, between its close and the open, there is no reference loss at all.
    loss, following = size_pair()
    unknown = unknown_result(trade("09:30", "10:20", "-5", reviewed=False, symbol="GBPUSD"))
    between = trade("10:25", "10:28", "5", reviewed=False, symbol="USDJPY")

    result = only("size_after_loss", history(loss, unknown, following))

    assert result.flags == ()
    assert lacks(result) == [("size_after_loss", following, "profit of an earlier trade")]
    assert only("size_after_loss", history(loss, unknown, between, following)) == Evaluation((), ())


def test_dc_ac5_losses_in_row_is_not_checked_when_a_trade_of_unknown_result_may_extend_it() -> None:
    # two losses, before them a trade of unknown result: counted as a loss the run is 3, the
    # default threshold, so not checked; with one loss the run can reach only 2
    unknown = unknown_result(trade("07:00", "07:30", "-10", reviewed=False))
    losses = [trade(f"0{8 + n}:00", f"0{8 + n}:30", "-10", reviewed=False) for n in range(2)]
    entry = trade("09:30", "10:00")

    result = only("losses_in_row", history(unknown, *losses, entry))

    assert result.flags == ()
    assert lacks(result) == [("losses_in_row", entry, "profit of an earlier trade that day")]
    assert only("losses_in_row", history(unknown, losses[1], entry)) == Evaluation((), ())


def test_dc_ac5_daily_loss_without_the_days_start_balance_is_named_on_its_first_trade() -> None:
    # a deposit of amount not provided after the day's start: no start balance; named once, on
    # the day's first reviewed trade
    old = trade("08:00", "08:30", reviewed=False)
    first = trade("09:00", "09:30")
    second = trade("10:00", "10:30")
    deposit = (Transfer("deposit", at("12:00"), None),)

    result = only("daily_loss", history(old, second, first, transfers=deposit))

    assert (result.flags, lacks(result)) == ((), [("daily_loss", first, "balance")])


def test_dc_ac5_daily_loss_names_a_close_time_not_provided() -> None:
    no_close = without(trade("09:00", "10:00"), closed=None)

    result = only("daily_loss", history(no_close))

    assert (result.flags, lacks(result)) == ((), [("daily_loss", no_close, "close time")])


def test_dc_ac5_daily_loss_names_the_result_of_a_trade_that_day_not_provided() -> None:
    # the day's start balance and its running loss both need the profit not provided;
    # named once, on the day's first reviewed trade, before or after the one that lacks it
    unknown = unknown_result(trade("09:00", "09:30", "-100", reviewed=False))
    later = trade("10:00", "10:30", "-400")
    earlier = trade("08:00", "08:30", "-400")
    own = unknown_result(trade("09:00", "09:30", "-100"))

    def named(*items: StoredTrade) -> list[tuple[str, StoredTrade | StoredPosition, str]]:
        result = only("daily_loss", history(*items))
        assert result.flags == ()
        return lacks(result)

    assert named(unknown, later) == [("daily_loss", later, "profit of an earlier trade that day")]
    assert named(earlier, unknown, later) == [
        ("daily_loss", earlier, "profit of a later trade that day")
    ]
    assert named(own, later) == [("daily_loss", own, "profit")]


def test_dc_ac5_size_after_loss_by_volume_needs_both_volumes() -> None:
    # the loss has no stop loss, so the same symbol's volumes decide: the trade's volume not
    # provided, or the loss's volume 0, leaves the rule not checked
    loss = trade("09:00", "10:00", "-200", close_price="1.0980", stop_loss="0", reviewed=False)
    no_volume = without(trade("10:30", "11:00"), volume=None)
    following = trade("10:30", "11:00")
    zero_loss = without(loss, volume=D(0))

    assert lacks(only("size_after_loss", history(loss, no_volume))) == [
        ("size_after_loss", no_volume, "volume")
    ]
    assert lacks(only("size_after_loss", history(zero_loss, following))) == [
        ("size_after_loss", following, "volume")
    ]


def test_dc_ac5_size_after_loss_on_another_symbol_names_the_risk_value_missing() -> None:
    # on another symbol only the risk % decides: the trade's stop loss or the loss's not
    # provided leaves the rule not checked, naming whose
    loss = trade("09:00", "10:00", "-200", close_price="1.0980", reviewed=False)
    no_stop = trade("10:30", "11:00", symbol="GBPUSD", stop_loss=None)
    loss_no_stop = trade(
        "09:00", "10:00", "-200", close_price="1.0980", stop_loss=None, reviewed=False
    )
    following = trade("10:30", "11:00", symbol="GBPUSD")

    assert lacks(only("size_after_loss", history(loss, no_stop))) == [
        ("size_after_loss", no_stop, "stop loss")
    ]
    assert lacks(only("size_after_loss", history(loss_no_stop, following))) == [
        ("size_after_loss", following, "stop loss of the earlier losing trade")
    ]


# AC-6 -----------------------------------------------------------------------------------


def test_dc_ac6_a_trade_or_new_position_without_a_stop_loss_is_severe() -> None:
    # a stop loss of none, as `with_seen_stops` gives a closed trade whose position showed none
    naked = trade("09:00", "10:00", stop_loss="0")
    open_naked = position("11:00", datetime(2026, 3, 2, 12, tzinfo=UTC), stop_loss="0")
    covered = trade("13:00", "14:00")

    flags = only("no_stop_loss", history(naked, open_naked, covered)).flags

    assert [(f.subject, f.severity, f.threshold, f.measured) for f in flags] == [
        (naked, "severe", None, None),
        (open_naked, "severe", None, None),
    ]


def test_dc_ac6_a_naked_position_that_later_closes_is_flagged_again_as_a_trade() -> None:
    # spec 6.7: no ticket ties the closed trade to the position flagged in an earlier batch
    seen = position("09:00", datetime(2026, 3, 2, 9, 30, tzinfo=UTC), stop_loss="0", reviewed=False)
    closed = trade("09:00", "10:00", stop_loss="0")

    (flag,) = only("no_stop_loss", history(seen, closed)).flags

    assert flag.subject == closed


# AC-7 -----------------------------------------------------------------------------------


def test_dc_ac7_a_risk_above_the_threshold_is_severe() -> None:
    # risk 1 % (as in AC-2): not above the default 1 %, above 0.99 %
    buy = trade("09:00", "10:00", "-250", close_price="1.0950", stop_loss="1.0980")
    account = history(buy, balance="9750")

    assert only("risk_per_trade", account).flags == ()
    (flag,) = only("risk_per_trade", account, "0.99").flags
    assert (flag.severity, flag.threshold, flag.measured) == ("severe", D("0.99"), D("1"))


# AC-8 -----------------------------------------------------------------------------------


def test_dc_ac8_the_close_that_passes_the_daily_loss_is_severe() -> None:
    # day start = 9,600 − (−150 − 100 − 100 − 50) = 10,000, limit 3 % = 300;
    # running −150, −250, −350 → C passes; D stays unflagged; yesterday's trade is in the start
    yesterday = trade("09:00", "10:00", "500", day=1, reviewed=False)
    a = trade("09:00", "10:00", "-150", reviewed=False)
    b = trade("10:30", "11:00", "-100")
    c = trade("11:30", "12:00", "-100")
    d = trade("12:30", "13:00", "-50")
    account = history(yesterday, d, c, b, a, balance="9600")

    (flag,) = only("daily_loss", account).flags

    assert (flag.subject, flag.severity, flag.used) == (c, "severe", (a, b))
    assert flag.day == date(2026, 3, 2)
    assert flag.measured == D("3.5")  # 350 ÷ 10,000 × 100


def test_dc_ac8_a_loss_of_exactly_the_threshold_does_not_pass() -> None:
    # day start 9,600 − (−400) = 10,000, limit 300; running −200, −300 (equal, not larger),
    # −400 → the third trade passes
    a = trade("09:00", "10:00", "-200")
    b = trade("10:30", "11:00", "-100")
    c = trade("11:30", "12:00", "-100")

    (flag,) = only("daily_loss", history(a, b, c, balance="9600")).flags

    assert flag.subject == c


def test_dc_ac8_a_passing_trade_stored_in_an_earlier_batch_is_not_flagged_again() -> None:
    # spec 6.4: the day's trades split across batches; C passed in the earlier one
    a = trade("09:00", "10:00", "-200", reviewed=False)
    c = trade("11:30", "12:00", "-200", reviewed=False)
    later = trade("12:30", "13:00", "-100")

    assert only("daily_loss", history(a, c, later, balance="9500")).flags == ()


def test_dc_ac8_each_day_of_a_batch_counts_on_its_own() -> None:
    # spec 6.5: −200 a day stays under 3 % of each day's start (10,200 and 10,000)
    monday = trade("15:00", "16:00", "-200", day=2)
    tuesday = trade("09:00", "10:00", "-200", day=3)

    assert only("daily_loss", history(monday, tuesday, balance="9800")).flags == ()


# AC-9 -----------------------------------------------------------------------------------


def test_dc_ac9_an_entry_up_to_the_threshold_after_a_loss_is_flagged() -> None:
    # spec 6.15: 15 minutes after the loss closed → flagged with the default; 16 → not
    loss = trade("09:00", "10:00", "-50", reviewed=False)
    at_15 = trade("10:15", "10:45")
    at_16 = trade("10:16", "10:50")

    flags = evaluate(history(loss, at_15), {}, BROKER_DAYS).flags
    revenge = [f for f in flags if f.rule == "revenge_entry"]

    assert [(f.subject, f.measured, f.used, f.severity) for f in revenge] == [
        (at_15, D(15), (loss,), "minor")
    ]
    assert only("revenge_entry", history(loss, at_16)).flags == ()


def test_dc_ac9_an_entry_in_the_minute_the_loss_closed_counts_as_after_it() -> None:
    # spec 6.3: times are cut to the minute, so 0 minutes is after the loss
    loss = trade("09:00", "10:00", "-50", reviewed=False)
    same_minute = trade("10:00", "10:30")

    (flag,) = only("revenge_entry", history(loss, same_minute)).flags

    assert flag.measured == D(0)


def test_dc_ac9_an_entry_after_a_win_is_not_revenge() -> None:
    win = trade("09:00", "10:00", "50", reviewed=False)

    assert only("revenge_entry", history(win, trade("10:05", "10:30"))).flags == ()


# AC-10 ----------------------------------------------------------------------------------


def size_pair() -> tuple[StoredTrade, StoredTrade]:
    # loss: |−200 ÷ −0.0020| = 100,000 × 0.0010 = 100 risk; balance at its open
    # 10,000 − (−200) − 200 = 10,000 → 1 %.
    # next: |200 ÷ 0.0010| = 200,000 × 0.0020 = 400 risk; balance at its open
    # 10,000 − 200 = 9,800 → 4.0816… %, 4.08 times the loss's
    loss = trade("09:00", "10:00", "-200", close_price="1.0980", reviewed=False)
    following = trade("10:30", "11:00", "200", close_price="1.1010", stop_loss="1.0980")
    return loss, following


def test_dc_ac10_a_bigger_risk_right_after_a_loss_is_flagged() -> None:
    loss, following = size_pair()

    (flag,) = only("size_after_loss", history(loss, following)).flags

    assert (flag.subject, flag.used, flag.severity) == (following, (loss,), "minor")
    assert flag.measured is not None and flag.measured.quantize(D("0.0001")) == D("4.0816")


def test_dc_ac10_a_trade_opened_in_between_removes_the_reference_loss() -> None:
    loss, following = size_pair()
    between = trade("10:10", "10:20", "5", reviewed=False)

    assert only("size_after_loss", history(loss, between, following)).flags == ()


def test_dc_ac10_without_a_risk_the_volume_on_the_same_symbol_decides() -> None:
    # the loss had no stop loss, so its risk % can't be computed: volume 2 > 1.5 × 1
    loss = trade("09:00", "10:00", "-200", close_price="1.0980", stop_loss="0", reviewed=False)
    bigger = trade("10:30", "11:00", volume="2")
    elsewhere = trade("10:30", "11:00", volume="2", symbol="GBPUSD")

    (flag,) = only("size_after_loss", history(loss, bigger)).flags
    assert (flag.subject, flag.measured) == (bigger, D(2))
    assert only("size_after_loss", history(loss, elsewhere)).flags == ()


def test_dc_ac10_a_reference_loss_that_risked_0_compares_volumes_on_its_symbol_only() -> None:
    # stop loss at the buy's open 1.1000, or past it at 1.1005: risk % 0 (AC-2), taken as one
    # that can't be computed; the next trade's own risk is known (stop 1.0990)
    for stop in ("1.1000", "1.1005"):
        loss = trade("09:00", "10:00", "-200", close_price="1.0980", stop_loss=stop)
        loss = replace(loss, reviewed=False)
        bigger = trade("10:30", "11:00", volume="2")  # 2 ÷ 1 = 2 > 1.5
        same = trade("10:30", "11:00", volume="1.5")  # 1.5 ÷ 1 = 1.5, not above 1.5
        elsewhere = trade("10:30", "11:00", volume="2", symbol="GBPUSD")

        (flag,) = only("size_after_loss", history(loss, bigger)).flags
        assert (flag.subject, flag.measured, flag.used) == (bigger, D(2), (loss,))
        assert only("size_after_loss", history(loss, same)) == Evaluation((), ())
        assert only("size_after_loss", history(loss, elsewhere)) == Evaluation((), ())


# AC-11 ----------------------------------------------------------------------------------


def test_dc_ac11_the_poll_that_takes_the_day_above_the_count_flags_its_earliest_trade() -> None:
    # nine trades and a position stored before the poll: 10, not above 10; the poll brings
    # two trades: 12, above, so its earliest-opened one carries the flag, with the count 12
    earlier = [trade(f"{8 + n}:00", f"{8 + n}:30", reviewed=False) for n in range(9)]
    open_one = position("17:30", datetime(2026, 3, 2, 18, tzinfo=UTC), reviewed=False)
    eleventh = trade("18:00", "18:30")
    twelfth = trade("19:00", "19:30")

    result = only("overtrading", history(*earlier, eleventh, twelfth, open_one))

    (flag,) = result.flags
    assert (flag.subject, flag.measured, flag.day, flag.severity) == (
        eleventh, D(12), date(2026, 3, 2), "minor",
    )  # fmt: skip
    assert flag.used == (*earlier, open_one, twelfth)
    assert result.due == ()


def test_dc_ac11_the_crossing_polls_earliest_trade_is_flagged_before_earlier_ones() -> None:
    # spec 6.4: ten trades 08:00–17:00 stored by an earlier poll, none flagged (10 is not
    # above 10); the next poll brings 12:15 and 19:00: 12, and 12:15 carries the flag although
    # the earlier poll holds trades opened after it
    earlier = [trade(f"{8 + n}:00", f"{8 + n}:30", reviewed=False) for n in range(10)]
    first, second = trade("12:15", "12:45"), trade("19:00", "19:30")

    (flag,) = only("overtrading", history(*earlier, second, first)).flags

    assert (flag.subject, flag.measured, flag.day) == (first, D(12), date(2026, 3, 2))
    assert flag.used == (*earlier, second)  # in open order, the flagged one left out


def test_dc_ac11_a_position_and_its_closed_trade_count_as_one() -> None:
    # spec 6.16: seen open at 17:30, closed later: ten trades, not eleven
    earlier = [trade(f"{8 + n}:00", f"{8 + n}:30", reviewed=False) for n in range(9)]
    seen = position("17:30", datetime(2026, 3, 2, 18, tzinfo=UTC), reviewed=False)
    closed = trade("17:30", "18:30")

    assert only("overtrading", history(*earlier, seen, closed)) == Evaluation((), ())


def test_dc_ac11_a_day_already_above_the_count_before_the_poll_is_not_flagged() -> None:
    # twelve trades stored without review (`asst account add`) are above 10 before the poll;
    # a new trade, opened before or after them, did not take the day above
    stored = [trade(f"{8 + n}:00", f"{8 + n}:30", reviewed=False) for n in range(12)]
    for new in (trade("20:00", "20:30"), trade("07:00", "07:30")):
        assert only("overtrading", history(*stored, new)) == Evaluation((), ())
    # five trades stored by earlier polls and the threshold lowered to 4 since: 5 is above 4
    # by the threshold in force at this check, so the sixth is not flagged either
    five = [trade(f"{8 + n}:00", f"{8 + n}:30", reviewed=False) for n in range(5)]
    assert only("overtrading", history(*five, trade("14:00", "14:30")), "4").flags == ()


def test_dc_ac11_the_closed_trade_of_a_position_stored_earlier_did_not_pass_the_count() -> None:
    # ten trades and a position opened at 07:00, all stored without review, are 11 already;
    # the position's closed trade arrives: still 11 (spec 6.16), and it made nothing pass
    stored = [trade(f"{8 + n}:00", f"{8 + n}:30", reviewed=False) for n in range(10)]
    seen = position("07:00", datetime(2026, 3, 2, 18, tzinfo=UTC), reviewed=False)
    closed = trade("07:00", "07:30")

    assert only("overtrading", history(*stored, seen, closed)) == Evaluation((), ())


def test_dc_ac11_a_crossing_poll_with_a_known_positions_trade_flags_that_trade() -> None:
    # threshold 2: P (07:00) seen earlier and B (09:00) stored earlier are 2; the poll brings
    # P's closed trade T and a new position Q (08:00, GBPUSD): 3, above 2. The poll stores a
    # closed trade of the day, T, so T carries the flag
    seen = position("07:00", datetime(2026, 3, 2, 12, tzinfo=UTC), reviewed=False)
    closed = trade("07:00", "07:30")
    new = position("08:00", datetime(2026, 3, 2, 12, tzinfo=UTC), symbol="GBPUSD")
    stored = trade("09:00", "09:30", reviewed=False)

    (flag,) = only("overtrading", history(seen, closed, new, stored), "2").flags

    assert (flag.subject, flag.measured, flag.used) == (closed, D(3), (new, stored))


def test_dc_ac11_a_later_pending_batchs_position_does_not_make_an_older_one_cross() -> None:
    # the checked batch brings ten trades; a position opened that day is first seen by a later
    # batch still pending: it has not arrived yet, so 10 is not above 10 and nothing is due
    new = [trade(f"{8 + n}:00", f"{8 + n}:30") for n in range(10)]
    pending = replace(position("18:00", datetime(2026, 3, 2, 18, 30, tzinfo=UTC)), later=True)
    pending = replace(pending, reviewed=False)

    assert only("overtrading", history(*new, pending)) == Evaluation((), (), ())


def test_dc_ac11_a_poll_of_only_positions_leaves_the_flag_due_for_the_next_closed_trade() -> None:
    # spec 6.16: ten trades stored earlier; the poll brings only a position opened at 18:00:
    # 11, above 10, but no closed trade of the day to flag, so the day is due
    earlier = [trade(f"{8 + n}:00", f"{8 + n}:30", reviewed=False) for n in range(10)]
    day = date(2026, 3, 2)
    seen = position("18:00", datetime(2026, 3, 2, 18, 30, tzinfo=UTC))

    assert only("overtrading", history(*earlier, seen)) == Evaluation((), (), (day,))

    # the next poll brings the position's own closed trade: it carries the flag, count 11
    known = replace(seen, reviewed=False)
    own = trade("18:00", "19:00")
    result = evaluate(history(*earlier, known, own), only_overtrading(), BROKER_DAYS, (day,))
    assert [(f.subject, f.measured, f.used) for f in result.flags] == [(own, D(11), tuple(earlier))]
    assert result.due == ()

    # or its earliest-opened closed trade of the day, here one opened at 07:00: count 12
    early = trade("07:00", "07:30")
    result = evaluate(history(*earlier, known, own, early), only_overtrading(), BROKER_DAYS, (day,))
    assert [(f.subject, f.measured) for f in result.flags] == [(early, D(12))]

    # a poll that brings no closed trade of the day leaves it due
    other = trade("09:00", "09:30", day=3)
    assert evaluate(history(*earlier, known, other), {}, BROKER_DAYS, (day,)).due == (day,)


def test_dc_ac11_a_due_day_ends_at_the_next_closed_trade_even_without_a_flag() -> None:
    # the due day's next closed trade comes with the rule off, or with the threshold raised
    # to 12 (11 is not above 12): no flag, and the day is no longer due
    earlier = [trade(f"{8 + n}:00", f"{8 + n}:30", reviewed=False) for n in range(10)]
    known = position("18:00", datetime(2026, 3, 2, 18, 30, tzinfo=UTC), reviewed=False)
    own = trade("18:00", "19:00")
    account = history(*earlier, known, own)
    day = date(2026, 3, 2)
    off = {"overtrading": Setting(on=False, threshold=None)}

    assert evaluate(account, off, BROKER_DAYS, (day,)) == Evaluation((), ())
    raised = {**only_overtrading(), "overtrading": Setting(on=True, threshold=D(12))}
    assert evaluate(account, raised, BROKER_DAYS, (day,)) == Evaluation((), ())


def test_dc_ac11_a_stored_position_stands_for_one_of_two_identical_closed_trades() -> None:
    # nine trades and a position (17:30) stored earlier: 10, not above 10; the poll brings two
    # equal closed trades of the position's match key: one is the position's, the other is a
    # new trade, so 11, above 10, and the earlier-listed of the two carries the flag
    earlier = [trade(f"{8 + n}:00", f"{8 + n}:30", reviewed=False) for n in range(9)]
    seen = position("17:30", datetime(2026, 3, 2, 18, tzinfo=UTC), reviewed=False)
    one, two = trade("17:30", "18:30"), trade("17:30", "18:30")

    (flag,) = only("overtrading", history(*earlier, seen, one, two)).flags

    assert flag.subject is one
    assert (flag.measured, flag.day) == (D(11), date(2026, 3, 2))
    assert len(flag.used) == 10 and flag.used[-1] is two


def test_dc_ac11_identical_open_positions_each_count_for_the_day() -> None:
    # nine trades stored earlier; the poll brings two equal open positions (one state lists
    # both): 11, above 10, with no closed trade to flag, so the day is due
    earlier = [trade(f"{8 + n}:00", f"{8 + n}:30", reviewed=False) for n in range(9)]
    twins = [position("18:00", datetime(2026, 3, 2, 18, 30, tzinfo=UTC)) for _ in range(2)]

    result = only("overtrading", history(*earlier, *twins))

    assert result == Evaluation((), (), (date(2026, 3, 2),))


def only_overtrading() -> dict[str, Setting]:
    return {r: Setting(on=r == "overtrading", threshold=None) for r in RULES}


# AC-12 ----------------------------------------------------------------------------------


def test_dc_ac12_a_trade_opened_with_too_many_positions_open_is_flagged() -> None:
    # three trades open 09:00–12:00, the fourth opens at 10:00: 4 > 3
    running = [trade("09:00", "12:00", reviewed=False) for _ in range(2)]
    third = trade("09:30", "12:00", reviewed=False, volume="2")
    fourth = trade("10:00", "11:00", volume="3")

    (flag,) = only("open_positions", history(*running, third, fourth)).flags

    assert (flag.subject, flag.measured, flag.severity) == (fourth, D(4), "minor")
    assert set(flag.used) == {*running, third}


def test_dc_ac12_a_trade_closed_in_the_minute_another_opens_does_not_overlap() -> None:
    running = [trade("09:00", "12:00", reviewed=False) for _ in range(2)]
    closing = trade("09:30", "10:00", reviewed=False, volume="2")

    assert only("open_positions", history(*running, closing, trade("10:00", "11:00"))).flags == ()


def test_dc_ac12_an_unmatched_position_is_open_until_the_last_state_shows_it() -> None:
    # spec 6.17: last shown at 09:30 (UTC, taken as broker time without a broker zone)
    running = [trade("08:00", "12:00", reviewed=False) for _ in range(2)]
    gone = position("08:30", datetime(2026, 3, 2, 9, 30, tzinfo=UTC), reviewed=False)
    inside = trade("09:00", "09:45", volume="3")
    after = trade("10:00", "11:00", volume="4")

    flags = only("open_positions", history(*running, gone, inside, after)).flags

    assert [(f.subject, f.measured) for f in flags] == [(inside, D(4))]


def test_dc_ac12_a_new_position_counts_its_matching_trade_once() -> None:
    # spec 6.16 and a newly seen position as the subject: its own later close is not another
    running = [trade("08:00", "12:00", reviewed=False, volume=str(n + 2)) for n in range(3)]
    new = position("09:00", datetime(2026, 3, 2, 9, 30, tzinfo=UTC))
    its_close = trade("09:00", "11:00", reviewed=False)

    (flag,) = only("open_positions", history(*running, new, its_close)).flags

    assert (flag.subject, flag.measured) == (new, D(4))


def test_dc_ac12_identical_open_positions_are_each_a_position() -> None:
    # four equal positions opened at 09:00, newly seen in one state: each opens while, counting
    # it, 4 are open, above 3, so each is flagged with the other three
    last = datetime(2026, 3, 2, 12, tzinfo=UTC)
    four = [position("09:00", last) for _ in range(4)]

    flags = only("open_positions", history(*four), "3").flags

    assert [(f.subject, f.measured) for f in flags] == [(p, D(4)) for p in four]
    for flag, subject in zip(flags, four, strict=True):
        assert flag.subject is subject
        assert len(flag.used) == 3 and all(u is not subject for u in flag.used)

    # one of them left the states at 09:30 and its closed trade 09:00–09:30 is stored: the
    # trade stands for that one position only, so each still counts 4, not 5
    gone = replace(four[3], last_seen=datetime(2026, 3, 2, 9, 30, tzinfo=UTC))
    closed = trade("09:00", "09:30", reviewed=False)

    flags = only("open_positions", history(*four[:3], gone, closed), "3").flags

    assert [(f.subject, f.measured) for f in flags] == [(p, D(4)) for p in (*four[:3], gone)]
    assert closed not in flags[3].used  # its own close


# AC-13 ----------------------------------------------------------------------------------


def test_dc_ac13_a_take_profit_closer_than_the_stop_is_flagged() -> None:
    # |1.1005 − 1.1000| ÷ |1.1000 − 1.0990| = 0.5 < 1.0; 1.1010 gives 1.0, not below
    close_target = trade("09:00", "10:00", take_profit="1.1005")
    even = trade("11:00", "12:00", take_profit="1.1010")

    (flag,) = only("risk_reward", history(close_target, even)).flags

    assert (flag.subject, flag.measured, flag.severity) == (close_target, D("0.5"), "minor")


def test_dc_ac13_no_take_profit_or_a_stop_past_the_open_is_not_checked() -> None:
    # spec 6.1: a stop moved into profit sits on the take profit's side → R:R not checked
    no_target = trade("09:00", "10:00", take_profit="0")
    moved_stop = trade("11:00", "12:00", stop_loss="1.1005", take_profit="1.1007")

    result = only("risk_reward", history(no_target, moved_stop))

    assert result.flags == () and result.unchecked == ()


# AC-14 ----------------------------------------------------------------------------------


def test_dc_ac14_an_entry_after_three_losses_in_a_row_is_flagged() -> None:
    # spec 6.3: opened in the minute the third loss closed counts as after it
    losses = [trade(f"0{7 + n}:00", f"0{7 + n}:30", "-10", reviewed=False) for n in range(3)]
    entry = trade("09:30", "10:00")

    (flag,) = only("losses_in_row", history(*losses, entry)).flags

    assert (flag.subject, flag.measured, flag.used, flag.severity) == (
        entry, D(3), tuple(losses), "minor",
    )  # fmt: skip


def test_dc_ac14_a_trade_with_net_zero_ends_the_run() -> None:
    # spec 6.6: net 0 is not losing
    first = trade("07:00", "07:30", "-10", reviewed=False)
    even = trade("07:40", "07:50", "0", commission="-7", swap="-3", reviewed=False)
    rest = [trade(f"0{8 + n}:00", f"0{8 + n}:30", "-10", reviewed=False) for n in range(2)]

    assert only("losses_in_row", history(first, even, *rest, trade("09:30", "10:00"))).flags == ()


def test_dc_ac14_losses_of_the_day_before_do_not_count() -> None:
    yesterday = trade("23:00", "23:30", "-10", day=1, reviewed=False)
    today = [trade(f"0{7 + n}:00", f"0{7 + n}:30", "-10", reviewed=False) for n in range(2)]

    assert only("losses_in_row", history(yesterday, *today, trade("09:30", "10:00"))).flags == ()


# AC-16, AC-17, AC-18, AC-20: what `evaluate` itself holds of them -------------------------


def test_dc_ac16_day_rules_flag_once_per_day_within_one_call() -> None:
    # 3 new trades with threshold 1: the day goes from 0 to 3, one flag on the earliest
    # (AC-11); losses −200 each on 10,000 start with threshold 1 %: only the first passes
    trades = [trade(f"0{7 + n}:00", f"0{7 + n}:30", "-200") for n in range(3)]
    account = history(*trades, balance="9400")

    assert [f.subject for f in only("overtrading", account, "1").flags] == [trades[0]]
    assert [f.subject for f in only("daily_loss", account, "1").flags] == [trades[0]]


def test_dc_ac17_only_reviewed_subjects_are_flagged_or_named() -> None:
    old = trade("09:00", "10:00", stop_loss="0", reviewed=False)
    old_missing = trade("11:00", "12:00", stop_loss=None, reviewed=False)
    old_position = position(
        "13:00", datetime(2026, 3, 2, 14, tzinfo=UTC), stop_loss="0", reviewed=False
    )

    assert evaluate(history(old, old_missing, old_position), {}, BROKER_DAYS) == Evaluation((), ())


def test_dc_ac18_a_rule_turned_off_raises_and_names_nothing() -> None:
    naked = trade("09:00", "10:00", stop_loss="0")
    missing = trade("11:00", "12:00", stop_loss=None)
    off = {"no_stop_loss": Setting(on=False, threshold=None)}

    result = evaluate(history(naked, missing), off, BROKER_DAYS)

    assert all(f.rule != "no_stop_loss" for f in result.flags)
    assert all(u.rule != "no_stop_loss" for u in result.unchecked)


def test_dc_ac20_the_catalogue_holds_each_rule_with_its_severity_default_and_range() -> None:
    # severities D-3, defaults AC-6–AC-14, ranges AC-20
    table = {r.id: (r.severity, r.default, r.low, r.high) for r in RULES.values()}

    assert table == {
        "no_stop_loss": ("severe", None, None, None),
        "risk_per_trade": ("severe", D("1"), D("0.1"), D("20")),
        "daily_loss": ("severe", D("3"), D("0.5"), D("50")),
        "revenge_entry": ("minor", D("15"), D("1"), D("1440")),
        "size_after_loss": ("minor", D("1.5"), D("1.1"), D("10")),
        "overtrading": ("minor", D("10"), D("1"), D("200")),
        "open_positions": ("minor", D("3"), D("1"), D("100")),
        "risk_reward": ("minor", D("1.0"), D("0.1"), D("10")),
        "losses_in_row": ("minor", D("3"), D("2"), D("20")),
    }
    assert {r.id for r in RULES.values() if r.whole} == {
        "revenge_entry", "overtrading", "open_positions", "losses_in_row",
    }  # fmt: skip


# A2-closed-trade-values AC-7–AC-9: net result and risk without the swap -------------------


def test_ct_ac7_the_net_result_leaves_out_the_swap() -> None:
    # profit 0.18, commission 0 and swap −0.26 give 0.18, which is not losing
    swapped = trade("09:00", "10:00", "0.18", swap="-0.26", reviewed=False)
    later = trade("10:05", "11:00")

    assert net_result(swapped.trade) == D("0.18")
    assert only("revenge_entry", history(swapped, later)) == Evaluation((), ())
    assert net_result(ClosedTrade(profit=D("0.18"), commission=D("0"), swap=None)) == D("0.18")
    assert net_result(ClosedTrade(commission=D("0"), swap=D("0"))) is None


def test_ct_ac7_a_profit_that_holds_the_commission_is_the_net_result() -> None:
    # guide 4.3: Myfxbook's profit includes the commission, so it is not added again
    assert discipline.PROFIT_HAS_COMMISSION
    assert net_result(ClosedTrade(profit=D("0.18"), commission=D("-0.06"))) == D("0.18")
    assert net_result(ClosedTrade(profit=D("0.18"), commission=None)) == D("0.18")


def test_ct_ac7_a_profit_without_the_commission_adds_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discipline, "PROFIT_HAS_COMMISSION", False)
    unknown = unknown_result(trade("09:00", "10:00", "-50", reviewed=False))
    no_commission = without(unknown, profit=D("-50"), commission=None)
    soon = trade("10:10", "10:40")

    assert net_result(ClosedTrade(profit=D("0.18"), commission=D("-0.06"))) == D("0.12")
    assert net_result(no_commission.trade) is None
    assert lacks(only("revenge_entry", history(no_commission, soon))) == [
        ("revenge_entry", soon, "commission of an earlier trade")
    ]


def risky(profit: str, close_price: str, commission: str = "0", swap: str = "-0.26") -> StoredTrade:
    """A buy opened at 1.10000 with its stop loss 0.00100 below: 1 % of a balance of 100 at
    its open when its price move is worth 1,000 per price unit."""
    return trade(
        "09:00", "10:00", profit, open_price="1.10000", close_price=close_price,
        stop_loss="1.09900", take_profit="1.10200", commission=commission, swap=swap,
    )  # fmt: skip


def test_ct_ac8_the_risk_takes_the_price_move_from_the_profit_without_the_swap() -> None:
    # profit 0.18 and swap −0.26 count as 0.44 over 0.00044: 1,000 per unit, risk 1.00;
    # balance at its open 100.18 − 0.18 = 100 → 1 %
    (flag,) = only(
        "risk_per_trade", history(risky("0.18", "1.10044"), balance="100.18"), "0.5"
    ).flags

    assert flag.measured == D("1")


def test_ct_ac8_a_profit_that_holds_the_commission_counts_without_it() -> None:
    # 0.18 + 0.26 + 0.06 = 0.50 over 0.00050: 1,000 per unit → 1 %
    buy = risky("0.18", "1.10050", commission="-0.06")

    (flag,) = only("risk_per_trade", history(buy, balance="100.18"), "0.5").flags

    assert flag.measured == D("1")


def test_ct_ac8_a_profit_without_the_commission_counts_with_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 0.18 + 0.26 = 0.44 over 0.00044 → 1,000 per unit; net 0.18 − 0.06 = 0.12, so the
    # balance at its open is 100.12 − 0.12 = 100 → 1 %
    monkeypatch.setattr(discipline, "PROFIT_HAS_COMMISSION", False)
    buy = risky("0.18", "1.10044", commission="-0.06")

    (flag,) = only("risk_per_trade", history(buy, balance="100.12"), "0.5").flags

    assert flag.measured == D("1")


def test_ct_ac8_a_swap_or_commission_not_provided_leaves_the_risk_unchecked() -> None:
    # spec 6.7: the net result is still known, the price move is not
    no_swap = without(risky("0.18", "1.10044"), swap=None)
    no_commission = without(risky("0.18", "1.10044"), commission=None)

    for buy, missing in ((no_swap, "swap"), (no_commission, "commission")):
        result = only("risk_per_trade", history(buy, balance="100.18"))
        assert (result.flags, lacks(result)) == ((), [("risk_per_trade", buy, missing)])


def test_ct_ac9_the_balance_before_trades_takes_back_their_net_results() -> None:
    # 49,985.53 − (0.18 − 9.60 + 0.60 + 0.72) = 49,993.63, whatever their swaps
    trades = [
        ClosedTrade(closed=at(f"1{n}:00"), profit=D(p), commission=D(0), swap=D(s))
        for n, (p, s) in enumerate(
            (("0.18", "-0.26"), ("-9.60", "0"), ("0.60", "-0.13"), ("0.72", "1.05"))
        )
    ]

    before = balance_at(D("49985.53"), trades, (), at("09:00"), lambda moment: moment)

    assert before == D("49993.63")


# A2-closed-trade-values AC-1–AC-4: closed trades' stop loss and take profit ---------------

SEEN = datetime(2026, 3, 2, 9, 30, tzinfo=UTC)


def shown(
    stop_loss: str | None, take_profit: str | None = "1.1020", nth: int = 0
) -> StoredPosition:
    """The open position of `trade("09:00", …)`: its first state showed no stop loss and no
    take profit, the last state that shows it these values."""
    first = position("09:00", SEEN, reviewed=False, stop_loss="0").position
    first = replace(first, take_profit=D(0))
    last = replace(
        first,
        stop_loss=None if stop_loss is None else D(stop_loss),
        take_profit=None if take_profit is None else D(take_profit),
    )
    return StoredPosition(first, SEEN, SEEN, nth=nth, last=last)


def closed(
    stop_loss: str | None = "0", take_profit: str | None = "0", at_close: str = "10:00"
) -> StoredTrade:
    return trade("09:00", at_close, stop_loss=stop_loss, take_profit=take_profit)


def stops(*items: StoredTrade | StoredPosition) -> list[tuple[D | None, D | None]]:
    account = history(*items)
    found = seen_stops([t.trade for t in account.trades], account.positions)
    return [(t.stop_loss, t.take_profit) for t in found]


def seen_only(
    rule: str,
    *items: StoredTrade | StoredPosition,
    threshold: str | None = None,
    balance: str = "10000",
) -> Evaluation:
    """`only`, on the history `with_seen_stops` gives."""
    settings = {r: Setting(on=r == rule, threshold=None) for r in RULES}
    settings[rule] = Setting(on=True, threshold=None if threshold is None else D(threshold))
    return evaluate(with_seen_stops(history(*items, balance=balance)), settings, BROKER_DAYS)


def test_ct_ac1_a_value_other_than_0_stays() -> None:
    assert stops(closed("1.0995", "1.1030"), shown("1.0990")) == [(D("1.0995"), D("1.1030"))]


def test_ct_ac2_a_0_takes_the_value_the_position_last_showed() -> None:
    # each value on its own: the stop loss given stays, the take profit 0 takes the position's
    assert stops(closed(), shown("1.0990", "1.1020")) == [(D("1.0990"), D("1.1020"))]
    assert stops(closed("1.0995", "0"), shown("1.0990", "1.1020")) == [(D("1.0995"), D("1.1020"))]


def test_ct_ac2_the_rules_check_a_closed_trade_by_its_positions_values() -> None:
    # spec 2.2: stop loss 1.0990 and take profit 1.1005 last seen open: no `no_stop_loss`;
    # reward 0.0005 ÷ risk 0.0010 = 0.5; risk 0.0010 × |10 ÷ 0.0010| = 10 of 10,010 − 10 → 0.1 %
    seen = shown("1.0990", "1.1005")

    assert seen_only("no_stop_loss", closed(), seen) == Evaluation((), ())
    (ratio,) = seen_only("risk_reward", closed(), seen).flags
    (risk,) = seen_only("risk_per_trade", closed(), seen, threshold="0.05", balance="10010").flags
    assert (ratio.measured, risk.measured) == (D("0.5"), D("0.1"))
    assert (risk.subject.trade.stop_loss, ratio.subject.trade.take_profit) == (  # type: ignore[union-attr]
        D("1.0990"), D("1.1005"),
    )  # fmt: skip


def test_ct_ac3_a_0_the_position_last_showed_as_0_is_none() -> None:
    seen = shown("0", "0")

    (flag,) = seen_only("no_stop_loss", closed(), seen).flags

    assert stops(closed(), seen) == [(D(0), D(0))]
    assert flag.subject.trade.stop_loss == D(0)  # type: ignore[union-attr]
    for rule in ("risk_per_trade", "risk_reward"):
        assert seen_only(rule, closed(), seen) == Evaluation((), ())


def test_ct_ac4_a_0_without_a_matching_position_is_not_provided() -> None:
    lone = closed()
    other = replace(shown("1.0990"), position=replace(shown("1.0990").position, volume=D(2)))

    assert stops(lone) == stops(lone, other) == [(None, None)]
    for rule, missing in (
        ("no_stop_loss", "stop loss"),
        ("risk_per_trade", "stop loss"),
        ("risk_reward", "stop loss, take profit"),
    ):
        result = seen_only(rule, lone)
        assert (result.flags, [(u.rule, u.missing) for u in result.unchecked]) == (
            (), [(rule, missing)],
        )  # fmt: skip


def test_ct_ac4_a_position_matched_to_another_trade_gives_nothing() -> None:
    # one position for two equal closed trades: it stands for the one closed first
    first, second = closed(at_close="10:00"), closed(at_close="11:00")

    assert stops(second, first, shown("1.0990")) == [(None, None), (D("1.0990"), D("1.1020"))]


def test_ct_ac4_a_value_the_position_last_showed_not_provided_is_not_provided() -> None:
    assert stops(closed(), shown(None, "1.1020")) == [(None, D("1.1020"))]


def test_ct_ac4_equal_positions_last_seen_with_different_values_give_none_of_them() -> None:
    # spec 6.5: nothing tells which closed trade had the stop loss; their take profits agree
    trades = (closed(at_close="10:00"), closed(at_close="11:00"))
    differ = (shown("1.0990", nth=0), shown("0", nth=1))
    agree = (shown("1.0990", nth=0), shown("1.0990", nth=1))

    assert stops(*trades, *differ) == [(None, D("1.1020"))] * 2
    assert stops(*trades, *agree) == [(D("1.0990"), D("1.1020"))] * 2
    assert seen_only("no_stop_loss", *trades, *differ).flags == ()


def at_close(stop_loss: str) -> Position:
    """`shown(stop_loss)` as a state lists it."""
    return shown(stop_loss).last_shown


def key_of(open_position: Position) -> discipline.Key:
    return StoredPosition(open_position, SEEN, SEEN).key


@pytest.mark.parametrize("a_first", [True, False], ids=["a_listed_first", "b_listed_first"])
@pytest.mark.parametrize(("a_stop", "b_stop"), [("0", "1.0990"), ("1.0990", "0")])
def test_ct_ac4_equal_positions_one_closed_before_the_other_give_none_of_their_values(
    a_first: bool, a_stop: str, b_stop: str
) -> None:
    # spec 6.5: a state lists A and B, the next only B; which one left can't be told
    a, b = at_close(a_stop), at_close(b_stop)
    states = [[a, b] if a_first else [b, a], [b]]

    assert discipline.last_stops(states) == {
        key_of(a): {"stop_loss": None, "take_profit": D("1.1020")}
    }


def test_ct_ac2_a_position_moved_after_its_first_state_gives_its_last_value() -> None:
    # spec 6.2; equal positions both last seen with one value give it too
    zero, moved = at_close("0"), at_close("1.0990")
    last = {key_of(zero): {"stop_loss": D("1.0990"), "take_profit": D("1.1020")}}

    assert discipline.last_stops([[zero], [moved]]) == last
    assert discipline.last_stops([[zero, zero], [moved, moved]]) == last
    assert discipline.last_stops([[zero, zero], [moved, moved], [moved]]) == last


def test_ct_ac4_a_value_that_may_be_a_moved_one_or_the_others_is_not_provided() -> None:
    # A without a stop loss and B with one, then one left showing 1.0990: A moved it and B
    # closed, or A closed; nothing tells
    assert (
        discipline.last_stops([[at_close("0"), at_close("1.0990")], [at_close("1.0990")]])[
            key_of(at_close("0"))
        ]["stop_loss"]
        is None
    )


def test_ct_ac4_a_value_stored_as_not_provided_stays_so() -> None:
    # spec 6.6: a closed trade stored before `A2-discipline`, without a stop loss
    assert stops(closed(None, None), shown("1.0990")) == [(None, None)]


def test_ct_ac1_with_seen_stops_keeps_each_trades_marks_and_order() -> None:
    old = replace(closed(at_close="10:00"), reviewed=False, later=True)  # closed first: matched
    new = closed("1.0995", at_close="11:00")
    seen = shown("1.0990")
    account = history(new, old, seen)

    changed = with_seen_stops(account)

    assert [(t.reviewed, t.later, t.trade.stop_loss) for t in changed.trades] == [
        (True, False, D("1.0995")), (False, True, D("1.0990")),
    ]  # fmt: skip
    assert (changed.positions, changed.balance) == (account.positions, account.balance)
