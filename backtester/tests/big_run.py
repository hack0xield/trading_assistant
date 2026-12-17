"""A run folder as big as a 5-year M1 run, written column by column (B2-run-viewer plan 1.2).

Tests of the chart, table and equity endpoints use it under pytest's basetemp. It writes the
files `RunFiles` writes, with the bars, elements, orders, trades, signals and log rows a test asks
for and nothing else.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from backtester.adapters.storage.run_files import (
    BARS_SCHEMA,
    ELEMENTS_SCHEMA,
    LOG_SCHEMA,
    ORDERS_SCHEMA,
    ROW_GROUP_ROWS,
    SIGNALS_SCHEMA,
    TIME,
    TRADES_SCHEMA,
    equity_table,
)

START = datetime(2021, 1, 4, tzinfo=UTC)  # a Monday, 00:00 UTC
START_MS = int(START.timestamp()) * 1000
FIVE_YEARS_M1 = 1_860_000  # about 5 years of M1 bars of a week-day market
ORDER_ROWS = 166_874  # the rows of `sample_ma_cross/eurusd_m1` 2021-2025 (B2-run-viewer AC-59)
ORDER_TYPES = ("market", "close", "position")  # none of them `limit` or `stop` (D-5)
# The `rejected` rows of the same run (B6-crowded-markers 1.4); here their reasons cycle.
REFUSED_ROWS = 65_917
REFUSED_REASONS = ("insufficient_margin", "invalid_stops", "no_position", None)  # cycled
# About one trade per three order rows, and one signal per trade, of the same run.
TRADE_ROWS = ORDER_ROWS // 3
SIGNAL_ROWS = TRADE_ROWS
# A gap row on most of 1,300 broker days, several a day (B2-run-panels 6.6), and every trade's
# ambiguity: 100,000 log rows.
LOG_ROWS = 100_000
LOG_LEVELS = ("info", "warning", "warning", "error")  # cycled over the log rows
METRICS = {
    "trades": 0, "wins": 0, "win_rate": None, "net_points": 0.0, "net_usd": 0.0,
    "starting_balance": 100000.0, "final_balance": 100000.0, "max_drawdown_points": 0.0,
    "max_drawdown_usd": 0.0,
}  # fmt: skip


def _times(n: int, step_ms: int = 60_000) -> pa.Array:
    return pc.add(pc.multiply(pa.array(range(n), pa.int64()), step_ms), START_MS).cast(TIME)


def _column(value: object, n: int, type_: pa.DataType) -> pa.Array:
    return pa.array([value] * n, type_)


def _ramp(n: int) -> pa.Array:
    """0..255 repeating, as float64."""
    return pc.cast(pc.bit_wise_and(pa.array(range(n), pa.int64()), 255), pa.float64())


def _bars(n: int) -> pa.Table:
    ramp = pc.multiply(
        pc.cast(pc.bit_wise_and(pa.array(range(n), pa.int64()), 255), pa.float64()), 1e-5
    )
    low = pc.add(ramp, 1.0)
    return pa.table(
        [
            _column("M1", n, pa.string()), _times(n), pc.add(low, 0.0002), pc.add(low, 0.0004),
            low, pc.add(low, 0.0001), _column(1, n, pa.int64()), _column(0, n, pa.int64()),
        ],
        schema=BARS_SCHEMA,
    )  # fmt: skip


def _elements(n: int, names: tuple[str, ...]) -> pa.Table:
    """`used` line values, one per bar and name, sorted by name then time."""
    blocks = []
    for k, name in enumerate(names):
        value = pc.add(
            pc.cast(pc.bit_wise_and(pa.array(range(n), pa.int64()), 255), pa.float64()), k
        )
        blocks.append(
            pa.table(
                [
                    _column(name, n, pa.string()),
                    _column("line", n, pa.string()),
                    pc.add(_times(n).cast(pa.int64()), 60_000).cast(TIME),
                    _column("used", n, pa.string()),
                    pc.multiply(value, 1e-5),
                    _column(None, n, pa.float64()),
                    _column(None, n, pa.float64()),
                    _column(None, n, pa.string()),
                ],
                schema=ELEMENTS_SCHEMA,
            )  # fmt: skip
        )
    return pa.concat_tables(blocks) if blocks else ELEMENTS_SCHEMA.empty_table()


SPARSE = "ZigZag"  # sorts after the SMA names, so the file stays sorted by name
SPARSE_FIRST_DAY, SPARSE_EVERY_DAYS = 15, 30
DAY_MS = 86_400_000


def sparse_value(k: int) -> float:
    """The sparse line's `k`-th value, at day `SPARSE_FIRST_DAY + k * SPARSE_EVERY_DAYS`."""
    return 1.0 + k / 1000


def _sparse(bars: int) -> pa.Table:
    """`used` values of the `SPARSE` line, one every 30 days within the run's bars."""
    last_ms = START_MS + max(bars - 1, 0) * 60_000
    days = range(SPARSE_FIRST_DAY, (last_ms - START_MS) // DAY_MS + 1, SPARSE_EVERY_DAYS)
    times = [START_MS + d * DAY_MS + 60_000 for d in days]  # step time: the bar's close
    n = len(times)
    return pa.table(
        [
            _column(SPARSE, n, pa.string()), _column("line", n, pa.string()),
            pa.array(times, pa.int64()).cast(TIME), _column("used", n, pa.string()),
            pa.array([sparse_value(k) for k in range(n)], pa.float64()),
            _column(None, n, pa.float64()), _column(None, n, pa.float64()),
            _column(None, n, pa.string()),
        ],
        schema=ELEMENTS_SCHEMA,
    )  # fmt: skip


def _orders(n: int, rejected: int = 0) -> pa.Table:
    """`n` events of types that are not `limit` or `stop`, one per minute; the last `rejected` of
    them are `rejected` events with reasons cycling through `REFUSED_REASONS`."""
    kinds = [ORDER_TYPES[i % 3] for i in range(n)]
    first = n - rejected
    events = [("placed", "filled", "filled")[i % 3] if i < first else "rejected" for i in range(n)]
    reasons = [None] * first + [REFUSED_REASONS[k % 4] for k in range(rejected)]
    return pa.table(
        [
            pa.array([None if k == "position" else i // 3 for i, k in enumerate(kinds)]),
            _times(n), pa.array(events), pa.array(kinds),
            pa.array([("buy", "sell")[(i // 3) % 2] for i in range(n)]),
            _column(1.0, n, pa.float64()), _column(None, n, pa.float64()),
            _column(1.05, n, pa.float64()), _column(1.15, n, pa.float64()),
            _column(None, n, TIME), _column(None, n, pa.string()),
            pa.array([1.1 if e == "filled" else None for e in events], pa.float64()),
            pa.array(reasons, pa.string()),
            _column(None, n, pa.int64()), _column(None, n, pa.string()),
        ],
        schema=ORDERS_SCHEMA,
    )  # fmt: skip


def _trades(n: int) -> pa.Table:
    """`n` long trades of 1 lot, one every 47 minutes, each 20 points on a 20-point stop."""
    entry = _times(n, 47 * 60_000)
    return pa.table(
        [
            _column("long", n, pa.string()), entry, _column(1.1, n, pa.float64()),
            pc.add(entry.cast(pa.int64()), 60_000).cast(TIME), _column(1.1002, n, pa.float64()),
            _column(1.0, n, pa.float64()), _column(20.0, n, pa.float64()),
            _column(20.0, n, pa.float64()), _column("take_profit", n, pa.string()),
            _column(1.0998, n, pa.float64()), _column(1.1002, n, pa.float64()),
            _column(False, n, pa.bool_()), _column(0.0, n, pa.float64()),
            _column(0.0, n, pa.float64()),
            _column(None, n, pa.int64()), _column(None, n, pa.string()),
        ],
        schema=TRADES_SCHEMA,
    )  # fmt: skip


def _signals(n: int) -> pa.Table:
    return pa.table(
        [
            _times(n, 47 * 60_000), _column("cross up", n, pa.string()),
            _column(1.1, n, pa.float64()), _column("SMA 10 crossed SMA 30", n, pa.string()),
        ],
        schema=SIGNALS_SCHEMA,
    )  # fmt: skip


def _log(n: int) -> pa.Table:
    """`n` rows, levels cycling through `LOG_LEVELS`, one every 26 minutes."""
    levels = pa.array([LOG_LEVELS[i % len(LOG_LEVELS)] for i in range(n)], pa.string())
    return pa.table(
        [
            _times(n, 26 * 60_000), levels, _column("price_data", n, pa.string()),
            _column("No EURUSD M1 bars for 46 m on an open day.", n, pa.string()),
            _column(None, n, pa.int64()), _column(None, n, pa.int64()),
            _column(None, n, pa.int64()),
        ],
        schema=LOG_SCHEMA,
    )  # fmt: skip


def record(run_id: str, bars: int) -> dict:
    last = datetime.fromtimestamp((START_MS + max(bars - 1, 0) * 60_000) / 1000, UTC)
    return {
        "run_id": run_id,
        "created_utc": "2026-12-07T10:00:00Z",
        "strategy": {"type": "sample_ma_cross", "version": 1},
        "engine_version": "1",
        "app_version": "dev",
        "account": {"login": 5012345, "server": "MetaQuotes-Demo"},
        "broker_profile": {"id": "metaquotes-demo", "sha256": "a" * 64},
        "instrument": {
            "symbol": "EURUSD", "digits": 5, "contract_size": 100000.0, "currency_profit": "USD",
        },
        "timeframe": "M1",
        "period": {
            "from": START.strftime("%Y-%m-%d"),
            "to": last.strftime("%Y-%m-%d"),
            "start_utc": START.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end_utc": last.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        "config": {"type": "sample_ma_cross", "symbol": "EURUSD", "params": {}},
        "config_sha256": "b" * 64,
        "seed": 0,
        "bars": {
            "count": bars,
            "first_utc": START.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_utc": last.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "sha256": "c" * 64,
        },
        "timeframes": [
            {
                "timeframe": "M1", "count": bars, "sha256": "c" * 64,
                "first_utc": START.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "last_utc": last.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        ],
        "chart_elements": [{"name": n, "kind": "line"} for n in ("SMA 10", "SMA 30")],
    }  # fmt: skip


def write_big_run(
    root: Path,
    run_id: str,
    *,
    bars: int = 0,
    orders: int = 0,
    elements: int = 0,
    sparse: bool = False,
    trades: int = 0,
    signals: int = 0,
    log: int = 0,
    rejected: int = 0,
) -> Path:
    """`<root>/<run_id>/` with `bars` M1 bars, `orders` order events (the last `rejected` of them
    refused), two line elements of
    `elements` values each, `trades` trades, `signals` signals and `log` log rows, plus an empty
    equity file. With `sparse`, a third line, `SPARSE`, has one value every 30 days
    (B2-run-viewer AC-95)."""
    folder = root / run_id
    folder.mkdir(parents=True)
    rec = record(run_id, bars)
    table = _elements(elements, ("SMA 10", "SMA 30"))
    if sparse:
        rec["chart_elements"].append({"name": SPARSE, "kind": "line"})
        table = pa.concat_tables([table, _sparse(bars)])
    (folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
    (folder / "metrics.json").write_text(json.dumps(METRICS), encoding="utf-8")
    (folder / "quality.json").write_text("{}", encoding="utf-8")
    pq.write_table(_bars(bars), folder / "bars.parquet", row_group_size=ROW_GROUP_ROWS)
    pq.write_table(table, folder / "elements.parquet", row_group_size=ROW_GROUP_ROWS)
    pq.write_table(_orders(orders, rejected), folder / "orders.parquet")
    pq.write_table(_trades(trades), folder / "trades.parquet")
    pq.write_table(_signals(signals), folder / "signals.parquet")
    pq.write_table(equity_table(()), folder / "equity.parquet")
    pq.write_table(_log(log), folder / "log.parquet", row_group_size=ROW_GROUP_ROWS)
    return folder
