"""`GET /api/v1/strategy-types`: each strategy type with its version, description and the JSON
Schema of its whole config (B1-strategy-sdk AC-29–AC-31, AC-43, D-7).

It reads only code, so it answers the same whether the bridge is up or down.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import config_schema


class StrategyTypeOut(BaseModel):
    type: str
    version: int
    description: str
    config_schema: dict[str, Any] = Field(
        description="JSON Schema (draft 2020-12) of the type's whole `bt run` config"
    )


class StrategyTypesOut(BaseModel):
    types: list[StrategyTypeOut]


def types_router(types: Mapping[str, type[Strategy]]) -> APIRouter:
    answer = StrategyTypesOut(
        types=[
            StrategyTypeOut(
                type=t.type_id,
                version=t.version,
                description=t.description,
                config_schema=config_schema(t),
            )
            for t in sorted(types.values(), key=lambda t: t.type_id)
        ]
    )
    router = APIRouter()

    @router.get("/api/v1/strategy-types")
    def strategy_types() -> StrategyTypesOut:
        """Every strategy type, sorted by type id."""
        return answer

    return router
