"""The stored linked accounts, their states and history (`A2-accounts` AC-12, AC-13, AC-28)."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from assistant.adapters.store import Store
from assistant.domain.accounts import (
    AccountPoll,
    AccountRead,
    AccountState,
    Added,
    ClosedTrade,
    LinkedAccount,
    Position,
    Removed,
    SourceAccount,
    Transfer,
)
from assistant.domain.discipline import Flag, StoredTrade
from assistant.domain.reviews import Kind

NOW = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=15)
UPDATED = datetime(2026, 3, 2, 9, 30, tzinfo=UTC)
ACCOUNT = SourceAccount("77", login="555", server="MetaQuotes", name="Demo")
POSITION = Position(
    symbol="EURUSD",
    side="buy",
    volume=Decimal("0.10"),
    opened=datetime(2026, 3, 2, 8, 0),  # broker time, kept as given
    open_price=Decimal("1.0845"),
    stop_loss=None,
    take_profit=Decimal("1.0900"),
    swap=Decimal("0"),
    profit=Decimal("-1.20"),
)
STATE = AccountState(UPDATED, Decimal("1000.00"), None, (POSITION,))
TRADE = ClosedTrade(
    symbol="XAUUSD",
    side="sell",
    volume=Decimal("0.01"),
    opened=datetime(2026, 3, 1, 10, 0),
    closed=datetime(2026, 3, 1, 11, 0),
    open_price=Decimal("2000.5"),
    close_price=Decimal("1999.5"),
    profit=Decimal("1.00"),
    commission=None,
    swap=Decimal("0"),
)
DEPOSIT = Transfer("deposit", datetime(2026, 2, 28, 9, 0), Decimal("1000.00"))


def read(state=STATE, history=(DEPOSIT, TRADE), account=ACCOUNT) -> AccountRead:
    return AccountRead(account, "USD", state, None if history is None else list(history))


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "assistant.sqlite3"


@pytest.fixture
def store(path: Path) -> Store:
    return Store.open(path)


def test_ac28_a_link_and_its_data_survive_reopening_the_file(store: Store, path: Path) -> None:
    assert store.link_account("ann", read(), "Europe/Athens", NOW) == Added(states=1, entries=2)

    again = Store.open(path)

    linked = LinkedAccount(
        "77", "ann", "Europe/Athens", "555", "MetaQuotes", "Demo", "USD", True, False, NOW
    )
    assert again.linked_account("77") == linked
    assert again.linked_accounts() == [linked]
    assert again.trader_accounts("ann") == [linked]
    assert again.latest_account_state("ann", "77") == STATE
    assert again.account_history("ann", "77") == [DEPOSIT, TRADE]


def test_another_trader_reads_nothing_of_an_account(store: Store) -> None:
    store.link_account("ann", read(), None, NOW)

    assert store.trader_accounts("bob") == []
    assert store.latest_account_state("bob", "77") is None
    assert store.account_history("bob", "77") == []


def test_ac13_the_same_answer_stores_nothing_new(store: Store) -> None:
    store.link_account("ann", read(), None, NOW)

    assert store.save_account_read("77", read(), LATER) == Added(states=0, entries=0)

    assert store.linked_account("77").polled == LATER
    assert store.account_history("ann", "77") == [DEPOSIT, TRADE]
    assert store.remove_account("77") == Removed(states=1, positions=1, trades=1, transfers=1)


def test_ac13_entries_with_missing_fields_are_stored_once(store: Store) -> None:
    empty = [ClosedTrade(), Transfer()]
    store.link_account("ann", read(history=empty), None, NOW)

    assert store.save_account_read("77", read(history=empty), LATER).entries == 0


def test_ac12_new_entries_are_added_and_earlier_ones_kept(store: Store) -> None:
    store.link_account("ann", read(history=[DEPOSIT, TRADE]), None, NOW)
    changed = replace(TRADE, profit=Decimal("1.01"))  # spec 6.9: a changed one is a new entry
    newer = replace(TRADE, closed=datetime(2026, 3, 2, 11, 0))

    added = store.save_account_read("77", read(history=[changed, newer]), LATER)

    assert added.entries == 2
    assert store.account_history("ann", "77") == [DEPOSIT, TRADE, changed, newer]


def test_a_state_is_added_only_for_an_update_time_unlike_the_latest(store: Store) -> None:
    store.link_account("ann", read(), None, NOW)
    second = AccountState(UPDATED + timedelta(hours=4), Decimal("999"), Decimal("998.5"), ())

    assert store.save_account_read("77", read(state=second, history=None), LATER).states == 1
    assert store.latest_account_state("ann", "77") == second
    # spec 6.6: a time that moved back is a new state
    assert store.save_account_read("77", read(history=None), LATER).states == 1
    assert store.latest_account_state("ann", "77") == STATE


def test_a_read_refreshes_the_details_and_marks_the_account_held(store: Store) -> None:
    store.link_account("ann", read(), None, NOW)
    store.set_account_held("77", False)
    assert store.linked_account("77").held is False
    renamed = SourceAccount("77", login="555", server="Admiral", name="Prop\x07 one")

    store.save_account_read("77", read(state=None, history=None, account=renamed), LATER)

    linked = store.linked_account("77")
    assert (linked.broker, linked.name, linked.held) == ("Admiral", "Prop one", True)


def test_a_read_of_an_account_that_is_not_linked_stores_nothing(store: Store) -> None:
    assert store.save_account_read("77", read(), NOW) == Added(0, 0)
    assert store.linked_accounts() == []
    assert store.account_history("ann", "77") == []


def test_symbols_are_cleaned_before_they_are_stored(store: Store) -> None:
    store.link_account(
        "ann",
        read(
            state=AccountState(UPDATED, None, None, (replace(POSITION, symbol="EUR\x1bUSD"),)),
            history=[replace(TRADE, symbol="XAU\u2028USD")],
        ),
        None,
        NOW,
    )

    assert store.latest_account_state("ann", "77").positions[0].symbol == "EURUSD"
    assert store.account_history("ann", "77")[0].symbol == "XAUUSD"


@pytest.mark.parametrize(("count", "capped"), [(49, False), (50, True)])
def test_capped_when_the_first_read_gave_50_entries(store: Store, count: int, capped: bool) -> None:
    entries = [replace(TRADE, profit=Decimal(i)) for i in range(count)]

    store.link_account("ann", read(history=entries), None, NOW)
    store.save_account_read("77", read(history=[DEPOSIT]), LATER)  # later reads don't change it

    assert store.linked_account("77").capped is capped


def test_the_zone_is_set_and_cleared(store: Store) -> None:
    store.link_account("ann", read(), None, NOW)

    assert store.set_account_zone("77", "Europe/Athens") is True
    assert store.linked_account("77").zone == "Europe/Athens"
    assert store.set_account_zone("77", None) is True
    assert store.linked_account("77").zone is None
    assert store.set_account_zone("99", "Europe/Athens") is False


def test_removing_an_account_deletes_only_its_data(store: Store) -> None:
    store.link_account("ann", read(), None, NOW)
    other = SourceAccount("88", login="556")
    store.link_account("bob", read(account=other), None, NOW)

    assert store.remove_account("77") == Removed(states=1, positions=1, trades=1, transfers=1)

    assert store.remove_account("77") is None
    assert store.linked_account("77") is None
    assert store.account_history("ann", "77") == []
    assert store.latest_account_state("ann", "77") is None
    assert store.account_history("bob", "88") == [DEPOSIT, TRADE]
    assert store.latest_account_state("bob", "88") == STATE


def test_the_last_poll_is_kept(store: Store, path: Path) -> None:
    assert store.account_poll() == AccountPoll(None, None)

    store.set_account_poll(AccountPoll(NOW, "myfxbook_unavailable"))

    assert Store.open(path).account_poll() == AccountPoll(NOW, "myfxbook_unavailable")


def rows(path: Path, sql: str) -> list[tuple]:
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql).fetchall()


BATCHES = (
    "SELECT id, trader_id, account_id, chat_id, state, kind, bundle, updated FROM review_batches"
)


def test_dc_ac39_a_polled_trade_keeps_its_stop_loss_and_take_profit(store: Store) -> None:
    store.link_account("ann", read(history=[]), None, NOW)
    protected = replace(TRADE, stop_loss=Decimal("0"), take_profit=Decimal("1990.5"))

    store.save_account_read("77", read(history=[protected]), LATER)

    assert store.account_history("ann", "77") == [protected]


def test_dc_ac17_the_first_link_of_an_account_makes_no_batch(store: Store, path: Path) -> None:
    assert store.link_account("ann", read(), None, NOW).batch is None

    assert rows(path, BATCHES) == []
    assert [t.batch for t in store.stored_trades("ann", "77")] == [None]
    assert [p.batch for p in store.stored_positions("ann", "77")] == [None]


def test_dc_ac17_a_poll_marks_only_the_new_trades_and_newly_seen_positions(
    store: Store, path: Path
) -> None:
    store.link_account("ann", read(), None, NOW)
    newer = replace(TRADE, closed=datetime(2026, 3, 2, 11, 0))
    second = replace(POSITION, symbol="GBPUSD")
    later = UPDATED + timedelta(hours=4)
    state = AccountState(later, Decimal("999"), None, (replace(POSITION, profit=None), second))

    added = store.save_account_read("77", read(state=state, history=[TRADE, newer]), LATER)

    [batch] = rows(path, BATCHES)
    assert batch == (added.batch, "ann", "77", None, "pending", None, None, batch[7])
    assert datetime.fromisoformat(batch[7]) == later
    assert [(t.trade, t.batch) for t in store.stored_trades("ann", "77")] == [
        (TRADE, None),
        (newer, added.batch),
    ]
    assert [
        (p.position.symbol, p.updated, p.batch) for p in store.stored_positions("ann", "77")
    ] == [
        ("EURUSD", UPDATED, None),
        ("EURUSD", later, None),
        ("GBPUSD", later, added.batch),
    ]
    assert store.stored_trades("bob", "77") == store.stored_positions("bob", "77") == []


def test_dc_ac17_a_poll_with_nothing_new_makes_no_batch(store: Store, path: Path) -> None:
    store.link_account("ann", read(), None, NOW)
    moved = AccountState(UPDATED + timedelta(hours=4), Decimal("999"), None, (POSITION,))
    withdrawal = Transfer("withdrawal", datetime(2026, 3, 2, 9, 0), Decimal("-5"))

    added = store.save_account_read("77", read(state=moved, history=[TRADE, withdrawal]), LATER)

    assert (added.states, added.entries, added.batch) == (1, 1, None)
    assert rows(path, BATCHES) == []


def test_dc_ac40_a_database_from_before_gains_the_columns_and_keeps_its_rows(path: Path) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE account_trades (trader_id TEXT NOT NULL, account_id TEXT NOT NULL, "
            "symbol TEXT, side TEXT, volume TEXT, opened TEXT, closed TEXT, open_price TEXT, "
            "close_price TEXT, profit TEXT, commission TEXT, swap TEXT)"
        )
        db.execute(
            "INSERT INTO account_trades (trader_id, account_id, symbol) "
            "VALUES ('ann', '77', 'XAUUSD')"
        )

    store = Store.open(path)
    Store.open(path)  # a second open adds nothing more

    [row] = store.stored_trades("ann", "77")
    assert (row.trade, row.batch) == (ClosedTrade(symbol="XAUUSD"), None)


def flagged(rule: str, trade: ClosedTrade, day: date | None = None) -> Flag:
    subject = StoredTrade(trade, True)
    return Flag(rule, "minor", Decimal("1"), Decimal("2"), subject, (), day)


def test_dc_ac16_a_rule_is_stored_once_per_trade_and_a_day_rule_once_per_day(
    store: Store,
) -> None:
    store.link_account("ann", read(), None, NOW)
    other = replace(TRADE, symbol="EURUSD")
    # the same stored trade: its stop loss is not among the columns that tell trades apart
    same = replace(TRADE, stop_loss=Decimal("2001"))
    # another trade with the match key of AC-11 (a partial close of equal size): its own flag
    twin = replace(TRADE, closed=datetime(2026, 3, 1, 11, 30), close_price=Decimal("1999"))
    day = date(2026, 3, 1)
    first = [flagged("risk_reward", TRADE), flagged("overtrading", TRADE, day)]

    assert store.add_flags("ann", "77", first, NOW) == first

    again = [
        flagged("risk_reward", same),
        flagged("risk_reward", twin),
        flagged("overtrading", other, day),
        flagged("risk_reward", other),
        flagged("overtrading", other, date(2026, 3, 2)),
    ]
    expected = [again[1], *again[3:]]
    assert Store.open(store.path).add_flags("ann", "77", again, LATER) == expected


def test_removing_an_account_deletes_its_flags_and_batches(store: Store, path: Path) -> None:
    store.link_account("ann", read(), None, NOW)
    other = SourceAccount("88", login="556")
    store.link_account("bob", read(account=other), None, NOW)
    for trader, account_id in (("ann", "77"), ("bob", "88")):
        newer = replace(TRADE, closed=datetime(2026, 3, 2, 11, 0))
        added = store.save_account_read(account_id, read(state=None, history=[newer]), LATER)
        assert added.batch is not None
        flags = [flagged("risk_reward", newer)]
        due = [date(2026, 3, 2)]
        store.save_checked_batch(trader, added.batch, flags, NOW, quiet, due=due)

    store.remove_account("77")

    assert rows(path, "SELECT account_id FROM review_batches") == [("88",)]
    assert rows(path, "SELECT account_id FROM flags") == [("88",)]
    assert rows(path, "SELECT account_id FROM overtrading_due") == [("88",)]


def quiet(added: list[Flag]) -> tuple[Kind, dict[str, Any]]:
    return "quiet", {}


def test_dc_ac11_a_checked_batch_sets_the_accounts_due_days(store: Store) -> None:
    store.link_account("ann", read(), None, NOW)
    first, second = (
        store.save_account_read("77", read(state=None, history=[replace(TRADE, closed=c)]), NOW)
        for c in (datetime(2026, 3, 2, 11, 0), datetime(2026, 3, 2, 12, 0))
    )
    assert first.batch is not None and second.batch is not None
    days = [date(2026, 3, 1), date(2026, 3, 2)]

    assert store.save_checked_batch("ann", first.batch, [], NOW, quiet, due=days)
    assert store.overtrading_due("ann", "77") == set(days)
    # another trader's batch, or one already checked, changes nothing
    assert not store.save_checked_batch("bob", second.batch, [], NOW, quiet, due=[])
    assert not store.save_checked_batch("ann", first.batch, [], NOW, quiet, due=[])
    assert store.overtrading_due("ann", "77") == set(days)
    assert store.overtrading_due("bob", "77") == frozenset()
    # the next check replaces them
    assert store.save_checked_batch("ann", second.batch, [], NOW, quiet, due=days[1:])
    assert store.overtrading_due("ann", "77") == {date(2026, 3, 2)}
