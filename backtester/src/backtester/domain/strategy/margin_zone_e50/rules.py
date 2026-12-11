"""The rules of `margin_zone_e50`, pure and without a context (B1-mz-e50-core AC-12 to AC-27).

Source: `docs/strategies/margin_zone_e50/source/eng/e50-near-tp-exit2c.md` §3 to §7.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from backtester.domain.indicators.zigzag import Point
from backtester.domain.market.daily_close import Close

Direction = Literal["short", "long"]
TakeProfit = Literal["mz0", "mz100"]
Crossing = Literal["true cross", "false cross"]
ExitEvent = Literal["warning", "early exit", "warning reset"]

# symbol: (CME product, contract unit), AC-12
PRODUCTS = {"EURUSD": ("EC", 125_000), "GBPUSD": ("BP", 62_500), "XAUUSD": ("GC", 100)}

IMZ_RATIO = 1.1  # dIMZ = 1.1 x dFMZ (AC-12)


@dataclass(frozen=True)
class ZoneVersion:
    """One immutable zone version, known from `known` on (AC-13). Prices are not rounded."""

    version: int
    direction: Direction
    anchor: float  # the candidate's price: the high of a short zone, the low of a long one
    mz0: float
    mz50: float
    mz100: float
    e50: float
    known: datetime
    depth: int = 0  # 0 for a regular zone, the chain depth for a child (B1-mz-e50-chain AC-5)


def build_zone(
    version: int,
    direction: Direction,
    anchor: float,
    d_fmz: float,
    d_imz: float,
    known: datetime,
    depth: int = 0,
) -> ZoneVersion:
    """The levels around `anchor` for the distances to the near and far boundary (source §3)."""
    sign = -1.0 if direction == "short" else 1.0
    mz0 = anchor + sign * d_fmz
    mz100 = anchor + sign * d_imz
    mz50 = (mz0 + mz100) / 2
    e50 = (anchor + mz50) / 2
    return ZoneVersion(version, direction, anchor, mz0, mz50, mz100, e50, known, depth)


ChainMode = Literal["limit", "daily", "ended"]
_NOISE = 10  # decimals kept in a child level


def child_zone(parent: ZoneVersion, known: datetime) -> ZoneVersion:
    """The zone after a take profit of a trade on `parent`: anchored at its E50, with its distances
    to MZ0 and MZ100, one level deeper (B1-mz-e50-chain AC-4, AC-5).

    Not rounded to the instrument's digits, but each level to 10 decimals: that removes binary
    float noise only, so a price exactly on a level compares equal to it (AC-7, AC-12, AC-15).
    """
    z = build_zone(
        parent.version,
        parent.direction,
        parent.e50,
        abs(parent.anchor - parent.mz0),
        abs(parent.anchor - parent.mz100),
        known,
        depth=parent.depth + 1,
    )
    return replace(
        z,
        anchor=round(z.anchor, _NOISE),
        mz0=round(z.mz0, _NOISE),
        mz50=round(z.mz50, _NOISE),
        mz100=round(z.mz100, _NOISE),
        e50=round(z.e50, _NOISE),
    )


def chain_mode(zone: ZoneVersion, p: float) -> ChainMode:
    """The entry method for a child zone, chosen once from the price `p` (AC-7): `limit` strictly
    between E50 and MZ0, `ended` at MZ0 or beyond it, else `daily`."""
    short = zone.direction == "short"
    if p <= zone.mz0 if short else p >= zone.mz0:
        return "ended"
    if p < zone.e50 if short else p > zone.e50:
        return "limit"
    return "daily"


def zone(
    version: int, point: Point, mm: float | None, unit: float, known: datetime
) -> ZoneVersion | None:
    """The zone of a candidate version, None without a margin (AC-12 to AC-14)."""
    if mm is None:
        return None
    d_fmz = mm / unit
    direction: Direction = "short" if point.kind == "high" else "long"
    return build_zone(version, direction, point.price, d_fmz, IMZ_RATIO * d_fmz, known)


def target(zone: ZoneVersion, take_profit: TakeProfit, digits: int) -> float:
    """The take profit: MZ0 or MZ100, rounded to the instrument's digits (AC-18, AC-21)."""
    return round(zone.mz0 if take_profit == "mz0" else zone.mz100, digits)


def stops(
    entry: float, zone: ZoneVersion, take_profit: TakeProfit, digits: int
) -> tuple[float, float]:
    """`(stop loss, take profit)` of a trade filled at `entry`: `2E - MZ100` and the target,
    both rounded. The stop does not depend on `take_profit` (AC-21, source §13.2)."""
    return round(2 * entry - zone.mz100, digits), target(zone, take_profit, digits)


def cross(prev: Close, cur: Close, zone: ZoneVersion) -> Crossing | None:
    """The crossing the closes `prev` and `cur` form on `zone`, if any (AC-17).

    Both closes must be valid, consecutive and known strictly after the zone version, and lie
    strictly on opposite sides of its E50. A move toward the zone is a `true cross`.
    """
    if not (prev.valid and cur.valid and cur.consecutive):
        return None
    if prev.price is None or cur.price is None:
        return None
    if prev.known <= zone.known or cur.known <= zone.known:
        return None
    down = prev.price > zone.e50 > cur.price
    up = prev.price < zone.e50 < cur.price
    if not (down or up):
        return None
    toward = down if zone.direction == "short" else up
    return "true cross" if toward else "false cross"


class EntryGate:
    """When a `true cross` may enter (AC-18, AC-19, AC-23)."""

    def __init__(self) -> None:
        self._used: set[int] = set()
        self._last_exit: datetime | None = None
        self.zone: ZoneVersion | None = None  # the zone of the open trade, kept as filled

    def allows(
        self, zone: ZoneVersion, prev: Close, cur: Close, *, flat: bool, pending: bool
    ) -> bool:
        """True when no position is open, no entry is pending, the version made no trade and both
        closes became known after the last exit."""
        if not flat or pending or zone.version in self._used:
            return False
        last = self._last_exit
        return last is None or (prev.known > last and cur.known > last)

    def filled(self, zone: ZoneVersion) -> None:
        """An entry filled: the version is used and the trade keeps these levels."""
        if zone.depth == 0:  # a child never uses up a regular version (B1-mz-e50-chain 1.4)
            self._used.add(zone.version)
        self.zone = zone

    def exited(self, time: datetime) -> None:
        """The position closed at `time`: nothing known up to then makes an entry."""
        self._last_exit = time
        self.zone = None


class EarlyExit:
    """Two adverse daily closes in a row against the origin E50 of a trade (AC-25 to AC-27)."""

    def __init__(self, origin_e50: float, direction: Direction, filled: datetime) -> None:
        self._e50 = origin_e50
        self._direction = direction
        self._filled = filled
        self.warned = False  # a warning is open; after `warning reset` it says a new one began
        self.done = False

    def _adverse(self, close: Close) -> bool:
        if close.price is None or not close.valid:
            return False
        return close.price > self._e50 if self._direction == "short" else close.price < self._e50

    def on_close(self, close: Close) -> ExitEvent | None:
        """The event this daily close causes. After `warning reset`, `warned` tells whether the
        close itself starts a new warning."""
        if self.done or close.known <= self._filled:
            return None
        adverse = self._adverse(close)
        if not self.warned:
            self.warned = adverse
            return "warning" if adverse else None
        if adverse and close.consecutive:
            self.done = True
            return "early exit"
        self.warned = adverse
        return "warning reset"
