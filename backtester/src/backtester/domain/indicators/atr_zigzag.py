"""The ATR ZigZag: swing candidates from closes beyond a multiple of the ATR
(B1-atr-zone-e50 AC-3 to AC-6, D-3). Not MT5's ZigZag: no depth, no backstep."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from backtester.domain.indicators.wilder_atr import WilderAtr


@dataclass(frozen=True, slots=True)
class Candidate:
    """One new swing candidate. `side` is `short` for a high, `long` for a low; `atr` is the
    ATR of the bar that set it; `swing` is the swing's number from 1, so a later candidate of
    the same swing replaces this one."""

    version: int
    side: Literal["short", "long"]
    price: float
    atr: float
    swing: int


class AtrZigZag:
    """Fed one closed bar at a time. Only scalars are kept."""

    def __init__(self, atr_period: int, zz_mult: float) -> None:
        self._atr = WilderAtr(atr_period)
        self._mult = zz_mult
        self._bars = 0
        self._seed: float | None = None
        self._side: Literal["short", "long"] | None = None  # a high candidate is an up swing
        self._price = 0.0
        self._candidate_atr = 0.0
        self._swing = 0
        self._version = 0

    def update(self, high: float, low: float, close: float) -> list[Candidate]:
        """The bar's new candidates in the order made, 0 to 2."""
        atr = self._atr.update(high, low, close)
        index = self._bars
        self._bars += 1
        if atr is None or atr <= 0 or index < self._atr.n:
            return []
        if self._seed is None:
            self._seed = close
            return []
        made: list[Candidate] = []
        if self._side is None:
            if close >= self._seed + self._mult * atr:
                made.append(self._start("short", high, atr))
            elif close <= self._seed - self._mult * atr:
                made.append(self._start("long", low, atr))
            return made
        if self._side == "short":
            if high > self._price:
                made.append(self._extend(high, atr))
            if close <= self._price - self._mult * self._candidate_atr:
                made.append(self._start("long", low, atr))
        else:
            if low < self._price:
                made.append(self._extend(low, atr))
            if close >= self._price + self._mult * self._candidate_atr:
                made.append(self._start("short", high, atr))
        return made

    def _start(self, side: Literal["short", "long"], price: float, atr: float) -> Candidate:
        self._swing += 1
        self._side = side
        return self._set(price, atr)

    def _extend(self, price: float, atr: float) -> Candidate:
        return self._set(price, atr)

    def _set(self, price: float, atr: float) -> Candidate:
        assert self._side is not None
        self._version += 1
        self._price, self._candidate_atr = price, atr
        return Candidate(self._version, self._side, price, atr, self._swing)
