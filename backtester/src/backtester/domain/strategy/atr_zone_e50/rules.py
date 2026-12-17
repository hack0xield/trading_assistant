"""The rules of `atr_zone_e50`, pure and without a context (B1-atr-zone-e50 AC-7, AC-11,
AC-12, AC-14, AC-15, AC-17). Source: `docs/strategies/atr_zone_e50/README.md` section 3."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from backtester.domain.indicators.atr_zigzag import Candidate
from backtester.domain.market.broker import Bar

Side = Literal["short", "long"]
TakeProfit = Literal["mz0", "mz50", "mz100"]


@dataclass(frozen=True)
class ZoneVersion:
    """One immutable zone version, known from `known` on. Prices are not rounded (AC-7)."""

    version: int
    side: Side
    anchor: float
    atr: float
    mz0: float
    mz50: float
    mz100: float
    e50: float
    known: datetime
    update: int  # the anchor update number (AC-5)


def zone(
    c: Candidate, near_atr: float, far_atr: float, known: datetime, update: int
) -> ZoneVersion:
    """The zone of a candidate (AC-7): below a short anchor, above a long one."""
    sign = -1.0 if c.side == "short" else 1.0
    mz0 = c.price + sign * near_atr * c.atr
    mz100 = c.price + sign * far_atr * c.atr
    mz50 = (mz0 + mz100) / 2
    e50 = (c.price + mz50) / 2
    return ZoneVersion(c.version, c.side, c.price, c.atr, mz0, mz50, mz100, e50, known, update)


class AnchorUpdates:
    """The anchor update counts per side (Variant D AC-5, D-4): a short version adds 1 to the
    short count and zeroes the long one, a long version the reverse; both start at 0."""

    def __init__(self) -> None:
        self._count = {"short": 0, "long": 0}

    def next(self, side: Side) -> int:
        """The update number of a new version of `side`."""
        self._count["long" if side == "short" else "short"] = 0
        self._count[side] += 1
        return self._count[side]


class Baseline:
    """The last counted H1 close of the active zone version (AC-11)."""

    def __init__(self) -> None:
        self._close: float | None = None

    def clear(self) -> None:
        self._close = None

    def on_close(self, close: float, zone: ZoneVersion) -> bool:
        """True when `close` crosses E50 toward the zone from the other side of the baseline
        (AC-12); a cross clears the baseline, any other close becomes it, one exactly at E50
        included."""
        before, e50 = self._close, zone.e50
        if before is not None and (
            (zone.side == "short" and before > e50 and close < e50)
            or (zone.side == "long" and before < e50 and close > e50)
        ):
            self._close = None
            return True
        self._close = close
        return False


def allows(direction: str, side: str) -> bool:
    """Whether `direction` (`short`, `long` or `both`) trades a zone of `side` (AC-12, AC-14)."""
    return direction == "both" or direction == side


def order_prices(
    zone: ZoneVersion, sl_fraction: float, take_profit: TakeProfit, digits: int
) -> tuple[float, float, float]:
    """The limit price, stop loss and take profit, rounded to `digits` (AC-15). The stop lies
    `sl_fraction` times the E50 to MZ100 distance beyond E50, away from the zone's targets."""
    stop = zone.e50 + sl_fraction * (zone.e50 - zone.mz100)
    target = {"mz0": zone.mz0, "mz50": zone.mz50, "mz100": zone.mz100}[take_profit]
    return round(zone.e50, digits), round(stop, digits), round(target, digits)


def reached_mz0(bar: Bar, zone: ZoneVersion) -> bool:
    """Whether the bid bar reached MZ0: its low (short zone) or its high (long) (AC-17)."""
    return bar.low <= zone.mz0 if zone.side == "short" else bar.high >= zone.mz0
