"""The average true range as MT5's `ATR.mq5` computes it: the simple mean of the true range
(B1-shared-parts AC-2, AC-3, D-5)."""

from __future__ import annotations

from collections import deque


class Atr:
    """The first bar only sets the previous close, so the first value comes with bar `n + 1`.
    A running sum over the last `n` true ranges keeps the cost of an update independent of `n`."""

    def __init__(self, n: int) -> None:
        self.n = n
        self._ranges: deque[float] = deque(maxlen=n)
        self._sum = 0.0
        self._prev_close: float | None = None
        self.value: float | None = None

    def update(self, high: float, low: float, close: float) -> float | None:
        """The mean true range of the last `n` bars, None while fewer than `n + 1` have closed."""
        prev, self._prev_close = self._prev_close, close
        if prev is None:
            return None
        leaving = self._ranges[0] if len(self._ranges) == self.n else None
        true_range = max(high, prev) - min(low, prev)
        self._ranges.append(true_range)
        self._sum += true_range
        if leaving is not None:
            self._sum -= leaving
        self.value = self._sum / self.n if len(self._ranges) == self.n else None
        return self.value
