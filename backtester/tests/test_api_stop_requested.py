"""`stop_requested` on a run, its list row and the update stream (B3-live-launcher AC-32, D-5)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from api_server import api_client
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_api_live_view import at, index_row, make
from test_api_stream import LIVE, Script, messages

from backtester.adapters.storage.live_runs import SqliteLiveRuns, stop_requests
from backtester.adapters.storage.run_files import LiveRunFiles, RunReader
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.runs.log import run_row
from backtester.entrypoints.api_stream import stream_router

ID = "01JFZ0000000000000000{:05d}"
ASKED, QUIET, ENDED, NOROW = (ID.format(n) for n in (1, 2, 3, 4))
ASKED_AT = datetime(2025, 3, 3, 9, 30, 15, 250000, tzinfo=UTC)
KEEP = "2025-03-03T09:30:15Z"


def new_row(live: SqliteLiveRuns, run_id: str, now: datetime) -> None:
    live.create(
        run_id, mode="live", config={}, name="ma", requester="admin", warmup_from="2025-02-01",
        login=7, server="S", seed=3, now=now,
    )  # fmt: skip


def test_ac_32_a_running_run_with_a_stop_request_shows_its_time(tmp_path: Path) -> None:
    runs, db = tmp_path / "runs", tmp_path / "db" / "i.sqlite3"
    runs.mkdir()
    files, index = LiveRunFiles(runs), SqliteRunIndex(db)
    for run_id, status in ((ASKED, "running"), (QUIET, "running"), (ENDED, "stopped"),
                           (NOROW, "running")):  # fmt: skip
        body = make(files, run_id, status, None, [run_row(at(0), "started")])
        index.add(index_row(run_id, body))
    index.close()

    # no `live_runs` table yet: nothing is asked and no file or table is created
    assert stop_requests(db, [ASKED]) == {}
    assert stop_requests(tmp_path / "none.sqlite3", [ASKED]) == {}
    assert not (tmp_path / "none.sqlite3").exists()
    client = api_client(runs_dir=runs, db_path=db)
    assert client.get(f"/api/v1/runs/{ASKED}").json()["stop_requested"] is None

    live = SqliteLiveRuns(db)
    for run_id in (ASKED, QUIET, ENDED):
        new_row(live, run_id, at(0))
        live.claim(run_id, at(1))
    assert live.request_stop(ASKED, True, ASKED_AT)
    assert live.request_stop(ENDED, False, ASKED_AT)
    live.finish(ENDED, "stopped", None, at(40))  # a request of a run that ended is not shown
    live.close()

    def shown(run_id: str) -> str | None:
        return client.get(f"/api/v1/runs/{run_id}").json()["stop_requested"]

    assert [shown(r) for r in (ASKED, QUIET, ENDED, NOROW)] == [KEEP, None, None, None]
    assert stop_requests(db, [ASKED, QUIET, ENDED]) == {ASKED: KEEP}
    rows = {r["run_id"]: r for r in client.get("/api/v1/runs").json()["runs"]}
    assert {k: v["stop_requested"] for k, v in rows.items()} == {
        ASKED: KEEP, QUIET: None, ENDED: None, NOROW: None,
    }  # fmt: skip

    # the update stream sends a message when only the request changes, and holds it
    live = SqliteLiveRuns(db)
    new_row(live, LIVE, at(0))
    live.claim(LIVE, at(1))
    body = make(files, LIVE, "running", None, [run_row(at(0), "started")])

    def ask() -> None:  # the wait runs in the app's thread, which needs its own connection
        other = SqliteLiveRuns(db)
        other.request_stop(LIVE, False, ASKED_AT)
        other.close()

    def end() -> None:
        files.seal(LIVE, body | {"status": "stopped"})

    nothing = lambda: None  # noqa: E731
    script = Script([nothing, ask, nothing, end])
    app = FastAPI()
    app.include_router(stream_router(RunReader(runs), db, wait=script.wait, clock=script.clock))
    with TestClient(app) as c:
        events = messages(c.get(f"/api/v1/runs/{LIVE}/stream").text)
    live.close()
    data = [e for e in events if isinstance(e, dict)]
    assert [(e["status"], e["stop_requested"]) for e in data] == [
        ("running", None), ("running", KEEP), ("stopped", None),
    ]  # fmt: skip
