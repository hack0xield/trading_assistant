"""Run folders: `<root>/<run_id>/` with `record.json`, `metrics.json`, `trades.parquet` (AC-34),
`bars.parquet` and `elements.parquet` (B1-minimal-chart AC-1, AC-4), and `quality.json`
(B1-market-data AC-25, AC-30, plan 1.9).

`bars.parquet` holds every bar the strategy received, with a `timeframe` column, sorted by
timeframe from lowest, then time (B1-strategy-sdk AC-25, D-12). `elements.parquet` holds one
`used` row per recorded value and one `final` row per revised value that differs, sorted by name,
step time and view (AC-38, plan 1.9). Runs stored before have no `timeframe` column in
`bars.parquet` and only `name`, `time` and `value` in `elements.parquet`.

A run is written into `<root>/.partial/<run_id>/` and renamed into place, so a folder under
`<root>` is always whole. On any error, Ctrl-C or SIGTERM the staging folder is removed
(plan 1.4); nothing reads `.partial/`.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from backtester.domain.execution.simulated import Trade
from backtester.domain.market.broker import Bar, from_ms, to_ms
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.elements import ElementRow

STAGING = ".partial"
TIME = pa.timestamp("ms", tz="UTC")
TRADES_SCHEMA = pa.schema(
    [
        ("direction", pa.string()),
        ("entry_time", TIME),
        ("entry_price", pa.float64()),
        ("exit_time", TIME),
        ("exit_price", pa.float64()),
        ("volume", pa.float64()),
        ("points", pa.float64()),
        ("usd", pa.float64()),
        ("exit_reason", pa.string()),
    ]
)

BARS_SCHEMA = pa.schema(
    [
        ("timeframe", pa.string()),
        ("time", TIME),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
        ("tick_volume", pa.int64()),
        ("spread", pa.int64()),
    ]
)
ELEMENTS_SCHEMA = pa.schema(
    [
        ("name", pa.string()),
        ("kind", pa.string()),
        ("time", TIME),
        ("view", pa.string()),
        ("value", pa.float64()),
        ("low", pa.float64()),
        ("high", pa.float64()),
        ("text", pa.string()),
    ]
)
# Runs stored before B1-strategy-sdk (B1-minimal-chart AC-4).
OLD_ELEMENTS_SCHEMA = pa.schema([("name", pa.string()), ("time", TIME), ("value", pa.float64())])


class RunExists(Exception):
    """A run folder with this ID already exists; it is never written into (AC-38)."""


def json_text(obj: object) -> str:
    """The one JSON form for run files, so equal content gives equal bytes (plan 1.7)."""
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def trades_table(trades: list[Trade]) -> pa.Table:
    return pa.table(
        [
            pa.array(["long" if t.direction == 1 else "short" for t in trades], pa.string()),
            pa.array([to_ms(t.entry_time) for t in trades], TIME),
            pa.array([t.entry_price for t in trades], pa.float64()),
            pa.array([to_ms(t.exit_time) for t in trades], TIME),
            pa.array([t.exit_price for t in trades], pa.float64()),
            pa.array([t.volume for t in trades], pa.float64()),
            pa.array([t.points for t in trades], pa.float64()),
            pa.array([t.usd for t in trades], pa.float64()),
            pa.array([t.exit_reason for t in trades], pa.string()),
        ],
        schema=TRADES_SCHEMA,
    )


def bars_table(by_tf: Mapping[Timeframe, Sequence[Bar]]) -> pa.Table:
    """Rows by timeframe from lowest, then time, as each timeframe's bars come (AC-25)."""
    tfs = sorted(by_tf, key=lambda tf: tf.bar)
    names = [str(tf) for tf in tfs for _ in by_tf[tf]]
    bars = [b for tf in tfs for b in by_tf[tf]]
    return pa.table(
        [
            pa.array(names, pa.string()),
            pa.array([to_ms(b.time_utc) for b in bars], TIME),
            pa.array([b.open for b in bars], pa.float64()),
            pa.array([b.high for b in bars], pa.float64()),
            pa.array([b.low for b in bars], pa.float64()),
            pa.array([b.close for b in bars], pa.float64()),
            pa.array([b.tick_volume for b in bars], pa.int64()),
            pa.array([b.spread for b in bars], pa.int64()),
        ],
        schema=BARS_SCHEMA,
    )


def elements_table(elements: list[ElementRow]) -> pa.Table:
    """The rows sorted by name, step time and view (AC-38)."""
    rows = sorted(elements, key=lambda e: (e.name, e.time, e.view))
    return pa.table(
        [
            pa.array([e.name for e in rows], pa.string()),
            pa.array([e.kind for e in rows], pa.string()),
            pa.array([to_ms(e.time) for e in rows], TIME),
            pa.array([e.view for e in rows], pa.string()),
            pa.array([e.value for e in rows], pa.float64()),
            pa.array([e.low for e in rows], pa.float64()),
            pa.array([e.high for e in rows], pa.float64()),
            pa.array([e.text for e in rows], pa.string()),
        ],
        schema=ELEMENTS_SCHEMA,
    )


class RunFiles:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write(
        self,
        run_id: str,
        record: dict,
        metrics: dict,
        trades: list[Trade],
        bars: Mapping[Timeframe, Sequence[Bar]],
        elements: list[ElementRow],
        quality: dict,
    ) -> str:
        final = self.root / run_id
        if final.exists():
            raise RunExists(f"run folder {final} already exists")
        staging = self.root / STAGING / run_id
        staging.parent.mkdir(parents=True, exist_ok=True)
        staging.mkdir()
        try:
            (staging / "record.json").write_text(json_text(record), encoding="utf-8")
            (staging / "metrics.json").write_text(json_text(metrics), encoding="utf-8")
            (staging / "quality.json").write_text(json_text(quality), encoding="utf-8")
            pq.write_table(trades_table(trades), staging / "trades.parquet")
            pq.write_table(bars_table(bars), staging / "bars.parquet")
            pq.write_table(elements_table(elements), staging / "elements.parquet")
            if final.exists():
                raise RunExists(f"run folder {final} already exists")
            os.rename(staging, final)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return str(final)


class RunReader:
    """Reads stored run folders for the API (B1-minimal-chart AC-12–AC-16). Takes only IDs that
    passed `is_run_id`, so no other path is built from a request."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _folder(self, run_id: str) -> Path:
        return self.root / run_id

    def exists(self, run_id: str) -> bool:
        return self._folder(run_id).is_dir()

    def record(self, run_id: str) -> dict:
        return json.loads((self._folder(run_id) / "record.json").read_text(encoding="utf-8"))

    def metrics(self, run_id: str) -> dict:
        return json.loads((self._folder(run_id) / "metrics.json").read_text(encoding="utf-8"))

    def trades(self, run_id: str) -> list[dict]:
        """Rows of `trades.parquet` in file order; times are aware UTC datetimes."""
        table = pq.read_table(self._folder(run_id) / "trades.parquet", schema=TRADES_SCHEMA)
        rows = []
        for row in table.to_pylist():
            for key in ("entry_time", "exit_time"):
                row[key] = _utc(row[key])
            rows.append(row)
        return rows

    def has_chart(self, run_id: str) -> bool:
        return (self._folder(run_id) / "bars.parquet").is_file()

    def bar_count(self, run_id: str) -> int:
        """The lowest timeframe's bars, from `record.json`, which every run holds
        (B1-minimal-chart D-6; B1-strategy-sdk plan 1.10)."""
        return int(self.record(run_id)["bars"]["count"])

    def chart_json(self, run_id: str) -> bytes:
        """`{"bars": {...}, "elements": [...]}` as JSON: columns, times in Unix seconds (D-3),
        elements by name. Encoded one column at a time, so a run at the 200,000-bar cap keeps
        `api` within its memory budget (spec 7.2).

        A run stored by B1-strategy-sdk gives its lowest timeframe's bars and the `used` values of
        its `line` and `level` elements, each at its step time minus that timeframe's length
        (AC-41); an older run gives what it stored (AC-42)."""
        folder = self._folder(run_id)
        path = folder / "bars.parquet"
        columns = ["time", "open", "high", "low", "close"]
        shift = 0
        if "timeframe" in pq.ParquetFile(path).schema_arrow.names:
            lowest = Timeframe(self.record(run_id)["timeframe"])
            shift = int(lowest.bar.total_seconds())
            bars = pq.read_table(path, columns=columns, filters=[("timeframe", "=", str(lowest))])
        else:
            bars = pq.read_table(path, columns=columns)
        parts = ['{"bars":{"time":', _json(_seconds(bars.column("time")))]
        for key in ("open", "high", "low", "close"):
            parts += [f',"{key}":', _json(bars.column(key))]
        parts.append('},"elements":[')
        del bars
        path = folder / "elements.parquet"
        if path.is_file():
            if "view" in pq.ParquetFile(path).schema_arrow.names:
                used = [("view", "=", "used"), ("kind", "in", ["line", "level"])]
                table = pq.read_table(path, columns=["name", "time", "value"], filters=used)
            else:
                table = pq.read_table(path, schema=OLD_ELEMENTS_SCHEMA)
            counts = pc.value_counts(table.column("name")).to_pylist()  # first-seen order
            offset = 0
            for i, entry in enumerate(counts):
                part = table.slice(offset, entry["counts"])
                offset += entry["counts"]
                parts += [
                    "," if i else "",
                    '{"name":',
                    json.dumps(entry["values"], ensure_ascii=False),
                    ',"time":',
                    _json(pc.subtract(_seconds(part.column("time")), shift)),
                    ',"value":',
                    _json(part.column("value")),
                    "}",
                ]
        parts.append("]}")
        return "".join(parts).encode()


def _json(column: pa.ChunkedArray) -> str:
    return json.dumps(column.to_pylist(), separators=(",", ":"), allow_nan=False)


def _seconds(column: pa.ChunkedArray) -> pa.ChunkedArray:
    return pc.divide(column.cast(pa.int64()), 1000)


def _utc(t: datetime) -> datetime:
    return from_ms(to_ms(t))
