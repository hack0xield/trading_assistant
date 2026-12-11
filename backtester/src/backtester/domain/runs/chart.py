"""The chart's timeframe rule and the bars and element values it draws (B2-run-viewer AC-9,
AC-11, AC-53, D-1).

Pure functions on pyarrow arrays and tables; every `time` is Unix milliseconds (UTC), an `int64`
or a timestamp column. Higher-timeframe bars follow `BarBuilder`: periods run from server 00:00 in
steps of the timeframe, and a bar opens at the period's start in UTC (`bars.period_start`). One
difference: a period repeated by a DST fall-back is one bar here, where `BarBuilder` starts a
second bar with the same open time for a sub-hour timeframe; the chart needs strictly rising
times.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from functools import lru_cache

import pyarrow as pa
import pyarrow.compute as pc

from backtester.domain.market.broker import ServerTimeRule, to_ms
from backtester.domain.market.timeframe import Timeframe

CHART_TIMEFRAMES = (
    Timeframe.M5,
    Timeframe.M15,
    Timeframe.M30,
    Timeframe.H1,
    Timeframe.H4,
    Timeframe.D1,
)
MAX_BARS = 20_000
_HOUR_MS = 3_600_000
_EPOCH = datetime(1970, 1, 1)


def _seconds(tf: Timeframe) -> int:
    return int(tf.bar.total_seconds())


def chart_timeframe(lowest: Timeframe, span_s: int) -> Timeframe | None:
    """The timeframe a chart of `span_s` seconds uses: the run's `lowest` if the span holds at most
    `MAX_BARS` of its bars, else the lowest of `CHART_TIMEFRAMES` above it that does; None when
    even `D1` is too short (AC-9)."""
    if span_s <= MAX_BARS * _seconds(lowest):
        return lowest
    for tf in CHART_TIMEFRAMES:
        if _seconds(tf) > _seconds(lowest) and span_s <= MAX_BARS * _seconds(tf):
            return tf
    return None


def _ms(column: pa.Array | pa.ChunkedArray) -> pa.Array:
    if isinstance(column, pa.ChunkedArray):
        column = column.combine_chunks()
    return column.cast(pa.int64())


def _offsets_ms(times: pa.Array, rule: ServerTimeRule) -> pa.Array:
    """Server time minus UTC for each UTC time, from `rule.offset` once per hour that holds a
    change and once per other day (zone changes fall on whole UTC hours)."""
    low_high = pc.min_max(times).as_py()
    first = low_high["min"] // _HOUR_MS // 24
    last = low_high["max"] // _HOUR_MS // 24

    def at(hour: int) -> int:
        utc = datetime.fromtimestamp(hour * 3600, UTC)
        return rule.offset(utc) // timedelta(milliseconds=1)

    table: list[int] = []
    start = at(first * 24)
    for day in range(first, last + 1):
        end = at((day + 1) * 24)
        table += [start] * 24 if start == end else [at(day * 24 + h) for h in range(24)]
        start = end
    hours = pc.subtract(pc.divide(times, _HOUR_MS), first * 24)
    return pc.take(pa.array(table, pa.int64()), hours)


def _server_keys(times: pa.Array, tf: Timeframe, rule: ServerTimeRule) -> pa.Array:
    """The server time (as ms since the epoch, zone ignored) of the start of the period of `tf`
    holding each UTC time."""
    step = _seconds(tf) * 1000
    server = pc.add(times, _offsets_ms(times, rule))
    return pc.multiply(pc.divide(server, step), step)


@lru_cache(maxsize=1 << 16)
def _utc_open(rule: ServerTimeRule, key: int) -> int:
    return to_ms(rule.to_utc(_EPOCH + timedelta(milliseconds=key)))


def _keys_to_utc(keys: pa.Array, rule: ServerTimeRule) -> pa.Array:
    """UTC ms of each server period start, as `BarBuilder` opens its bars: `rule.to_utc`, which
    takes the first occurrence of a repeated wall time. The same keys come back for every batch
    and element, so each is worked out once."""
    return pa.array([_utc_open(rule, k) for k in keys.to_pylist()], pa.int64())


def bar_opens(times_ms: pa.Array, tf: Timeframe, rule: ServerTimeRule) -> pa.Array:
    """The UTC open (ms) of the `tf` bar holding each time of `times_ms`, as
    `bars.period_start` gives it in server time (AC-11, AC-53)."""
    times = _ms(times_ms)
    if len(times) == 0:
        return times
    keys = _server_keys(times, tf, rule)
    unique = pc.unique(keys)
    opens = _keys_to_utc(unique, rule)
    return pc.take(opens, pc.index_in(keys, value_set=unique))


def _column(table: pa.Table, name: str) -> pa.Array:
    return _ms(table.column(name)) if name == "time" else table.column(name).combine_chunks()


_AGG = [("open", "first"), ("high", "max"), ("low", "min"), ("close", "last")]


def _bars_table(grouped: pa.Table, time: pa.Array) -> pa.Table:
    table = pa.table(
        [time] + [grouped.column(f"{c}_{a}") for c, a in _AGG],
        names=["time", "open", "high", "low", "close"],
    )
    return table.sort_by("time")


def build_bars(m1: pa.Table, tf: Timeframe, rule: ServerTimeRule) -> pa.Table:
    """Bars of `tf` from lowest-timeframe rows (`time`, `open`, `high`, `low`, `close`, oldest
    first), each period's `open` first, `high` max, `low` min, `close` last, ordered by `time`
    (UTC ms). A period with no row gives no bar (AC-53)."""
    if m1.num_rows == 0:
        return pa.table(
            [pa.array([], pa.int64())] + [pa.array([], pa.float64())] * 4,
            names=["time", "open", "high", "low", "close"],
        )
    keys = _server_keys(_column(m1, "time"), tf, rule)
    work = pa.table(
        [keys] + [m1.column(c) for c in ("open", "high", "low", "close")],
        names=["key", "open", "high", "low", "close"],
    )
    grouped = work.group_by("key", use_threads=False).aggregate(_AGG)
    return _bars_table(grouped, _keys_to_utc(grouped.column("key").combine_chunks(), rule))


def merge_bars(parts: pa.Table) -> pa.Table:
    """Partial bars of the same timeframe (`build_bars` of consecutive slices, concatenated)
    as one bar per `time`: the first `open`, the last `close`, the extreme `high` and `low`."""
    grouped = parts.group_by("time", use_threads=False).aggregate(_AGG)
    return _bars_table(grouped, grouped.column("time").combine_chunks())


def _flat(column: pa.Array | pa.ChunkedArray) -> pa.Array:
    return column.combine_chunks() if isinstance(column, pa.ChunkedArray) else column


def _last_of_runs(name: pa.Array, time: pa.Array, rows: pa.Array) -> pa.Array:
    """The `rows` entries that are the last of each (`name`, `time`), in `rows` order.

    Rows of one name come in time order, so one key's rows are neighbours and a row is kept when
    the next one's key differs. Snapped times may go back once within a name: a DST fall-back
    repeats the sub-hour bar opens of one hour. Then the rows are sorted by key first."""
    count = len(rows)
    if count == 0:
        return rows
    same = pc.equal(name.slice(0, count - 1), name.slice(1))
    back = pc.less(time.slice(1), time.slice(0, count - 1))
    if pc.any(pc.and_(same, back)).as_py():
        keys = pa.table({"name": name, "time": time, "row": rows})
        order = pc.sort_indices(keys, sort_keys=[(c, "ascending") for c in keys.column_names])
        name, time, rows = (pc.take(a, order) for a in (name, time, rows))
        kept = _last_of_runs(name, time, rows)
        return pc.take(kept, pc.sort_indices(kept))
    differs = pc.or_(pc.invert(same), pc.not_equal(time.slice(0, count - 1), time.slice(1)))
    return rows.filter(pa.concat_arrays([differs, pa.array([True])]))


def last_per_bar(values: pa.Table) -> pa.Table:
    """The last row of each (`name`, `view`, `time`) the table has, in the order the rows came.
    The rows of one `name` and `view` come in time order (`elements.parquet` is sorted by name,
    time and view), so one bar's rows are neighbours once the views are told apart; comparing
    neighbours is much cheaper than grouping (AC-11)."""
    count = values.num_rows
    if count == 0:
        return values
    position = _flat(pc.subtract(pc.cumulative_sum(pa.repeat(1, count)), 1))
    name, time = _flat(values.column("name")), _flat(values.column("time"))
    if "view" not in values.column_names:
        kept = _last_of_runs(name, time, position)
    else:
        view = _flat(values.column("view"))
        parts = []
        for v in pc.unique(view).to_pylist():
            mask = pc.equal(view, v) if v is not None else pc.is_null(view)
            parts.append(_last_of_runs(name.filter(mask), time.filter(mask), position.filter(mask)))
        kept = pa.concat_arrays(parts)
        kept = pc.take(kept, pc.sort_indices(kept))
    return values.take(kept)


def snap(values: pa.Table, tf: Timeframe, rule: ServerTimeRule, keep_last: bool) -> pa.Table:
    """`values` with `time` moved to the open of the `tf` bar holding it; with `keep_last` only
    the last row per `name`, `view` and bar (lines, levels, zones), else every row (markers)
    (AC-11, 6.8)."""
    index = values.column_names.index("time")
    snapped = values.set_column(index, "time", bar_opens(_column(values, "time"), tf, rule))
    return last_per_bar(snapped) if keep_last else snapped
