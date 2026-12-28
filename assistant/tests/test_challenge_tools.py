"""`get_challenge` and `set_challenge_rules` (`A2-challenge-guard` AC-2–AC-5, AC-11,
AC-25–AC-29), on the real store, for two traders."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from decimal import Decimal as D
from pathlib import Path
from typing import Any

import pytest

from assistant.adapters.store import Store
from assistant.app.tools import TOOLS, ToolContext, Waits, code_callable, definitions, run_tool
from assistant.domain.accounts import AccountRead, AccountState, ClosedTrade, SourceAccount

NOW = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
UPDATED = datetime(2026, 3, 10, 9, 30, tzinfo=UTC)
RULES = {"starting_balance": 10000, "daily_drawdown_pct": 5, "max_drawdown_pct": 10}
# Closed at 08:00 broker time (Kyiv) of 10 March, after that day's reset: -200
LOSS = ClosedTrade(closed=datetime(2026, 3, 10, 8, 0), profit=D("-200"), commission=D(0), swap=D(0))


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
    zone: str | None = "Europe/Kyiv",
    equity: str | None = "9600",
    balance: str | None = "9800",
) -> None:
    account = SourceAccount(account_id, "5001", "MetaQuotes", f"Demo {account_id}")
    state = AccountState(
        UPDATED,
        None if balance is None else D(balance),
        None if equity is None else D(equity),
        (),
    )
    store.link_account(trader, AccountRead(account, "USD", state, [LOSS]), zone, NOW)


def call(store: Store, name: str, args: dict[str, Any], trader: str = "ann") -> tuple[str, Any]:
    context = ToolContext(trader, NOW, Waits(lambda: NOW), store)
    return asyncio.run(run_tool(TOOLS, name, args, context))


def put(store: Store, given: dict[str, Any], account: str = "11", trader: str = "ann") -> Any:
    status, result = call(store, "set_challenge_rules", {"account_id": account, **given}, trader)
    assert status == "done", result
    return result


def get(store: Store, args: dict[str, Any] | None = None, trader: str = "ann") -> Any:
    status, result = call(store, "get_challenge", args or {}, trader)
    assert status == "done", result
    return result


def stored(store: Store, account: str = "11", trader: str = "ann") -> Any:
    return store.challenge_rules(trader, account)


def test_cg_ac2_the_fields_given_go_over_the_stored_ones_and_defaults_are_named(
    store: Store,
) -> None:
    link(store)

    first = put(store, RULES | {"prop_firm": "Acme"})
    second = put(store, {"max_drawdown_pct": 8, "warning_levels": [80]})

    assert first["rules"]["defaults"] == [
        "daily_base",
        "reset_zone",
        "news_restriction",
        "warning_levels",
    ]
    assert second == {
        "account_id": "11",
        "name": "Demo 11",
        "currency": "USD",
        "rules": {
            "prop_firm": "Acme",
            "starting_balance": "10000.00",
            "daily_drawdown_pct": "5",
            "daily_base": "initial",
            "reset_zone": "Europe/Kyiv",
            "max_drawdown_pct": "8",
            "profit_target_pct": "not set",
            "news_restriction": "none",
            "warning_levels": [80],
            "defaults": ["daily_base", "reset_zone", "news_restriction"],
        },
    }


def test_cg_ac2_a_prop_firm_loses_control_characters_and_is_cut(store: Store) -> None:
    link(store)

    answer = put(store, RULES | {"prop_firm": "Ac\nme\x00" + "x" * 70})

    assert answer["rules"]["prop_firm"] == "Acme" + "x" * 56


def test_cg_ac3_a_refused_change_stores_nothing_and_names_each_field(store: Store) -> None:
    link(store)
    put(store, RULES)
    before = stored(store)

    status, result = call(
        store,
        "set_challenge_rules",
        {"account_id": "11", "max_drawdown_pct": 60, "daily_base": "week", "leverage": 100},
    )

    assert status == "failed"
    for name in ("max_drawdown_pct needs", "daily_base needs", "leverage is not a field"):
        assert name in result["error"]
    assert stored(store) == before


def test_cg_ac3_rules_without_a_starting_balance_or_a_drawdown_are_refused(store: Store) -> None:
    link(store)

    status, result = call(store, "set_challenge_rules", {"account_id": "11", "prop_firm": "FTMO"})

    assert status == "failed"
    assert "starting_balance needs" in result["error"]
    assert "daily_drawdown_pct or max_drawdown_pct" in result["error"]
    assert stored(store) is None


def test_cg_ac4_clear_deletes_the_rules(store: Store) -> None:
    link(store)
    put(store, RULES)

    answer = put(store, {"clear": True})

    assert answer["note"] == "the account has no challenge rules"
    assert stored(store) is None
    assert get(store)["accounts"][0]["note"] == "the account has no challenge rules"


def test_cg_ac5_the_description_lists_every_field(store: Store) -> None:
    [tool] = [t for t in definitions(TOOLS) if t["name"] == "set_challenge_rules"]
    text = tool["description"]

    for part in (
        "prop_firm (text, at most 60 characters; optional",
        "starting_balance (number, account currency, above 0 to 10000000; required)",
        "daily_drawdown_pct (number, %, 0.5 to 50; optional",
        "day_start: of the day's starting balance; optional, default initial)",
        "optional, default the account's broker zone)",
        "max_drawdown_pct (number, %, 0.5 to 50; optional",
        "profit_target_pct (number, %, 0.5 to 100; optional",
        "whole minutes 0 to 240 each; optional, default none)",
        "10 to 99; optional, default 50, 75, 90)",
        "At least one of daily_drawdown_pct and max_drawdown_pct is required",
    ):
        assert part in text


def test_cg_ac11_without_a_broker_zone_the_daily_limit_is_not_checked(store: Store) -> None:
    link(store, zone=None)
    put(store, RULES)

    daily, top = get(store)["accounts"][0]["limits"]

    assert daily["not_checked"] == "the account's broker zone is not set"
    assert (top["limit"], top["share_used_pct"]) == ("max", "40.00")


def test_cg_ac25_the_status_of_each_limit_and_the_profit(store: Store) -> None:
    link(store)
    put(store, RULES | {"profit_target_pct": 8})

    [account] = get(store, {"account_id": "11"})["accounts"]

    assert account["updated"] == "2026-03-10T09:30:00Z"
    # The day starts at 9800 + 200 = 10000; daily amount 500, max amount 1000, equity 9600
    assert account["limits"] == [
        {
            "limit": "daily",
            "drawdown_pct": "5",
            "daily_base": "initial",
            "reset_zone": "Europe/Kyiv",
            "floor": "9500.00",
            "measured_on": "equity",
            "equity": "9600.00",
            "share_used_pct": "80.00",
            "level": 75,
            "money_left": "100.00",
            "day_start_balance": "10000.00",
        },
        {
            "limit": "max",
            "drawdown_pct": "10",
            "floor": "9000.00",
            "measured_on": "equity",
            "equity": "9600.00",
            "share_used_pct": "40.00",
            "level": "none",
            "money_left": "600.00",
        },
    ]
    # 9800 - 10000, of 10000 x 8 % = 800
    assert account["profit"] == {
        "profit": "-200.00",
        "target_amount": "800.00",
        "share_of_target_pct": "-25.00",
    }


def test_cg_ac25_an_account_without_rules_says_so(store: Store) -> None:
    link(store)

    assert get(store)["accounts"] == [
        {
            "account_id": "11",
            "name": "Demo 11",
            "currency": "USD",
            "note": "the account has no challenge rules",
        }
    ]


def test_cg_ac26_every_account_of_the_trader_or_none(store: Store) -> None:
    assert get(store) == {"accounts": [], "note": "no account is connected"}
    link(store)
    link(store, "12")
    link(store, "13", "bob")

    assert [a["account_id"] for a in get(store)["accounts"]] == ["11", "12"]


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("get_challenge", {}),
        ("set_challenge_rules", RULES),
        ("set_challenge_rules", {"clear": True}),
    ],
)
def test_cg_ac27_another_traders_account_is_not_connected(
    store: Store, name: str, args: dict[str, Any]
) -> None:
    link(store, "13", "bob")

    for account in ("13", "99"):
        status, result = call(store, name, {"account_id": account, **args})
        assert (status, result) == ("failed", {"error": f"no account {account} is connected"})


def test_cg_ac28_both_tools_are_offered_and_code_may_not_call_them() -> None:
    offered = {t["name"]: t for t in definitions(TOOLS, code_execution=True)}

    for name in ("get_challenge", "set_challenge_rules"):
        assert name in offered
        assert not code_callable(name) and "allowed_callers" not in offered[name]


def test_cg_ac29_each_trader_reads_and_changes_only_its_own_rules(store: Store) -> None:
    link(store)
    link(store, "13", "bob")
    put(store, RULES | {"prop_firm": "Bob's"}, "13", "bob")

    put(store, RULES)
    put(store, {"clear": True})

    assert "Bob's" not in str(get(store))
    assert stored(store, "13", "bob").prop_firm == "Bob's"
    assert not store.set_challenge_rules("ann", "13", stored(store, "13", "bob"), NOW)
    assert not store.clear_challenge_rules("ann", "13")
    assert stored(store, "13", "ann") is None
