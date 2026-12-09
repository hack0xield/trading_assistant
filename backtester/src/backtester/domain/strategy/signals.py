"""Signals: events a strategy records when one of its rules fires (B1-execution AC-36, AC-37,
D-5)."""

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass
from datetime import datetime

NAME_MAX = 40
TEXT_MAX = 200


@dataclass(frozen=True)
class Signal:
    """One row of `signals.parquet` (AC-38): the step time (UTC), name, price and text."""

    time: datetime
    name: str
    price: float | None = None
    text: str | None = None


def _control(text: str) -> bool:
    return any(unicodedata.category(c) == "Cc" for c in text)


def check_signal(
    name: object, price: object = None, text: object = None
) -> tuple[str, float | None, str | None]:
    """The name, the price as a float and the text, or ValueError naming the problem (AC-37)."""
    if not isinstance(name, str):
        raise ValueError(f"signal: name {name!r} is not a text")
    if not name:
        raise ValueError("signal: name is empty")
    if len(name) > NAME_MAX:
        raise ValueError(f"signal: name {name!r} is over {NAME_MAX} characters")
    if _control(name):
        raise ValueError(f"signal: name {name!r} has a control character")
    if price is not None and (
        isinstance(price, bool) or not isinstance(price, int | float) or not math.isfinite(price)
    ):
        raise ValueError(f"signal: {name} price {price!r} is not a finite number")
    if text is not None:
        if not isinstance(text, str):
            raise ValueError(f"signal: {name} text {text!r} is not a text")
        if len(text) > TEXT_MAX:
            raise ValueError(f"signal: {name} text is over {TEXT_MAX} characters")
        if _control(text):
            raise ValueError(f"signal: {name} text has a control character")
    return name, None if price is None else float(price), text
