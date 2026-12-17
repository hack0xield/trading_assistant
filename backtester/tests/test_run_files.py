"""Run folders and run IDs (B1-walking-skeleton AC-31, AC-34, AC-36, AC-38; B1-execution AC-34,
AC-35, AC-38, AC-39, AC-61, 6.13)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from backtester.adapters.storage import run_files
from backtester.adapters.storage.run_files import (
    STAGING,
    LiveRunFiles,
    RunExists,
    RunFiles,
    RunReader,
    RunSealed,
)
from backtester.adapters.storage.ulid import ALPHABET, new_run_id, ulid
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.market.broker import Bar, bars_sha256, from_ms
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import EquityPoint
from backtester.domain.runs.log import LogRow
from backtester.domain.strategy.elements import ElementRow
from backtester.domain.strategy.signals import Signal

RUN_ID = "01JFZ0000000000000000000AB"
T = datetime(2025, 3, 3, 9, tzinfo=UTC)
TRADES = [
    Trade(1, T, 1.0806, T + timedelta(hours=5), 1.0821, 1.0, 150.0, 150.0, "signal"),
    Trade(
        -1,
        T + timedelta(hours=5),
        1.0821,
        T + timedelta(hours=9),
        1.0831,
        1.0,
        -100.0,
        -100.0,
        "end_of_run",
        initial_sl=1.0900,
        ambiguous=True,
    ),
]
H = timedelta(hours=1)
# Out of order on purpose: the file is sorted by time, then by the order given (B1-execution AC-34).
ORDERS = [
    OrderEvent(1, T + H, "filled", "limit", "buy", 1.0, 1.0806, 1.07, 1.1, T + 5 * H, "g",
               fill_price=1.0806),
    OrderEvent(1, T, "placed", "limit", "buy", 1.0, 1.0806, 1.07, 1.1, T + 5 * H, "g"),
    OrderEvent(2, T, "placed", "stop", "buy", 0.5, 1.09, oco="g"),
    OrderEvent(2, T + H, "cancelled", "stop", "buy", 0.5, 1.09, oco="g", reason="oco"),
    OrderEvent(None, T + 2 * H, "changed", "position", "sell", 1.0, sl=1.075, tp=1.1),
    OrderEvent(None, T + 5 * H, "filled", "position", "sell", 1.0, sl=1.075, tp=1.1,
               fill_price=1.1, reason="take_profit"),
    OrderEvent(3, T + 2 * H, "placed", "close", "sell", None),
]  # fmt: skip
SIGNALS = [
    Signal(T + H, "b", 1.08, None),
    Signal(T, "a", None, "Київ"),
    Signal(T + H, "c"),
]
RECORD = {"run_id": RUN_ID, "seed": 0, "config": {"type": "sample_ma_cross", "note": "Київ"}}
METRICS = {"trades": 2, "wins": 1, "win_rate": 0.5}
QUALITY = {  # B1-market-data plan 1.9
    "range": {"start_utc": "2025-01-01T22:00:00Z", "end_utc": "2025-01-02T22:00:00Z"},
    "trading_calendar": {"profile": "metaquotes-demo", "version": 1},
    "days": {"open": 1, "closed": 0, "unknown": 0, "after_calendar": 0},
    "gaps": [],
    "missing_sessions": [],
    "outliers": [],
    "short_history": None,
}
H1, D1 = Timeframe.H1, Timeframe.D1
H1_BARS = [
    Bar(T + timedelta(hours=i), 1.08 + i / 1000, 1.09, 1.07, 1.085 + i / 1000, 100 + i, 7 + i % 2)
    for i in range(10)
]
BARS = {H1: H1_BARS}
# Out of order on purpose: the file is sorted by name, step time, then view (B1-strategy-sdk AC-38).
ELEMENTS = [
    ElementRow("SMA 3", "line", T + timedelta(hours=2), "used", value=1.081),
    ElementRow("SMA 2", "line", T + timedelta(hours=1), "used", value=1.0805),
    ElementRow("Zone", "zone", T + timedelta(hours=1), "used", low=1.07, high=1.08),
    ElementRow("SMA 3", "line", T + timedelta(hours=3), "used", value=1.082),
    ElementRow("Roll", "marker", T, "final"),
    ElementRow("SMA 2", "line", T + timedelta(hours=2), "used", value=1.0815),
    ElementRow("Roll", "marker", T, "used", value=1.08, text="True"),
    ElementRow("SMA 2", "line", T + timedelta(hours=1), "final", value=1.08),
]


def test_writes_the_ten_files(tmp_path: Path) -> None:
    folder = RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    assert folder == str(tmp_path / RUN_ID)
    assert sorted(p.name for p in Path(folder).iterdir()) == [
        "bars.parquet",
        "elements.parquet",
        "equity.parquet",
        "log.parquet",
        "metrics.json",
        "orders.parquet",
        "quality.json",
        "record.json",
        "signals.parquet",
        "trades.parquet",
    ]
    assert json.loads((tmp_path / RUN_ID / "record.json").read_text()) == RECORD
    assert json.loads((tmp_path / RUN_ID / "metrics.json").read_text()) == METRICS
    assert json.loads((tmp_path / RUN_ID / "quality.json").read_text()) == QUALITY  # AC-30


def test_json_form_is_sorted_indented_utf8_with_a_final_newline(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    text = (tmp_path / RUN_ID / "metrics.json").read_text()
    assert text == '{\n  "trades": 2,\n  "win_rate": 0.5,\n  "wins": 1\n}\n'
    assert "Київ" in (tmp_path / RUN_ID / "record.json").read_text(encoding="utf-8")


# B1-run-store AC-9


def test_equity_columns_types_and_order(tmp_path: Path) -> None:
    equity = [
        EquityPoint(T, 100_000.0, 0.0),
        EquityPoint(T + H, 100_150.0, 0.0),
        EquityPoint(T + 2 * H, 100_050.0, 100.0),
    ]
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS, equity
    )
    table = pq.read_table(tmp_path / RUN_ID / "equity.parquet")
    assert table.schema.names == ["time", "balance", "drawdown_usd"]
    assert table.schema.types == [pa.timestamp("ms", tz="UTC"), pa.float64(), pa.float64()]
    assert table.column("time").to_pylist() == [p.time_utc for p in equity]
    assert table.column("balance").to_pylist() == [100_000.0, 100_150.0, 100_050.0]
    assert table.column("drawdown_usd").to_pylist() == [0.0, 0.0, 100.0]


def test_no_equity_gives_an_empty_table_with_its_columns(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, [], BARS, [], QUALITY, [], [])
    table = pq.read_table(tmp_path / RUN_ID / "equity.parquet")
    assert (table.num_rows, table.schema.names) == (0, ["time", "balance", "drawdown_usd"])


# B2-run-panels AC-9, AC-15


def test_log_columns_types_and_order(tmp_path: Path) -> None:
    log = [
        LogRow(T, "warning", "run", "engine version 1, now 2", None, None, None),
        LogRow(T + H, "warning", "execution", "both inside", 2, None, None),
        LogRow(T + 2 * H, "info", "execution", "filled", None, 7, 3),
    ]
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS, (), log
    )
    table = pq.read_table(tmp_path / RUN_ID / "log.parquet")
    assert table.schema == run_files.LOG_SCHEMA
    assert table.schema.names == [
        "time",
        "level",
        "source",
        "message",
        "trade",
        "order_id",
        "signal",
    ]
    assert (
        table.schema.types == [pa.timestamp("ms", tz="UTC")] + [pa.string()] * 3 + [pa.int64()] * 3
    )
    assert table.to_pylist() == [
        {
            "time": r.time_utc,
            "level": r.level,
            "source": r.source,
            "message": r.message,
            "trade": r.trade,
            "order_id": r.order_id,
            "signal": r.signal,
        }
        for r in log
    ]


def test_log_row_groups_are_small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_files, "ROW_GROUP_ROWS", 2)
    log = [LogRow(T + i * H, "info", "price_data", "x", None, None, None) for i in range(5)]
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS, (), log
    )
    assert pq.ParquetFile(tmp_path / RUN_ID / "log.parquet").metadata.num_row_groups == 3


def test_no_log_gives_an_empty_table_with_its_columns(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, [], BARS, [], QUALITY, [], [])
    table = pq.read_table(tmp_path / RUN_ID / "log.parquet")
    assert (table.num_rows, table.schema) == (0, run_files.LOG_SCHEMA)


def test_the_log_changes_no_other_file(tmp_path: Path) -> None:
    log = [LogRow(T, "warning", "run", "x", None, None, None)]
    args = (RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS, ())
    without = Path(RunFiles(tmp_path / "a").write(RUN_ID, *args))
    with_log = Path(RunFiles(tmp_path / "b").write(RUN_ID, *args, log))
    names = sorted(p.name for p in without.iterdir() if p.name != "log.parquet")
    assert names == sorted(p.name for p in with_log.iterdir() if p.name != "log.parquet")
    for name in names:
        assert (without / name).read_bytes() == (with_log / name).read_bytes(), name


# AC-36


def test_trades_columns(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    table = pq.read_table(tmp_path / RUN_ID / "trades.parquet")
    assert table.schema.names == [
        "direction",
        "entry_time",
        "entry_price",
        "exit_time",
        "exit_price",
        "volume",
        "points",
        "usd",
        "exit_reason",
        "initial_sl",  # B1-execution AC-39
        "initial_tp",
        "ambiguous",
        "commission",  # B1-costs-margin AC-19
        "swap",
        "position_id",  # B1-independent-positions AC-25
        "tag",
    ]
    assert table.schema.field("entry_time").type == pa.timestamp("ms", tz="UTC")
    assert table.schema.field("initial_sl").type == pa.float64()
    assert table.schema.field("initial_tp").type == pa.float64()
    assert table.schema.field("ambiguous").type == pa.bool_()
    assert table.schema.field("commission").type == pa.float64()
    assert table.schema.field("swap").type == pa.float64()
    rows = table.to_pylist()
    assert [r["direction"] for r in rows] == ["long", "short"]
    assert [r["exit_reason"] for r in rows] == ["signal", "end_of_run"]
    assert rows[0]["entry_time"] == T
    assert (rows[1]["points"], rows[1]["usd"]) == (-100.0, -100.0)
    assert [(r["initial_sl"], r["initial_tp"], r["ambiguous"]) for r in rows] == [
        (None, None, False),
        (1.0900, None, True),
    ]


def test_the_reader_gives_trades_their_first_columns_and_initial_stops(
    tmp_path: Path,
) -> None:
    # B2-run-viewer AC-5: the first columns plus the initial stop loss and target.
    # B2-run-panels AC-3: plus `ambiguous`, `r` (from the instrument's digits) and `number`
    record = {**RECORD, "instrument": {"digits": 5}}
    RunFiles(tmp_path).write(
        RUN_ID, record, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    rows, total = RunReader(tmp_path).trades(RUN_ID)
    assert total == 2
    assert [list(r) for r in rows] == [
        ["direction", "entry_time", "entry_price", "exit_time", "exit_price", "volume",
         "points", "usd", "exit_reason", "initial_sl", "initial_tp", "ambiguous",
         "position_id", "tag", "r", "number"],
    ] * 2  # fmt: skip
    assert rows[1]["exit_time"] == T + 9 * H


# B1-execution 6.13: a run with no orders, signals or trades keeps every column


@pytest.mark.parametrize(
    ("name", "columns"),
    [
        (
            "trades.parquet",
            ["direction", "entry_time", "entry_price", "exit_time", "exit_price", "volume",
             "points", "usd", "exit_reason", "initial_sl", "initial_tp", "ambiguous",
             "commission", "swap", "position_id", "tag"],
        ),
        (
            "orders.parquet",
            ["order_id", "time", "event", "type", "side", "volume", "price", "sl", "tp",
             "expires", "oco", "fill_price", "reason", "position_id", "tag"],
        ),
        ("signals.parquet", ["time", "name", "price", "text"]),
    ],
)  # fmt: skip
def test_empty_files_keep_their_columns(tmp_path: Path, name: str, columns: list[str]) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, [], BARS, [], QUALITY, [], [])
    table = pq.read_table(tmp_path / RUN_ID / name)
    assert (table.num_rows, table.schema.names) == (0, columns)


# B1-execution AC-34, AC-35, AC-61


def test_orders_columns_types_and_order(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    table = pq.read_table(tmp_path / RUN_ID / "orders.parquet")
    ms = pa.timestamp("ms", tz="UTC")
    assert table.schema == pa.schema(
        [
            ("order_id", pa.int64()),
            ("time", ms),
            ("event", pa.string()),
            ("type", pa.string()),
            ("side", pa.string()),
            ("volume", pa.float64()),
            ("price", pa.float64()),
            ("sl", pa.float64()),
            ("tp", pa.float64()),
            ("expires", ms),
            ("oco", pa.string()),
            ("fill_price", pa.float64()),
            ("reason", pa.string()),
            ("position_id", pa.int64()),  # B1-independent-positions AC-24
            ("tag", pa.string()),
        ]
    )

    def row(oid, hours, event, type_, side, volume, price=None, sl=None, tp=None, expires=None,
            oco=None, fill_price=None, reason=None):  # fmt: skip
        return {
            "order_id": oid, "time": T + hours * H, "event": event, "type": type_, "side": side,
            "volume": volume, "price": price, "sl": sl, "tp": tp, "expires": expires, "oco": oco,
            "fill_price": fill_price, "reason": reason, "position_id": None, "tag": None,
        }  # fmt: skip

    assert table.to_pylist() == [
        row(1, 0, "placed", "limit", "buy", 1.0, 1.0806, 1.07, 1.1, T + 5 * H, "g"),
        row(2, 0, "placed", "stop", "buy", 0.5, 1.09, oco="g"),
        row(1, 1, "filled", "limit", "buy", 1.0, 1.0806, 1.07, 1.1, T + 5 * H, "g",
            fill_price=1.0806),
        row(2, 1, "cancelled", "stop", "buy", 0.5, 1.09, oco="g", reason="oco"),
        row(None, 2, "changed", "position", "sell", 1.0, sl=1.075, tp=1.1),
        row(3, 2, "placed", "close", "sell", None),
        row(None, 5, "filled", "position", "sell", 1.0, sl=1.075, tp=1.1, fill_price=1.1,
            reason="take_profit"),
    ]  # fmt: skip


# B1-execution AC-38


def test_signals_columns_and_order(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    table = pq.read_table(tmp_path / RUN_ID / "signals.parquet")
    assert table.schema == pa.schema(
        [
            ("time", pa.timestamp("ms", tz="UTC")),
            ("name", pa.string()),
            ("price", pa.float64()),
            ("text", pa.string()),
        ]
    )
    assert table.to_pylist() == [
        {"time": T, "name": "a", "price": None, "text": "Київ"},
        {"time": T + H, "name": "b", "price": 1.08, "text": None},
        {"time": T + H, "name": "c", "price": None, "text": None},
    ]


# B1-minimal-chart AC-1


def test_bars_columns_and_types(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    table = pq.read_table(tmp_path / RUN_ID / "bars.parquet")
    assert table.schema == pa.schema(
        [
            ("timeframe", pa.string()),
            ("time", pa.timestamp("ms", tz="UTC")),
            ("open", pa.float64()),
            ("high", pa.float64()),
            ("low", pa.float64()),
            ("close", pa.float64()),
            ("tick_volume", pa.int64()),
            ("spread", pa.int64()),
        ]
    )


def test_bars_read_back_give_the_record_hash(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    table = pq.read_table(tmp_path / RUN_ID / "bars.parquet")
    assert set(table.column("timeframe").to_pylist()) == {"H1"}
    times = table.column("time").cast(pa.int64()).to_pylist()
    cols = [table.column(n).to_pylist() for n in table.schema.names[2:]]
    back = [Bar(from_ms(t), *row) for t, *row in zip(times, *cols, strict=True)]
    assert back == H1_BARS
    assert bars_sha256(back) == bars_sha256(H1_BARS)


# B1-strategy-sdk AC-25, spec 6.2


def test_bars_of_several_timeframes_lowest_first_then_by_time(tmp_path: Path) -> None:
    d1 = [Bar(T - timedelta(hours=9), 1.0, 1.1, 0.9, 1.05, 1000, 5)]
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, [], {D1: d1, H1: H1_BARS}, [], QUALITY, [], []
    )
    rows = pq.read_table(tmp_path / RUN_ID / "bars.parquet").to_pylist()
    assert [r["timeframe"] for r in rows] == ["H1"] * 10 + ["D1"]
    assert [r["time"] for r in rows] == [b.time_utc for b in H1_BARS] + [d1[0].time_utc]
    assert rows[-1]["tick_volume"] == 1000


# B1-minimal-chart AC-4


def test_elements_sorted_by_name_step_time_and_view(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    table = pq.read_table(tmp_path / RUN_ID / "elements.parquet")
    assert table.schema == pa.schema(
        [
            ("name", pa.string()),
            ("kind", pa.string()),
            ("time", pa.timestamp("ms", tz="UTC")),
            ("view", pa.string()),
            ("value", pa.float64()),
            ("low", pa.float64()),
            ("high", pa.float64()),
            ("text", pa.string()),
        ]
    )

    def row(name, kind, hours, view, value=None, low=None, high=None, text=None):
        time = T + timedelta(hours=hours)
        return {"name": name, "kind": kind, "time": time, "view": view} | {
            "value": value,
            "low": low,
            "high": high,
            "text": text,
        }

    assert table.to_pylist() == [
        row("Roll", "marker", 0, "final"),
        row("Roll", "marker", 0, "used", value=1.08, text="True"),
        row("SMA 2", "line", 1, "final", value=1.08),
        row("SMA 2", "line", 1, "used", value=1.0805),
        row("SMA 2", "line", 2, "used", value=1.0815),
        row("SMA 3", "line", 2, "used", value=1.081),
        row("SMA 3", "line", 3, "used", value=1.082),
        row("Zone", "zone", 1, "used", low=1.07, high=1.08),
    ]


def test_no_elements_gives_an_empty_table(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, [], BARS, [], QUALITY, [], [])
    assert pq.read_table(tmp_path / RUN_ID / "elements.parquet").num_rows == 0


# AC-31, B1-minimal-chart AC-6


def test_same_content_gives_byte_identical_files(tmp_path: Path) -> None:
    RunFiles(tmp_path / "a").write(
        RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    other = "01JFZ0000000000000000000CD"
    RunFiles(tmp_path / "b").write(
        other, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
    )
    for name in (
        "metrics.json",
        "quality.json",
        "trades.parquet",
        "bars.parquet",
        "elements.parquet",
        "orders.parquet",
        "signals.parquet",
    ):
        a = (tmp_path / "a" / RUN_ID / name).read_bytes()
        b = (tmp_path / "b" / "01JFZ0000000000000000000CD" / name).read_bytes()
        assert a == b, name


# AC-38


@pytest.mark.parametrize("error", [OSError("disk full"), KeyboardInterrupt(), SystemExit(143)])
def test_failure_mid_write_leaves_no_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(run_files.pq, "write_table", fail)
    with pytest.raises(type(error)):
        RunFiles(tmp_path).write(
            RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
        )
    assert not (tmp_path / RUN_ID).exists()
    assert not (tmp_path / ".partial" / RUN_ID).exists()
    assert [p.name for p in tmp_path.iterdir()] == [".partial"]


def test_never_writes_into_an_existing_run_folder(tmp_path: Path) -> None:
    existing = tmp_path / RUN_ID
    existing.mkdir()
    (existing / "record.json").write_text("old")
    with pytest.raises(RunExists):
        RunFiles(tmp_path).write(
            RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY, ORDERS, SIGNALS
        )
    assert [p.name for p in existing.iterdir()] == ["record.json"]
    assert (existing / "record.json").read_text() == "old"


# Run IDs (main-spec D-9)


def test_ulid_known_vectors() -> None:
    assert ulid(0, bytes(10)) == "0" * 26
    assert ulid(2**48 - 1, b"\xff" * 10) == "7" + "Z" * 25
    # The ULID spec's example time.
    assert ulid(1469918176385, bytes(10)).startswith("01ARYZ6S41")
    assert ulid(1469918176385, bytes(9) + b"\x01") == "01ARYZ6S41" + "0" * 15 + "1"


def test_ulid_sorts_by_time() -> None:
    ids = [ulid(ms, b"\xff" * 10 if ms % 2 else bytes(10)) for ms in (1, 2, 1000, 2**40)]
    assert ids == sorted(ids)


def test_ulid_refuses_bad_input() -> None:
    with pytest.raises(ValueError):
        ulid(-1, bytes(10))
    with pytest.raises(ValueError):
        ulid(0, bytes(9))


def test_new_run_id() -> None:
    a, b = new_run_id(), new_run_id()
    assert len(a) == 26 and set(a) <= set(ALPHABET)
    assert a != b


# B3-live-runner D-1: a live run's folder grows, then is sealed


LOG = [
    LogRow(T, "warning", "execution", "x", 1, 7, 2),
    LogRow(T + H, "info", "run", "y", None, None, None),
]


def live_update(files: LiveRunFiles, trades: list[Trade], record: dict | None = None) -> None:
    files.update(
        RUN_ID, record=record or RECORD | {"status": "running"}, metrics=METRICS, trades=trades,
        bars=BARS, elements=ELEMENTS, orders=ORDERS, signals=SIGNALS, equity=[], log=LOG,
    )  # fmt: skip


def test_a_live_folder_is_readable_from_create_and_grows_with_each_update(tmp_path: Path) -> None:
    files, reader = LiveRunFiles(tmp_path), RunReader(tmp_path)
    files.create(RUN_ID, RECORD | {"status": "running"})
    assert (tmp_path / RUN_ID / "bars.parquet").is_file()
    assert not (tmp_path / RUN_ID / "quality.json").exists()
    assert reader.quality(RUN_ID) is None
    live_update(files, TRADES[:1])
    assert pq.read_table(tmp_path / RUN_ID / "trades.parquet").num_rows == 1
    live_update(files, TRADES)
    assert pq.read_table(tmp_path / RUN_ID / "trades.parquet").num_rows == 2
    assert not [p for p in (tmp_path / RUN_ID).iterdir() if p.name.endswith(".tmp")]


def test_a_sealed_live_folder_takes_no_write(tmp_path: Path) -> None:
    files = LiveRunFiles(tmp_path)
    files.create(RUN_ID, RECORD | {"status": "running"})
    live_update(files, TRADES)
    files.seal(RUN_ID, RECORD | {"status": "stopped"})
    assert json.loads((tmp_path / RUN_ID / "record.json").read_text())["status"] == "stopped"
    with pytest.raises(RunSealed):
        live_update(files, TRADES[:1])
    with pytest.raises(RunSealed):
        files.seal(RUN_ID, RECORD | {"status": "failed"})
    assert pq.read_table(tmp_path / RUN_ID / "trades.parquet").num_rows == 2


def test_a_seal_with_log_rows_writes_them_with_the_record(tmp_path: Path) -> None:
    files = LiveRunFiles(tmp_path)
    files.create(RUN_ID, RECORD | {"status": "running"})
    live_update(files, TRADES)
    files.seal(RUN_ID, RECORD | {"status": "failed"}, LOG)
    assert json.loads((tmp_path / RUN_ID / "record.json").read_text())["status"] == "failed"
    assert files.load(RUN_ID).log == list(LOG)


def test_a_live_folder_is_never_made_over_an_existing_one(tmp_path: Path) -> None:
    files = LiveRunFiles(tmp_path)
    files.create(RUN_ID, RECORD)
    with pytest.raises(RunExists):
        files.create(RUN_ID, RECORD)


def test_a_live_folder_loads_back_into_the_objects_it_was_updated_with(tmp_path: Path) -> None:
    files = LiveRunFiles(tmp_path)
    files.create(RUN_ID, RECORD | {"status": "running"})
    live_update(files, TRADES)
    stored = LiveRunFiles(tmp_path).load(RUN_ID)
    assert stored.record == RECORD | {"status": "running"}
    assert stored.trades == TRADES
    assert stored.bars == BARS
    assert stored.orders == sorted(ORDERS, key=lambda e: e.time)
    assert stored.signals == sorted(SIGNALS, key=lambda s: s.time)
    assert stored.elements == sorted(ELEMENTS, key=lambda e: (e.name, e.time, e.view))
    assert stored.metrics == json.loads(json.dumps(METRICS))
    assert stored.log == LOG


def test_a_folder_created_with_no_update_loads_an_empty_log(tmp_path: Path) -> None:
    files = LiveRunFiles(tmp_path)
    files.create(RUN_ID, RECORD | {"status": "running"})
    assert files.load(RUN_ID).log == []


def test_a_live_folder_appears_only_once_create_wrote_it_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A process killed inside `create` leaves no folder a resume can't read (D-1): the folder
    takes its run ID only once every file is in it, and a later `create` starts afresh."""
    files = LiveRunFiles(tmp_path)
    real = pq.write_table

    def killed(table: object, where: object, **kw: object) -> None:
        if str(where).endswith("log.parquet.tmp"):
            raise KeyboardInterrupt
        real(table, where, **kw)

    monkeypatch.setattr(pq, "write_table", killed)
    with pytest.raises(KeyboardInterrupt):
        files.create(RUN_ID, RECORD | {"status": "running"})
    assert not (tmp_path / RUN_ID).exists()
    monkeypatch.setattr(pq, "write_table", real)
    left = tmp_path / STAGING / RUN_ID  # as a SIGKILL leaves it: no cleanup ran
    left.mkdir(parents=True, exist_ok=True)
    (left / "record.json").write_text("{", encoding="utf-8")
    files.create(RUN_ID, RECORD | {"status": "running"})
    assert files.load(RUN_ID).record == RECORD | {"status": "running"}
    assert not left.exists()


# B1-independent-positions AC-24, AC-25, 1.7, 1.8

HEDGED = [
    Trade(1, T, 1.08, T + H, 1.09, 1.0, 100.0, 100.0, "signal", position_id=1, tag="a"),
    Trade(-1, T, 1.08, T + 2 * H, 1.07, 1.0, 100.0, 100.0, "signal", position_id=2),
]
HEDGED_ORDERS = [
    OrderEvent(1, T, "filled", "market", "buy", 1.0, fill_price=1.08, position_id=1, tag="a"),
    OrderEvent(None, T + H, "filled", "position", "sell", 1.0, fill_price=1.09, position_id=1,
               tag="a"),
]  # fmt: skip


def test_ip_ac24_ip_ac25_the_new_columns_are_written_and_read_back(tmp_path: Path) -> None:
    record = RECORD | {"instrument": {"digits": 5}}
    RunFiles(tmp_path).write(
        RUN_ID, record, METRICS, HEDGED, BARS, ELEMENTS, QUALITY, HEDGED_ORDERS, SIGNALS
    )
    trades = pq.read_table(tmp_path / RUN_ID / "trades.parquet")
    assert trades.schema.field("position_id").type == pa.int64()
    assert trades.schema.field("tag").type == pa.string()
    assert [(r["position_id"], r["tag"]) for r in trades.to_pylist()] == [(1, "a"), (2, None)]
    orders = pq.read_table(tmp_path / RUN_ID / "orders.parquet")
    assert [(r["position_id"], r["tag"]) for r in orders.to_pylist()] == [(1, "a"), (1, "a")]
    rows, _ = RunReader(tmp_path).trades(RUN_ID)
    assert [(r["position_id"], r["tag"]) for r in rows] == [(1, "a"), (2, None)]
    cols = json.loads(RunReader(tmp_path).orders_json(RUN_ID))["orders"]
    assert (cols["position_id"], cols["tag"]) == ([1, 1], ["a", "a"])


def _strip(folder: Path, name: str) -> None:
    table = pq.read_table(folder / name)
    drop = [n for n in ("position_id", "tag") if n in table.schema.names]
    pq.write_table(table.drop_columns(drop), folder / name)


def test_ip_ac24_ip_ac25_runs_stored_before_the_columns_read_them_as_null(tmp_path: Path) -> None:
    record = RECORD | {"instrument": {"digits": 5}, "status": "running"}
    files = LiveRunFiles(tmp_path)
    files.create(RUN_ID, record)
    live_update(files, TRADES, record)
    for name in ("trades.parquet", "orders.parquet"):
        _strip(tmp_path / RUN_ID, name)
    rows, total = RunReader(tmp_path).trades(RUN_ID)
    assert total == 2 and {(r["position_id"], r["tag"]) for r in rows} == {(None, None)}
    cols = json.loads(RunReader(tmp_path).orders_json(RUN_ID))["orders"]
    assert cols["position_id"] == [None] * 7 and cols["tag"] == [None] * 7
    desc = json.loads(RunReader(tmp_path).orders_json(RUN_ID, offset=5, limit=5, desc=True))
    assert desc["orders"]["tag"] == [None, None]
    stored = files.load(RUN_ID)
    assert stored.trades == TRADES and stored.orders == sorted(ORDERS, key=lambda e: e.time)


def test_ip_ac24_ip_ac25_a_live_folder_loads_the_new_fields_back(tmp_path: Path) -> None:
    files = LiveRunFiles(tmp_path)
    files.create(RUN_ID, RECORD | {"status": "running"})
    files.update(
        RUN_ID, record=RECORD | {"status": "running"}, metrics=METRICS, trades=HEDGED,
        bars=BARS, elements=ELEMENTS, orders=HEDGED_ORDERS, signals=SIGNALS, equity=[], log=LOG,
    )  # fmt: skip
    stored = files.load(RUN_ID)
    assert stored.trades == HEDGED and stored.orders == HEDGED_ORDERS
