"""The base of every strategy type's parameters (B1-strategy-sdk AC-45, D-6, D-14; plan 1.6).

Parameters are strict and frozen, and unknown names are refused. A JSON number with a zero
fraction (`10.0`) counts as an integer, as JSON Schema counts it; `True` never does. A choice
matches as JSON Schema's `enum` does: a boolean only a boolean, a number any equal number.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal, get_args, get_origin

from pydantic import BaseModel, ConfigDict, ValidationInfo, field_validator


def whole(value: object) -> object:
    """`10.0` as `10`; any other value unchanged."""
    if type(value) is float and value.is_integer():
        return int(value)
    return value


def _json(value: object) -> object:
    """An enum member as the value the JSON Schema gives for it."""
    return value.value if isinstance(value, Enum) else value


def _json_kind(value: object) -> type:
    if isinstance(value, bool):
        return bool
    if isinstance(value, int | float):
        return float
    return type(value)


def choice(value: object, choices: tuple) -> object:
    """The choice equal to `value` by JSON's rules, or `value` itself when there is none."""
    for c in choices:
        if _json_kind(_json(c)) is _json_kind(value) and _json(c) == value:
            return c
    if any(c == value for c in choices):  # only Python's `True == 1` matches
        raise ValueError("Input should be " + " or ".join(repr(c) for c in choices))
    return value


class StrategyParams(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    @field_validator("*", mode="before")
    @classmethod
    def _as_json(cls, value: Any, info: ValidationInfo) -> Any:
        """Choices and integers as JSON Schema reads them, so `bt run` and `config_schema`
        agree (AC-31): pydantic's strict `Literal` compares with `==`, so takes `True` for 1."""
        annotation = cls.model_fields[info.field_name].annotation  # type: ignore[index]
        if get_origin(annotation) is Literal:
            return choice(value, get_args(annotation))
        if annotation is int:
            return whole(value)
        return value
