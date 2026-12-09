"""Run folders and run IDs (B1-walking-skeleton AC-31, AC-34, AC-36, AC-38)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from backtester.adapters.storage import run_files
from backtester.adapters.storage.run_files import RunExists, RunFiles
from backtester.adapters.storage.ulid import ALPHABET, new_run_id, ulid
from backtester.domain.execution.simulated import Trade
from backtester.domain.market.broker import Bar, bars_sha256, from_ms
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.elements import ElementRow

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
    ),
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


def test_writes_the_six_files(tmp_path: Path) -> None:
    folder = RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY)
    assert folder == str(tmp_path / RUN_ID)
    assert sorted(p.name for p in Path(folder).iterdir()) == [
        "bars.parquet",
        "elements.parquet",
        "metrics.json",
        "quality.json",
        "record.json",
        "trades.parquet",
    ]
    assert json.loads((tmp_path / RUN_ID / "record.json").read_text()) == RECORD
    assert json.loads((tmp_path / RUN_ID / "metrics.json").read_text()) == METRICS
    assert json.loads((tmp_path / RUN_ID / "quality.json").read_text()) == QUALITY  # AC-30


def test_json_form_is_sorted_indented_utf8_with_a_final_newline(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY)
    text = (tmp_path / RUN_ID / "metrics.json").read_text()
    assert text == '{\n  "trades": 2,\n  "win_rate": 0.5,\n  "wins": 1\n}\n'
    assert "Київ" in (tmp_path / RUN_ID / "record.json").read_text(encoding="utf-8")


# AC-36


def test_trades_columns(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY)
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
    ]
    assert table.schema.field("entry_time").type == pa.timestamp("ms", tz="UTC")
    rows = table.to_pylist()
    assert [r["direction"] for r in rows] == ["long", "short"]
    assert [r["exit_reason"] for r in rows] == ["signal", "end_of_run"]
    assert rows[0]["entry_time"] == T
    assert (rows[1]["points"], rows[1]["usd"]) == (-100.0, -100.0)


def test_no_trades_gives_an_empty_table(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, [], BARS, [], QUALITY)
    assert pq.read_table(tmp_path / RUN_ID / "trades.parquet").num_rows == 0


# B1-minimal-chart AC-1


def test_bars_columns_and_types(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY)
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
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY)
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
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, [], {D1: d1, H1: H1_BARS}, [], QUALITY)
    rows = pq.read_table(tmp_path / RUN_ID / "bars.parquet").to_pylist()
    assert [r["timeframe"] for r in rows] == ["H1"] * 10 + ["D1"]
    assert [r["time"] for r in rows] == [b.time_utc for b in H1_BARS] + [d1[0].time_utc]
    assert rows[-1]["tick_volume"] == 1000


# B1-minimal-chart AC-4


def test_elements_sorted_by_name_step_time_and_view(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY)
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
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, [], BARS, [], QUALITY)
    assert pq.read_table(tmp_path / RUN_ID / "elements.parquet").num_rows == 0


# AC-31, B1-minimal-chart AC-6


def test_same_content_gives_byte_identical_files(tmp_path: Path) -> None:
    RunFiles(tmp_path / "a").write(RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY)
    other = "01JFZ0000000000000000000CD"
    RunFiles(tmp_path / "b").write(other, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY)
    for name in (
        "metrics.json",
        "quality.json",
        "trades.parquet",
        "bars.parquet",
        "elements.parquet",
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
        RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY)
    assert not (tmp_path / RUN_ID).exists()
    assert not (tmp_path / ".partial" / RUN_ID).exists()
    assert [p.name for p in tmp_path.iterdir()] == [".partial"]


def test_never_writes_into_an_existing_run_folder(tmp_path: Path) -> None:
    existing = tmp_path / RUN_ID
    existing.mkdir()
    (existing / "record.json").write_text("old")
    with pytest.raises(RunExists):
        RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES, BARS, ELEMENTS, QUALITY)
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
