"""Chart elements: what a strategy type declares and the values it records (B1-strategy-sdk
AC-32–AC-38, D-9–D-11).

Four kinds: `line` and `level` hold a number, `zone` a low and a high price, `marker` a price and
an optional short text. Values are keyed by step time; a `used` value is what the strategy used
at that step, a `final` value what it turned out to be, stored only where the two differ.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Kind = Literal["line", "level", "zone", "marker"]
KINDS: tuple[str, ...] = ("line", "level", "zone", "marker")
MAX_NAME = 40  # [P] AC-32
MAX_TEXT = 40  # [P] AC-35
View = Literal["used", "final"]


@dataclass(frozen=True)
class ChartElement:
    name: str
    kind: str


@dataclass(frozen=True)
class Zone:
    """A price band, `low` at or below `high`."""

    low: float
    high: float


@dataclass(frozen=True)
class Marker:
    """A point at `price` with an optional short text such as `True` or `False`."""

    price: float
    text: str | None = None


Value = float | Zone | Marker


@dataclass(frozen=True)
class ElementRow:
    """One row of `elements.parquet` (AC-38): a marker's price goes in `value`."""

    name: str
    kind: str
    time: datetime
    view: View
    value: float | None = None
    low: float | None = None
    high: float | None = None
    text: str | None = None


def _text_problem(text: str, limit: int) -> str | None:
    if len(text) > limit:
        return f"is over {limit} characters"
    if any(unicodedata.category(ch).startswith("C") for ch in text):
        return "has a control character"
    return None


def declared_problems(elements: Sequence[ChartElement]) -> list[str]:
    """Why a declared list of elements breaks AC-32; empty when it does not."""
    out: list[str] = []
    seen: set[str] = set()
    for e in elements:
        if not isinstance(e, ChartElement):
            out.append(f"chart element {e!r} is not a ChartElement")
            continue
        if not isinstance(e.name, str) or not e.name:
            out.append("a chart element has an empty name")
            continue
        problem = _text_problem(e.name, MAX_NAME)
        if problem is not None:
            out.append(f"chart element name {e.name!r} {problem}")
        if e.name in seen:
            out.append(f"chart element {e.name!r} is declared twice")
        seen.add(e.name)
        if e.kind not in KINDS:
            out.append(f"chart element {e.name!r} has kind {e.kind!r}, not one of {KINDS}")
    return out


def _number(x: object) -> float | None:
    """`x` as a float when it is a finite number (not a bool); else None."""
    if isinstance(x, int | float) and not isinstance(x, bool) and math.isfinite(x):
        return float(x)
    return None


def check_value(kind: str, value: object) -> Value:
    """The value in its stored form; ValueError naming what is wrong for its kind (AC-35)."""
    if kind in ("line", "level"):
        number = _number(value)
        if number is None:
            raise ValueError("is not a finite number")
        return number
    if kind == "zone":
        if not isinstance(value, Zone):
            raise ValueError("is not a Zone")
        low, high = _number(value.low), _number(value.high)
        if low is None or high is None:
            raise ValueError("has a low or high that is not a finite number")
        if low > high:
            raise ValueError("has its low above its high")
        return Zone(low, high)
    if not isinstance(value, Marker):
        raise ValueError("is not a Marker")
    price = _number(value.price)
    if price is None:
        raise ValueError("has a price that is not a finite number")
    if value.text is not None:
        if not isinstance(value.text, str):
            raise ValueError("has a text that is not a string")
        problem = _text_problem(value.text, MAX_TEXT)
        if problem is not None:
            raise ValueError(f"has a text that {problem}")
    return Marker(price, value.text)


def element_row(
    name: str, kind: str, time: datetime, view: View, value: Value | None
) -> ElementRow:
    """The row of one value; None (a removed final value) gives empty columns."""
    if isinstance(value, Zone):
        return ElementRow(name, kind, time, view, low=value.low, high=value.high)
    if isinstance(value, Marker):
        return ElementRow(name, kind, time, view, value=value.price, text=value.text)
    return ElementRow(name, kind, time, view, value=value)


def element_rows(
    kinds: dict[str, str],
    used: dict[tuple[str, datetime], Value],
    final: dict[tuple[str, datetime], Value | None],
) -> list[ElementRow]:
    """One `used` row per recorded value and one `final` row per revised step whose final value
    differs from its used one, sorted by name, step time and view (AC-38)."""
    rows = [element_row(n, kinds[n], t, "used", v) for (n, t), v in used.items()]
    for (n, t), v in final.items():
        if (n, t) in used and used[(n, t)] == v:
            continue  # 6.6
        if (n, t) not in used and v is None:
            continue  # nothing used, nothing final
        rows.append(element_row(n, kinds[n], t, "final", v))
    return sorted(rows, key=lambda r: (r.name, r.time, r.view))
