"""The simple moving average of the close, as MT5's `iMA` in `MODE_SMA` (B1-shared-parts AC-1,
AC-3, D-5)."""

from __future__ import annotations

from collections import deque


class Sma:
    """One update per closed bar at a cost that does not depend on `n`: a running sum over the
    last `n` closes. The new close is added before the leaving one is subtracted, the float order
    `sample_ma_cross` has always used, so its averages keep their exact values (plan 1.2)."""

    def __init__(self, n: int) -> None:
        self.n = n
        self._closes: deque[float] = deque(maxlen=n)
        self._sum = 0.0
        self.value: float | None = None

    def update(self, close: float) -> float | None:
        """The mean of the last `n` closes, None while fewer than `n` bars have closed."""
        leaving = self._closes[0] if len(self._closes) == self.n else None
        self._closes.append(close)
        self._sum += close
        if leaving is not None:
            self._sum -= leaving
        self.value = self._sum / self.n if len(self._closes) == self.n else None
        return self.value
