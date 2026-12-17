"""The average true range with Wilder's smoothing, as pandas `ewm(alpha=1/n, adjust=False,
min_periods=n)` computes it (B1-atr-zone-e50 AC-1, AC-2, D-2)."""

from __future__ import annotations


class WilderAtr:
    """`ATR0 = TR0`, `ATRi = ATRi-1 + (TRi - ATRi-1) / n`, from the first bar given.

    The first bar's true range is `high - low`. A value is reported from the `n`-th bar on.
    The state is three numbers, so an update costs the same at any length.
    """

    def __init__(self, n: int) -> None:
        self.n = n
        self._seen = 0
        self._prev_close: float | None = None
        self._atr = 0.0
        self.value: float | None = None

    def update(self, high: float, low: float, close: float) -> float | None:
        """The ATR after this closed bar, None while fewer than `n` bars have closed."""
        prev, self._prev_close = self._prev_close, close
        if prev is None:
            true_range = high - low
            self._atr = true_range
        else:
            true_range = max(high - low, abs(high - prev), abs(low - prev))
            self._atr += (true_range - self._atr) / self.n
        self._seen += 1
        self.value = self._atr if self._seen >= self.n else None
        return self.value
