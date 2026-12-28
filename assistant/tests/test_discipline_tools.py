"""The rules and flags tools (`A2-discipline` AC-18 to AC-20, AC-37, AC-38, AC-41), on the real
store, for two traders."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from assistant.adapters.store import Store
from assistant.app.tools import TOOLS, ToolContext, Waits, code_callable, definitions, run_tool
from assistant.domain.accounts import AccountRead, ClosedTrade, Position, SourceAccount
from assistant.domain.discipline import RULES, Flag, Setting, StoredPosition, StoredTrade

NOW = datetime(2026, 3, 30, 12, 0, tzinfo=UTC)
NAMES = ("get_flags", "get_discipline_rules", "update_discipline_rules")

LOSS = ClosedTrade(
    "XAUUSD", "sell", Decimal("1"), datetime(2026, 3, 10, 8, 0), datetime(2026, 3, 10, 9, 30),
    Decimal("2650.10"), Decimal("2655.00"), Decimal("-490"), Decimal("-7"), Decimal("0"),
    stop_loss=Decimal("0"),
)  # fmt: skip
ENTRY = ClosedTrade(
    "EURUSD", "buy", Decimal("0.10"), datetime(2026, 3, 10, 9, 40), datetime(2026, 3, 10, 10, 0),
    Decimal("1.0850"), Decimal("1.0860"), Decimal("10"), Decimal("0"), Decimal("0"),
)  # fmt: skip
POSITION = Position("GBPUSD", "buy", Decimal("0.20"), datetime(2026, 3, 10, 11, 0),
                    Decimal("1.2700"))  # fmt: skip


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    store.add_trader("bob", "hash", NOW)
    return store


def link(
    store: Store, account_id: str = "11", trader: str = "ann", zone: str | None = None
) -> None:
    account = SourceAccount(account_id, "5001", "MetaQuotes", f"Demo {account_id}")
    store.link_account(trader, AccountRead(account, "USD", None, []), zone, NOW)


def call(store: Store, name: str, args: dict[str, Any], trader: str = "ann") -> tuple[str, Any]:
    context = ToolContext(trader, NOW, Waits(lambda: NOW), store)
    return asyncio.run(run_tool(TOOLS, name, args, context))


def done(store: Store, name: str, args: dict[str, Any] | None = None, trader: str = "ann") -> Any:
    status, result = call(store, name, args or {}, trader)
    assert status == "done", result
    return result


def rules(store: Store, trader: str = "ann") -> dict[str, dict[str, Any]]:
    answer = done(store, "get_discipline_rules", trader=trader)
    return {r["rule"]: r for r in answer["rules"]}


def update(store: Store, *changes: tuple[str, object], trader: str = "ann") -> tuple[str, Any]:
    args = {"rules": [{"rule": rule, "value": value} for rule, value in changes]}
    return call(store, "update_discipline_rules", args, trader)


def flag(rule: str = "revenge_entry", trade: ClosedTrade = ENTRY, **given: Any) -> Flag:
    fields: dict[str, Any] = {
        "severity": RULES[rule].severity,
        "threshold": Decimal("15"),
        "measured": Decimal("10"),
        "subject": StoredTrade(trade, True),
        "used": (StoredTrade(LOSS),),
        "day": None,
    }
    return Flag(rule, **(fields | given))


def test_dc_ac38_the_three_tools_are_offered_and_code_may_not_call_them() -> None:
    offered = {t["name"]: t for t in definitions(TOOLS, code_execution=True)}

    assert set(NAMES) <= set(offered)
    assert not any(code_callable(name) or "allowed_callers" in offered[name] for name in NAMES)


def test_dc_ac18_a_trader_who_changed_nothing_has_every_rule_on_with_its_default(
    store: Store,
) -> None:
    listed = rules(store)

    # the defaults of AC-6 to AC-14
    assert {name: (r["on"], r["threshold"]) for name, r in listed.items()} == {
        "no_stop_loss": (True, "none"),
        "risk_per_trade": (True, "1"),
        "daily_loss": (True, "3"),
        "revenge_entry": (True, "15"),
        "size_after_loss": (True, "1.5"),
        "overtrading": (True, "10"),
        "open_positions": (True, "3"),
        "risk_reward": (True, "1.0"),
        "losses_in_row": (True, "3"),
    }


def test_dc_ac19_each_rule_is_described(store: Store) -> None:
    listed = rules(store)

    assert listed["daily_loss"] == {
        "rule": "daily_loss",
        "checks": RULES["daily_loss"].checks,
        "severity": "severe",
        "on": True,
        "threshold": "3",
        "unit": "%",
        "default": "3",
        "range": "0.5 to 50",
    }
    assert (listed["no_stop_loss"]["unit"], listed["no_stop_loss"]["range"]) == (
        "none",
        "on or off only",
    )


def test_dc_ac20_thresholds_off_on_and_default_are_stored_for_the_trader(store: Store) -> None:
    status, answer = update(
        store, ("daily_loss", 4.5), ("overtrading", 20), ("no_stop_loss", "off")
    )
    assert status == "done", answer
    update(store, ("overtrading", "off"), ("daily_loss", "default"))

    listed = rules(store)

    assert answer["rules"][2]["threshold"] == "4.5"
    assert (listed["daily_loss"]["on"], listed["daily_loss"]["threshold"]) == (True, "3")
    assert (listed["overtrading"]["on"], listed["overtrading"]["threshold"]) == (False, "20")
    assert listed["no_stop_loss"]["on"] is False
    assert store.discipline_rules("ann")["overtrading"] == Setting(False, Decimal("20"))
    assert store.discipline_rules("bob") == {}

    update(store, ("overtrading", "on"))

    assert store.discipline_rules("ann")["overtrading"] == Setting(True, Decimal("20"))


# the ends of the ranges of AC-20
@pytest.mark.parametrize(
    ("rule", "low", "high"),
    [
        ("risk_per_trade", 0.1, 20),
        ("daily_loss", 0.5, 50),
        ("revenge_entry", 1, 1440),
        ("size_after_loss", 1.1, 10),
        ("overtrading", 1, 200),
        ("open_positions", 1, 100),
        ("risk_reward", 0.1, 10),
        ("losses_in_row", 2, 20),
    ],
)
def test_dc_ac20_a_threshold_is_taken_within_its_range_only(
    store: Store, rule: str, low: float, high: float
) -> None:
    for value in (low, high):
        assert update(store, (rule, value))[0] == "done"

    for value in (low - 0.01, high + 1):
        status, answer = update(store, (rule, value))

        assert status == "failed"
        assert rule in answer["error"] and f"{low} to {high}" in answer["error"]
    assert store.discipline_rules("ann")[rule].threshold == Decimal(str(high))


@pytest.mark.parametrize(
    "bad",
    [
        ("made_up", 5),
        ("daily_loss", 60),
        ("no_stop_loss", 1),
        ("revenge_entry", 1.5),  # minutes are whole
    ],
)
def test_dc_ac20_one_bad_item_stores_nothing(store: Store, bad: tuple[str, object]) -> None:
    status, answer = update(store, ("risk_per_trade", 2), bad)

    assert status == "failed"
    assert bad[0] in answer["error"]
    assert store.discipline_rules("ann") == {}


def test_dc_ac37_the_flags_of_an_account_by_the_utc_day_they_were_raised(store: Store) -> None:
    link(store, zone="Europe/Athens")  # UTC+2 on 10 March
    position = StoredPosition(POSITION, NOW, NOW, True)
    early = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)  # 29 days before today
    old = early - timedelta(seconds=1)
    store.add_flags("ann", "11", [flag("risk_reward")], old)
    store.add_flags("ann", "11", [flag("open_positions", subject=position, used=())], NOW)
    store.add_flags("ann", "11", [flag(measured=Decimal("10"))], early)

    answer = done(store, "get_flags", {"account_id": "11"})

    assert (answer["from"], answer["to"]) == ("2026-03-01", "2026-03-30")
    first, second = answer["flags"]
    assert first == {
        "rule": "revenge_entry",
        "severity": "minor",
        "threshold": "15",
        "measured": "10",
        "unit": "minutes",
        "raised_at": "2026-03-01T00:00:00Z",
        "on": {
            "kind": "closed trade",
            "symbol": "EURUSD",
            "side": "buy",
            "volume": "0.10",
            "opened": "2026-03-10T07:40:00Z",
            "closed": "2026-03-10T08:00:00Z",
        },
        "earlier_trades_used": [
            {
                "kind": "closed trade",
                "symbol": "XAUUSD",
                "side": "sell",
                "volume": "1",
                "opened": "2026-03-10T06:00:00Z",
                "closed": "2026-03-10T07:30:00Z",
            }
        ],
    }
    assert second["on"] == {
        "kind": "open position",
        "symbol": "GBPUSD",
        "side": "buy",
        "volume": "0.20",
        "opened": "2026-03-10T09:00:00Z",
    }
    one_day = done(store, "get_flags", {"from": "2026-02-28", "to": "2026-02-28"})
    assert [f["rule"] for f in one_day["flags"]] == ["risk_reward"]


def test_dc_ac37_a_day_rule_names_its_day_and_a_long_value_is_rounded(store: Store) -> None:
    link(store)
    store.add_flags(
        "ann",
        "11",
        [flag("daily_loss", measured=Decimal("3.456789"), day=date(2026, 3, 10))],
        NOW,
    )

    [found] = done(store, "get_flags")["flags"]

    assert (found["measured"], found["day"]) == ("3.46", "2026-03-10")


def test_dc_ac37_more_than_200_flags_are_cut_to_the_oldest(store: Store) -> None:
    link(store)
    start = datetime(2026, 3, 10, 8, 0)
    many = [
        flag(subject=StoredTrade(ClosedTrade(opened=start + timedelta(minutes=n)), True), used=())
        for n in range(201)
    ]
    store.add_flags("ann", "11", many, NOW)

    answer = done(store, "get_flags")

    assert len(answer["flags"]) == 200
    assert answer["cut"] == (
        "only the oldest 200 of 201 flags are listed; "
        "the last one listed was raised at 2026-03-30T12:00:00Z"
    )


def test_dc_ac37_two_accounts_need_an_id_and_none_is_said(store: Store) -> None:
    assert done(store, "get_flags", trader="bob")["note"] == "no account is connected"
    link(store)
    link(store, "12")

    status, answer = call(store, "get_flags", {})

    assert status == "failed"
    assert answer == {
        "error": "you have more than one account, give account_id: 11 (Demo 11), 12 (Demo 12)"
    }


def test_dc_ac41_another_traders_flags_and_rules_are_never_answered_or_changed(
    store: Store,
) -> None:
    link(store)
    link(store, "13", "bob")
    store.add_flags("bob", "13", [flag()], NOW)
    update(store, ("daily_loss", 5), trader="bob")

    other = call(store, "get_flags", {"account_id": "13"})
    unknown = call(store, "get_flags", {"account_id": "99"})
    update(store, ("daily_loss", 7))

    assert other == ("failed", {"error": "no account 13 is connected"})
    assert unknown == ("failed", {"error": "no account 99 is connected"})
    assert done(store, "get_flags")["flags"] == []
    assert rules(store, "bob")["daily_loss"]["threshold"] == "5"
    assert rules(store)["daily_loss"]["threshold"] == "7"
    assert store.add_flags("ann", "13", [flag()], NOW) == []
    assert store.flags("ann", "13") == []
