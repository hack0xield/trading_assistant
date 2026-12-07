"""The `bt run` config: one JSON object, checked strictly (B1-walking-skeleton AC-2–AC-4).

`B1-strategy-sdk` replaces this format (spec 3.2).
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.registry import STRATEGY_TYPES


class ConfigError(Exception):
    """The config fails its schema at `field` (AC-3)."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


class UnknownType(Exception):
    """The config's `type` is not a known strategy type (AC-4)."""

    def __init__(self, type_id: str) -> None:
        super().__init__(f"unknown strategy type: {type_id}")
        self.type_id = type_id


class RunConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    type: str
    symbol: str
    # JSON gives the timeframe as a string; strict mode would want the enum itself.
    timeframe: Annotated[Timeframe, Field(strict=False)]
    volume: float = Field(1.0, gt=0, allow_inf_nan=False)
    spread_points: int = Field(ge=0)
    params: dict[str, Any] = Field(default_factory=dict)


def _first_error(e: ValidationError, prefix: str = "") -> ConfigError:
    error = e.errors()[0]
    parts = [prefix] if prefix else []
    parts += [str(part) for part in error["loc"]]
    message = str(error["msg"]).removeprefix("Value error, ")
    return ConfigError(".".join(parts) or "(root)", message)


def parse_config(data: object) -> tuple[RunConfig, BaseModel]:
    """The config and its type's parameters, validated; defaults filled in."""
    try:
        config = RunConfig.model_validate(data)
    except ValidationError as e:
        raise _first_error(e) from None
    strategy = STRATEGY_TYPES.get(config.type)
    if strategy is None:
        raise UnknownType(config.type)
    try:
        params = strategy.Params.model_validate(config.params)
    except ValidationError as e:
        raise _first_error(e, "params") from None
    return config, params
