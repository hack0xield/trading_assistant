"""Renaming a stored run to a saved config (run-origin-2026-12-13 AC-14, AC-26, D-3, 7.1)."""

import sqlite3
from pathlib import Path

import pytest
from test_api_runs import BARS, METRICS, QUALITY, TRADES, record

from backtester.adapters.storage import run_rename
from backtester.adapters.storage.run_files import RunFiles, json_text
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.adapters.storage.run_rename import RenameFailed, rename_run
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.index import index_row
from backtester.domain.runs.origin import renamed_record

RUN = "01JFZ0000000000000000003AB"
MISSING = "01JFZ0000000000000000003ZZ"


def eurusd_a(run_id: str) -> dict:
    out = record(run_id)
    out["strategy"]["name"] = "eurusd_a"
    out["config"]["period"] = {"from": "2020-10-01", "to": "2026-09-30"}
    return out


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path]:
    runs, db = tmp_path / "runs", tmp_path / "db" / "index.sqlite3"
    RunFiles(runs).write(
        RUN, eurusd_a(RUN), METRICS, TRADES, {Timeframe.H1: BARS}, [], QUALITY, [], []
    )
    index = SqliteRunIndex(db)
    index.add(index_row(RUN, eurusd_a(RUN), METRICS))
    index.close()
    return runs, db


def files(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


def row(db: Path) -> tuple:
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT * FROM runs WHERE run_id = ?", (RUN,)).fetchone()
    finally:
        con.close()


def test_the_record_and_the_index_row_change_together(paths: tuple[Path, Path]) -> None:
    runs, db = paths
    before = files(runs / RUN)
    assert rename_run(runs, db, RUN, "test1") is True
    after = files(runs / RUN)
    expected = renamed_record(eurusd_a(RUN), "test1")
    assert after["record.json"].decode() == json_text(expected)
    assert {k: v for k, v in after.items() if k != "record.json"} == {
        k: v for k, v in before.items() if k != "record.json"
    }  # nothing else in the folder changed, and no temp file is left
    new = index_row(RUN, expected, METRICS)
    assert row(db) == (
        RUN, new.created_utc, "sample_ma_cross", "test1", "EURUSD", "H1", "2025-03-03",
        "2025-03-03", "admin", new.record_sha256, 2, 50.0, "backtest", "done",
    )  # fmt: skip
    assert new.record_sha256 == expected["record_sha256"]


def test_a_renamed_run_renamed_again_takes_the_latest_name(paths: tuple[Path, Path]) -> None:
    runs, db = paths
    rename_run(runs, db, RUN, "test1")
    rename_run(runs, db, RUN, "test2")
    assert row(db)[3] == "test2"
    expected = renamed_record(eurusd_a(RUN), "test2")
    assert (runs / RUN / "record.json").read_text() == json_text(expected)


def test_a_failing_replace_leaves_the_record_and_the_row_unchanged(
    paths: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    runs, db = paths
    before, row_before = files(runs / RUN), row(db)

    def fail(src: object, dst: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(run_rename.os, "replace", fail)
    with pytest.raises(RenameFailed) as e:
        rename_run(runs, db, RUN, "test1")
    assert "No space left on device" in e.value.reason
    assert files(runs / RUN) == before
    assert row(db) == row_before


def test_a_run_not_stored_is_not_renamed(paths: tuple[Path, Path]) -> None:
    runs, db = paths
    assert rename_run(runs, db, MISSING, "test1") is False
    assert not (runs / MISSING).exists()


def test_a_missing_index_fails_and_creates_no_file(paths: tuple[Path, Path]) -> None:
    runs, db = paths
    before = files(runs / RUN)
    with pytest.raises(RenameFailed):
        rename_run(runs, db.parent / "none.sqlite3", RUN, "test1")
    assert not (db.parent / "none.sqlite3").exists()
    assert files(runs / RUN) == before


def test_the_record_is_written_in_the_one_json_form_of_run_files() -> None:
    data = {"b": [1, 2.5], "a": {"é": None}}
    assert run_rename._json_text(data) == json_text(data)
