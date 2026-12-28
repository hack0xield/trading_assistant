"""The poll of every connected account (`A2-accounts` AC-10, AC-11, AC-14, AC-26, AC-36)."""

import asyncio
import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from test_myfxbook import Server, answer
from test_myfxbook import source as myfxbook

from assistant.adapters.store import Store
from assistant.app.accounts import AccountSourceError
from assistant.domain.accounts import (
    AccountInfo,
    AccountPoll,
    AccountRead,
    AccountState,
    ClosedTrade,
    Position,
    SourceAccount,
)
from assistant.entrypoints.account_poll import PollSummary, poll_accounts, poll_forever
from assistant.entrypoints.settings import Settings

NOW = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
UPDATED = datetime(2026, 3, 2, 9, 30, tzinfo=UTC)
POSITION = Position(symbol="EURUSD", side="buy", volume=Decimal("0.10"))
TRADE = ClosedTrade(symbol="XAUUSD", closed=datetime(2026, 3, 1, 11, 0), profit=Decimal("1.00"))
SETTINGS = replace(
    Settings.from_env(), myfxbook_email="admin@example.test", myfxbook_password="secret-password"
)


class Source:
    """Accounts `77` and `88`; `fails` maps a call to the error it raises."""

    def __init__(self) -> None:
        self.listed = ["77", "88"]
        self.updated = UPDATED
        self.trades = [TRADE]
        self.fails: dict[str, AccountSourceError] = {}
        self.calls: list[str] = []

    def _call(self, name: str) -> None:
        self.calls.append(name)
        if name in self.fails:
            raise self.fails[name]

    def refresh(self) -> None:
        self.calls.append("refresh")

    def accounts(self):
        self._call("accounts")
        return [SourceAccount(i, login=f"login-{i}") for i in self.listed]

    def info(self, account_id):
        self._call(f"info {account_id}")
        return AccountInfo("USD", None, Decimal("1000"), Decimal("998"), self.updated)

    def positions(self, account_id):
        self._call(f"positions {account_id}")
        return [POSITION]

    def history(self, account_id, start, end):
        self._call(f"history {account_id}")
        return list(self.trades)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store.open(tmp_path / "assistant.sqlite3")


def link(store: Store, account_id: str = "77", trader_id: str = "ann") -> None:
    read = AccountRead(SourceAccount(account_id), "USD", None, [])
    store.link_account(trader_id, read, None, NOW - timedelta(days=1))


STATE = AccountState(UPDATED, Decimal("1000"), Decimal("998"), (POSITION,))


def test_ac11_a_new_update_time_stores_a_state_with_its_positions(store: Store, caplog) -> None:
    link(store)
    source = Source()
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    assert poll_accounts(source, store, NOW) == PollSummary(accounts=1, states=1, entries=1)

    assert store.latest_account_state("ann", "77") == STATE
    assert store.account_history("ann", "77") == [TRADE]
    assert store.linked_account("77").polled == NOW
    assert store.account_poll() == AccountPoll(NOW, None)
    assert "1 accounts read, 1 states and 1 entries added" in caplog.text


def test_positions_and_history_are_read_only_when_the_update_time_changes(store: Store) -> None:
    link(store)
    source = Source()
    poll_accounts(source, store, NOW)
    source.calls.clear()

    assert poll_accounts(source, store, NOW) == PollSummary(accounts=1, states=0, entries=0)
    assert source.calls == ["refresh", "accounts", "info 77"]

    source.updated = UPDATED + timedelta(hours=4)
    assert poll_accounts(source, store, NOW).states == 1
    assert source.calls[-2:] == ["positions 77", "history 77"]


def test_with_no_connected_account_the_list_is_still_read(store: Store) -> None:
    source = Source()

    assert poll_accounts(source, store, NOW) == PollSummary(accounts=0, states=0, entries=0)

    assert source.calls == ["refresh", "accounts"]
    assert store.account_poll() == AccountPoll(NOW, None)


def test_ac14_ac36_an_account_myfxbook_drops_is_marked_and_resumes(store: Store) -> None:
    link(store)
    source = Source()
    poll_accounts(source, store, NOW)

    source.listed = ["88"]
    later = NOW + timedelta(minutes=15)
    assert poll_accounts(source, store, later) == PollSummary(accounts=0, states=0, entries=0)
    assert store.linked_account("77").held is False
    assert store.linked_account("77").polled == NOW
    assert store.latest_account_state("ann", "77") == STATE
    assert store.account_history("ann", "77") == [TRADE]

    source.listed = ["77"]
    source.updated = UPDATED + timedelta(hours=4)
    assert poll_accounts(source, store, later).states == 1
    assert store.linked_account("77").held is True


@pytest.mark.parametrize(
    ("kind", "reason"),
    [("refused", "credentials_refused"), ("unavailable", "myfxbook_unavailable")],
)
def test_ac26_a_failed_poll_keeps_the_last_success(store: Store, caplog, kind, reason) -> None:
    link(store)
    source = Source()
    poll_accounts(source, store, NOW)
    source.fails["accounts"] = AccountSourceError(kind, "no luck")
    caplog.clear()

    summary = poll_accounts(source, store, NOW + timedelta(minutes=15))

    assert summary.error == reason
    assert store.account_poll() == AccountPoll(NOW, reason)
    assert "no luck" in caplog.text


def test_a_failed_read_stores_no_state_and_the_other_accounts_are_read(store: Store) -> None:
    link(store)
    link(store, "88", "bob")
    source = Source()
    source.fails["history 77"] = AccountSourceError("unavailable", "HTTP 500")

    summary = poll_accounts(source, store, NOW)

    assert summary == PollSummary(1, states=1, entries=1, error="myfxbook_unavailable")
    assert store.latest_account_state("ann", "77") is None
    assert store.latest_account_state("bob", "88") == STATE
    assert store.account_poll() == AccountPoll(None, "myfxbook_unavailable")

    source.fails.clear()
    assert poll_accounts(source, store, NOW).states == 1  # read again, though nothing changed


def test_refresh_reads_the_list_again_in_the_same_session() -> None:
    second = answer("get-my-accounts.json")
    second["accounts"] = second["accounts"][:1]
    server = Server(get_my_accounts=[answer("get-my-accounts.json"), second])
    client = myfxbook(server)
    first = client.accounts()

    client.refresh()

    assert len(client.accounts()) == 1 < len(first)
    assert server.methods == ["login", "get-my-accounts", "get-my-accounts"]


class Clocked:
    """A source whose poll takes the next of `took` seconds."""

    def __init__(self, source, clock: list[datetime], took) -> None:
        self.source, self.clock, self.took = source, clock, took

    def __getattr__(self, name):
        return getattr(self.source, name)

    def refresh(self) -> None:
        self.clock[0] += timedelta(seconds=next(self.took))
        self.source.refresh()


def run_polls(store: Store, make_source, settings: Settings, took: list[float]) -> list[float]:
    """Runs the loop until its sleep number `len(took)`; `took` are each poll's seconds. Returns
    what it slept."""
    slept: list[float] = []
    clock = [NOW]
    seconds_taken = iter(took)

    def make(given, zone):
        assert zone is None
        return Clocked(make_source(), clock, seconds_taken)

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) == len(took):
            raise asyncio.CancelledError
        clock[0] += timedelta(seconds=seconds)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(poll_forever(store, make, settings, lambda: clock[0], sleep))
    return slept


def test_ac10_polls_every_15_minutes_from_start_to_start(store: Store) -> None:
    source = Source()
    made: list[Source] = []

    def make() -> Source:
        made.append(source)
        return source

    assert run_polls(store, make, SETTINGS, [60, 0, 1200]) == [840, 900, 0]
    assert len(made) == 1  # one client and its session for every poll


def test_ac10_no_error_ends_the_polling(store: Store) -> None:
    link(store)
    source = Source()
    source.fails["info 77"] = ValueError("boom")

    assert run_polls(store, lambda: source, SETTINGS, [0, 0]) == [900, 900]
    assert store.account_poll() == AccountPoll(None, "myfxbook_unavailable")


@pytest.mark.parametrize("missing", ["myfxbook_email", "myfxbook_password"])
def test_ac26_without_credentials_nothing_is_asked(store: Store, missing: str) -> None:
    store.set_account_poll(AccountPoll(NOW, None))

    def make() -> Source:
        raise AssertionError("no client without credentials")

    run_polls(store, make, replace(SETTINGS, **{missing: ""}), [0])

    assert store.account_poll() == AccountPoll(NOW, "credentials_missing")


def test_ac26_a_refused_login_during_an_account_read_ends_the_poll(store: Store) -> None:
    link(store)
    link(store, "88", "bob")
    source = Source()
    poll_accounts(source, store, NOW)
    source.updated = UPDATED + timedelta(hours=4)
    source.fails = {
        f"info {i}": AccountSourceError("refused", "Invalid session.") for i in ("77", "88")
    }
    source.calls.clear()

    summary = poll_accounts(source, store, NOW + timedelta(minutes=15))

    assert summary == PollSummary(0, states=0, entries=0, error="credentials_refused")
    assert [call for call in source.calls if call.startswith("info")] in (["info 77"], ["info 88"])
    assert store.account_poll() == AccountPoll(NOW, "credentials_refused")


def test_a_stored_state_and_no_update_time_reads_and_stores_nothing_more(store: Store) -> None:
    link(store)
    source = Source()
    poll_accounts(source, store, NOW)
    source.updated = None
    source.trades = [TRADE, replace(TRADE, symbol="EURUSD")]
    source.calls.clear()

    assert poll_accounts(source, store, NOW) == PollSummary(accounts=1, states=0, entries=0)

    assert source.calls == ["refresh", "accounts", "info 77"]
    assert store.latest_account_state("ann", "77") == STATE
    assert store.account_history("ann", "77") == [TRADE]


def test_dc_ac17_a_poll_puts_what_it_stored_in_one_review_batch(store: Store) -> None:
    link(store)
    source = Source()

    poll_accounts(source, store, NOW)

    [trade] = store.stored_trades("ann", "77")
    [position] = store.stored_positions("ann", "77")
    assert trade.batch is not None and position.batch == trade.batch

    source.updated = UPDATED + timedelta(hours=4)  # the same trade and position again
    poll_accounts(source, store, NOW)

    assert [t.batch for t in store.stored_trades("ann", "77")] == [trade.batch]
    assert [p.batch for p in store.stored_positions("ann", "77")] == [trade.batch, None]
