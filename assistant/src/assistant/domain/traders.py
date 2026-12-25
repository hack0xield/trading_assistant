"""Traders and their login sessions (`A0-runtime` AC-1–AC-8, AC-36)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

TRADER_ID = re.compile(r"^[a-z0-9_-]{1,64}$")  # match with `fullmatch`: `$` lets a newline by
MIN_PASSWORD = 12  # characters (AC-2)


@dataclass(frozen=True)
class Trader:
    id: str
    user_profile_id: str | None = None  # Anthropic's, `uprof_…` (AC-36)


@dataclass(frozen=True)
class Session:
    trader_id: str
    created_at: datetime
