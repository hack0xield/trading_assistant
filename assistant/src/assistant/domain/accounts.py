"""A trading account as Myfxbook reads it (`A0-account-source`).

A field Myfxbook does not give is `None`, never 0 or a guess (AC-11). An aware time is
known in UTC; a naive one is as Myfxbook gave it, its zone unknown."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

Side = Literal["buy", "sell"]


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


@dataclass(frozen=True)
class Transfer:
    """A deposit or withdrawal."""

    kind: Literal["deposit", "withdrawal"] | None = None
    at: datetime | None = None
    amount: Decimal | None = None


def clean(text: str) -> str:
    """Without control, format and line-separator characters, for text from Myfxbook."""
    removed = ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")
    return "".join(ch for ch in text if unicodedata.category(ch) not in removed)


def source_time(naive: datetime, zone: ZoneInfo | None) -> datetime:
    """A time Myfxbook gives without a zone: UTC when its zone is known, unchanged otherwise."""
    if zone is None:
        return naive
    return naive.replace(tzinfo=zone).astimezone(UTC)
