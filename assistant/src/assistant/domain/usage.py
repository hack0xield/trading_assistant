"""The usage ledger and the price of a model call (`A0-runtime` AC-26–AC-30, AC-43)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

PER_TOKENS = Decimal(1_000_000)  # prices are in USD per this many tokens


class Purpose(StrEnum):
    CHAT = "chat"
    ALERT = "alert"
    BRIEF = "brief"
    EVAL = "eval"


@dataclass(frozen=True)
class Tokens:
    """A call's token counts; None where the provider reported none (AC-43)."""

    input: int | None = None
    output: int | None = None
    cache_read: int | None = None
    cache_write: int | None = None


@dataclass(frozen=True)
class Price:
    """One model's USD per million tokens of each kind."""

    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal


@dataclass(frozen=True)
class UsageEntry:
    trader_id: str
    purpose: Purpose
    provider: str
    model: str
    tokens: Tokens
    cost_usd: Decimal | None
    request_id: str | None
    started_at: datetime
    ended_at: datetime
    complete: bool


def parse_prices(table: Mapping[str, Any]) -> dict[str, Price]:
    """The price table of `config/prices.json`, by model. A row that lacks a kind or has one
    that is not a number raises."""
    return {
        model: Price(
            input=Decimal(str(row["input"])),
            output=Decimal(str(row["output"])),
            cache_read=Decimal(str(row["cache_read"])),
            cache_write=Decimal(str(row["cache_write"])),
        )
        for model, row in table.items()
    }


def cost(tokens: Tokens, price: Price) -> Decimal:
    """The USD cost of the reported counts (AC-28). A count that is not reported adds nothing."""
    counted = (
        (tokens.input, price.input),
        (tokens.output, price.output),
        (tokens.cache_read, price.cache_read),
        (tokens.cache_write, price.cache_write),
    )
    return sum((n * usd for n, usd in counted if n is not None), Decimal(0)) / PER_TOKENS
