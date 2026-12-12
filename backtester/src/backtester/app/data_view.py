"""The data view: what the price cache and the dataset store hold, and the quality of the cached
M1 months (B2-data-view AC-2–AC-12, D-1, D-3).

Reads only the cache, the dataset versions and the broker profiles; never the terminal (AC-11).
A symbol is checked with the run's `QualityCheck`, once per run of consecutive cached months,
and the result is kept until the symbol's months or the calendar version change.
"""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime

from backtester.app.datasets import CALENDAR, latest
from backtester.app.ports import DatasetStore, PriceCache, VersionInfo
from backtester.domain.market.broker import BrokerProfile
from backtester.domain.market.quality import QualityCheck
from backtester.domain.market.timeframe import Timeframe, period_bounds
from backtester.domain.refdata.calendar import calendar_last_day, history_start
from backtester.domain.refdata.rows import Row

log = logging.getLogger(__name__)


class NotFound(LookupError):
    """A profile or symbol the view does not hold (AC-12)."""


@dataclass(frozen=True)
class Calendar:
    version: int
    last_day: date


@dataclass(frozen=True)
class LongestGap:
    start: str
    end: str
    minutes: int


@dataclass(frozen=True)
class SymbolSummary:
    symbol: str
    cached_from: str | None
    cached_to: str | None
    months: int
    history_from: str | None
    gaps: int | None
    longest_gap: LongestGap | None
    closed_weekdays: int | None
    outliers: int | None


@dataclass(frozen=True)
class ProfileSummary:
    calendar: Calendar | None
    symbols: list[SymbolSummary]
    profile_file: bool


@dataclass(frozen=True)
class MonthEntry:
    month: str
    status: str
    version: int | None
    gaps: int | None


@dataclass(frozen=True)
class SymbolMonths:
    months: list[MonthEntry]
    closed_weekdays: list[str] | None


@dataclass(frozen=True)
class Gap:
    start: str
    end: str
    minutes: int


@dataclass(frozen=True)
class Outlier:
    time: str
    reason: str


@dataclass(frozen=True)
class _Loaded:
    """A profile's latest calendar: its rows and history start by symbol."""

    number: int
    rows: dict[str, list[Row]]
    history: dict[str, datetime | None]


@dataclass(frozen=True)
class DatasetRow:
    name: str
    kind: str
    scope: str
    description: str
    latest: int
    rows: int
    first_utc: datetime
    last_utc: datetime
    imported_utc: datetime
    source: str


@dataclass(frozen=True)
class _Checked:
    """One symbol's check result."""

    gaps: list[Gap]  # longest first
    outliers: list[Outlier]  # time order
    closed_weekdays: list[str]  # broker dates, oldest first


def _month_of(now: datetime) -> str:
    return f"{now.year:04d}-{now.month:02d}"


def _runs(months: list[str]) -> list[list[str]]:
    """The months split into runs of consecutive calendar months."""
    runs: list[list[str]] = []
    previous: tuple[int, int] | None = None
    for month in months:
        y, m = int(month[:4]), int(month[5:])
        if previous is not None and (y * 12 + m) == previous[0] * 12 + previous[1] + 1:
            runs[-1].append(month)
        else:
            runs.append([month])
        previous = (y, m)
    return runs


class DataView:
    def __init__(
        self, cache: PriceCache, store: DatasetStore, profiles: Mapping[str, BrokerProfile]
    ) -> None:
        self.cache = cache
        self.store = store
        self.profiles = profiles
        self._lock = threading.Lock()
        self._results: dict[tuple[str, str], tuple[tuple, _Checked]] = {}
        self._symbol_locks: dict[tuple[str, str], threading.Lock] = {}
        self._calendars: dict[str, _Loaded] = {}

    # Profiles and symbols

    def profile_ids(self) -> list[str]:
        return sorted(set(self.profiles) | set(self.cache.profiles()))

    def _symbols(self, profile_id: str) -> list[str]:
        profile = self.profiles.get(profile_id)
        mapped = set(profile.symbols) if profile is not None else set()
        return sorted(mapped | set(self.cache.symbols(profile_id)))

    def _known(self, profile_id: str, symbol: str | None = None) -> None:
        if profile_id not in self.profile_ids():
            raise NotFound(profile_id)
        if symbol is not None and symbol not in self._symbols(profile_id):
            raise NotFound(symbol)

    def _calendar(self, profile_id: str) -> tuple[Calendar, _Loaded] | None:
        """The profile's latest calendar and its rows, None with no profile file or no calendar
        version (AC-8)."""
        profile = self.profiles.get(profile_id)
        if profile is None:
            return None
        info = latest(self.store, CALENDAR, profile_id)
        if info is None:
            return None
        with self._lock:
            held = self._calendars.get(profile_id)
        if held is None or held.number != info.number:
            by_symbol: dict[str, list[Row]] = defaultdict(list)
            for row in self.store.rows(info):
                by_symbol[str(row["symbol"])].append(row)
            history = {s: history_start(rows, Timeframe.M1) for s, rows in by_symbol.items()}
            held = _Loaded(info.number, dict(by_symbol), history)
            with self._lock:
                self._calendars[profile_id] = held
        last_day = calendar_last_day(info.last_utc, profile.server_time)
        return Calendar(info.number, last_day), held

    def _history(self, profile_id: str, symbol: str) -> datetime | None:
        """The symbol's history start (B1-market-data D-7), cached or not; None by AC-8 or with
        no calendar row that is not `unknown`."""
        found = self._calendar(profile_id)
        return None if found is None else found[1].history.get(symbol)

    def _history_from(self, profile_id: str, first: datetime | None) -> str | None:
        """The history start as a broker date `YYYY-MM-DD`."""
        if first is None:
            return None
        return self.profiles[profile_id].server_time.to_server(first).date().isoformat()

    # Check

    def _check(self, profile_id: str, symbol: str) -> _Checked | None:
        """The symbol's result, None when it can't be checked or has no cached month."""
        found = self._calendar(profile_id)
        if found is None:
            return None
        calendar, loaded = found
        months = self.cache.months(profile_id, symbol)
        if not months:
            return None
        key = (tuple(months.items()), calendar.version)
        slot = (profile_id, symbol)
        with self._lock:
            held = self._results.get(slot)
            guard = self._symbol_locks.setdefault(slot, threading.Lock())
        if held is not None and held[0] == key:
            return held[1]
        with guard:
            with self._lock:
                held = self._results.get(slot)
            if held is not None and held[0] == key:
                return held[1]
            result = self._run_check(profile_id, symbol, months, calendar, loaded.rows)
            with self._lock:
                self._results[slot] = (key, result)
            return result

    def _run_check(
        self,
        profile_id: str,
        symbol: str,
        months: dict[str, int],
        calendar: Calendar,
        by_symbol: dict[str, list[Row]],
    ) -> _Checked:
        rule = self.profiles[profile_id].server_time
        rows = by_symbol.get(symbol, [])
        gaps: list[Gap] = []
        outliers: list[Outlier] = []
        closed: list[str] = []
        for run in _runs(sorted(months)):
            start, end = (
                period_bounds(Timeframe.M1, run[0])[0],
                period_bounds(Timeframe.M1, run[-1])[1],
            )
            check = QualityCheck(rule, rows, calendar.last_day, start, end)
            for month in run:
                check.add_columns(self.cache.columns(profile_id, symbol, month, months[month]))
            result = check.result(None)
            gaps += [Gap(g["start_utc"], g["end_utc"], g["minutes"]) for g in result["gaps"]]
            outliers += [Outlier(o["time_utc"], o["reason"]) for o in result["outliers"]]
            closed += result["missing_sessions"]
        gaps.sort(key=lambda g: (-g.minutes, g.start))
        outliers.sort(key=lambda o: o.time)
        return _Checked(gaps, outliers, sorted(closed))

    # Price data

    def summary(self, profile_id: str, now: datetime) -> ProfileSummary:
        self._known(profile_id)
        found = self._calendar(profile_id)
        out = []
        for symbol in self._symbols(profile_id):
            months = sorted(self.cache.months(profile_id, symbol))
            checked = self._check(profile_id, symbol)
            longest = None
            if checked is not None and checked.gaps:
                g = checked.gaps[0]
                longest = LongestGap(g.start, g.end, g.minutes)
            out.append(
                SymbolSummary(
                    symbol=symbol,
                    cached_from=months[0] if months else None,
                    cached_to=months[-1] if months else None,
                    months=len(months),
                    history_from=self._history_from(
                        profile_id, None if found is None else found[1].history.get(symbol)
                    ),
                    gaps=None if checked is None else len(checked.gaps),
                    longest_gap=longest,
                    closed_weekdays=None if checked is None else len(checked.closed_weekdays),
                    outliers=None if checked is None else len(checked.outliers),
                )
            )
        has_file = profile_id in self.profiles
        return ProfileSummary(None if found is None else found[0], out, has_file)

    def months(self, profile_id: str, symbol: str, now: datetime) -> SymbolMonths:
        self._known(profile_id, symbol)
        cached = self.cache.months(profile_id, symbol)
        checked = self._check(profile_id, symbol)
        now = now.astimezone(UTC)
        first = self._history(profile_id, symbol)
        history = self._history_from(profile_id, first)
        starts = [int(m[:4]) for m in sorted(cached)[:1]]
        if history is not None:
            starts.append(int(history[:4]))
        year = min(starts) if starts else now.year
        current = _month_of(now)
        per_month: dict[str, int] = defaultdict(int)
        if checked is not None:
            for g in checked.gaps:
                per_month[g.start[:7]] += 1
        entries = []
        month = f"{year:04d}-01"
        while month <= current:
            if month == current:
                status = "current"
            elif first is not None and period_bounds(Timeframe.M1, month)[1] <= first:
                status = "before_history"
            elif month in cached:
                status = "cached"
            else:
                status = "not_cached"
            entries.append(
                MonthEntry(
                    month,
                    status,
                    cached.get(month),
                    None if checked is None else per_month.get(month, 0),
                )
            )
            y, m = int(month[:4]), int(month[5:])
            month = f"{y + m // 12:04d}-{m % 12 + 1:02d}"
        return SymbolMonths(entries, None if checked is None else checked.closed_weekdays)

    def gaps(self, profile_id: str, symbol: str, limit: int, offset: int) -> tuple[list[Gap], int]:
        self._known(profile_id, symbol)
        checked = self._check(profile_id, symbol)
        found = [] if checked is None else checked.gaps
        return found[offset : offset + limit], len(found)

    def outliers(
        self, profile_id: str, symbol: str, limit: int, offset: int
    ) -> tuple[list[Outlier], int]:
        self._known(profile_id, symbol)
        checked = self._check(profile_id, symbol)
        found = [] if checked is None else checked.outliers
        return found[offset : offset + limit], len(found)

    def warm(self, now: datetime) -> None:
        """Checks every profile's symbols, so the first page load finds the results kept."""
        for profile_id in self.profile_ids():
            for symbol in self._symbols(profile_id):
                try:
                    self._check(profile_id, symbol)
                except Exception:
                    log.exception("data view warm-up failed for %s %s", profile_id, symbol)

    # Datasets

    def datasets(self) -> list[DatasetRow]:
        out = []
        for name, scope in self.store.datasets():
            info = latest(self.store, name, scope)
            if info is None:
                continue
            d = info.definition
            out.append(
                DatasetRow(
                    name=name,
                    kind=str(d.kind),
                    scope=scope,
                    description=d.description,
                    latest=info.number,
                    rows=info.rows,
                    first_utc=info.first_utc,
                    last_utc=info.last_utc,
                    imported_utc=info.imported_utc,
                    source=info.source,
                )
            )
        return out

    def versions(self, name: str, scope: str) -> list[VersionInfo] | None:
        found = self.store.versions(name, scope)
        return found or None
