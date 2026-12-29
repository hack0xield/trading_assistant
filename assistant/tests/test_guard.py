"""The guard over the states polls stored (`A2-challenge-guard` AC-4, AC-13, AC-15, AC-17,
AC-19, AC-31), on the real store."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal as D
from pathlib import Path
from typing import Any

import pytest

from assistant.adapters.store import Store
from assistant.app.guard import check_guard
from assistant.domain.accounts import (
    AccountRead,
    AccountState,
    ClosedTrade,
    SourceAccount,
    Transfer,
)
from assistant.domain.challenge import merge

NOW = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
# On 10 March Kyiv is UTC+2, so that day's reset is 9 March 22:00 UTC
LINKED = datetime(2026, 3, 10, 6, 0, tzinfo=UTC)
ACCOUNT = SourceAccount("11", "5001", "MetaQuotes", "Demo 11")
# Daily limit 500 (5 % of 10000), max limit 1000, floor 9000
RULES = {"starting_balance": 10000, "daily_drawdown_pct": 5, "max_drawdown_pct": 10}


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "assistant.sqlite3"


@pytest.fixture
def store(path: Path) -> Store:
    store = Store.open(path)
    store.add_trader("ann", "hash", NOW)
    return store


def state(equity: str, updated: datetime) -> AccountState:
    """With no trade after the reset, the day's starting balance is the balance, 10000."""
    return AccountState(updated, D("10000"), D(equity), ())


def link(store: Store, equity: str = "10000", updated: datetime = LINKED) -> None:
    read = AccountRead(ACCOUNT, "USD", state(equity, updated), [])
    store.link_account("ann", read, "Europe/Kyiv", NOW)


def rules(store: Store, **given: Any) -> None:
    assert store.set_challenge_rules("ann", "11", merge(None, RULES | given), NOW)


def poll(store: Store, equity: str, updated: datetime) -> None:
    read = AccountRead(ACCOUNT, "USD", state(equity, updated), [])
    store.save_account_read("11", read, NOW)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, 10, hour, minute, tzinfo=UTC)


def marks(path: Path) -> list[str | None]:
    with closing(sqlite3.connect(path)) as db:
        return [row[0] for row in db.execute("SELECT guard FROM account_states ORDER BY id")]


def warned(store: Store) -> list[tuple[str, int]]:
    return [(w.limit, w.level) for w in store.challenge_warnings("ann", "11")]


def test_cg_ac13_only_a_polled_state_of_an_account_with_rules_is_marked(
    store: Store, path: Path
) -> None:
    link(store)
    poll(store, "9000", at(7))  # no rules yet
    rules(store)
    poll(store, "9000", at(8))

    assert marks(path) == [None, None, "pending"]


def test_cg_ac13_a_level_higher_than_the_state_before_raises_one_warning(
    store: Store, path: Path
) -> None:
    link(store)
    rules(store)
    poll(store, "9740", at(7))  # daily 260 of 500: 52 %, level 50; max 26 %
    poll(store, "9700", at(8))  # daily 60 %: still 50
    poll(store, "9620", at(9))  # daily 76 %: 75; max 38 %

    assert check_guard(store, NOW) == 3

    assert warned(store) == [("daily", 50), ("daily", 75)]
    assert marks(path) == [None, "checked", "checked", "checked"]
    assert [b.kind for b in store.review_batches("checked")] == ["warning", "warning"]
    assert check_guard(store, NOW) == 0


def test_cg_ac13_a_daily_level_from_before_the_reset_counts_as_none(store: Store) -> None:
    link(store, updated=datetime(2026, 3, 9, 20, 0, tzinfo=UTC))
    rules(store)
    # 9400: daily 600 of 500, level 100; max 600 of 1000, level 50
    poll(store, "9400", datetime(2026, 3, 9, 21, 0, tzinfo=UTC))
    poll(store, "9400", datetime(2026, 3, 9, 23, 0, tzinfo=UTC))

    check_guard(store, NOW)

    assert warned(store) == [("daily", 100), ("max", 50), ("daily", 100)]


def test_cg_ac6_an_older_state_takes_the_day_start_from_the_latest_balance(
    store: Store,
) -> None:
    """Two polls before one guard tick, a loss and a deposit closed between them, after the
    reset (9 March 22:00 UTC). Broker times are naive Kyiv times, UTC+2."""
    link(store)
    rules(store)
    # 21:00 UTC on 9 March, before the reset: already in the day's starting balance
    won = ClosedTrade(
        closed=datetime(2026, 3, 9, 23, 0), profit=D("250"), commission=D("0"), swap=D("0")
    )
    # 07:30 UTC, net -300: Myfxbook's profit holds the commission and the swap
    # (A2-closed-trade-values AC-7); then a deposit of 100 at 07:45 UTC
    loss = ClosedTrade(
        closed=datetime(2026, 3, 10, 9, 30), profit=D("-300"), commission=D("-15"), swap=D("-5")
    )
    deposit = Transfer("deposit", datetime(2026, 3, 10, 9, 45), D("100"))
    first = AccountState(at(7), D("10000"), D("9700"), ())
    store.save_account_read("11", AccountRead(ACCOUNT, "USD", first, [won]), NOW)
    second = AccountState(at(8), D("9800"), D("9600"), ())  # 10000 - 300 + 100
    store.save_account_read("11", AccountRead(ACCOUNT, "USD", second, [loss, deposit]), NOW)

    assert check_guard(store, NOW) == 2

    # Day start for both states: latest balance 9800 - (-300) - 100 = 10000; daily floor
    # 10000 - 500 = 9500. First: (10000 - 9700) / 500 = 60 %, level 50, 200 left (max 30 %).
    # Second: (10000 - 9600) / 500 = 80 %, level 75, 100 left (max 40 %).
    # With the first state's own balance, 10000 + 300 - 100 = 10200: floor 9700, 100 %.
    found = [
        (w.limit, w.level, w.share, w.day_start, w.floor, w.money_left)
        for w in store.challenge_warnings("ann", "11")
    ]
    assert found == [
        ("daily", 50, D("60"), D("10000"), D("9500"), D("200")),
        ("daily", 75, D("80"), D("10000"), D("9500"), D("100")),
    ]


def test_cg_ac15_a_warning_is_stored_with_its_figures(store: Store) -> None:
    link(store)
    rules(store)
    poll(store, "9620", at(9))

    check_guard(store, NOW)

    [warning] = store.challenge_warnings("ann", "11")
    [batch] = store.review_batches("checked")
    assert (warning.trader_id, warning.account_id, warning.batch_id) == ("ann", "11", batch.id)
    assert (warning.limit, warning.level, warning.share) == ("daily", 75, D("76"))
    assert (warning.basis, warning.used, warning.floor) == ("equity", D("9620"), D("9500"))
    assert (warning.money_left, warning.day_start) == (D("120"), D("10000"))
    assert (warning.updated, warning.raised_at) == (at(9), NOW)
    assert store.challenge_warnings("bob", "11") == []


def test_cg_ac17_the_bundle_holds_the_warnings_and_each_limit_and_nothing_else(
    store: Store,
) -> None:
    link(store)
    rules(store, prop_firm="Acme")
    poll(store, "9620", at(9))

    check_guard(store, NOW)

    [batch] = store.review_batches("checked")
    assert (batch.trader_id, batch.account_id, batch.kind) == ("ann", "11", "warning")
    assert batch.updated == at(9)
    assert batch.bundle == {
        "account": {"name": "Demo 11", "currency": "USD", "updated": "2026-03-10T09:00:00Z"},
        "prop_firm": "Acme",
        "warnings": [
            {
                "limit": "daily",
                "level": 75,
                "share_used_pct": "76.00",
                "measured_on": "equity",
                "equity": "9620.00",
                "floor": "9500.00",
                "money_left": "120.00",
                "day_start_balance": "10000.00",
                "updated": "2026-03-10T09:00:00Z",
                "raised_at": "2026-03-10T12:00:00Z",
            }
        ],
        "limits": [
            {
                "limit": "daily",
                "drawdown_pct": "5",
                "daily_base": "initial",
                "reset_zone": "Europe/Kyiv",
                "measured_on": "equity",
                "floor": "9500.00",
                "share_used_pct": "76.00",
                "level": 75,
                "money_left": "120.00",
            },
            {
                "limit": "max",
                "drawdown_pct": "10",
                "measured_on": "equity",
                "floor": "9000.00",
                "share_used_pct": "38.00",
                "level": "none",
                "money_left": "620.00",
            },
        ],
        "warning_levels": [50, 75, 90],
    }


def test_cg_ac17_a_limit_that_is_not_checked_says_why(store: Store) -> None:
    link(store)
    store.set_account_zone("11", None)
    rules(store)
    poll(store, "9400", at(9))

    check_guard(store, NOW)

    [batch] = store.review_batches("checked")
    assert batch.bundle is not None
    assert batch.bundle["prop_firm"] == "not set"
    assert batch.bundle["limits"][0] == {
        "limit": "daily",
        "drawdown_pct": "5",
        "daily_base": "initial",
        "reset_zone": "the account's broker zone, not set",
        "not_checked": "the account's broker zone is not set",
    }
    assert warned(store) == [("max", 50)]


def test_cg_ac4_a_state_of_an_account_whose_rules_were_cleared_raises_nothing(
    store: Store, path: Path
) -> None:
    link(store)
    rules(store)
    poll(store, "9000", at(9))
    store.clear_challenge_rules("ann", "11")

    assert check_guard(store, NOW) == 1

    assert marks(path) == [None, "checked"]
    assert warned(store) == []
    assert store.review_batches("checked") == []


def test_cg_ac19_changed_rules_apply_to_later_states_and_stored_warnings_stay(
    store: Store,
) -> None:
    link(store)
    rules(store)
    poll(store, "9620", at(9))  # daily 76 %
    check_guard(store, NOW)
    before = store.challenge_warnings("ann", "11")

    rules(store, warning_levels=[30])
    assert check_guard(store, NOW) == 0  # a rule change alone raises nothing (D-3)
    # The daily limit stays at level 30 on both states; the max one goes from 20 % to 40 %
    poll(store, "9800", at(9, 30))
    check_guard(store, NOW)
    poll(store, "9600", at(10))
    check_guard(store, NOW)

    after = store.challenge_warnings("ann", "11")
    assert after[: len(before)] == before
    assert [(w.limit, w.level) for w in after[len(before) :]] == [("max", 30)]


def test_cg_ac31_rules_and_warnings_survive_a_restart(store: Store, path: Path) -> None:
    link(store)
    rules(store)
    poll(store, "9620", at(9))
    check_guard(store, NOW)
    before = store.challenge_warnings("ann", "11")

    again = Store.open(path)

    assert again.challenge_rules("ann", "11") == merge(None, RULES)
    assert again.challenge_warnings("ann", "11") == before
