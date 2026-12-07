"""`bt mt5 depth`: how far back the broker's history goes (B0-data-sources AC-1–AC-6)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TextIO
from zoneinfo import ZoneInfo

from backtester.adapters.mt5.client import Mt5, clean
from backtester.domain.market.broker import BrokerProfile, format_time
from backtester.domain.market.depth import SeriesDepth, measure

BAR = {
    "M1": timedelta(minutes=1),
    "M5": timedelta(minutes=5),
    "H1": timedelta(hours=1),
    "H4": timedelta(hours=4),
    "D1": timedelta(days=1),
}
MAX_BARS = 100_000  # B0-mt5-bridge AC-7
FLOOR = datetime(1971, 1, 1, tzinfo=UTC)  # plan 1.2
STEP = timedelta(minutes=1)  # every bar opens on a whole minute
DST_MARGIN = timedelta(hours=1)  # a range across a DST change is longer in server time


def _ceil_minute(t: datetime) -> datetime:
    whole = t.replace(second=0, microsecond=0)
    return whole if whole == t else whole + STEP


def bar_times(mt5: Mt5, symbol: str, tf: str, now: datetime) -> list[datetime]:
    """Open times of every bar the terminal serves, oldest first (AC-2, plan 1.2).

    Reads ranges of fewer than 100,000 bars from now backwards. Each range after the first ends
    on the oldest bar read so far. The terminal returns nothing when a start is before its local
    history (edge case 6.1), so an empty range means the oldest bar lies inside it: the start is
    then halved between the last empty start and the last start that gave bars, keeping the end,
    until the oldest bar is found to the minute. A range that holds only the bar it ends on lies
    in a hole: the next range ends on its start. A hole of two whole ranges or more (M1: about
    139 days, M5: about 2 years) looks like the start of the history, so older bars are missed.
    """
    span = (MAX_BARS - 1) * BAR[tf] - DST_MARGIN
    end = _ceil_minute(now)
    known = False  # whether `end` is the open of a bar already read
    chunks: list[list[datetime]] = []
    empty: datetime | None = None  # the latest start known to return nothing
    full = end  # the earliest start known to return bars, or `end`
    while True:
        if empty is None:
            start = max(end - span, FLOOR)
        elif full - empty <= STEP:
            break
        else:
            start = empty + (full - empty) // 2 // STEP * STEP
        times = [b.time_utc for b in mt5.bars(symbol, tf, start, end)]
        if not times:
            empty, full = start, (end if empty is None else full)
            continue
        new = [t for t in times if t < end] if known else times
        if new:
            chunks.append(new)
            end, known = new[0], True
        if empty is not None:
            full = start
        elif start == FLOOR:
            break
        elif not new:
            end, known = start, False
    chunks.reverse()
    return [t for chunk in chunks for t in chunk]


def _line(symbol: str, tf: str, d: SeriesDepth | None, zone: ZoneInfo | None) -> str:
    name = f"{clean(symbol)} {tf}"
    if d is None:
        return f"{name}: no bars"
    longest = "-" if d.longest_gap is None else f"{d.longest_gap.total_seconds() / 3600:.1f}"
    return (
        f"{name}: {format_time(d.oldest, zone, seconds=False)} .. "
        f"{format_time(d.newest, zone, seconds=False)}, {d.count} bars, {d.gaps} gaps, "
        f"longest {longest} h"
    )


def depth(
    mt5: Mt5, profile: BrokerProfile, now: datetime, out: TextIO, zone: ZoneInfo | None = None
) -> int:
    """One line per profile symbol and timeframe (AC-1, AC-4, AC-6, plan 1.6)."""
    symbols = list(profile.symbols)
    found: dict[str, dict[str, SeriesDepth | None]] = {}
    for tf, bar in BAR.items():
        found[tf] = measure({s: bar_times(mt5, s, tf, now) for s in symbols}, bar)
    for s in symbols:
        for tf in BAR:
            print(_line(s, tf, found[tf][s], zone), file=out, flush=True)
    return 0
