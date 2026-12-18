"""The API additions of B3-live-view: `position` and `terminal_off_since` on a run and its row,
the `running` filter of the run list, and the log's sort order (AC-4, AC-13, AC-17, AC-28,
AC-29; D-4, D-6)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from api_server import api_client, unchanged
from fastapi.testclient import TestClient
from test_api_runs import METRICS, record

from backtester.adapters.storage.run_files import LiveRunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.runs.index import IndexRow
from backtester.domain.runs.log import LogRow, back_row, lost_row, run_row, terminal_off_since

T = datetime(2025, 3, 3, 9, tzinfo=UTC)
POSITION = {
    "side": "long", "volume": 0.5, "price": 1.0812, "floating_usd": -12.5,
    "as_of": "2025-03-03T09:05:00Z",
}  # fmt: skip
ID = "01JFZ00000000000000000{:04d}"
FLAT, HELD, OFF, BACK, ENDED, BACKTEST = (ID.format(n) for n in (1, 2, 3, 4, 5, 6))


def at(minutes: int) -> datetime:
    return T + timedelta(minutes=minutes)


def make(
    files: LiveRunFiles, run_id: str, status: str, position: dict | None, rows: list,
    open_positions: dict | None = None,
) -> dict:  # fmt: skip
    body = record(run_id) | {"mode": "live", "status": status}
    body["live"] = {
        "warmup_from": "2025-02-01", "started_utc": "2025-03-03T09:00:00Z", "ended_utc": None,
        "ended": None, "error": None, "magic": 7, "position": position,
        "open_positions": open_positions,
    }  # fmt: skip
    files.create(run_id, body)
    (files.root / run_id / "metrics.json").write_text(json.dumps(METRICS), encoding="utf-8")
    files.write_log(run_id, rows)
    return body


def index_row(run_id: str, body: dict) -> IndexRow:
    return IndexRow(
        run_id, f"2026-12-07T10:{run_id[-2:]}:00Z", "sample_ma_cross", "eurusd_h1", "EURUSD", "M1",
        "2025-03-03", "2025-03-03", "admin", run_id[-2:] * 32, 0, 0.0,
        run_mode=body.get("mode", "backtest"), run_status=body["status"],
    )  # fmt: skip


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    """Five live runs and a backtest, one app over them; the tests only read (AC-16)."""
    root = tmp_path_factory.mktemp("live_view")
    runs, db = root / "runs", root / "db" / "i.sqlite3"
    runs.mkdir()
    files, index = LiveRunFiles(runs), SqliteRunIndex(db)
    started = [run_row(at(0), "started")]
    made = {
        FLAT: make(files, FLAT, "running", None, started),
        HELD: make(files, HELD, "running", POSITION, started),
        OFF: make(files, OFF, "running", None, [*started, lost_row(at(3), "no answer")]),
        BACK: make(
            files, BACK, "running", None,
            [*started, lost_row(at(3), "x"), back_row(at(6), 3)],
        ),
        ENDED: make(files, ENDED, "stopped", POSITION, [lost_row(at(3), "x")]),
    }  # fmt: skip
    for run_id, body in made.items():
        index.add(index_row(run_id, body))
    index.add(index_row(BACKTEST, {"status": "done"}))
    index.close()
    with unchanged(root):
        yield api_client(runs_dir=runs, db_path=db)


OFF_SINCE = "2025-03-03T09:03:00Z"


def test_ac_17_ac_28_running_runs_hold_position_and_terminal_off_since(
    client: TestClient,
) -> None:
    def run(run_id: str) -> dict:
        data = client.get(f"/api/v1/runs/{run_id}").json()
        return {"position": data["position"], "terminal_off_since": data["terminal_off_since"]}

    assert run(FLAT) == {"position": None, "terminal_off_since": None}
    assert run(HELD) == {"position": POSITION, "terminal_off_since": None}
    assert run(OFF) == {"position": None, "terminal_off_since": OFF_SINCE}
    assert run(BACK) == {"position": None, "terminal_off_since": None}
    assert run(ENDED) == {"position": None, "terminal_off_since": None}  # not running (D-4)

    rows = {r["run_id"]: r for r in client.get("/api/v1/runs").json()["runs"]}
    assert rows[HELD]["position"] == POSITION and rows[HELD]["terminal_off_since"] is None
    assert rows[OFF]["terminal_off_since"] == OFF_SINCE and rows[OFF]["position"] is None
    assert rows[BACK]["terminal_off_since"] is None
    assert rows[ENDED]["position"] is None and rows[ENDED]["terminal_off_since"] is None
    assert rows[BACKTEST]["position"] is None and rows[BACKTEST]["terminal_off_since"] is None


def test_ac_29_the_running_filter(client: TestClient) -> None:
    def ids(query: str) -> set[str]:
        return {r["run_id"] for r in client.get(f"/api/v1/runs?{query}").json()["runs"]}

    every = {FLAT, HELD, OFF, BACK, ENDED, BACKTEST}
    assert ids("running=true") == {FLAT, HELD, OFF, BACK}
    assert ids("running=false") == {ENDED, BACKTEST}
    assert ids("") == every
    body = client.get("/api/v1/runs?running=false&limit=1").json()
    assert body["total"] == 2 and len(body["runs"]) == 1
    assert client.get("/api/v1/runs?running=true&status=stopped").json()["total"] == 0


def test_ac_4_the_log_newest_first_with_sort_desc(client: TestClient) -> None:
    shown = client.get(f"/api/v1/runs/{OFF}/log").json()["log"]
    assert [r["time"] for r in shown] == ["2025-03-03T09:00:00Z", OFF_SINCE]
    newest = client.get(f"/api/v1/runs/{OFF}/log?sort=desc&limit=1").json()
    assert [r["time"] for r in newest["log"]] == [OFF_SINCE]
    assert newest["total"] == 2


def test_ac_13_the_status_rule_over_the_run_rows() -> None:
    def row(minutes: int, source: str, message: str) -> LogRow:
        return LogRow(at(minutes), "info", source, message, None, None, None)

    lost = lost_row(at(3), "x")
    assert terminal_off_since([lost]) == at(3)
    assert terminal_off_since([lost, back_row(at(5), 2)]) is None
    assert terminal_off_since([lost, run_row(at(5), "resumed")]) is None
    assert terminal_off_since([lost, run_row(at(5), "started")]) is None
    assert terminal_off_since([lost, back_row(at(5), 2), lost_row(at(8), "y")]) == at(8)
    assert terminal_off_since([lost, row(4, "execution", "MT5 answers again after 1 m.")]) == at(3)
    assert terminal_off_since([]) is None


OPEN = {"count": 3, "floating_usd": -7.25, "as_of": "2025-03-03T09:05:00Z"}


def test_ip_ac53_ip_ac54_ip_ac55_open_positions_of_a_running_hedging_run(tmp_path: Path) -> None:
    runs, db = tmp_path / "runs", tmp_path / "db" / "i.sqlite3"
    runs.mkdir()
    files, index = LiveRunFiles(runs), SqliteRunIndex(db)
    held, flat, ended = ID.format(11), ID.format(12), ID.format(13)
    made = {}
    for run_id, status, open_positions in ((held, "running", OPEN), (flat, "running", None),
                                           (ended, "stopped", OPEN)):  # fmt: skip
        body = make(files, run_id, status, None, [run_row(at(0), "started")], open_positions)
        made[run_id] = body
        index.add(index_row(run_id, body))
    index.close()
    client = api_client(runs_dir=runs, db_path=db)

    got = {r: client.get(f"/api/v1/runs/{r}").json() for r in made}
    assert got[held]["open_positions"] == OPEN and got[held]["position"] is None
    assert got[flat]["open_positions"] is None
    assert got[ended]["open_positions"] is None
    rows = {r["run_id"]: r for r in client.get("/api/v1/runs").json()["runs"]}
    assert rows[held]["open_positions"] == OPEN
    assert rows[flat]["open_positions"] is None and rows[ended]["open_positions"] is None
    since = client.get(f"/api/v1/runs/{held}/summary", params={"since": "2025-03-03T00:00:00Z"})
    assert since.json()["since"]["open_positions"] == OPEN
    quiet = client.get(f"/api/v1/runs/{flat}/summary", params={"since": "2025-03-03T00:00:00Z"})
    assert quiet.json()["since"]["open_positions"] is None
