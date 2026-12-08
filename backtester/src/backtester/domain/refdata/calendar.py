"""Trading calendar rows inferred from M1 bar times (B1-reference-data AC-42, AC-43, plan 1.11;
`docs/guides/data-sources.md` 3.2).

A broker day runs from server-time midnight to midnight. Bars are added oldest first, one cache
period at a time; only per-day bar counts and the minutes of each day's break window are kept,
so memory stays small for any history length.
"""

from __future__ import annotations

from bisect import insort
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from backtester.domain.market.broker import ServerTimeRule
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.asof import AsOfDataset
from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.refdata.rows import Row

MIN_OPEN_BARS = 60  # AC-42 [P]: the first day with this many M1 bars starts the known history
MIN_BREAK = 30  # AC-43: a break is at least this many missing minutes
WINDOW_START = time(20)  # AC-43: the break window runs 20:00 to 03:00 the next day
WINDOW_MINUTES = 7 * 60
BREAK_DAYS = {0, 1, 2, 3}  # Monday to Thursday
MINUTE = timedelta(minutes=1)


@dataclass
class _Window:
    """The minutes of one day's break window that have a bar, as offsets from 20:00."""

    present: set[int] = field(default_factory=set)
    candidate: tuple[datetime, datetime | None] | None = None
    done: bool = False


class CalendarDays:
    """One symbol's broker days, built from its M1 bar open times (UTC)."""

    def __init__(self, symbol: str, rule: ServerTimeRule) -> None:
        self.symbol = symbol
        self.rule = rule
        self.counts: dict[date, int] = {}
        self.first_day: date | None = None
        self._windows: dict[date, _Window] = {}
        self._last: datetime | None = None
        self._pending: list[date] = []  # window days whose break waits for a later bar

    def add(self, times: Iterable[datetime]) -> None:
        """M1 open times in UTC, oldest first across calls."""
        for t in times:
            if self._last is not None and t <= self._last:
                raise ValueError(f"bar times must increase: {t.isoformat()}")
            self._last = t
            server = self.rule.to_server(t)
            day = server.date()
            if self.first_day is None:
                self.first_day = day
            self.counts[day] = self.counts.get(day, 0) + 1
            self._settle(server, t)
            self._window(day)  # a day with bars gets a window, even if no bar falls in it
            clock = server.time()
            if clock >= WINDOW_START:
                self._window(day).present.add((clock.hour - 20) * 60 + clock.minute)
            elif clock.hour < 3:
                previous = self._window(day - timedelta(days=1))
                if not previous.done:
                    previous.present.add(240 + clock.hour * 60 + clock.minute)

    def _window(self, day: date) -> _Window:
        w = self._windows.get(day)
        if w is None:
            w = self._windows[day] = _Window()
            insort(self._pending, day)
        return w

    def _window_start(self, day: date) -> datetime:
        return datetime.combine(day, WINDOW_START)

    def _settle(self, server: datetime, t: datetime | None) -> None:
        """Decides the break of every window that ended by `server` (server time); `t` (UTC) is
        the first bar after those windows, or None at the end of the data."""
        while self._pending:
            day = self._pending[0]
            end = self._window_start(day) + timedelta(minutes=WINDOW_MINUTES)
            if t is not None and server < end:
                return
            self._pending.pop(0)
            w = self._windows[day]
            w.candidate = self._longest_hole(day, w.present, t)
            w.present = set()
            w.done = True

    def _longest_hole(
        self, day: date, present: set[int], after: datetime | None
    ) -> tuple[datetime, datetime | None] | None:
        """The start of the longest run of missing window minutes (the earlier of equal ones),
        at least `MIN_BREAK` long, and the open of the first bar after it (AC-43)."""
        best: tuple[int, int] | None = None  # (start, length)
        run_start: int | None = None
        for m in range(WINDOW_MINUTES + 1):
            missing = m < WINDOW_MINUTES and m not in present
            if missing and run_start is None:
                run_start = m
            elif not missing and run_start is not None:
                length = m - run_start
                if length >= MIN_BREAK and (best is None or length > best[1]):
                    best = (run_start, length)
                run_start = None
        if best is None:
            return None
        start, length = best
        window = self._window_start(day)
        start_utc = self.rule.to_utc(window + start * MINUTE)
        end_offset = start + length
        if end_offset < WINDOW_MINUTES:
            return start_utc, self.rule.to_utc(window + end_offset * MINUTE)
        return start_utc, after

    def last_day(self, end_utc: datetime) -> date:
        """The last broker day that ends by `end_utc` (plan 1.11)."""
        return self.rule.to_server(end_utc).date() - timedelta(days=1)

    def rows(self, last_day: date) -> list[Row]:
        """One row per broker day from the first M1 day to `last_day` (AC-42, AC-43)."""
        self._settle(datetime.max, None)
        if self.first_day is None or last_day < self.first_day:
            return []
        known = [d for d, n in self.counts.items() if n >= MIN_OPEN_BARS and d <= last_day]
        first_known = min(known) if known else None

        def status(d: date) -> str:
            if first_known is None or d < first_known:
                return "unknown"
            return "open" if self.counts.get(d, 0) else "closed"

        out: list[Row] = []
        day = self.first_day
        while day <= last_day:
            s = status(day)
            start = end = None
            nxt = day + timedelta(days=1)
            if s == "open" and day.weekday() in BREAK_DAYS and nxt <= last_day:
                if status(nxt) == "open":
                    w = self._windows.get(day)
                    if w is not None and w.candidate is not None:
                        start, end = w.candidate
            if start is not None and end is None:
                start = None
            out.append(
                {
                    "symbol": self.symbol,
                    "valid_from": self.rule.to_utc(datetime.combine(day, time())),
                    "status": s,
                    "break_start": start,
                    "break_end": end,
                }
            )
            day = nxt
        return out


def history_start(rows: list[Row], tf: Timeframe) -> datetime | None:
    """The symbol's history start: the `valid_from` of its first calendar row for D1, and of its
    first row that is not `unknown` below D1; None when there is no such row (B1-market-data
    AC-21, D-7). `rows` are one symbol's rows."""
    ordered = sorted(rows, key=lambda r: r["valid_from"])  # type: ignore[arg-type, return-value]
    for r in ordered:
        if tf is Timeframe.D1 or r["status"] != "unknown":
            return r["valid_from"]  # type: ignore[return-value]
    return None


def calendar_last_day(last_utc: datetime, rule: ServerTimeRule) -> date:
    """A calendar version's last broker day: its `last_utc` as a server date (plan 1.10)."""
    return rule.to_server(last_utc).date()


class CalendarAsOf(AsOfDataset):
    """A `trading_calendar` version as a run reads it: a broker day after the version's last
    day reads as `unknown`, never as the last covered day's row (B1-market-data AC-40, D-9)."""

    def __init__(
        self, d: DatasetDefinition, rows: Sequence[Row], last_day: date, rule: ServerTimeRule
    ) -> None:
        super().__init__(d, rows)
        self.last_day = last_day
        self.rule = rule

    def row(self, key: tuple, t: datetime) -> Row | None:
        found = super().row(key, t)
        day = self.rule.to_server(t).date()
        if found is None or day <= self.last_day:
            return found
        return {
            "symbol": found["symbol"],
            "valid_from": self.rule.to_utc(datetime.combine(day, time())),
            "status": "unknown",
            "break_start": None,
            "break_end": None,
        }
