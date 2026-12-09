"""Rules every registered strategy type meets; `./check.sh` runs them through the tests
(B1-strategy-sdk AC-27, AC-28, AC-32, D-6, D-8, D-10). Each problem names the type, and the
parameter or chart element."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal, get_args, get_origin

from pydantic.fields import FieldInfo

from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.elements import declared_problems


def _bounds(field: FieldInfo) -> tuple[bool, bool]:
    """Whether the field has a lower and an upper bound."""

    def has(*names: str) -> bool:
        return any(getattr(m, n, None) is not None for m in field.metadata for n in names)

    low, high = has("ge", "gt"), has("le", "lt")
    return low, high


def _category(field: FieldInfo) -> str | None:
    extra = field.json_schema_extra
    value = extra.get("x-category") if isinstance(extra, dict) else None
    return value if isinstance(value, str) and value.strip() else None


def _parameter_problems(name: str, field: FieldInfo) -> list[str]:
    out = []
    if not field.description:
        out.append("has no description")
    if _category(field) is None:
        out.append("has no category")
    if field.is_required():
        out.append("has no default")
    kind = field.annotation
    if kind in (int, float):
        low, high = _bounds(field)
        if not low:
            out.append("has no minimum")
        if not high:
            out.append("has no maximum")
    elif kind is bool:
        pass
    elif get_origin(kind) is Literal and get_args(kind):
        pass
    else:
        out.append("is neither a number, a boolean nor a choice")
    return [f"parameter {name} {problem}" for problem in out]


def _element_problems(t: type[Strategy]) -> list[str]:
    """The chart elements of the default parameters (AC-32)."""
    try:
        params = t.Params()
    except Exception as e:
        return [f"default parameters are invalid: {type(e).__name__}: {e}"]
    try:
        return declared_problems(t.chart_elements(params))
    except Exception as e:
        return [f"chart elements of the default parameters fail: {type(e).__name__}: {e}"]


def type_problems(t: type[Strategy]) -> list[str]:
    """The type's broken rules, each `<type>: <problem>`."""
    out = []
    v = getattr(t, "version", None)
    if type(v) is not int or v < 1:
        out.append(f"version {v!r} is not an integer of at least 1")
    for name, field in t.Params.model_fields.items():
        out += _parameter_problems(name, field)
    if not any(f.is_required() for f in t.Params.model_fields.values()):
        out += _element_problems(t)
    return [f"{t.type_id}: {problem}" for problem in out]


def registry_problems(types: Iterable[type[Strategy]]) -> list[str]:
    """Every type's problems, and each type id that two types share."""
    out: list[str] = []
    seen: set[str] = set()
    for t in types:
        if t.type_id in seen:
            out.append(f"{t.type_id}: type id used by two types")
            continue
        seen.add(t.type_id)
        out += type_problems(t)
    return out
