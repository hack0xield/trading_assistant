"""MetaTrader 5's `Examples\\ZigZag`, bar by bar (B1-mz-e50-core D-1, AC-1 to AC-4).

An own implementation of the algorithm, checked against its full recalculation. The state is the
indicator's three buffers: the two maps of marked highs and lows and the buffer of ZigZag points,
with 0.0 for "none".
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

MIN_BARS = 100
RECALC_POINTS = 3  # MT5 recalculates from the third newest point

_EXTREMUM, _PEAK, _BOTTOM = 0, 1, -1  # search for the first point, the next high, the next low


@dataclass(frozen=True, slots=True)
class Point:
    """A ZigZag point: the bar's index in the series, its high or low, and which one."""

    index: int
    price: float
    kind: Literal["high", "low"]


class ZigZag:
    """The indicator, fed one closed bar at a time.

    `deviation` is a price (points times the instrument's point size).
    """

    def __init__(self, depth: int, deviation: float, backstep: int) -> None:
        self._depth = depth
        self._deviation = deviation
        self._backstep = backstep
        self._high: list[float] = []
        self._low: list[float] = []
        self._hmap: list[float] = []
        self._lmap: list[float] = []
        self._zz: list[float] = []
        self._kind: list[Literal["high", "low"]] = []
        self._pts: list[int] = []  # indexes of the points, oldest first
        self._calculated = False
        self.recalc_start = 0  # the bar the last update recalculated from
        self.bars_read = 0  # bars read by the last update: the span it recalculated plus the window

    def update(self, high: float, low: float) -> None:
        """Add one closed bar and recalculate."""
        self._high.append(high)
        self._low.append(low)
        for buf in (self._hmap, self._lmap, self._zz):
            buf.append(0.0)
        self._kind.append("high")
        n = len(self._high)
        if n < MIN_BARS:
            return
        if not self._calculated or not self._pts:
            self._calculated = True
            self._full()
        else:
            self._incremental()

    @property
    def points(self) -> list[Point]:
        if len(self._high) < MIN_BARS:
            return []
        return [Point(i, self._zz[i], self._kind[i]) for i in self._pts]

    @property
    def candidate(self) -> Point | None:
        """The newest point (AC-4); None under 100 bars or with no point (AC-3)."""
        if len(self._high) < MIN_BARS or not self._pts:
            return None
        i = self._pts[-1]
        return Point(i, self._zz[i], self._kind[i])

    def recalculate(self, highs: Sequence[float], lows: Sequence[float]) -> None:
        """Replace the bars and calculate everything from scratch (`prev_calculated = 0`)."""
        n = len(highs)
        self._high, self._low = list(highs), list(lows)
        self._kind = ["high"] * n
        if n >= MIN_BARS:
            self._calculated = True
            self._full()
        else:
            self._calculated = False
            self._hmap, self._lmap, self._zz = [0.0] * n, [0.0] * n, [0.0] * n
            self._pts.clear()

    def _full(self) -> None:
        n = len(self._high)
        for buf in (self._hmap, self._lmap, self._zz):
            buf[:] = [0.0] * n
        self._pts.clear()
        self.recalc_start = self._depth
        self._run(self._depth, _EXTREMUM, 0.0, 0.0, 0, 0)

    def _incremental(self) -> None:
        """Recalculate from the third newest point, as MT5 does.

        The new bar's backstep can still change a point within `backstep` bars of it, so the
        start moves back to an older point when the third is that close (MT5 itself keeps it), or
        to the first bar when no point is older.
        """
        pts = self._pts
        n = len(self._high)
        k = min(RECALC_POINTS, len(pts))
        while k < len(pts) and pts[-k] > n - 2 - self._backstep:
            k += 1
        start = pts[-k]
        if start > n - 2 - self._backstep:  # no older point: calculate everything again
            self._full()
            return
        self.recalc_start = start
        for i in range(start + 1, n):
            self._zz[i] = self._lmap[i] = self._hmap[i] = 0.0
        while pts and pts[-1] > start:
            pts.pop()
        if self._kind[start] == "low":
            self._run(start, _PEAK, self._zz[start], 0.0, start, 0)
        else:
            self._run(start, _BOTTOM, 0.0, self._zz[start], 0, start)

    def _set(self, shift: int, price: float, kind: Literal["high", "low"]) -> None:
        self._zz[shift] = price
        self._kind[shift] = kind
        if not self._pts or self._pts[-1] != shift:
            self._pts.append(shift)

    def _run(
        self,
        start: int,
        search: int,
        last_low: float,
        last_high: float,
        last_low_pos: int,
        last_high_pos: int,
    ) -> None:
        n = len(self._high)
        self.bars_read = n - max(0, start - self._depth + 1)
        self._mark(start)
        hmap, lmap, zz, pts = self._hmap, self._lmap, self._zz, self._pts
        for shift in range(start, n):
            if search == _EXTREMUM:
                if last_low == 0.0 and last_high == 0.0:
                    if hmap[shift] != 0.0:
                        last_high, last_high_pos = self._high[shift], shift
                        search = _BOTTOM
                        self._set(shift, last_high, "high")
                    if lmap[shift] != 0.0:
                        last_low, last_low_pos = self._low[shift], shift
                        search = _PEAK
                        self._set(shift, last_low, "low")
            elif search == _PEAK:
                if lmap[shift] != 0.0 and lmap[shift] < last_low and hmap[shift] == 0.0:
                    if pts and pts[-1] == last_low_pos:
                        pts.pop()
                    zz[last_low_pos] = 0.0
                    last_low_pos, last_low = shift, lmap[shift]
                    self._set(shift, last_low, "low")
                if hmap[shift] != 0.0 and lmap[shift] == 0.0:
                    last_high, last_high_pos = hmap[shift], shift
                    self._set(shift, last_high, "high")
                    search = _BOTTOM
            else:
                if hmap[shift] != 0.0 and hmap[shift] > last_high and lmap[shift] == 0.0:
                    if pts and pts[-1] == last_high_pos:
                        pts.pop()
                    zz[last_high_pos] = 0.0
                    last_high_pos, last_high = shift, hmap[shift]
                    self._set(shift, last_high, "high")
                if lmap[shift] != 0.0 and hmap[shift] == 0.0:
                    last_low, last_low_pos = lmap[shift], shift
                    self._set(shift, last_low, "low")
                    search = _PEAK

    def _mark(self, start: int) -> None:
        """Mark the highs and lows of the bars from `start` on (the first loop of MT5's code)."""
        depth, dev, backstep = self._depth, self._deviation, self._backstep
        high, low, hmap, lmap = self._high, self._low, self._hmap, self._lmap
        last_low = last_high = 0.0
        for shift in range(start, len(high)):
            first = max(0, shift - depth + 1)
            lowest = min(low[first : shift + 1])
            val = 0.0
            if lowest != last_low:
                last_low = lowest
                if low[shift] - lowest <= dev:
                    val = lowest
                    for back in range(1, min(backstep, shift) + 1):
                        res = lmap[shift - back]
                        if res != 0.0 and res > val:
                            lmap[shift - back] = 0.0
            lmap[shift] = val if val != 0.0 and low[shift] == val else 0.0

            highest = max(high[first : shift + 1])
            val = 0.0
            if highest != last_high:
                last_high = highest
                if highest - high[shift] <= dev:
                    val = highest
                    for back in range(1, min(backstep, shift) + 1):
                        res = hmap[shift - back]
                        if res != 0.0 and res < val:
                            hmap[shift - back] = 0.0
            hmap[shift] = val if val != 0.0 and high[shift] == val else 0.0


def zigzag_points(
    highs: Sequence[float], lows: Sequence[float], depth: int, deviation: float, backstep: int
) -> list[Point]:
    """MT5's full recalculation over the bars, oldest point first; nothing under 100 bars (AC-1)."""
    zz = ZigZag(depth, deviation, backstep)
    zz.recalculate(highs, lows)
    return zz.points
