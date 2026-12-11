"""A run's M1 bars as columns, for the fill model (B1-execution D-1, AC-7, AC-56; plan 1.3).

Times are UTC milliseconds in an `array('q')`, prices bids in `array('d')`: a `Bar` per M1 bar
would cost about 500 MB for five years (`backtester/main-spec` 4.5.6).
"""

from __future__ import annotations

from array import array
from collections.abc import Iterable
from datetime import datetime

from backtester.domain.market.broker import Bar, ServerTimeRule, to_ms


class M1Columns:
    """M1 bars added oldest first, and where each broker-server-time month ends."""

    def __init__(self, rule: ServerTimeRule) -> None:
        self._rule = rule
        self.times = array("q")
        self.opens = array("d")
        self.highs = array("d")
        self.lows = array("d")
        self.closes = array("d")
        self.spreads = array("l")
        self._ends: list[tuple[int, str]] = []
        self._month: str | None = None
        self._next_month_ms = 0  # the UTC start of the server month after `_month`

    def __len__(self) -> int:
        return len(self.times)

    def add(self, bars: Iterable[Bar]) -> None:
        """Append bars later than every bar added so far; an earlier one raises ValueError."""
        for b in bars:
            ms = to_ms(b.time_utc)
            if self.times and ms <= self.times[-1]:
                raise ValueError(f"M1 bar {b.time_utc.isoformat()} is not after the last one")
            if self._month is None or ms >= self._next_month_ms:
                self._start_month(b.time_utc)
            self.times.append(ms)
            self.opens.append(b.open)
            self.highs.append(b.high)
            self.lows.append(b.low)
            self.closes.append(b.close)
            self.spreads.append(b.spread)

    def _start_month(self, utc: datetime) -> None:
        if self._month is not None:
            self._ends.append((len(self.times), self._month))
        server = self._rule.to_server(utc)
        self._month = f"{server.year:04d}-{server.month:02d}"
        y, m = (server.year + 1, 1) if server.month == 12 else (server.year, server.month + 1)
        self._next_month_ms = to_ms(self._rule.to_utc(datetime(y, m, 1)))

    @property
    def month_ends(self) -> list[tuple[int, str]]:
        """Per server month with bars, oldest first: the index after its last bar and `YYYY-MM`."""
        last = [] if self._month is None else [(len(self.times), self._month)]
        return self._ends + last
