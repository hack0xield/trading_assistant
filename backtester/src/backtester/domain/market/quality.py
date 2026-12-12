"""The data quality check of a run's M1 bars against the trading calendar (B1-market-data
AC-26–AC-31, AC-48, D-8).

Bars are added oldest first, one month at a time (plan 1.5), as `Bar`s or as Arrow columns
(B2-data-view AC-3); outliers are found with `pyarrow.compute` one broker day at a time.
Holes between bars are cut into the minutes that can hold a gap: minutes of an `open` broker day
outside that day's and the previous day's break. Consecutive such minutes with no bar form a
run; a run of 30 minutes or more is a gap unless it starts at the first minute, or ends at the
last minute, of its period of consecutive `open` days. The checked range is not such a period end
(AC-48): the run is only cut to the range. Bars are never changed (AC-32).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

import pyarrow as pa
import pyarrow.compute as pc

from backtester.domain.market.broker import Bar, ServerTimeRule, from_ms, iso_utc, to_ms
from backtester.domain.refdata.rows import Row

MIN_GAP = timedelta(minutes=30)  # AC-26
RANGE_FACTOR = 25  # AC-29 [P]
_TOLERANCE = 1e-9  # a range equal to 25 medians up to float error is not an outlier
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)
_MS = timedelta(milliseconds=1)
_MINUTE_MS = MINUTE // _MS
_HOUR_MS = 3_600_000
_DAY_MS = DAY // _MS
_PRICES = ("open", "high", "low", "close")


def offsets_ms(times: pa.Array, rule: ServerTimeRule) -> pa.Array:
    """Server time minus UTC for each UTC time (Unix ms, `int64`), from `rule.offset` once per
    hour that holds a change and once per other day (zone changes fall on whole UTC hours)."""
    low_high = pc.min_max(times).as_py()
    first = low_high["min"] // _HOUR_MS // 24
    last = low_high["max"] // _HOUR_MS // 24

    def at(hour: int) -> int:
        utc = datetime.fromtimestamp(hour * 3600, UTC)
        return rule.offset(utc) // _MS

    table: list[int] = []
    start = at(first * 24)
    for day in range(first, last + 1):
        end = at((day + 1) * 24)
        table += [start] * 24 if start == end else [at(day * 24 + h) for h in range(24)]
        start = end
    hours = pc.subtract(pc.divide(times, _HOUR_MS), first * 24)
    return pc.take(pa.array(table, pa.int64()), hours)


def _array(column: pa.Array | pa.ChunkedArray) -> pa.Array:
    return column.combine_chunks() if isinstance(column, pa.ChunkedArray) else column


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
        self._start_ms, self._end_ms = to_ms(start), to_ms(end)
        # The bars of the last broker day seen, which a later call may continue: columns
        # `time`, `day`, `range`, `invalid`.
        self._last_day: pa.Table | None = None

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
        bars = list(m1)
        times = pa.array([to_ms(b.time_utc) for b in bars], pa.int64())
        columns = {
            name: pa.array([getattr(b, name) for b in bars], pa.float64()) for name in _PRICES
        }
        self.add_columns(pa.table({"time": times.cast(pa.timestamp("ms", "UTC")), **columns}))

    def add_columns(self, table: pa.Table) -> None:
        """M1 bars as columns `time` (timestamp ms UTC), `open`, `high`, `low`, `close`, oldest
        first across calls; bars outside the range are skipped."""
        times = _array(table["time"]).cast(pa.int64())
        prices = [_array(table[name]) for name in _PRICES]
        inside = pc.and_(pc.greater_equal(times, self._start_ms), pc.less(times, self._end_ms))
        if pc.sum(inside).as_py() != len(times):
            times, prices = times.filter(inside), [p.filter(inside) for p in prices]
        if len(times) == 0:
            return
        self._holes(times)
        self._outlier_days(times, *prices)

    def _holes(self, times: pa.Array) -> None:
        """Each hole before a bar, from the minute after the bar before it (or the cursor). A
        hole shorter than `MIN_GAP` holds no gap, as a run never outlasts its hole: only longer
        ones go through the calendar."""
        after = pa.concat_arrays(
            [
                pa.array([to_ms(self._cursor)], pa.int64()),
                pc.add(times.slice(0, len(times) - 1), _MINUTE_MS),
            ]
        )
        long = pc.indices_nonzero(pc.greater_equal(pc.subtract(times, after), MIN_GAP // _MS))
        starts = pc.take(after, long).to_pylist()
        for a, b in zip(starts, pc.take(times, long).to_pylist(), strict=True):
            self._hole(from_ms(a), from_ms(b))
            self._close_run()
        self._cursor = from_ms(times[-1].as_py()) + MINUTE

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

    def _outlier_days(
        self, times: pa.Array, o: pa.Array, h: pa.Array, lo: pa.Array, c: pa.Array
    ) -> None:
        """Checks every broker day of the bars but the last, which a later call may continue."""
        invalid = pc.or_(
            pc.less_equal(pc.min_element_wise(o, h, lo, c), 0),
            pc.or_(
                pc.less(h, pc.max_element_wise(o, c)), pc.greater(lo, pc.min_element_wise(o, c))
            ),
        )
        server = pc.add(times, offsets_ms(times, self.rule))
        rows = pa.table(
            {
                "time": times,
                "day": pc.divide(server, _DAY_MS),
                "range": pc.subtract(h, lo),
                "invalid": invalid,
            }
        )
        if self._last_day is not None:
            rows = pa.concat_tables([self._last_day, rows]).combine_chunks()
        day, starts = _runs(_array(rows["day"]))
        last = starts[-1].as_py()
        # A copy, so the kept rows don't hold this call's columns alive.
        self._last_day = rows.take(pa.array(range(last, rows.num_rows), pa.int64()))
        if last:
            self._check_days(
                rows.slice(0, last), day.slice(0, last), starts.slice(0, len(starts) - 1)
            )

    def _check_days(self, rows: pa.Table, day: pa.Array, starts: pa.Array) -> None:
        """Outliers of whole broker days: `day` numbers each row's day from 0, `starts` holds the
        first row of each day."""
        n = rows.num_rows
        ranges, invalid = _array(rows["range"]), _array(rows["invalid"])
        counts = pc.subtract(pa.concat_arrays([starts.slice(1), pa.array([n], pa.int64())]), starts)
        order = pc.sort_indices(
            pa.table({"day": day, "range": ranges}),
            sort_keys=[("day", "ascending"), ("range", "ascending")],
        )
        ordered = pc.take(ranges, order)
        # The median as `statistics.median` takes it: the middle value, or the mean of the two.
        low = pc.take(ordered, pc.add(starts, pc.divide(pc.subtract(counts, 1), 2)))
        high = pc.take(ordered, pc.add(starts, pc.divide(counts, 2)))
        odd = pc.equal(pc.bit_wise_and(counts, 1), 1)
        median = pc.take(pc.if_else(odd, low, pc.divide(pc.add(low, high), 2.0)), day)
        limit = pc.multiply(pc.multiply(median, float(RANGE_FACTOR)), 1 + _TOLERANCE)
        wide = pc.and_(pc.greater(median, 0.0), pc.greater(ranges, limit))
        found = pc.indices_nonzero(pc.or_(invalid, wide))
        times = pc.take(_array(rows["time"]), found).to_pylist()
        for t, bad in zip(times, pc.take(invalid, found).to_pylist(), strict=True):
            reason = "invalid" if bad else "range"
            self._outliers.append({"time_utc": iso_utc(from_ms(t)), "reason": reason})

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
        if self._last_day is not None:
            rows, self._last_day = self._last_day, None
            day, starts = _runs(_array(rows["day"]))
            self._check_days(rows, day, starts)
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


def _runs(day: pa.Array) -> tuple[pa.Array, pa.Array]:
    """For the runs of equal `day` values: the run of each row, from 0, and each run's first
    row."""
    change = pc.not_equal(day.slice(1), day.slice(0, len(day) - 1))
    zero = pa.array([0], pa.int64())
    index = pa.concat_arrays([zero, pc.cumulative_sum(pc.cast(change, pa.int64()))])
    starts = pa.concat_arrays([zero, pc.add(pc.indices_nonzero(change).cast(pa.int64()), 1)])
    return index, starts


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
