"""The data quality check of a run's M1 bars against the trading calendar (B1-market-data
AC-26–AC-31, AC-48, D-8).

Bars are added oldest first, one month at a time (plan 1.5). Holes between bars are cut into
the minutes that can hold a gap: minutes of an `open` broker day outside that day's and the
previous day's break. Consecutive such minutes with no bar form a run; a run of 30 minutes or
more is a gap unless it starts at the first minute, or ends at the last minute, of its period of
consecutive `open` days. The checked range is not such a period end (AC-48): the run is only cut
to the range. Bars are never changed (AC-32).
"""

from __future__ import annotations

import statistics
from collections.abc import Callable, Iterable
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from backtester.domain.market.broker import Bar, ServerTimeRule, iso_utc
from backtester.domain.refdata.rows import Row

MIN_GAP = timedelta(minutes=30)  # AC-26
RANGE_FACTOR = 25  # AC-29 [P]
_TOLERANCE = 1e-9  # a range equal to 25 medians up to float error is not an outlier
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)


class QualityCheck:
    """One symbol's M1 bars in the UTC range `[start, end)`. `calendar_rows` are the symbol's
    rows of the run's `trading_calendar` version, whose last day is `last_day`."""

    def __init__(
        self,
        rule: ServerTimeRule,
        calendar_rows: list[Row],
        last_day: date,
        start: datetime,
        end: datetime,
    ) -> None:
        self.rule = rule
        self.last_day = last_day
        self.start = start
        self.end = end
        self._rows = {rule.to_server(r["valid_from"]).date(): r for r in calendar_rows}  # type: ignore[arg-type]
        self._cursor = start  # the first minute not yet looked at
        self._run: tuple[datetime, datetime] | None = None  # missing open minutes [a, b)
        self._gaps: list[dict] = []
        self._outliers: list[dict] = []
        self._day: date | None = None
        self._day_bars: list[Bar] = []

    # Calendar

    def status(self, day: date) -> str:
        """`open`, `closed`, `unknown`, or `after` for a day after the calendar's last day."""
        if day > self.last_day:
            return "after"
        row = self._rows.get(day)
        return "unknown" if row is None else str(row["status"])

    def _day_start(self, day: date) -> datetime:
        return self.rule.to_utc(datetime.combine(day, time()))

    def _break(self, day: date) -> tuple[datetime, datetime] | None:
        row = self._rows.get(day)
        if row is None or row["break_start"] is None or row["break_end"] is None:
            return None
        return row["break_start"], row["break_end"]  # type: ignore[return-value]

    # Bars

    def add(self, m1: Iterable[Bar]) -> None:
        """M1 bars, oldest first across calls; bars outside the range are skipped."""
        for b in m1:
            if not self.start <= b.time_utc < self.end:
                continue
            self._hole(self._cursor, b.time_utc)
            self._close_run()
            self._cursor = b.time_utc + MINUTE
            self._outlier_day(b)

    def _hole(self, a: datetime, b: datetime) -> None:
        """Minutes `[a, b)` with no bar, cut into the minutes that can hold a gap."""
        if a >= b:
            return
        day = self.rule.to_server(a).date()
        while True:
            day_start, day_end = self._day_start(day), self._day_start(day + DAY)
            lo, hi = max(a, day_start), min(b, day_end)
            if lo < hi:
                if self.status(day) == "open":
                    for piece in self._open_pieces(day, lo, hi):
                        self._missing(*piece)
                else:
                    self._close_run()
            if day_end >= b:
                return
            day += DAY

    def _open_pieces(
        self, day: date, lo: datetime, hi: datetime
    ) -> list[tuple[datetime, datetime]]:
        """`[lo, hi)` within an open day, without the day's and the previous day's break."""
        pieces = [(lo, hi)]
        for brk in (self._break(day - DAY), self._break(day)):
            if brk is None:
                continue
            bs, be = brk
            cut: list[tuple[datetime, datetime]] = []
            for p, q in pieces:
                if be <= p or bs >= q:
                    cut.append((p, q))
                    continue
                if p < bs:
                    cut.append((p, bs))
                if be < q:
                    cut.append((be, q))
            pieces = cut
        return pieces

    def _missing(self, a: datetime, b: datetime) -> None:
        if self._run is not None and self._run[1] == a:
            self._run = (self._run[0], b)
            return
        self._close_run()
        self._run = (a, b)

    def _touches_period_bound(self, a: datetime, b: datetime) -> bool:
        first = self.rule.to_server(a).date()
        if a == self._day_start(first) and self.status(first - DAY) != "open":
            return True
        last = self.rule.to_server(b - MINUTE).date()
        return b == self._day_start(last + DAY) and self.status(last + DAY) != "open"

    def _close_run(self) -> None:
        run, self._run = self._run, None
        if run is None:
            return
        a, b = run
        if b - a < MIN_GAP or self._touches_period_bound(a, b):
            return
        self._gaps.append(
            {"start_utc": iso_utc(a), "end_utc": iso_utc(b), "minutes": (b - a) // MINUTE}
        )

    # Outliers (AC-29)

    def _outlier_day(self, b: Bar) -> None:
        day = self.rule.to_server(b.time_utc).date()
        if day != self._day:
            self._flush_day()
            self._day = day
        self._day_bars.append(b)

    def _flush_day(self) -> None:
        bars, self._day_bars = self._day_bars, []
        if not bars:
            return
        median = statistics.median(b.high - b.low for b in bars)
        limit = RANGE_FACTOR * median * (1 + _TOLERANCE)
        for b in bars:
            if _invalid(b):
                self._outliers.append({"time_utc": iso_utc(b.time_utc), "reason": "invalid"})
            elif median > 0 and b.high - b.low > limit:
                self._outliers.append({"time_utc": iso_utc(b.time_utc), "reason": "range"})

    # Result

    def _days(self) -> list[date]:
        first = self.rule.to_server(self.start).date()
        last = self.rule.to_server(self.end - MINUTE).date()
        return [first + i * DAY for i in range((last - first).days + 1)]

    def result(self, short_history: dict | None) -> dict:
        """The `quality.json` content but `trading_calendar`, which the caller adds (plan 1.9,
        AC-30). Call once, after the last bars."""
        self._hole(self._cursor, self.end)
        self._close_run()
        self._cursor = self.end
        self._flush_day()
        days = self._days()
        statuses = [self.status(d) for d in days]
        return {
            "range": {"start_utc": iso_utc(self.start), "end_utc": iso_utc(self.end)},
            "days": {
                "open": statuses.count("open"),
                "closed": statuses.count("closed"),
                "unknown": statuses.count("unknown"),
                "after_calendar": statuses.count("after"),
            },
            "gaps": self._gaps,
            "missing_sessions": [
                d.isoformat()
                for d, s in zip(days, statuses, strict=True)
                if s == "closed" and d.weekday() < 5
            ],
            "outliers": self._outliers,
            "short_history": short_history,
        }


def _invalid(b: Bar) -> bool:
    return (
        min(b.open, b.high, b.low, b.close) <= 0
        or b.high < max(b.open, b.close)
        or b.low > min(b.open, b.close)
    )


def quality_line(result: dict, show: Callable[[datetime], str]) -> str | None:
    """AC-31's warning line, or None when the check found no issue."""
    gaps, days = result["gaps"], result["days"]
    counts = (
        len(result["outliers"]),
        len(result["missing_sessions"]),
        days["unknown"],
        days["after_calendar"],
    )
    if not gaps and not any(counts):
        return None
    if gaps:
        longest = max(gaps, key=lambda g: g["minutes"])  # the earliest of equal ones
        start = datetime.fromisoformat(longest["start_utc"])
        hours = (Decimal(longest["minutes"]) / 60).quantize(Decimal("0.1"), ROUND_HALF_UP)
        gap_text = f"{len(gaps)} gaps, longest {hours} h from {show(start)};"
    else:
        gap_text = "0 gaps;"
    o, s, u, a = counts
    return (
        f"warning: data quality: {gap_text} {o} outlier bars; {s} missing sessions; "
        f"{u} unknown days; {a} days after the calendar; details in quality.json"
    )
