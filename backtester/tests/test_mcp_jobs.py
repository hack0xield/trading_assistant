"""The job tools of `/mcp`: `run_backtest`, `get_job`, `list_jobs`, `cancel_job` (B4-mcp plan 2.2).

No worker runs, so a job stays `queued` unless a test sets its status in the store.
"""

import shutil
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from mcp_harness import McpApp, mcp_app
from test_mcp import BAD, SAMPLE, TOOLS, body_of, text

PROJECT = Path(__file__).resolve().parent.parent
S = f"{SAMPLE}/eurusd_h1"
WINDOW = {"strategy": S, "from": "2025-01-01", "to": "2025-12-31"}


class Jobs:
    def __init__(self, app: McpApp, db: Path) -> None:
        self.app, self.db = app, db
        self.seed = 100

    def request(self, **extra: Any) -> dict:
        """Arguments no earlier test used, so each test gets its own job."""
        self.seed += 1
        return {**WINDOW, "seed": self.seed, **extra}

    def stored(self) -> int:
        with sqlite3.connect(self.db) as c:
            return c.execute("SELECT count(*) FROM jobs").fetchone()[0]

    def set_status(self, job_id: str, status: str) -> None:
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE jobs SET status = ? WHERE job_id = ?", (status, job_id))


@contextmanager
def jobs_app(root: Path, poll_s: float) -> Iterator[Jobs]:
    configs, db = root / "strategies", root / "db" / "catalog.sqlite"
    (configs / SAMPLE).mkdir(parents=True)
    shutil.copy(PROJECT / "strategies" / SAMPLE / "eurusd_h1.json", configs / SAMPLE)
    with mcp_app(poll_s=poll_s, strategies_dir=configs, db_path=db) as app:
        yield Jobs(app, db)


@pytest.fixture(scope="module")
def jobs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Jobs]:
    with jobs_app(tmp_path_factory.mktemp("mcp-jobs"), poll_s=0.02) as found:
        yield found


def test_ac4_annotations_of_all_tools(jobs: Jobs) -> None:
    tools = {t.name: t for t in jobs.app.list_tools().tools}
    assert sorted(tools) == TOOLS
    for name, tool in tools.items():
        a = tool.annotations
        assert a is not None
        expected = (
            (False, name == "cancel_job")
            if name in ("run_backtest", "cancel_job")
            else (True, False)
        )
        assert (a.read_only_hint, a.destructive_hint) == expected, name
        assert a.open_world_hint is False, name


def test_ac8_a_job_is_what_the_endpoint_answers(jobs: Jobs) -> None:
    job = body_of(jobs.app.call("run_backtest", jobs.request(accept_short_history=True)))
    assert job["status"] == "queued" and job["from"] == "2025-01-01"
    assert job["accept_short_history"] is True and job["reused"] is False
    assert jobs.app.get(f"/api/v1/jobs/{job['job_id']}").json() == job
    listed = body_of(jobs.app.call("list_jobs", {"status": "queued", "limit": 100}))
    assert job["job_id"] in [j["job_id"] for j in listed["jobs"]]
    assert (
        listed
        == jobs.app.get("/api/v1/jobs", {"status": "queued", "limit": 100, "offset": 0}).json()
    )


def test_ac9_the_requester_is_the_header_or_admin(jobs: Jobs) -> None:
    named = jobs.app.call("run_backtest", jobs.request(), headers={"X-Requester": "tg-1001"})
    assert body_of(named)["requester"] == "tg-1001"
    assert body_of(jobs.app.call("run_backtest", jobs.request()))["requester"] == "admin"
    found = body_of(jobs.app.call("list_jobs", {"requester": "tg-1001"}))
    assert {j["requester"] for j in found["jobs"]} == {"tg-1001"}


def test_ac10_a_bad_header_stores_no_job(jobs: Jobs) -> None:
    before = jobs.stored()
    result = jobs.app.call("run_backtest", jobs.request(), headers={"X-Requester": BAD})
    assert result.is_error and text(result) == "bad X-Requester"
    assert jobs.stored() == before


def test_ac7_overrides_out_of_range_are_the_apis_detail(jobs: Jobs) -> None:
    arguments = jobs.request(overrides={"params": {"fast": 1}})
    expected = jobs.app.rest("POST", "/api/v1/jobs", json=arguments)
    assert expected.status_code == 422
    result = jobs.app.call("run_backtest", arguments)
    assert result.is_error and text(result) == expected.json()["detail"]
    assert "fast" in text(result)


def test_ac13_two_sessions_asking_while_queued_get_one_job(jobs: Jobs) -> None:
    arguments = jobs.request()
    first = body_of(jobs.app.call("run_backtest", arguments))
    second = body_of(jobs.app.call("run_backtest", arguments, headers={"X-Requester": "tg-2002"}))
    assert first["job_id"] == second["job_id"]


def test_ac12_get_job_answers_when_the_job_ends(jobs: Jobs) -> None:
    job = body_of(jobs.app.call("run_backtest", jobs.request()))
    queued = body_of(jobs.app.call("get_job", {"job_id": job["job_id"]}))
    assert queued["status"] == "queued"  # wait_seconds 0: one read
    timer = threading.Timer(0.05, jobs.set_status, (job["job_id"], "done"))
    timer.start()
    start = time.monotonic()
    done = body_of(jobs.app.call("get_job", {"job_id": job["job_id"], "wait_seconds": 30}))
    timer.join()
    assert done["status"] == "done"
    assert time.monotonic() - start < 5
    again = body_of(jobs.app.call("get_job", {"job_id": job["job_id"], "wait_seconds": 30}))
    assert again["status"] == "done"  # 6.3: ended before the call, answers at once


@pytest.mark.slow
def test_ac12_get_job_answers_the_queued_job_after_the_wait(jobs: Jobs) -> None:
    job = body_of(jobs.app.call("run_backtest", jobs.request()))
    start = time.monotonic()
    result = body_of(jobs.app.call("get_job", {"job_id": job["job_id"], "wait_seconds": 1}))
    assert result["status"] == "queued"
    assert 0.9 < time.monotonic() - start < 4


@pytest.mark.slow
def test_ac12_get_job_waits_the_whole_time_when_a_poll_is_as_long(tmp_path: Path) -> None:
    with jobs_app(tmp_path, poll_s=1.0) as slow:  # the default poll and wait_seconds 1
        job = body_of(slow.app.call("run_backtest", slow.request()))
        start = time.monotonic()
        result = body_of(slow.app.call("get_job", {"job_id": job["job_id"], "wait_seconds": 1}))
        took = time.monotonic() - start
    assert result["status"] == "queued"
    assert 0.9 < took < 4


def test_6_9_cancel_on_an_ended_job_is_a_tool_error(jobs: Jobs) -> None:
    job = body_of(jobs.app.call("run_backtest", jobs.request()))
    jobs.set_status(job["job_id"], "done")
    result = jobs.app.call("cancel_job", {"job_id": job["job_id"]})
    assert result.is_error and text(result) == f"job {job['job_id']} is done"
    fresh = body_of(jobs.app.call("run_backtest", jobs.request()))
    cancelled = body_of(jobs.app.call("cancel_job", {"job_id": fresh["job_id"]}))
    assert cancelled["status"] == "cancelled"
