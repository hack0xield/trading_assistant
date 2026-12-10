"""Run memory estimate and warning (B1-run-memory-warning AC-6–AC-9, D-2)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import ceil

from backtester.domain.market.broker import ServerTimeRule
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.rows import Row

M1_DAY = 1440


@dataclass(frozen=True)
class MemoryModel:
    base_mib: float
    m1_mib_per_bar: float
    other_mib_per_bar: float


# Least-squares fit of the peak RSS (second run, M1 cache warm) of `bt run` on `local`,
# 2026-12-10, sample_ma_cross, each run to 2025-12-31 (peak MiB, n = M1 bars of the estimate):
#   eurusd_m1.json from 2025-01-01  n=372842   peak 792.2
#   eurusd_m1.json from 2024-01-01  n=746763   peak 1344.5
#   eurusd_m1.json from 2022-01-01  n=1495323  peak 2495.1
#   eurusd_h1.json from 2025-01-01  n=372842   peak 235.7
#   eurusd_h1.json from 2024-01-01  n=746763   peak 266.2
#   eurusd_h1.json from 2022-01-01  n=1495323  peak 329.2
MODEL = MemoryModel(
    base_mib=212.0,
    m1_mib_per_bar=1601 / 2**20,
    other_mib_per_bar=81 / 2**20,
)


def m1_bar_count(
    rows: Sequence[Row],
    rule: ServerTimeRule,
    first: date,
    last: date,
    calendar_last: date,
    now: datetime,
) -> int:
    """The M1 bars of broker days `first`..`last`, an upper bound from the calendar (AC-7)."""
    by_day = {rule.to_server(r["valid_from"]).date(): r for r in rows}  # type: ignore[arg-type]
    total = 0
    day = first
    while day <= last:
        if rule.to_utc(datetime.combine(day, time())) > now:
            day += timedelta(days=1)
            continue
        row = by_day.get(day)
        if day > calendar_last or row is None or row["status"] == "unknown":
            total += M1_DAY
        elif row["status"] == "open":
            start, end = row["break_start"], row["break_end"]
            if start is not None and end is not None:
                total += M1_DAY - int((end - start).total_seconds() // 60)  # type: ignore[operator]
            else:
                total += M1_DAY
        day += timedelta(days=1)
    return total


def estimate_mib(n: int, lowest: Timeframe, model: MemoryModel = MODEL) -> int:
    per_bar = model.m1_mib_per_bar if lowest is Timeframe.M1 else model.other_mib_per_bar
    return ceil(model.base_mib + per_bar * n)


def memory_warning(estimate: int, n: int, limit: int) -> str | None:
    if estimate <= limit:
        return None
    return (
        f"warning: this run may need about {estimate} MiB for {n} M1 bars; "
        f"RUN_MEMORY_MIB on this target is {limit} MiB, so it may run out of memory"
    )
