"""The usage ledger and the price of a model call (`A0-runtime` AC-26–AC-30, AC-43), and the
models and effort levels a trader may choose (`A1-settings` AC-20–AC-27)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from assistant.domain.traders import ModelChoice

PER_TOKENS = Decimal(1_000_000)  # prices are in USD per this many tokens
DEFAULT_EFFORT = "medium"  # of every model (`A1-settings` AC-24)


class Purpose(StrEnum):
    CHAT = "chat"
    ALERT = "alert"
    BRIEF = "brief"
    EVAL = "eval"
    REVIEW = "review"  # a review the service starts (`A2-discipline` D-7)
    WARNING = "warning"  # a drawdown warning's turn (`A2-challenge-guard` D-4)
    NEWS = "news"  # a news warning's turn (`A3-reminders` D-2)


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


@dataclass(frozen=True)
class ModelInfo:
    """A model a reply can be made with. Without a price table row (OpenRouter's `MODEL`) it has
    no efforts and no price."""

    id: str
    name: str
    efforts: tuple[str, ...]
    price: Price | None


def parse_models(table: Mapping[str, Any]) -> dict[str, ModelInfo]:
    """The price table of `config/prices.json`, by model ID, in the file's order. A row that
    lacks a field or has a price that is not a number raises."""
    return {
        model: ModelInfo(
            id=model,
            name=str(row["name"]),
            efforts=tuple(row["efforts"]),
            price=Price(
                input=Decimal(str(row["input"])),
                output=Decimal(str(row["output"])),
                cache_read=Decimal(str(row["cache_read"])),
                cache_write=Decimal(str(row["cache_write"])),
            ),
        )
        for model, row in table.items()
    }


class NotOffered(Exception):
    """A model or effort that the menus do not offer (`A1-settings` AC-26)."""


@dataclass(frozen=True)
class Catalogue:
    """What a trader may choose on this target. `default_model` is its `MODEL`."""

    models: Mapping[str, ModelInfo]  # the price table's rows
    default_model: str
    provider: str

    def offered(self) -> list[ModelInfo]:
        """The model menu, each model with its effort menu (AC-20, AC-21). Only Anthropic offers
        a choice: elsewhere it is `MODEL` alone, with no efforts (AC-27)."""
        if self.provider == "anthropic":
            return list(self.models.values())
        return [ModelInfo(self.default_model, self.default_model, (), None)]

    def resolve(self, choice: ModelChoice | None) -> ModelChoice:
        """What a reply uses for a trader's saved `choice`: the default model or effort where
        there is none, or the saved one is no longer offered (AC-24, AC-25). The result always
        passes `check`: a model with no efforts gets None, and where the model leaves out
        `DEFAULT_EFFORT`, its first level stands in for it."""
        if self.provider != "anthropic":
            return ModelChoice(self.default_model, None)
        model = self.default_model
        if choice is not None and choice.model in self.models:
            model = choice.model
        info = self.models.get(model)
        efforts = info.efforts if info is not None else (DEFAULT_EFFORT,)
        if not efforts:
            return ModelChoice(model, None)
        if choice is not None and choice.effort in efforts:
            return ModelChoice(model, choice.effort)
        return ModelChoice(model, DEFAULT_EFFORT if DEFAULT_EFFORT in efforts else efforts[0])

    def check(self, model: str, effort: str | None) -> None:
        """Raises `NotOffered` unless the menus offer both; `effort` is None only for a model
        with no effort menu (AC-26)."""
        info = next((m for m in self.offered() if m.id == model), None)
        if info is None or not (effort in info.efforts if info.efforts else effort is None):
            raise NotOffered(f"{model} {effort}")


def cost(tokens: Tokens, price: Price) -> Decimal:
    """The USD cost of the reported counts (AC-28). A count that is not reported adds nothing."""
    counted = (
        (tokens.input, price.input),
        (tokens.output, price.output),
        (tokens.cache_read, price.cache_read),
        (tokens.cache_write, price.cache_write),
    )
    return sum((n * usd for n, usd in counted if n is not None), Decimal(0)) / PER_TOKENS
