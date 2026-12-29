"""`get_account_state` and `get_account_trades` (`A2-accounts` AC-15 to AC-25, AC-38), on the
real store, for two traders."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from assistant.adapters.store import Store
from assistant.app.tools import TOOLS, ToolContext, Waits, code_callable, run_tool
from assistant.domain.accounts import (
    AccountRead,
    AccountState,
    ClosedTrade,
    Position,
    SourceAccount,
    Transfer,
)

NOW = datetime(2026, 3, 30, 12, 0, tzinfo=UTC)
POLLED = datetime(2026, 3, 30, 11, 45, tzinfo=UTC)
UPDATED = datetime(2026, 3, 30, 9, 30, tzinfo=UTC)
NP = "not provided"

POSITION = Position(
    "EURUSD", "buy", Decimal("0.10"), datetime(2026, 3, 30, 10, 0), Decimal("1.08500"),
    Decimal("1.08000"), Decimal("1.09000"), Decimal("-0.50"), Decimal("5.00"),
)  # fmt: skip
TRADE = ClosedTrade(
    "XAUUSD", "sell", Decimal("1"), datetime(2026, 3, 10, 8, 0), datetime(2026, 3, 10, 9, 30),
    Decimal("2650.10"), Decimal("2640.00"), Decimal("1010"), Decimal("-7"), Decimal("0"),
)  # fmt: skip
DEPOSIT = Transfer("deposit", datetime(2026, 3, 1, 12, 0), Decimal("500"))


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    store.add_trader("bob", "hash", NOW)
    return store


def link(
    store: Store,
    account_id: str = "11",
    trader: str = "ann",
    history: list[ClosedTrade | Transfer] | None = None,
    zone: str | None = None,
    positions: tuple[Position, ...] = (POSITION,),
    name: str = "Demo",
) -> None:
    read = AccountRead(
        SourceAccount(account_id, "5001", "MetaQuotes", name),
        "USD",
        AccountState(UPDATED, Decimal("1000.00"), Decimal("1005.00"), positions),
        [DEPOSIT, TRADE] if history is None else history,
    )
    store.link_account(trader, read, zone, POLLED)


def call(store: Store, name: str, args: dict[str, Any], trader: str = "ann") -> tuple[str, Any]:
    context = ToolContext(trader, NOW, Waits(lambda: NOW), store)
    return asyncio.run(run_tool(TOOLS, name, args, context))


def state(store: Store, args: dict[str, Any] | None = None, trader: str = "ann") -> Any:
    status, result = call(store, "get_account_state", args or {}, trader)
    assert status == "done", result
    return result


def trades(store: Store, args: dict[str, Any] | None = None, trader: str = "ann") -> Any:
    status, result = call(store, "get_account_trades", args or {}, trader)
    assert status == "done", result
    return result


def test_at_the_tools_are_offered_and_code_may_not_call_them() -> None:
    names = [t.name for t in TOOLS]

    assert {"get_account_state", "get_account_trades"} <= set(names)
    assert not code_callable("get_account_state") and not code_callable("get_account_trades")


def test_at_ac15_the_state_of_an_account(store: Store) -> None:
    link(store)

    assert state(store, {"account_id": "11"}) == {
        "accounts": [
            {
                "account_id": "11",
                "name": "Demo",
                "login": "5001",
                "broker": "MetaQuotes",
                "currency": "USD",
                "balance": "1000.00",
                "equity": "1005.00",
                "updated": "2026-03-30T09:30:00Z",
                "last_poll": "2026-03-30T11:45:00Z",
                "held_by_myfxbook": True,
                "position_times": "broker time, not converted to UTC",
                "open_positions": [
                    {
                        "symbol": "EURUSD",
                        "side": "buy",
                        "volume": "0.10",
                        "opened": "2026-03-30T10:00:00",
                        "open_price": "1.08500",
                        "stop_loss": "1.08000",
                        "take_profit": "1.09000",
                        "swap": "-0.50",
                        "profit": "5.00",
                    }
                ],
            }
        ]
    }


def test_at_ac16_every_account_of_the_trader_without_an_id(store: Store) -> None:
    link(store)
    link(store, "12")
    link(store, "13", "bob")
    store.set_account_held("12", False)

    answer = state(store)

    assert [(a["account_id"], a["held_by_myfxbook"]) for a in answer["accounts"]] == [
        ("11", True),
        ("12", False),
    ]


@pytest.mark.parametrize("name", ["get_account_state", "get_account_trades"])
def test_at_ac16_a_trader_without_an_account_is_told_so(store: Store, name: str) -> None:
    status, result = call(store, name, {})

    assert (status, result) == ("done", {"accounts": [], "note": "no account is connected"})


def test_at_ac17_the_trades_of_the_last_30_days_oldest_first(store: Store) -> None:
    old = Transfer("withdrawal", datetime(2026, 2, 28, 23, 59), Decimal("1"))
    first = Transfer("deposit", datetime(2026, 3, 1, 0, 0), Decimal("2"))  # 29 days before
    link(store, history=[TRADE, DEPOSIT, first, old])

    answer = trades(store)

    assert (answer["account_id"], answer["currency"]) == ("11", "USD")
    assert (answer["from"], answer["to"]) == ("2026-03-01", "2026-03-30")
    assert answer["updated"] == "2026-03-30T09:30:00Z"
    assert answer["entries"] == [
        {"kind": "deposit", "time": "2026-03-01T00:00:00", "amount": "2"},
        {"kind": "deposit", "time": "2026-03-01T12:00:00", "amount": "500"},
        {
            "symbol": "XAUUSD",
            "side": "sell",
            "volume": "1",
            "opened": "2026-03-10T08:00:00",
            "closed": "2026-03-10T09:30:00",
            "open_price": "2650.10",
            "close_price": "2640.00",
            "profit": "1010",
            "commission": "-7",
            "swap": "0",
            "stop_loss": NP,
            "take_profit": NP,
        },
    ]


@pytest.mark.parametrize(
    ("args", "days", "count"),
    [
        ({"from": "2026-03-10"}, ("2026-03-10", "2026-03-30"), 1),
        ({"to": "2026-03-09"}, ("2026-02-08", "2026-03-09"), 1),
        ({"from": "2026-03-10", "to": "2026-03-10"}, ("2026-03-10", "2026-03-10"), 1),
        ({"from": "2026-03-11", "to": "2026-03-20"}, ("2026-03-11", "2026-03-20"), 0),
    ],
)
def test_at_ac17_a_range_of_days(
    store: Store, args: dict[str, str], days: tuple[str, str], count: int
) -> None:
    link(store)

    answer = trades(store, args)

    assert (answer["from"], answer["to"]) == days
    assert len(answer["entries"]) == count


@pytest.mark.parametrize(
    "args",
    [
        {"from": "2026-03-10", "to": "2026-03-09"},
        {"from": "2026-04-01"},  # after today, the missing `to`
        {"from": "10.03.2026"},
        {"to": "20260310"},
        {"from": "2026-02-30"},
        {"to": "0001-01-01"},  # 29 days before it there is no day
        {"from": 1},
    ],
)
def test_at_a_bad_range_is_an_error_with_no_data(store: Store, args: dict[str, Any]) -> None:
    link(store)

    status, result = call(store, "get_account_trades", args)

    assert status == "failed"
    assert list(result) == ["error"]


@pytest.mark.parametrize(("count", "cut"), [(200, False), (201, True)])
def test_at_ac18_more_than_200_entries_are_cut_to_the_oldest(
    store: Store, count: int, cut: bool
) -> None:
    start = datetime(2026, 3, 2)
    history = [Transfer("deposit", start + timedelta(minutes=n), Decimal(n)) for n in range(count)]
    link(store, history=history)

    answer = trades(store)

    assert len(answer["entries"]) == 200
    assert answer["entries"][-1]["amount"] == "199"
    if cut:
        assert answer["cut"] == (
            "only the oldest 200 of 201 entries are listed; "
            "the last one listed closed at 2026-03-02T03:19:00"
        )
    else:
        assert "cut" not in answer


def history_of(count: int) -> list[ClosedTrade | Transfer]:
    start = datetime(2026, 3, 5, 10, 0)
    return [Transfer("deposit", start + timedelta(minutes=n), Decimal(1)) for n in range(count)]


@pytest.mark.parametrize(
    ("first", "noted"), [("2026-03-05", True), ("2026-03-01", True), ("2026-03-06", False)]
)
def test_at_ac19_a_capped_account_notes_a_range_that_starts_before_its_oldest_entry(
    store: Store, first: str, noted: bool
) -> None:
    link(store, history=history_of(50))

    answer = trades(store, {"from": first})

    if noted:
        assert answer["may_be_missing"] == (
            "entries from before 2026-03-05T10:00:00 may be missing: the first read of the "
            "account gave only its last 50 entries"
        )
    else:
        assert "may_be_missing" not in answer


def test_at_ac38_an_account_first_read_with_fewer_than_50_entries_has_no_note(
    store: Store,
) -> None:
    link(store, history=history_of(49))

    assert "may_be_missing" not in trades(store, {"from": "2020-01-01"})


def test_at_ac20_two_accounts_need_an_id(store: Store) -> None:
    link(store, name="First")
    link(store, "12", name="Second")
    link(store, "13", "bob", name="Bobs")

    status, result = call(store, "get_account_trades", {})

    assert status == "failed"
    assert result == {
        "error": "you have more than one account, give account_id: 11 (First), 12 (Second)"
    }


@pytest.mark.parametrize("name", ["get_account_state", "get_account_trades"])
def test_at_ac21_another_traders_account_reads_as_one_that_does_not_exist(
    store: Store, name: str
) -> None:
    link(store)
    link(store, "13", "bob")

    other = call(store, name, {"account_id": "13"})
    unknown = call(store, name, {"account_id": "99"})

    assert other == ("failed", {"error": "no account 13 is connected"})
    assert unknown == ("failed", {"error": "no account 99 is connected"})


def test_at_ac22_what_myfxbook_did_not_give_is_not_provided(store: Store) -> None:
    read = AccountRead(
        SourceAccount("11"), None, None, [ClosedTrade(closed=datetime(2026, 3, 10, 9, 0))]
    )
    store.link_account("ann", read, None, POLLED)

    [account] = state(store)["accounts"]
    [entry] = trades(store)["entries"]

    for field in ("name", "login", "broker", "currency", "balance", "equity", "updated"):
        assert account[field] == NP
    assert account["open_positions"] == NP
    assert entry == {
        "symbol": NP,
        "side": NP,
        "volume": NP,
        "opened": NP,
        "closed": "2026-03-10T09:00:00",
        "open_price": NP,
        "close_price": NP,
        "profit": NP,
        "commission": NP,
        "swap": NP,
        "stop_loss": NP,
        "take_profit": NP,
    }


def test_at_ac23_ac24_a_zone_set_later_converts_every_time_and_the_range(store: Store) -> None:
    late = Transfer("deposit", datetime(2026, 3, 11, 1, 0), Decimal("3"))  # 10 March in UTC
    link(store, history=[DEPOSIT, TRADE, late])
    day = {"from": "2026-03-10", "to": "2026-03-10"}

    before = trades(store, day)
    store.set_account_zone("11", "Europe/Athens")  # UTC+2 in March before the 29th
    after = trades(store, day)
    [account] = state(store)["accounts"]

    assert before["days"] == "broker days"
    assert before["times"] == "broker time, not converted to UTC"
    assert [e.get("time", e.get("closed")) for e in before["entries"]] == ["2026-03-10T09:30:00"]
    assert after["days"] == "UTC days"
    assert after["times"] == "UTC"
    assert [e.get("time", e.get("closed")) for e in after["entries"]] == [
        "2026-03-10T07:30:00Z",
        "2026-03-10T23:00:00Z",
    ]
    assert after["entries"][0]["opened"] == "2026-03-10T06:00:00Z"
    assert account["position_times"] == "UTC"
    assert account["open_positions"][0]["opened"] == "2026-03-30T07:00:00Z"  # UTC+3 by then


def test_at_ac25_nothing_of_another_traders_account_is_answered(store: Store) -> None:
    link(store)
    link(
        store,
        "13",
        "bob",
        positions=(Position("BOBPOS"),),
        history=[ClosedTrade("BOBTRADE", closed=datetime(2026, 3, 10))],
        name="Bobs",
    )

    answers = str([state(store), trades(store)])

    assert "13" not in [a["account_id"] for a in state(store)["accounts"]]
    assert "BOB" not in answers and "Bobs" not in answers


def test_dc_ac40_stop_loss_and_take_profit_are_a_price_none_or_not_provided(
    store: Store,
) -> None:
    protected = replace(TRADE, stop_loss=Decimal("2660.5"), take_profit=Decimal("0"))
    old = replace(TRADE, closed=datetime(2026, 3, 11, 9, 0))  # stored before they were
    link(store, history=[protected, old], positions=(replace(POSITION, stop_loss=Decimal("0")),))

    first, second = trades(store)["entries"]
    [position] = state(store)["accounts"][0]["open_positions"]

    # Myfxbook's 0 with no open position seen is not provided (A2-closed-trade-values AC-4);
    # a closed trade's none: test_ct_ac5_…
    assert (first["stop_loss"], first["take_profit"]) == ("2660.5", NP)
    assert (second["stop_loss"], second["take_profit"]) == (NP, NP)
    assert (position["stop_loss"], position["take_profit"]) == ("none", "1.09000")


# A2-closed-trade-values AC-5, AC-13 -------------------------------------------------------

ZEROED = replace(TRADE, stop_loss=Decimal("0"), take_profit=Decimal("0"))  # Myfxbook's 0s


def open_of(trade: ClosedTrade, stop_loss: str, take_profit: str) -> Position:
    return Position(
        trade.symbol, trade.side, trade.volume, trade.opened, trade.open_price,
        Decimal(stop_loss), Decimal(take_profit),
    )  # fmt: skip


def closed_later(
    store: Store, history: list[ClosedTrade | Transfer], positions: tuple[Position, ...] = ()
) -> None:
    """A poll after the link: these trades closed, the other positions gone."""
    state = AccountState(UPDATED + timedelta(hours=4), Decimal("1000"), Decimal("1000"), positions)
    read = AccountRead(SourceAccount("11", "5001", "MetaQuotes", "Demo"), "USD", state, history)
    store.save_account_read("11", read, NOW)


def test_ct_ac5_a_closed_trade_has_the_values_its_position_last_showed(store: Store) -> None:
    # seen open with a stop loss and no take profit; another trade never seen open
    unseen = replace(ZEROED, opened=datetime(2026, 3, 11, 8, 0), closed=datetime(2026, 3, 11, 9))
    link(store, history=[], positions=(open_of(TRADE, "2660.5", "0"),))
    closed_later(store, [ZEROED, unseen])

    shown = [(e["stop_loss"], e["take_profit"]) for e in trades(store)["entries"]]

    assert shown == [("2660.5", "none"), (NP, NP)]


def test_ct_ac5_a_trade_closed_before_the_asked_days_still_has_its_position(
    store: Store,
) -> None:
    # the position matches the first of two equal trades, closed before the days asked for
    twin = replace(ZEROED, closed=datetime(2026, 3, 12, 9, 0))
    link(store, history=[], positions=(open_of(TRADE, "2660.5", "2600"),))
    closed_later(store, [ZEROED, twin])

    [entry] = trades(store, {"from": "2026-03-11", "to": "2026-03-30"})["entries"]

    assert (entry["closed"], entry["stop_loss"], entry["take_profit"]) == (
        "2026-03-12T09:00:00", NP, NP,
    )  # fmt: skip


def test_ct_ac5_another_traders_equal_position_gives_no_value(store: Store) -> None:
    # spec 7.2: bob's account showed a position with ann's trade's match key open
    link(store, history=[], positions=())
    closed_later(store, [ZEROED])
    link(store, "13", "bob", history=[], positions=(open_of(TRADE, "2660.5", "2600"),))

    [entry] = trades(store)["entries"]

    assert (entry["stop_loss"], entry["take_profit"]) == (NP, NP)


@pytest.mark.parametrize("a_first", [True, False], ids=["a_listed_first", "b_listed_first"])
@pytest.mark.parametrize(("a_stop", "b_stop"), [("0", "2660.5"), ("2660.5", "0")])
def test_ct_ac5_equal_positions_one_closed_before_the_other_give_no_value(
    store: Store, a_first: bool, a_stop: str, b_stop: str
) -> None:
    # spec 6.5: A and B equal, A closed while B is still open; which one closed can't be told
    a, b = open_of(TRADE, a_stop, "2600"), open_of(TRADE, b_stop, "2600")
    link(store, history=[], positions=(a, b) if a_first else (b, a))
    closed_later(store, [ZEROED], (b,))

    [entry] = trades(store)["entries"]

    assert (entry["stop_loss"], entry["take_profit"]) == (NP, "2600")


def test_ct_ac13_the_store_keeps_myfxbooks_0(store: Store) -> None:
    # the values are taken when read: nothing stored is rewritten
    link(store, history=[], positions=(open_of(TRADE, "2660.5", "0"),))
    closed_later(store, [ZEROED])

    trades(store)

    assert [row.trade for row in store.stored_trades("ann", "11")] == [ZEROED]
