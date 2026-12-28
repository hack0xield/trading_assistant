"""The service's poll of every connected account (`A2-accounts` AC-10 to AC-14, AC-36), and the
Myfxbook client it shares with `asst account`."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from assistant.app.accounts import (
    AccountSourceError,
    day_range,
    needs_rest,
    sync_account_state,
)
from assistant.app.ports import Store, StoreError
from assistant.domain.accounts import AccountPoll, AccountRead, AccountState, SourceAccount
from assistant.entrypoints.settings import Settings, SettingsError

if TYPE_CHECKING:
    from assistant.adapters.myfxbook import Myfxbook

EVERY = timedelta(minutes=15)  # from one poll's start to the next (`A2-accounts` D-3)
REFUSED = "credentials_refused"
MISSING = "credentials_missing"
UNAVAILABLE = "myfxbook_unavailable"

logger = logging.getLogger(__name__)

# Builds the Myfxbook client from the settings and Myfxbook's zone; tests pass a fake.
MakeSource = Callable[[Settings, ZoneInfo | None], "Myfxbook"]


def build_source(settings: Settings, zone: ZoneInfo | None) -> Myfxbook:
    """Imported here: only the accounts need the client."""
    from assistant.adapters.myfxbook import Myfxbook

    return Myfxbook(settings.myfxbook_email, settings.myfxbook_password, zone)


@dataclass(frozen=True)
class PollSummary:
    accounts: int  # read
    states: int  # added
    entries: int  # added
    error: str | None = None


def read_account(
    source: Myfxbook, account: SourceAccount, latest: AccountState | None, now: datetime
) -> AccountRead:
    """The account's info and, when `needs_rest`, its positions and history. A state needs
    Myfxbook's update time; without one only the history is kept."""
    info = source.info(account.id)
    state = history = None
    if needs_rest(latest, info):
        positions = source.positions(account.id)
        # Myfxbook takes no range: it gives its last entries whatever the days
        history = source.history(account.id, *day_range(date.min, now.date()))
        if info.updated is not None:
            state = AccountState(info.updated, info.balance, info.equity, tuple(positions))
    return AccountRead(account, info.currency, state, history)


def poll_accounts(source: Myfxbook, store: Store, now: datetime) -> PollSummary:
    """One poll. An account whose read fails keeps the others from nothing; a refused login
    ends the poll. The result is logged and stored (AC-26); `StoreError` is the caller's."""
    accounts = states = entries = 0
    try:
        source.refresh()
        listed = {account.id: account for account in source.accounts()}
        held = []
        for account in store.linked_accounts():
            found = listed.get(account.id)
            if account.held != (found is not None):
                store.set_account_held(account.id, found is not None)
                logger.warning(
                    "Myfxbook %s account %s",
                    "holds again" if found else "no longer holds",
                    account.id,
                )
            if found is not None:
                held.append((account, found))
        failed = None
        for account, found in held:
            try:
                latest = store.latest_account_state(account.trader_id, account.id)
                read = read_account(source, found, latest, now)
            except AccountSourceError as e:
                if e.kind == "refused":
                    raise
                failed = failed or e
                continue
            added = sync_account_state(store, account.id, read, now)
            accounts += 1
            states += added.states
            entries += added.entries
        if failed is not None:
            raise failed
    except AccountSourceError as e:
        error = REFUSED if e.kind == "refused" else UNAVAILABLE
        store.set_account_poll(AccountPoll(store.account_poll().polled, error))
        logger.error(
            "account poll failed, %s: %s (%d accounts read, %d states and %d entries added)",
            error,
            e.detail,
            accounts,
            states,
            entries,
        )
        return PollSummary(accounts, states, entries, error)
    store.set_account_poll(AccountPoll(now, None))
    logger.info(
        "account poll: %d accounts read, %d states and %d entries added", accounts, states, entries
    )
    return PollSummary(accounts, states, entries)


def _record_failure(store: Store, error: str) -> None:
    try:
        store.set_account_poll(AccountPoll(store.account_poll().polled, error))
    except StoreError:
        logger.exception("the account poll's failure was not stored")


async def poll_forever(
    store: Store,
    make_source: MakeSource,
    settings: Settings,
    now: Callable[[], datetime],
    sleep: Callable[[float], Awaitable[None]],
) -> None:
    """Polls every `EVERY` until cancelled, with one client, so one Myfxbook session. Without
    credentials nothing is asked. A failure never ends the loop."""
    source = None
    while True:
        started = now()
        try:
            settings.check_myfxbook()
            source = source or make_source(settings, None)
            await asyncio.to_thread(poll_accounts, source, store, started)
        except SettingsError as e:
            logger.warning("account poll not run: %s", e)
            _record_failure(store, MISSING)
        except Exception:
            logger.exception("account poll failed")
            _record_failure(store, UNAVAILABLE)
        await sleep(max((started + EVERY - now()).total_seconds(), 0))
