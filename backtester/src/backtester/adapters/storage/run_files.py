"""Run folders: `<root>/<run_id>/` with `record.json`, `metrics.json`, `trades.parquet` (AC-34),
`bars.parquet` and `elements.parquet` (B1-minimal-chart AC-1, AC-4), `quality.json`
(B1-market-data AC-25, AC-30, plan 1.9), and `orders.parquet` and `signals.parquet`
(B1-execution AC-34, AC-38). `equity.parquet` holds the balance after each trade (B1-run-store
AC-9); runs stored before have none. `log.parquet` holds the run's log rows sorted by time
(B2-run-panels AC-9); runs stored before have none.

`bars.parquet` holds every bar the strategy received, with a `timeframe` column, sorted by
timeframe from lowest, then time (B1-strategy-sdk AC-25, D-12). `elements.parquet` holds one
`used` row per recorded value and one `final` row per revised value that differs, sorted by name,
step time and view (AC-38, plan 1.9). Runs stored before have no `timeframe` column in
`bars.parquet` and only `name`, `time` and `value` in `elements.parquet`. Runs stored before
B1-execution have no `orders.parquet` or `signals.parquet`, and only the `B1-walking-skeleton`
AC-36 columns in `trades.parquet` (B1-execution AC-41, plan 1.11). An empty table keeps its
columns (B1-execution 6.13).

A run is written into `<root>/.partial/<run_id>/` and renamed into place, so a folder under
`<root>` is always whole. On any error, Ctrl-C or SIGTERM the staging folder is removed
(plan 1.4); nothing reads `.partial/`.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from backtester.adapters.storage.ulid import is_run_id
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.market.broker import (
    Bar,
    BrokerProfile,
    ServerTimeRule,
    from_ms,
    to_ms,
)
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import EquityPoint, trade_r
from backtester.domain.runs.chart import (
    build_bars,
    chart_timeframe,
    last_per_bar,
    merge_bars,
    snap,
)
from backtester.domain.runs.drift import ENTRY_TYPES, DriftSide
from backtester.domain.runs.log import LEVELS, LogRow, is_lost, terminal_off_since
from backtester.domain.runs.summary import run_status
from backtester.domain.strategy.elements import ElementRow
from backtester.domain.strategy.signals import Signal

if TYPE_CHECKING:
    from backtester.app.live import StoredLive

STAGING = ".partial"
# Rows per Parquet row group of the bars and elements: a chart range reads whole row groups, so a
# small one keeps `api` within its memory budget (B2-run-viewer AC-15, plan 1.2).
ROW_GROUP_ROWS = 50_000
TIME = pa.timestamp("ms", tz="UTC")
# The columns of B1-walking-skeleton AC-36, which every run's `trades.parquet` holds.
TRADES_READ_SCHEMA = pa.schema(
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
TRADES_SCHEMA = pa.schema(
    list(TRADES_READ_SCHEMA)
    + [
        ("initial_sl", pa.float64()),
        ("initial_tp", pa.float64()),
        ("ambiguous", pa.bool_()),
        ("commission", pa.float64()),
        ("swap", pa.float64()),
        ("position_id", pa.int64()),
        ("tag", pa.string()),
    ]
)
ORDERS_SCHEMA = pa.schema(
    [
        ("order_id", pa.int64()),
        ("time", TIME),
        ("event", pa.string()),
        ("type", pa.string()),
        ("side", pa.string()),
        ("volume", pa.float64()),
        ("price", pa.float64()),
        ("sl", pa.float64()),
        ("tp", pa.float64()),
        ("expires", TIME),
        ("oco", pa.string()),
        ("fill_price", pa.float64()),
        ("reason", pa.string()),
        ("position_id", pa.int64()),
        ("tag", pa.string()),
    ]
)
# The columns a drift comparison reads (B3-drift-check plan 1.2).
DRIFT_TRADE_COLUMNS = (
    "direction", "entry_time", "entry_price", "exit_time", "exit_price", "volume", "usd",
    "exit_reason", "commission", "swap",
)  # fmt: skip
DRIFT_ORDER_COLUMNS = [
    "order_id", "time", "event", "type", "side", "volume", "price", "fill_price", "position_id",
]  # fmt: skip
SIGNALS_SCHEMA = pa.schema(
    [("time", TIME), ("name", pa.string()), ("price", pa.float64()), ("text", pa.string())]
)
LOG_SCHEMA = pa.schema(
    [
        ("time", TIME),
        ("level", pa.string()),
        ("source", pa.string()),
        ("message", pa.string()),
        ("trade", pa.int64()),
        ("order_id", pa.int64()),
        ("signal", pa.int64()),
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


class BadChartRange(ValueError):
    """The chart range is empty or too long for one chart (B2-run-viewer AC-13); the message is
    the answer's text."""


class NoBrokerProfile(LookupError):
    """A higher chart timeframe needs the run's broker profile, which is not loaded."""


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
            pa.array([t.initial_sl for t in trades], pa.float64()),
            pa.array([t.initial_tp for t in trades], pa.float64()),
            pa.array([t.ambiguous for t in trades], pa.bool_()),
            pa.array([t.commission for t in trades], pa.float64()),
            pa.array([t.swap for t in trades], pa.float64()),
            pa.array([t.position_id for t in trades], pa.int64()),
            pa.array([t.tag for t in trades], pa.string()),
        ],
        schema=TRADES_SCHEMA,
    )


def equity_table(equity: Sequence[EquityPoint]) -> pa.Table:
    """`time` (UTC ms), `balance` and `drawdown_usd`, in the order given (B1-run-store AC-9)."""
    return pa.table(
        [
            pa.array([to_ms(p.time_utc) for p in equity], TIME),
            pa.array([p.balance for p in equity], pa.float64()),
            pa.array([p.drawdown_usd for p in equity], pa.float64()),
        ],
        names=["time", "balance", "drawdown_usd"],
    )


def _ms(t: datetime | None) -> int | None:
    return None if t is None else to_ms(t)


def orders_table(orders: list[OrderEvent]) -> pa.Table:
    """Rows by event time, then in the order given, the order they happened (B1-execution
    AC-34)."""
    rows = sorted(orders, key=lambda e: e.time)
    return pa.table(
        [
            pa.array([e.order_id for e in rows], pa.int64()),
            pa.array([to_ms(e.time) for e in rows], TIME),
            pa.array([e.event for e in rows], pa.string()),
            pa.array([e.type for e in rows], pa.string()),
            pa.array([e.side for e in rows], pa.string()),
            pa.array([e.volume for e in rows], pa.float64()),
            pa.array([e.price for e in rows], pa.float64()),
            pa.array([e.sl for e in rows], pa.float64()),
            pa.array([e.tp for e in rows], pa.float64()),
            pa.array([_ms(e.expires) for e in rows], TIME),
            pa.array([e.oco for e in rows], pa.string()),
            pa.array([e.fill_price for e in rows], pa.float64()),
            pa.array([e.reason for e in rows], pa.string()),
            pa.array([e.position_id for e in rows], pa.int64()),
            pa.array([e.tag for e in rows], pa.string()),
        ],
        schema=ORDERS_SCHEMA,
    )


def signals_table(signals: list[Signal]) -> pa.Table:
    """Rows by step time, then in the order recorded (B1-execution AC-38)."""
    rows = sorted(signals, key=lambda s: s.time)
    return pa.table(
        [
            pa.array([to_ms(s.time) for s in rows], TIME),
            pa.array([s.name for s in rows], pa.string()),
            pa.array([s.price for s in rows], pa.float64()),
            pa.array([s.text for s in rows], pa.string()),
        ],
        schema=SIGNALS_SCHEMA,
    )


def log_table(rows: Sequence[LogRow]) -> pa.Table:
    """The rows in the order given, which `run_log` sorts (B2-run-panels AC-9)."""
    return pa.table(
        [
            pa.array([to_ms(r.time_utc) for r in rows], TIME),
            pa.array([r.level for r in rows], pa.string()),
            pa.array([r.source for r in rows], pa.string()),
            pa.array([r.message for r in rows], pa.string()),
            pa.array([r.trade for r in rows], pa.int64()),
            pa.array([r.order_id for r in rows], pa.int64()),
            pa.array([r.signal for r in rows], pa.int64()),
        ],
        schema=LOG_SCHEMA,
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
        orders: list[OrderEvent],
        signals: list[Signal],
        equity: Sequence[EquityPoint] = (),
        log: Sequence[LogRow] = (),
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
            pq.write_table(
                bars_table(bars), staging / "bars.parquet", row_group_size=ROW_GROUP_ROWS
            )
            pq.write_table(
                elements_table(elements),
                staging / "elements.parquet",
                row_group_size=ROW_GROUP_ROWS,
            )
            pq.write_table(orders_table(orders), staging / "orders.parquet")
            pq.write_table(signals_table(signals), staging / "signals.parquet")
            pq.write_table(equity_table(equity), staging / "equity.parquet")
            pq.write_table(log_table(log), staging / "log.parquet", row_group_size=ROW_GROUP_ROWS)
            if final.exists():
                raise RunExists(f"run folder {final} already exists")
            os.rename(staging, final)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return str(final)


class RunSealed(Exception):
    """The run folder is sealed: its run has ended, and nothing is written into it any more."""


class LiveRunFiles:
    """The folder of a live or signal run, which grows while the run runs (B3-live-runner D-1,
    AC-43). It is made in `<root>` at once and each file is replaced whole through a temp file
    and `os.replace`, so a reader sees an old file or a new one, never half of one. No
    `quality.json`: a live run has none. After `seal` any write raises `RunSealed`."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._sealed: set[str] = set()

    def _put(self, folder: Path, name: str, write: Callable[[Path], None]) -> None:
        temp = folder / f".{name}.tmp"
        try:
            write(temp)
            os.replace(temp, folder / name)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise

    def _json(self, folder: Path, name: str, obj: object) -> None:
        self._put(folder, name, lambda p: p.write_text(json_text(obj), encoding="utf-8"))

    def _table(self, folder: Path, name: str, table: pa.Table) -> None:
        self._put(
            folder,
            name,
            lambda p: pq.write_table(table, p, row_group_size=ROW_GROUP_ROWS),
        )

    def _folder(self, run_id: str) -> Path:
        if run_id in self._sealed:
            raise RunSealed(f"run {run_id} is sealed")
        folder = self.root / run_id
        if not folder.is_dir():
            raise FileNotFoundError(f"no run folder {folder}")
        return folder

    def create(self, run_id: str, record: dict) -> str:
        """The folder with `record.json` and empty files, so every endpoint reads it from the
        start; raises `RunExists` when the folder is there. It is written in the staging folder
        and renamed into place, so a process killed meanwhile leaves no run folder, and the
        staging folder it left is replaced at the next `create`."""
        folder = self.root / run_id
        if folder.exists():
            raise RunExists(f"run folder {folder} already exists")
        staging = self.root / STAGING / run_id
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        try:
            self._json(staging, "record.json", record)
            self._json(staging, "metrics.json", {})
            for name, table in (
                ("trades.parquet", trades_table([])),
                ("bars.parquet", bars_table({})),
                ("elements.parquet", elements_table([])),
                ("orders.parquet", orders_table([])),
                ("signals.parquet", signals_table([])),
                ("equity.parquet", equity_table([])),
                ("log.parquet", log_table([])),
            ):
                self._table(staging, name, table)
            if folder.exists():
                raise RunExists(f"run folder {folder} already exists")
            os.rename(staging, folder)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return str(folder)

    def update(
        self,
        run_id: str,
        *,
        record: dict,
        metrics: dict,
        trades: list[Trade],
        bars: Mapping[Timeframe, Sequence[Bar]],
        elements: list[ElementRow],
        orders: list[OrderEvent],
        signals: list[Signal],
        equity: Sequence[EquityPoint],
        log: Sequence[LogRow],
    ) -> None:
        """Replace every file with what the run has now. The data files come first and
        `record.json` last, so a record never describes more than the files hold."""
        folder = self._folder(run_id)
        self._json(folder, "metrics.json", metrics)
        self._table(folder, "trades.parquet", trades_table(trades))
        self._table(folder, "bars.parquet", bars_table(bars))
        self._table(folder, "elements.parquet", elements_table(elements))
        self._table(folder, "orders.parquet", orders_table(orders))
        self._table(folder, "signals.parquet", signals_table(signals))
        self._table(folder, "equity.parquet", equity_table(equity))
        self._table(folder, "log.parquet", log_table(log))
        self._json(folder, "record.json", record)

    def record(self, run_id: str) -> dict:
        """The run's `record.json` as it is now; a rename changes it (B3-live-events 6.8)."""
        return json.loads((self._folder(run_id) / "record.json").read_text(encoding="utf-8"))

    def load(self, run_id: str) -> StoredLive:
        """Read the record and the data files back into the objects `update` took, for a resume
        (D-5). Rows come in the order the files keep them."""
        from backtester.app.live import StoredLive  # lazy: the API imports this module too

        folder = self.root / run_id
        record = json.loads((folder / "record.json").read_text(encoding="utf-8"))

        def rows(name: str) -> list[dict]:
            return pq.read_table(folder / name).to_pylist()

        bars: dict[Timeframe, list[Bar]] = {}
        for r in rows("bars.parquet"):
            bars.setdefault(Timeframe(r["timeframe"]), []).append(
                Bar(
                    r["time"], r["open"], r["high"], r["low"], r["close"],
                    r["tick_volume"], r["spread"],
                )
            )  # fmt: skip
        return StoredLive(
            record=record,
            trades=[
                Trade(
                    1 if r["direction"] == "long" else -1,
                    r["entry_time"],
                    r["entry_price"],
                    r["exit_time"],
                    r["exit_price"],
                    r["volume"],
                    r["points"],
                    r["usd"],
                    r["exit_reason"],
                    r["initial_sl"],
                    r["initial_tp"],
                    r["ambiguous"],
                    r["commission"],
                    r["swap"],
                    r.get("position_id"),
                    r.get("tag"),
                )
                for r in rows("trades.parquet")
            ],  # fmt: skip
            bars=bars,
            elements=[ElementRow(**r) for r in rows("elements.parquet")],
            orders=[
                OrderEvent(**{k: v for k, v in r.items() if k in ORDERS_SCHEMA.names})
                for r in rows("orders.parquet")
            ],
            signals=[Signal(**r) for r in rows("signals.parquet")],
            metrics=json.loads((folder / "metrics.json").read_text(encoding="utf-8")),
            log=[
                LogRow(
                    r["time"],
                    r["level"],
                    r["source"],
                    r["message"],
                    r["trade"],
                    r["order_id"],
                    r["signal"],
                )
                for r in (rows("log.parquet") if (folder / "log.parquet").is_file() else [])
            ],  # fmt: skip
        )

    def write_log(self, run_id: str, log: Sequence[LogRow]) -> None:
        """Replace `log.parquet` alone, through a temp file."""
        self._table(self._folder(run_id), "log.parquet", log_table(log))

    def seal(self, run_id: str, record: dict, log: Sequence[LogRow] | None = None) -> None:
        """Write the final `record.json`, and `log.parquet` from `log` when given; the folder
        takes no write after it."""
        folder = self._folder(run_id)
        if log is not None:
            self._table(folder, "log.parquet", log_table(log))
        self._json(folder, "record.json", record)
        self._sealed.add(run_id)


class RunReader:
    """Reads stored run folders for the API (B1-minimal-chart AC-12–AC-16). Takes only IDs that
    passed `is_run_id`, so no other path is built from a request."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _folder(self, run_id: str) -> Path:
        return self.root / run_id

    def ids(self) -> list[str]:
        """The names of the run folders, which pass `is_run_id`; never `.partial` (AC-34)."""
        if not self.root.is_dir():
            return []
        return sorted(p.name for p in self.root.iterdir() if is_run_id(p.name) and p.is_dir())

    def exists(self, run_id: str) -> bool:
        return self._folder(run_id).is_dir()

    def record(self, run_id: str) -> dict:
        return json.loads((self._folder(run_id) / "record.json").read_text(encoding="utf-8"))

    def metrics(self, run_id: str) -> dict:
        return json.loads((self._folder(run_id) / "metrics.json").read_text(encoding="utf-8"))

    def quality(self, run_id: str) -> dict | None:
        """`quality.json` as stored; None for a run stored before B1-market-data."""
        path = self._folder(run_id) / "quality.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def trades(
        self, run_id: str, offset: int = 0, limit: int | None = None, desc: bool = False
    ) -> tuple[list[dict], int]:
        """The rows of `trades.parquet` from `offset` on, at most `limit` of them, in file order,
        and the file's row count (B2-run-panels AC-3, AC-4). Each row has the columns of
        B1-walking-skeleton AC-36, `initial_sl`, `initial_tp` and `ambiguous`, which are None,
        None and False for a run stored before B1-execution (B2-run-viewer AC-5); its 1-based
        `number`; and `r`, its R rounded to 2 decimals as `avg_r` counts it, or None. Times are
        aware UTC datetimes. With `desc` the rows come in reverse file order, `offset` counted
        from the last row, each keeping its `number` (B6-table-navigation AC-3, D-1)."""
        path = self._folder(run_id) / "trades.parquet"
        names = pq.ParquetFile(path).schema_arrow.names
        optional = ("initial_sl", "initial_tp", "ambiguous", "position_id", "tag")
        extra = [TRADES_SCHEMA.field(n) for n in optional if n in names]
        schema = pa.schema(list(TRADES_READ_SCHEMA) + extra)
        table, total = _page(path, schema.names, None, offset, limit, desc)
        table = table.cast(schema)
        rows = []
        if table.num_rows:  # a run refused before its digits resolved has none (live-start AC-6)
            point = 10.0 ** -self.record(run_id)["instrument"]["digits"]
        numbers = _numbers(total, offset, table.num_rows, desc)
        for number, row in zip(numbers, table.to_pylist(), strict=True):
            for key in ("entry_time", "exit_time"):
                row[key] = _utc(row[key])
            row.setdefault("initial_sl", None)
            row.setdefault("initial_tp", None)
            row["ambiguous"] = bool(row.get("ambiguous"))
            row.setdefault("position_id", None)
            row.setdefault("tag", None)
            r = trade_r(row["points"], row["entry_price"], row["initial_sl"], point)
            row["r"] = None if r is None else round(r, 2) + 0.0
            row["number"] = number
            rows.append(row)
        return rows, total

    def breakdown_trades(self, run_id: str) -> list[tuple[datetime, str, float]]:
        """`(entry_time, direction, usd)` of every trade, read from only those columns of
        `trades.parquet` (B5-trade-breakdown AC-2, plan 2.2); entry times are aware UTC."""
        path = self._folder(run_id) / "trades.parquet"
        rows: list[tuple[datetime, str, float]] = []
        if not path.is_file():
            return rows
        for batch in _scan(path, ["entry_time", "direction", "usd"], None):
            columns = (batch.column(i).to_pylist() for i in range(3))
            rows.extend(zip(*columns, strict=True))
        return rows

    def has_chart(self, run_id: str) -> bool:
        return (self._folder(run_id) / "bars.parquet").is_file()

    def chart_json(
        self, run_id: str, from_s: int | None, to_s: int | None, profile: BrokerProfile | None
    ) -> bytes:
        """`{"timeframe", "from", "to", "bars": {...}, "elements": [...]}` as JSON for the bars
        whose open time is in `[from_s, to_s)` (B2-run-viewer AC-9–AC-14, D-1): columns, times in
        Unix seconds, elements in declaration order. The range defaults to the run's first bar
        and the end of its period (AC-12). A timeframe above the run's lowest is built from its
        stored bars through the run's broker `profile` (AC-53). The files are read in batches and
        the JSON encoded one column at a time, so no range holds more than one batch and the
        answer in memory (plan 1.2).

        Each `line`, `level` and `zone` element also gets its `before` and `after` values
        (AC-95, D-8), searched in windows widening from the range's edges (plan 1.2).

        A run stored before B1-strategy-sdk answers its elements as `line` elements with `used`
        values only (AC-14)."""
        record = self.record(run_id)
        lowest = Timeframe(record["timeframe"])
        first_s = _unix(record["bars"].get("first_utc") or record["period"]["start_utc"])
        end_s = _unix(record["period"]["end_utc"])
        if from_s is None and to_s is None and record["bars"].get("count") == 0:
            # A run with no bar yet: its start and end are one time (live-start AC-10).
            end_s = max(end_s, first_s + int(lowest.bar.total_seconds()))
        if from_s is None:
            from_s = first_s
        if to_s is None:
            to_s = end_s
        if from_s >= to_s:
            raise BadChartRange(f"bad range: {from_s}\u2013{to_s}")
        tf = chart_timeframe(lowest, to_s - from_s)
        if tf is None:
            raise BadChartRange(f"range too long for one chart: {from_s}\u2013{to_s}")
        rule = None
        if tf is not lowest:
            if profile is None:
                wanted = (record.get("broker_profile") or {}).get("id")
                raise NoBrokerProfile(f"no broker profile {wanted}")
            rule = profile.server_time
        lo, hi = from_s * 1000, to_s * 1000
        ahead = 0 if tf is lowest else 2 * int(tf.bar.total_seconds()) * 1000
        folder = self._folder(run_id)
        bars = _bars(folder / "bars.parquet", lowest, tf, rule, lo, hi, hi + ahead)
        head = f'{{"timeframe":"{tf}","from":{from_s},"to":{to_s},"bars":'
        parts = [head, _columns_json(None, bars, ("time",)).decode(), ',"elements":[']
        del bars
        bounds = (first_s * 1000, end_s * 1000)
        parts += _elements_json(folder, record, lowest, tf, rule, lo, hi, hi + ahead, bounds)
        parts.append("]}")
        return "".join(parts).encode()

    def orders_json(
        self,
        run_id: str,
        types: list[str] | None = None,
        offset: int = 0,
        limit: int | None = None,
        desc: bool = False,
    ) -> bytes:
        """`{"orders": {<column>: [...]}, "total": <n>}`: one list per column of `orders.parquet`
        in file order, `time` and `expires` in Unix seconds, only the rows whose `type` is in
        `types` when given (B2-run-viewer AC-7, D-5), from `offset` on, at most `limit` of them;
        `total` counts the rows before paging (B2-run-panels AC-4). A run without the file gets
        empty lists. Encoded one column at a time (plan 1.2). With `desc` the rows come in
        reverse file order, `offset` counted from the last (B6-table-navigation AC-3, AC-5)."""
        path = self._folder(run_id) / "orders.parquet"
        if path.is_file():
            where = pc.field("type").isin(types) if types else None
            names = pq.read_schema(path).names
            have = [n for n in ORDERS_SCHEMA.names if n in names]
            table, total = _page(path, have, where, offset, limit, desc)
            for field in ORDERS_SCHEMA:  # a run stored before B1-independent-positions
                if field.name not in names:
                    table = table.append_column(field, pa.nulls(table.num_rows, field.type))
            table = table.select(ORDERS_SCHEMA.names)
        else:
            table, total = ORDERS_SCHEMA.empty_table(), 0
        body = _columns_json("orders", table, ("time", "expires"))
        return body[:-1] + b',"total":' + str(total).encode() + b"}"

    def refused_orders(self, run_id: str) -> list[dict]:
        """`[{"reason", "count"}]`: the `rejected` rows of `orders.parquet` counted per reason, a
        null reason as `unknown`, by count from high to low and then by reason (B6-crowded-markers
        AC-10, AC-11). Empty without the file. Reads only `event` and `reason` in 32 k-row
        batches and keeps only the counts (spec 7.1)."""
        path = self._folder(run_id) / "orders.parquet"
        if not path.is_file():
            return []
        counts: dict[str, int] = {}
        where = pc.field("event") == "rejected"
        for batch in _scan(path, ["event", "reason"], where, _REFUSED_BATCH_ROWS):
            reasons = pc.fill_null(batch.column("reason"), "unknown")
            for item in pc.value_counts(reasons).to_pylist():
                counts[item["values"]] = counts.get(item["values"], 0) + item["counts"]
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        return [{"reason": reason, "count": count} for reason, count in ranked]

    def signals_json(self, run_id: str, offset: int, limit: int, desc: bool = False) -> bytes:
        """`{"signals": [...], "total": <n>}`: the rows of `signals.parquet` in file order from
        `offset` on, at most `limit` of them, each with its 1-based `number`; `total` counts the
        file's rows. A run without the file gets an empty list and 0 (B2-run-panels AC-5). With
        `desc` the rows come in reverse file order, `offset` counted from the last, each keeping
        its `number` (B6-table-navigation AC-3, D-1)."""
        path = self._folder(run_id) / "signals.parquet"
        if not path.is_file():
            return b'{"signals":[],"total":0}'
        table, total = _page(path, SIGNALS_SCHEMA.names, None, offset, limit, desc)
        numbers = _numbers(total, offset, table.num_rows, desc)
        rows = [
            {"number": number, **row, "time": _iso(row["time"])}
            for number, row in zip(numbers, table.to_pylist(), strict=True)
        ]
        return _dumps({"signals": rows, "total": total})

    def log_counts(self, run_id: str) -> dict[str, int]:
        """The log rows per level, every level of `LEVELS` present; scans only the `level`
        column, and answers zeros for a run stored without `log.parquet` (B4-api AC-11)."""
        counts = dict.fromkeys(LEVELS, 0)
        path = self._folder(run_id) / "log.parquet"
        if not path.is_file():
            return counts
        for batch in _scan(path, ["level"], None):
            for item in pc.value_counts(batch.column("level")).to_pylist():
                counts[item["values"]] = counts.get(item["values"], 0) + item["counts"]
        return counts

    def since_counts(self, run_id: str, since: datetime) -> dict:
        """`{"trades", "net_usd", "signals", "orders_rejected", "outages"}` after `since`
        (B3-live-launcher AC-36, AC-38, D-3): the trades whose exit time, the signals and
        `rejected` order events whose time, and the lost log rows whose time is after it, and the
        trades' `usd` summed to cents. Each scan reads only its columns; a missing file counts 0."""
        folder = self._folder(run_id)
        cut = pa.scalar(to_ms(since), TIME)
        counts = {"trades": 0, "net_usd": 0.0, "signals": 0, "orders_rejected": 0, "outages": 0}
        path = folder / "trades.parquet"
        if path.is_file():
            for batch in _scan(path, ["usd"], pc.field("exit_time") > cut):
                counts["trades"] += batch.num_rows
                counts["net_usd"] += pc.sum(batch.column("usd")).as_py() or 0.0
        path = folder / "signals.parquet"
        if path.is_file():
            for batch in _scan(path, ["time"], pc.field("time") > cut):
                counts["signals"] += batch.num_rows
        path = folder / "orders.parquet"
        if path.is_file():
            where = (pc.field("time") > cut) & (pc.field("event") == "rejected")
            for batch in _scan(path, ["time"], where):
                counts["orders_rejected"] += batch.num_rows
        path = folder / "log.parquet"
        if path.is_file():
            where = (pc.field("time") > cut) & (pc.field("source") == "run")
            for batch in _scan(path, LOG_SCHEMA.names, where):
                for r in batch.to_pylist():
                    row = LogRow(r["time"], r["level"], r["source"], r["message"], None, None, None)
                    counts["outages"] += is_lost(row)
        counts["net_usd"] = round(counts["net_usd"], 2) + 0.0
        return counts

    def drift_side(self, run_id: str) -> DriftSide:
        """The run's side of a drift comparison (B3-drift-check AC-23–AC-28, plan 1.2): its
        trades, and only the order events the comparison reads, those of entry orders and every
        fill, with only the columns it reads; a missing file or column reads empty."""
        folder = self._folder(run_id)
        trades: list[dict] = []
        path = folder / "trades.parquet"
        if path.is_file():
            names = set(pq.read_schema(path).names)
            columns = [c for c in DRIFT_TRADE_COLUMNS if c in names]
            for batch in _scan(path, columns, None):
                trades.extend(batch.to_pylist())
        orders: list[dict] = []
        path = folder / "orders.parquet"
        if path.is_file():
            where = pc.field("type").isin(list(ENTRY_TYPES)) | (pc.field("event") == "filled")
            names = set(pq.read_schema(path).names)
            columns = [c for c in DRIFT_ORDER_COLUMNS if c in names]
            for batch in _scan(path, columns, where):
                orders.extend(batch.to_pylist())
        return DriftSide(trades, orders)

    def live_state(self, run_id: str) -> dict:
        """`{"position": dict | None, "open_positions": dict | None, "terminal_off_since": str |
        None}` of a `running` run, from its record and the `run` rows of its log; all None for
        any other run (B3-live-view AC-17, AC-28). `open_positions` is a hedging run's, None for
        a netting run and a run stored before it (B1-independent-positions AC-53, D-10)."""
        return self._live_state(run_id, self.record(run_id))

    def _live_state(self, run_id: str, record: dict) -> dict:
        off = None
        if record.get("status") != "running":
            return {"position": None, "open_positions": None, "terminal_off_since": None}
        path = self._folder(run_id) / "log.parquet"
        if path.is_file():
            names = LOG_SCHEMA.names
            rows = []
            for batch in _scan(path, names, pc.field("source") == "run"):
                for r in batch.to_pylist():
                    rows.append(
                        LogRow(r["time"], r["level"], r["source"], r["message"], None, None, None)
                    )
            since = terminal_off_since(rows)
            off = _iso(since) if since is not None else None
        live = record.get("live") or {}
        return {
            "position": live.get("position"),
            "open_positions": live.get("open_positions"),
            "terminal_off_since": off,
        }

    def stream_stamp(self, run_id: str) -> tuple:
        """What changes when `record.json` or `log.parquet` is rewritten: each file's inode, size
        and modification time, None for a missing log; raises `FileNotFoundError` once the run
        is gone (B3-live-view D-1)."""
        stamp = []
        for name in ("record.json", "log.parquet"):
            try:
                s = (self._folder(run_id) / name).stat()
            except FileNotFoundError:
                if name == "record.json":
                    raise
                stamp.append(None)
                continue
            stamp.append((s.st_ino, s.st_size, s.st_mtime_ns))
        return tuple(stamp)

    def stream_state(self, run_id: str) -> dict:
        """One message of the run's update stream (B3-live-view D-1): its status and error, the
        fields of `live_state`, the record's `period.end_utc`, and its rows per table, read from
        the Parquet footers, and per log level. Reads one record, so status and position agree."""
        record = self.record(run_id)
        folder = self._folder(run_id)
        tables = ("trades", "orders", "signals")
        counts: dict = {n: _row_count(folder / f"{n}.parquet") for n in tables}
        return {
            "status": run_status(record),
            "error": (record.get("live") or {}).get("error"),
            **self._live_state(run_id, record),
            "end_utc": record["period"]["end_utc"],
            "counts": counts | {"log": self.log_counts(run_id)},
        }

    def log_json(
        self, run_id: str, level: str, offset: int, limit: int, desc: bool = False
    ) -> bytes:
        """`{"recorded", "counts", "log", "total"}` (B2-run-panels AC-6): the rows of `log.parquet`
        at `level` or above in file order, or newest first with `desc` (B3-live-view AC-4), from
        `offset` on, at most `limit` of them; `total`
        counts the rows at that level or above, `counts` every row per level. A run stored
        without the file answers `recorded` false, an empty list and zero counts."""
        path = self._folder(run_id) / "log.parquet"
        counts = self.log_counts(run_id)
        if not path.is_file():
            return _dumps({"recorded": False, "counts": counts, "log": [], "total": 0})
        shown = list(LEVELS[LEVELS.index(level) :])
        where = None if level == LEVELS[0] else pc.field("level").isin(shown)
        table, total = _page(path, LOG_SCHEMA.names, where, offset, limit, desc)
        rows = [row | {"time": _iso(row["time"])} for row in table.to_pylist()]
        return _dumps({"recorded": True, "counts": counts, "log": rows, "total": total})

    def equity_json(self, run_id: str) -> bytes:
        """`{"time": [...], "balance": [...], "drawdown_usd": [...]}` from `equity.parquet`, `time`
        in Unix seconds; empty lists for a run stored without the file (AC-8)."""
        path = self._folder(run_id) / "equity.parquet"
        table = pq.read_table(path) if path.is_file() else equity_table(()).slice(0, 0)
        return _columns_json(None, table, ("time",))


def _row_count(path: Path) -> int:
    """The rows of a Parquet file from its footer; 0 when there is no such file."""
    return pq.read_metadata(path).num_rows if path.is_file() else 0


def _unix(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp())


def _iso(t: datetime) -> str:
    return _utc(t).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dumps(obj: object) -> bytes:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def _numbers(total: int, offset: int, rows: int, desc: bool) -> range:
    """The 1-based places in the file of a page's `rows` rows: from `offset + 1` up, or with
    `desc` from `total - offset` down (B6-table-navigation plan 1.3)."""
    if desc:
        return range(total - offset, total - offset - rows, -1)
    return range(offset + 1, offset + 1 + rows)


def _page(
    path: Path,
    columns: list[str],
    where: pc.Expression | None,
    offset: int,
    limit: int | None,
    desc: bool = False,
) -> tuple[pa.Table, int]:
    """The rows of a Parquet file that meet `where`, from `offset` on, at most `limit` of them
    (all without it), in file order, and the number of rows that meet `where` (B2-run-panels
    AC-4). Without `where` only the row groups holding the page are read; either way the rows
    come in batches and only the page's rows are kept (plan 1.4).

    With `desc` the rows come in reverse file order and `offset` counts from the last row
    (B6-table-navigation AC-3, AC-5): the same rows in file order are read as above, then only
    the page is reversed. With `where`, a first scan reading no column counts the rows."""
    if not desc:
        return _page_asc(path, columns, where, offset, limit)
    if where is None:
        total = pq.ParquetFile(path, pre_buffer=False).metadata.num_rows
    else:
        total = sum(batch.num_rows for batch in _scan(path, [], where))
    hi = max(0, total - offset)
    lo = 0 if limit is None else max(0, hi - limit)
    if lo >= hi:
        schema = pq.ParquetFile(path, pre_buffer=False).schema_arrow
        return pa.schema([schema.field(c) for c in columns]).empty_table(), total
    table = _page_asc(path, columns, where, lo, hi - lo)[0]
    return table.take(pa.array(range(table.num_rows - 1, -1, -1))), total


def _page_asc(
    path: Path, columns: list[str], where: pc.Expression | None, offset: int, limit: int | None
) -> tuple[pa.Table, int]:
    if where is None:
        file = pq.ParquetFile(path, pre_buffer=False)
        total, skipped, start, groups = file.metadata.num_rows, 0, 0, []
        for i in range(file.metadata.num_row_groups):
            end = start + file.metadata.row_group(i).num_rows
            if end <= offset:
                skipped = end
            elif limit is None or start < offset + limit:
                groups.append(i)
            start = end
        schema = pa.schema([file.schema_arrow.field(c) for c in columns])
        batches = file.iter_batches(
            _BATCH_ROWS, row_groups=groups, columns=columns, use_threads=False
        )
        return _window(batches if groups else [], schema, offset - skipped, limit)[0], total
    reader = _scan(path, columns, where)
    return _window(reader, reader.schema, offset, limit)


def _window(
    batches: Iterable[pa.RecordBatch], schema: pa.Schema, offset: int, limit: int | None
) -> tuple[pa.Table, int]:
    """The rows of `batches` from `offset` on, at most `limit` of them, and the batches' row
    count; only the page's rows are kept."""
    total, kept = 0, []
    for batch in batches:
        start, total = total, total + batch.num_rows
        lo = max(offset - start, 0)
        hi = batch.num_rows if limit is None else min(offset + limit - start, batch.num_rows)
        if lo < hi:
            kept.append(batch.slice(lo, hi - lo))
    if not kept:
        return schema.empty_table(), total
    return pa.Table.from_batches(kept).select(schema.names), total


_BATCH_ROWS = 65_536
_REFUSED_BATCH_ROWS = 32_768


def _scan(
    path: Path, columns: list[str], where: pc.Expression | None, batch: int = _BATCH_ROWS
) -> pa.RecordBatchReader:
    """The rows of a Parquet file that meet `where`, one batch at a time."""
    fmt = ds.ParquetFileFormat(
        default_fragment_scan_options=ds.ParquetFragmentScanOptions(pre_buffer=False)
    )
    scanner = ds.dataset(path, format=fmt).scanner(
        columns=columns,
        filter=where,
        batch_size=batch,
        batch_readahead=1,
        fragment_readahead=1,
        use_threads=False,
    )
    return scanner.to_reader()


def _between(lo: int, hi: int) -> pc.Expression:
    return (pc.field("time") >= pa.scalar(lo, TIME)) & (pc.field("time") < pa.scalar(hi, TIME))


BAR_COLUMNS = ["time", "open", "high", "low", "close"]


def _bars(
    path: Path, lowest: Timeframe, tf: Timeframe, rule: ServerTimeRule | None, lo: int, hi: int,
    read_hi: int,
) -> pa.Table:  # fmt: skip
    """The `tf` bars with open time in `[lo, hi)` (ms): stored ones for the lowest timeframe,
    else built batch by batch from the lowest bars read up to `read_hi` (AC-10, AC-53)."""
    where = _between(lo, read_hi if rule else hi)
    if "timeframe" in pq.ParquetFile(path).schema_arrow.names:
        where = where & (pc.field("timeframe") == str(lowest))
    reader = _scan(path, BAR_COLUMNS, where)
    if rule is None:
        return reader.read_all().cast(
            pa.schema([("time", pa.int64())] + [(c, pa.float64()) for c in BAR_COLUMNS[1:]])
        )
    parts = [build_bars(pa.Table.from_batches([batch]), tf, rule) for batch in reader]
    if not parts:
        return build_bars(reader.schema.empty_table(), tf, rule)
    merged = merge_bars(pa.concat_tables(parts))
    inside = pc.and_(
        pc.greater_equal(merged.column("time"), lo), pc.less(merged.column("time"), hi)
    )
    return merged.filter(inside)


VALUE_COLUMNS = {
    "line": ["value"],
    "level": ["value"],
    "zone": ["low", "high"],
    "marker": ["value", "text"],
}
_ELEMENT_FIELDS = ["name", "kind", "time", "view", "value", "low", "high", "text"]


def _elements_json(
    folder: Path, record: dict, lowest: Timeframe, tf: Timeframe, rule: ServerTimeRule | None,
    lo: int, hi: int, read_hi: int, bounds: tuple[int, int],
) -> list[str]:  # fmt: skip
    """The `elements` entries of the chart answer, each as JSON text (AC-11, AC-14, AC-95).
    `bounds` are the run's first bar and the end of its period (ms), where edge searches stop."""
    path = folder / "elements.parquet"
    has_file = path.is_file()
    new = has_file and "view" in pq.ParquetFile(path).schema_arrow.names
    declared = record.get("chart_elements")
    shift = int(lowest.bar.total_seconds()) * 1000 if new else 0
    rest: list[pa.Table] = []
    marks: list[pa.Table] = []
    has_final: set[str] = set()
    if new:
        where = _between(lo + shift, read_hi + shift)
        for batch in _scan(path, _ELEMENT_FIELDS, where):
            table = pa.Table.from_batches([batch])
            time = pc.subtract(table.column("time").cast(pa.int64()), shift)
            kept, markers = _snapped(table.set_column(2, "time", time), tf, rule, True)
            rest.append(kept)
            marks.append(markers)
        for batch in _scan(path, ["name"], pc.field("view") == "final"):
            has_final.update(pc.unique(batch.column("name")).to_pylist())
    elif has_file:
        for batch in _scan(path, ["name", "time", "value"], _between(lo, read_hi)):
            table = pa.Table.from_batches([batch])
            table = table.set_column(1, "time", table.column("time").cast(pa.int64()))
            kept, _ = _snapped(table, tf, rule, False)
            rest.append(kept)
    merged = None
    if rest:
        merged = pa.concat_tables(rest)
        if rule is not None:
            # Values of one bar may come from several batches: keep the last of them.
            merged = pa.concat_tables([last_per_bar(merged), *marks])
            time = merged.column("time")
            merged = merged.filter(pc.and_(pc.greater_equal(time, lo), pc.less(time, hi)))
    if declared is None:
        # Every name of the file, not only those with a value in range, so a legend row does
        # not come and go while panning (AC-14).
        names: dict[str, None] = {}
        if has_file:
            for batch in _scan(path, ["name"], None):
                names.update(dict.fromkeys(pc.unique(batch.column("name")).to_pylist()))
        declared = [{"name": n, "kind": "line"} for n in names]
    edges = None
    if has_file:
        # The (name, view) pairs to search; a final view only where the run has final rows.
        pairs: set[tuple[str, str | None]] = set()
        for e in declared:
            if e["kind"] != "marker":
                pairs.add((e["name"], "used" if new else None))
                if e["name"] in has_final:
                    pairs.add((e["name"], "final"))
        edge = _EdgeSearch(path, new, shift, tf, rule)
        edges = (
            edge.rows(pairs, lo, hi - lo, bounds[0], after=False),
            edge.rows(pairs, hi, hi - lo, bounds[1], after=True),
        )
    out = []
    for i, element in enumerate(declared):
        columns = ["time"] + VALUE_COLUMNS[element["kind"]]
        text = (
            ("," if i else "")
            + '{"name":'
            + json.dumps(element["name"], ensure_ascii=False)
            + f',"kind":"{element["kind"]}","has_final":'
            + ("true" if element["name"] in has_final else "false")
            + _views_json(merged, element["name"], columns, new)
        )
        if element["kind"] != "marker":
            for key, table in zip(("before", "after"), edges or (None, None), strict=True):
                text += f',"{key}":{{' + _views_json(table, element["name"], columns, new)[1:] + "}"
        out.append(text + "}")
    return out


def _views_json(table: pa.Table | None, name: str, columns: list[str], new: bool) -> str:
    """`,"used":{...},"final":{...}` for the rows of element `name` in `table`."""
    mine = None if table is None else table.filter(pc.equal(table.column("name"), name))
    used = _element_columns(mine, columns, "used" if new else None)
    final = _element_columns(mine, columns, "final" if new else "none")
    return ',"used":' + used + ',"final":' + final


# Each edge search window is this many times wider than the one before (plan 1.2).
_WIDEN = 4
# The most a chart bar's rows can reach past its open: one bar and a DST shift.
_DST_MS = 3_600_000


class _EdgeSearch:
    """The values of elements at a chart range's edges (AC-95, D-8): per name and view, the last
    row whose chart time is before the range, or the last row of the first chart bar at or after
    its end. Searched in windows widening from the edge, by the range's width and then
    `_WIDEN` times more each step, up to the run's bound, reading only the names still missing
    (plan 1.2). A row's chart time is its step time minus `shift`, snapped to the chart bar
    through `rule` above the lowest timeframe (AC-11)."""

    def __init__(
        self, path: Path, new: bool, shift: int, tf: Timeframe, rule: ServerTimeRule | None
    ) -> None:
        self.path, self.new, self.shift, self.tf, self.rule = path, new, shift, tf, rule
        self.columns = _ELEMENT_FIELDS if new else ["name", "time", "value"]
        # Rows read past the edge, so the chart bar holding the edge is read whole.
        self.pad = 0 if rule is None else int(tf.bar.total_seconds()) * 1000 + _DST_MS

    def rows(
        self, pairs: set[tuple[str, str | None]], edge: int, width: int, bound: int, after: bool
    ) -> pa.Table:
        """The edge row of each (name, view) of `pairs` that has one: after `edge` (ms) when
        `after`, else before it. A view of None means the file has no `view` column."""
        found: list[pa.Table] = []
        pending = set(pairs)
        reach = max(width, 1)
        while pending:
            far = edge + reach if after else edge - reach
            last = far >= bound if after else far <= bound
            if after:
                window = (edge, None if last else far + self.pad)
            else:
                window = (None if last else far, edge + self.pad)
            table = self._window(pending, window, edge, None if last else far, after)
            if table.num_rows:
                found.append(table)
                names = table.column("name").to_pylist()
                views = table.column("view").to_pylist() if self.new else [None] * len(names)
                pending -= set(zip(names, views, strict=True))
            if last:
                break
            reach *= _WIDEN
        if not found:
            return self._empty()
        return pa.concat_tables(found)

    def _empty(self) -> pa.Table:
        table = ELEMENTS_SCHEMA.empty_table() if self.new else OLD_ELEMENTS_SCHEMA.empty_table()
        index = table.column_names.index("time")
        return table.set_column(index, "time", pa.array([], pa.int64()))

    def _window(
        self,
        pairs: set[tuple[str, str | None]],
        window: tuple[int | None, int | None],
        edge: int,
        far: int | None,
        after: bool,
    ) -> pa.Table:
        """The edge rows of `pairs` found among the rows whose time is in `window`. After the
        edge, only a chart bar opening before `far` counts, as only it is read whole."""
        where = None
        for name, view in pairs:
            match = pc.field("name") == name
            if view is not None:
                match = match & (pc.field("view") == view)
            where = match if where is None else where | match
        start, stop = window
        if start is not None:
            where = where & (pc.field("time") >= pa.scalar(start + self.shift, TIME))
        if stop is not None:
            where = where & (pc.field("time") < pa.scalar(stop + self.shift, TIME))
        parts = []
        for batch in _scan(self.path, self.columns, where):
            table = pa.Table.from_batches([batch])
            index = table.column_names.index("time")
            time = pc.subtract(table.column("time").cast(pa.int64()), self.shift)
            table = table.set_column(index, "time", time)
            if self.rule is not None:
                table = snap(table, self.tf, self.rule, False)
            time = table.column("time")
            if after:
                keep = pc.greater_equal(time, edge)
                if far is not None:
                    keep = pc.and_(keep, pc.less(time, far))
                parts.append(_per_key(last_per_bar(table.filter(keep)), "min"))
            else:
                parts.append(_per_key(table.filter(pc.less(time, edge)), "max"))
        if not parts:
            return self._empty()
        table = pa.concat_tables(parts)
        # A chart bar's rows may come in several batches: keep the last of them.
        return _per_key(last_per_bar(table), "min") if after else _per_key(table, "max")


def _per_key(table: pa.Table, how: str) -> pa.Table:
    """The first (`how` "min") or the last ("max") row of each name and view, in table order."""
    count = table.num_rows
    if count == 0:
        return table
    keys = [k for k in ("name", "view") if k in table.column_names]
    position = pc.subtract(pc.cumulative_sum(pa.repeat(1, count)), 1)
    work = pa.table([table.column(k) for k in keys] + [position], names=[*keys, "row"])
    picked = work.group_by(keys, use_threads=False).aggregate([("row", how)])
    rows = picked.column(f"row_{how}")
    return table.take(pc.take(rows, pc.sort_indices(rows)))


def _element_columns(table: pa.Table | None, columns: list[str], view: str | None) -> str:
    """The columns of one element's rows of `view` as JSON; empty lists when it has none."""
    schema = {"time": pa.int64(), "text": pa.string()}
    if table is not None and view is not None and view != "none":
        if "view" in table.column_names:
            table = table.filter(pc.equal(table.column("view"), view))
    elif view == "none":
        table = None
    empty = pa.schema([(c, schema.get(c, pa.float64())) for c in columns]).empty_table()
    if table is None:
        table = empty
    return _columns_json(None, table.select(columns), ("time",)).decode()


def _snapped(
    table: pa.Table, tf: Timeframe, rule: ServerTimeRule | None, kinds: bool
) -> tuple[pa.Table, pa.Table]:
    """The batch's rows with `time` at the chart bar, as (lines, levels and zones, markers): the
    last row per bar of the first and every row of the second on a timeframe above the lowest
    (AC-11); unchanged on the lowest. `kinds` says whether the table has a `kind` column."""
    if rule is None:
        return table, table.schema.empty_table()
    if not kinds:
        return snap(table, tf, rule, True), table.schema.empty_table()
    is_marker = pc.equal(table.column("kind"), "marker")
    if not pc.any(is_marker).as_py():
        return snap(table, tf, rule, True), table.schema.empty_table()
    return (
        snap(table.filter(pc.invert(is_marker)), tf, rule, True),
        snap(table.filter(is_marker), tf, rule, False),
    )


def _json(column: pa.ChunkedArray) -> str:
    return json.dumps(column.to_pylist(), separators=(",", ":"), allow_nan=False)


def _seconds(column: pa.ChunkedArray) -> pa.ChunkedArray:
    return pc.divide(column.cast(pa.int64()), 1000)


def _utc(t: datetime) -> datetime:
    return from_ms(to_ms(t))


def _columns_json(key: str | None, table: pa.Table, seconds: tuple[str, ...]) -> bytes:
    """The table as `{<column>: [...]}`, inside `{<key>: ...}` when `key` is given; the columns in
    `seconds` as Unix seconds. One column's text exists at a time besides the output."""
    out = bytearray(b'{"' + key.encode() + b'":' if key else b"")
    out += b"{"
    for i, name in enumerate(table.column_names):
        column = table.column(name)
        if name in seconds:
            column = _seconds(column)
        out += (("," if i else "") + json.dumps(name) + ":" + _json(column)).encode()
    out += b"}" + (b"}" if key else b"")
    return bytes(out)
