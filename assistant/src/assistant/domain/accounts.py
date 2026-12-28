"""A trading account as Myfxbook reads it (`A0-account-source`).

A field Myfxbook does not give is `None`, never 0 or a guess (AC-11); a stop loss or take
profit Myfxbook gives as `0` is none, kept as `Decimal(0)` (`A2-discipline` AC-39). An aware
time is known in UTC; a naive one is as Myfxbook gave it, its zone unknown."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

Side = Literal["buy", "sell"]
HISTORY_CAP = 50  # Myfxbook returns at most its last 50 history entries (AC-23)


@dataclass(frozen=True)
class SourceAccount:
    """One MT5 account Myfxbook holds for our login; `id` is Myfxbook's."""

    id: str
    login: str | None = None
    server: str | None = None
    name: str | None = None


@dataclass(frozen=True)
class AccountInfo:
    currency: str | None = None
    leverage: int | None = None
    balance: Decimal | None = None
    equity: Decimal | None = None
    updated: datetime | None = None


@dataclass(frozen=True)
class Position:
    symbol: str | None = None
    side: Side | None = None
    volume: Decimal | None = None
    opened: datetime | None = None
    open_price: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    swap: Decimal | None = None
    profit: Decimal | None = None


@dataclass(frozen=True)
class ClosedTrade:
    symbol: str | None = None
    side: Side | None = None
    volume: Decimal | None = None
    opened: datetime | None = None
    closed: datetime | None = None
    open_price: Decimal | None = None
    close_price: Decimal | None = None
    profit: Decimal | None = None
    commission: Decimal | None = None
    swap: Decimal | None = None
    # `Decimal(0)` is "none", Myfxbook's `0`; `None` is "not provided" (`A2-discipline` D-6).
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None


@dataclass(frozen=True)
class Transfer:
    """A deposit or withdrawal."""

    kind: Literal["deposit", "withdrawal"] | None = None
    at: datetime | None = None
    amount: Decimal | None = None


@dataclass(frozen=True)
class LinkedAccount:
    """A Myfxbook account linked to one trader (`A2-accounts` D-7); `id` is Myfxbook's."""

    id: str
    trader_id: str
    zone: str | None  # the broker's IANA zone (`A2-accounts` D-4)
    login: str | None
    broker: str | None
    name: str | None
    currency: str | None
    held: bool  # Myfxbook still holds it
    capped: bool  # its first read gave the cap of history entries (`A2-accounts` AC-19)
    polled: datetime | None  # our last successful read


@dataclass(frozen=True)
class AccountState:
    """What the account held at `updated`, Myfxbook's update time."""

    updated: datetime
    balance: Decimal | None
    equity: Decimal | None
    positions: tuple[Position, ...]


@dataclass(frozen=True)
class AccountRead:
    """One read of an account; a `None` part was not read this time (`A2-accounts` 8.2)."""

    account: SourceAccount
    currency: str | None
    state: AccountState | None
    history: list[ClosedTrade | Transfer] | None


@dataclass(frozen=True)
class Added:
    states: int
    entries: int
    batch: int | None = None  # the review batch a poll made (`A2-discipline` AC-17)


@dataclass(frozen=True)
class Removed:
    states: int
    positions: int
    trades: int
    transfers: int


@dataclass(frozen=True)
class AccountPoll:
    """The last successful poll of the accounts, and why the last one failed or did not run."""

    polled: datetime | None
    error: str | None


def clean(text: str) -> str:
    """Without control, format and line-separator characters, for text from Myfxbook."""
    removed = ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")
    return "".join(ch for ch in text if unicodedata.category(ch) not in removed)


def source_time(naive: datetime, zone: ZoneInfo | None) -> datetime:
    """A time Myfxbook gives without a zone: UTC when its zone is known, unchanged otherwise."""
    if zone is None:
        return naive
    return naive.replace(tzinfo=zone).astimezone(UTC)
