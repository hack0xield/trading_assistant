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


def test_writes_the_three_files(tmp_path: Path) -> None:
    folder = RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES)
    assert folder == str(tmp_path / RUN_ID)
    assert sorted(p.name for p in Path(folder).iterdir()) == [
        "metrics.json",
        "record.json",
        "trades.parquet",
    ]
    assert json.loads((tmp_path / RUN_ID / "record.json").read_text()) == RECORD
    assert json.loads((tmp_path / RUN_ID / "metrics.json").read_text()) == METRICS


def test_json_form_is_sorted_indented_utf8_with_a_final_newline(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES)
    text = (tmp_path / RUN_ID / "metrics.json").read_text()
    assert text == '{\n  "trades": 2,\n  "win_rate": 0.5,\n  "wins": 1\n}\n'
    assert "Київ" in (tmp_path / RUN_ID / "record.json").read_text(encoding="utf-8")


# AC-36


def test_trades_columns(tmp_path: Path) -> None:
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES)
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
    RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, [])
    assert pq.read_table(tmp_path / RUN_ID / "trades.parquet").num_rows == 0


# AC-31


def test_same_content_gives_byte_identical_files(tmp_path: Path) -> None:
    RunFiles(tmp_path / "a").write(RUN_ID, RECORD, METRICS, TRADES)
    RunFiles(tmp_path / "b").write("01JFZ0000000000000000000CD", RECORD, METRICS, TRADES)
    for name in ("metrics.json", "trades.parquet"):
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
        RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES)
    assert not (tmp_path / RUN_ID).exists()
    assert not (tmp_path / ".partial" / RUN_ID).exists()
    assert [p.name for p in tmp_path.iterdir()] == [".partial"]


def test_never_writes_into_an_existing_run_folder(tmp_path: Path) -> None:
    existing = tmp_path / RUN_ID
    existing.mkdir()
    (existing / "record.json").write_text("old")
    with pytest.raises(RunExists):
        RunFiles(tmp_path).write(RUN_ID, RECORD, METRICS, TRADES)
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
