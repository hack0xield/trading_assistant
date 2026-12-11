"""The parameters of the shared parts, as mixins a type's `Params` inherits, so every type that
uses a part has the same names, descriptions, categories, defaults and ranges (B1-shared-parts
AC-5, AC-6, AC-12, D-1)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from backtester.domain.strategy.params import StrategyParams

FILTER = {"x-category": "Filter"}
EXIT = {"x-category": "Exit"}
POINTS = 100_000


class SessionParams(StrategyParams):
    session: Literal["all", "asia", "london", "new_york", "london_new_york"] = Field(
        "all",
        description=(
            "Open positions only in this session (Asia 09:00-18:00 Tokyo, London 08:00-17:00 "
            "London, New York 08:00-17:00 New York, london_new_york where the last two overlap); "
            "all for no limit"
        ),
        json_schema_extra=FILTER,
    )


class VolatilityParams(StrategyParams):
    atr_bars: int = Field(
        14,
        ge=2,
        le=500,
        description="Bars of the run's lowest timeframe in the ATR the volatility filter reads",
        json_schema_extra=FILTER,
    )
    min_atr_points: int = Field(
        0,
        ge=0,
        le=POINTS,
        description="Open positions only when the ATR is at least this many points; 0 for no limit",
        json_schema_extra=FILTER,
    )
    max_atr_points: int = Field(
        0,
        ge=0,
        le=POINTS,
        description="Open positions only when the ATR is at most this many points; 0 for no limit",
        json_schema_extra=FILTER,
    )

    @model_validator(mode="after")
    def _min_atr_below_max(self) -> VolatilityParams:
        if 0 < self.max_atr_points < self.min_atr_points:
            raise ValueError("min_atr_points must not be above max_atr_points")
        return self


class ExitParams(StrategyParams):
    trail_points: int = Field(
        0,
        ge=0,
        le=POINTS,
        description="Trailing stop this many points behind the best price; 0 for none",
        json_schema_extra=EXIT,
    )
    trail_start_points: int = Field(
        0,
        ge=0,
        le=POINTS,
        description="Start trailing once the position is this many points in profit; 0 to start "
        "at once",
        json_schema_extra=EXIT,
    )
    breakeven_at_points: int = Field(
        0,
        ge=0,
        le=POINTS,
        description="Move the stop loss to the entry price once the position is this many points "
        "in profit; 0 for none",
        json_schema_extra=EXIT,
    )
    breakeven_offset_points: int = Field(
        0,
        ge=-POINTS,
        le=POINTS,
        description="Points past the entry price, in the profit direction, where break-even puts "
        "the stop loss",
        json_schema_extra=EXIT,
    )
    partial_at_points: int = Field(
        0,
        ge=0,
        le=POINTS,
        description="Close part of the position once it is this many points in profit; 0 for none",
        json_schema_extra=EXIT,
    )
    partial_percent: int = Field(
        50,
        ge=1,
        le=99,
        description="Percent of the position's volume the partial close closes",
        json_schema_extra=EXIT,
    )
    max_bars: int = Field(
        0,
        ge=0,
        le=POINTS,
        description="Close the position after this many bars of the run's lowest timeframe; "
        "0 for none",
        json_schema_extra=EXIT,
    )
