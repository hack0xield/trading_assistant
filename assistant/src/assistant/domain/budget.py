"""A trader's monthly budget in USD (`A1-runtime-limits` D-1). Months are calendar months in UTC.

The caller passes the time in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

NOTICE_SHARE = Decimal("0.8")  # of the budget: the trader is told once a month (AC-11)

_AMOUNT = re.compile(r"[0-9]+(\.[0-9]{1,2})?")


def month_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def resets_at(now: datetime) -> datetime:
    """00:00 UTC on the first day of the next month."""
    start = month_start(now)
    if start.month == 12:
        return start.replace(year=start.year + 1, month=1)
    return start.replace(month=start.month + 1)


def parse_usd(text: str) -> Decimal:
    """A number from 0 with at most two decimals, else `ValueError` (AC-6)."""
    if not _AMOUNT.fullmatch(text):
        raise ValueError(f"{text!r} is not a number from 0 with at most two decimals")
    return Decimal(text)


def usd(d: Decimal) -> str:
    """Money as it is shown: two decimals, half up."""
    return str(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Budget:
    """A trader's spend in the current month against the budget that applies."""

    spend: Decimal
    budget: Decimal
    resets_at: datetime

    @property
    def used_up(self) -> bool:
        return self.spend >= self.budget

    @property
    def near(self) -> bool:
        return not self.used_up and self.spend >= self.budget * NOTICE_SHARE
