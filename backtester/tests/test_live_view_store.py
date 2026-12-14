"""What a live or signal run stores for the viewer: its open position in `record.json` and its
outage rows as they happen (B3-live-view AC-13, AC-17, AC-28)."""

from __future__ import annotations

from pathlib import Path

import pyarrow.parquet as pq
import pytest
from test_live_resume import Rig
from test_live_run import RUN_ID, scripted, utc

from backtester.adapters.storage.run_files import LiveRunFiles
from backtester.app.live import fail_stored
from backtester.domain.runs.log import LogRow

BUY, CLOSE = utc(2025, 1, 6, 9, 2), utc(2025, 1, 6, 9, 4)


@pytest.fixture
def rig() -> Rig:
    return Rig(stop_at=utc(2025, 1, 6, 9, 6))


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_ac_17_the_record_holds_the_open_position_while_it_is_open(rig: Rig, mode: str) -> None:
    rig.go(scripted({BUY: ["buy"], CLOSE: ["close"]}), mode)
    positions = [w.record["live"]["position"] for w in rig.runs.writes[RUN_ID]]
    held = [p for p in positions if p is not None]
    assert held and positions[0] is None  # flat before the buy
    p = held[0]
    assert set(p) == {"side", "volume", "price", "floating_usd", "as_of"}
    assert p["side"] == "long" and p["volume"] > 0
    assert isinstance(p["floating_usd"], float)
    write = next(w for w in rig.runs.writes[RUN_ID] if w.record["live"]["position"] is not None)
    assert write.record["live"]["position"]["as_of"] == write.record["period"]["end_utc"]
    assert positions[-1] is None  # closed again


def test_ac_17_a_sealed_record_holds_no_position(rig: Rig) -> None:
    rig.go(scripted({BUY: ["buy"]}))  # the run ends with the position open
    assert any(w.record["live"]["position"] for w in rig.runs.writes[RUN_ID])
    assert rig.runs.sealed[RUN_ID]["live"]["position"] is None


def test_ac_17_a_run_failed_on_resume_is_sealed_with_no_position(rig: Rig) -> None:
    rig.start(scripted({BUY: ["buy"]}), crash_at=utc(2025, 1, 6, 9, 4, 30))
    stored = rig.runs.load(RUN_ID)
    assert stored.record["live"]["position"] is not None  # it crashed with the position open
    fail_stored(stored, RUN_ID, "boom", runs=rig.runs, index=rig.index, now=utc(2025, 1, 6, 9, 10))
    sealed = rig.runs.sealed[RUN_ID]
    assert sealed["live"]["position"] is None


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_ac_13_the_lost_and_back_rows_are_stored_when_they_happen(rig: Rig, mode: str) -> None:
    rig.down(utc(2025, 1, 6, 9, 2, 10), utc(2025, 1, 6, 9, 4, 30))
    rig.go(scripted({}), mode)
    writes = rig.runs.log_writes[RUN_ID]
    assert len(writes) == 2
    lost, back = (
        [r for r in rows if r.source == "run" and r.message.startswith("MT5 ")] for rows in writes
    )
    assert len(lost) == 1 and lost[0].message.startswith("MT5 has not answered")
    assert [r.message.split(" ")[1] for r in back] == ["has", "answers"]
    times = [r.time_utc for r in writes[1]]
    assert times == sorted(times)


def test_ac_13_write_log_replaces_the_log_file_alone(tmp_path: Path) -> None:
    files = LiveRunFiles(tmp_path)
    run_id = "01JH0000000000000000000001"
    files.create(run_id, {"status": "running"})
    before = {p.name: p.read_bytes() for p in (tmp_path / run_id).iterdir()}
    row = LogRow(utc(2025, 1, 6, 9, 3), "warning", "run", "MT5 has not answered", None, None, None)
    files.write_log(run_id, [row])
    after = {p.name: p.read_bytes() for p in (tmp_path / run_id).iterdir()}
    assert {k for k in before if before[k] != after[k]} == {"log.parquet"}
    table = pq.read_table(tmp_path / run_id / "log.parquet")
    assert table.column("message").to_pylist() == [row.message]
