"""The host memory budget: who may start when runs hold and wait for memory (B4-jobs AC-17,
AC-19–AC-21, D-3). Pure: `now` comes in."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

STALE = timedelta(seconds=60)


@dataclass(frozen=True)
class Hold:
    hold_id: str
    estimate_mib: int
    state: str  # "waiting" or "held"
    since_utc: datetime
    renewed_utc: datetime


@dataclass(frozen=True)
class Admitted:
    pass


@dataclass(frozen=True)
class Waiting:
    held_mib: int
    others: int  # live runs holding memory


def _live(h: Hold, now: datetime) -> bool:
    return now - h.renewed_utc < STALE


def admit(holds: Sequence[Hold], me: Hold, limit: int, now: datetime) -> Admitted | Waiting:
    """Admit `me` when no live waiter is earlier (by `since_utc`, then `hold_id`) and its
    estimate fits beside the live held ones; one run above `limit` goes only when nothing live
    is held (AC-21). Stale rows are ignored."""
    others = [h for h in holds if h.hold_id != me.hold_id and _live(h, now)]
    holding = [h for h in others if h.state == "held"]
    held = sum(h.estimate_mib for h in holding)
    my_key = (me.since_utc, me.hold_id)
    earlier = any(h.state == "waiting" and (h.since_utc, h.hold_id) < my_key for h in others)
    fits = held + me.estimate_mib <= limit or (me.estimate_mib > limit and not holding)
    if fits and not earlier:
        return Admitted()
    return Waiting(held, len(holding))


def waiting_line(e: int, h: int, limit: int, n: int) -> str:
    """AC-17."""
    return (
        f"waiting for memory: this run needs about {e} MiB; "
        f"{h} of {limit} MiB held by {n} other runs"
    )


def too_large_text(e: int, n: int, limit: int) -> str:
    """AC-20."""
    return (
        f"this run needs about {e} MiB for {n} M1 bars; RUN_MEMORY_MIB on this target is "
        f"{limit} MiB"
    )
