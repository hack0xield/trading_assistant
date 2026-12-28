"""The rules for a trading account read from Myfxbook: the probe's (`A0-account-source` AC-8,
AC-9, AC-13 to AC-15) and the poll's (`A2-accounts` 8.2). Plain functions: Myfxbook is the one
source, so there is no port (ARCH-4.3)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from assistant.app.ports import Store
from assistant.domain.accounts import (
    AccountInfo,
    AccountRead,
    AccountState,
    Added,
    ClosedTrade,
    Position,
    Transfer,
)

DEFAULT_DAYS = 30  # AC-9


class AccountSourceError(Exception):
    """Myfxbook could not be read. `detail` is fixed text or Myfxbook's own message passed
    through `clean`: never a credential, session ID or request URL (spec 7.1)."""

    def __init__(
        self, kind: Literal["refused", "unknown_account", "unavailable"], detail: str
    ) -> None:
        super().__init__(kind, detail)
        self.kind = kind
        self.detail = detail


class AccountError(Exception):
    """What was asked of the linked accounts cannot be done; `message` is what to say.
    `linked`: the account is already linked to that trader, so nothing is left to do."""

    def __init__(self, message: str, *, linked: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.linked = linked


def _utc(at: datetime) -> datetime:
    """A naive time is compared as if it were UTC."""
    return at.replace(tzinfo=UTC) if at.tzinfo is None else at.astimezone(UTC)


def _ended(entry: ClosedTrade | Transfer) -> datetime | None:
    return entry.closed if isinstance(entry, ClosedTrade) else entry.at


def default_days(today: date) -> tuple[date, date]:
    return today - timedelta(days=DEFAULT_DAYS - 1), today


def day_range(first_day: date, last_day: date) -> tuple[datetime, datetime]:
    """The UTC days `first_day` to `last_day` as times, both ends inclusive."""
    return datetime.combine(first_day, time.min, UTC), datetime.combine(last_day, time.max, UTC)


def by_open_time(positions: list[Position]) -> list[Position]:
    """Oldest first; a position without its open time comes last (AC-8)."""
    return sorted(positions, key=lambda p: (p.opened is None, _utc(p.opened) if p.opened else None))


def closed_on(
    history: list[ClosedTrade | Transfer], first_day: date, last_day: date
) -> list[ClosedTrade | Transfer]:
    """What closed on the UTC days `first_day` to `last_day`, oldest first (AC-9). An entry
    without its time cannot be placed in the range and is left out."""
    dated = [(_utc(at), entry) for entry in history if (at := _ended(entry)) is not None]
    return [
        entry
        for at, entry in sorted(dated, key=lambda pair: pair[0])
        if first_day <= at.date() <= last_day
    ]


def needs_rest(latest: AccountState | None, info: AccountInfo) -> bool:
    """Whether to read the positions and the history too: when nothing is stored, or Myfxbook's
    update time changed (`A2-accounts` 8.2)."""
    return latest is None or (info.updated is not None and info.updated != latest.updated)


def sync_account_state(store: Store, account_id: str, read: AccountRead, now: datetime) -> Added:
    """Stores what a poll read of a linked account (`A2-accounts` AC-11 to AC-13)."""
    return store.save_account_read(account_id, read, now)


def check_link(store: Store, trader_id: str, account_id: str) -> None:
    """Raises `AccountError` when the account cannot be linked to the trader: an unknown trader
    (`A2-accounts` AC-2), or an account already linked (AC-3, AC-6, D-7)."""
    if store.trader(trader_id) is None:
        raise AccountError(f"no trader {trader_id!r}")
    linked = store.linked_account(account_id)
    if linked is None:
        return
    if linked.trader_id == trader_id:
        raise AccountError(
            f"account {account_id} is already connected to trader {trader_id}", linked=True
        )
    raise AccountError(f"account {account_id} is connected to trader {linked.trader_id}")


def connect_account(
    store: Store, trader_id: str, read: AccountRead, zone: str | None, now: datetime
) -> Added:
    """Links the account and stores its first read (`A2-accounts` AC-1)."""
    check_link(store, trader_id, read.account.id)
    return store.link_account(trader_id, read, zone, now)
