"""The real worker and its children on the `bridge` fixture (B4-jobs AC-8, AC-10, AC-13, AC-14,
AC-25, AC-29, plan 1.4)."""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import RunningBridge
from test_bt_run import Paths, prepare, rates
from test_job_run import submit, with_calendar

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.jobs.jobs import Job

pytestmark = pytest.mark.slow


def wait_for(check: Callable[[], bool], timeout: float) -> float:
    """Seconds until `check` held; fails after `timeout`."""
    start = time.monotonic()
    while not check():
        assert time.monotonic() - start < timeout, "condition not reached"
        time.sleep(0.05)
    return time.monotonic() - start


class Project:
    def __init__(self, paths: Paths, worker: subprocess.Popen, log: Path) -> None:
        self.paths = paths
        self.worker = worker
        self.log = log
        self.store = SqliteJobs(paths.db)

    def job(self, job_id: str) -> Job:
        job = self.store.get(job_id)
        assert job is not None
        return job

    def ended(self, job_id: str, timeout: float = 30.0) -> Job:
        wait_for(lambda: self.job(job_id).status not in ("queued", "running"), timeout)
        return self.job(job_id)

    def child_pid(self) -> int:
        pid = self.worker.pid
        children = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
        assert len(children) == 1
        return int(children[0])

    def leftovers(self) -> list[str]:
        partial = self.paths.runs / ".partial"
        staged = sorted(p.name for p in partial.iterdir()) if partial.is_dir() else []
        return [f.name for f in self.paths.run_folders()] + staged

    def events(self) -> list[dict]:
        lines = self.log.read_text().splitlines()
        return [json.loads(line) for line in lines if line.startswith("{")]


@pytest.fixture
def project(
    tmp_path: Path, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Project]:
    p = Paths(tmp_path)
    prepare(p, monkeypatch, bridge.url)
    monkeypatch.setenv("JOB_WORKERS", "2")
    bridge.fake.symbols["GBPUSD.zz"] = dict(bridge.fake.symbols["EURUSD"])
    bridge.fake.rates["EURUSD"] = rates()
    with_calendar(p)
    log = tmp_path / "worker.log"
    with log.open("w") as err:
        worker = subprocess.Popen(
            [sys.executable, "-m", "backtester.entrypoints.worker"], stderr=err, cwd=tmp_path
        )
    project = Project(p, worker, log)
    try:
        wait_for(lambda: project.store.last_heartbeat() is not None, 10)
        yield project
    finally:
        worker.send_signal(signal.SIGTERM)
        try:
            worker.wait(timeout=10)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait()
        project.store.close()
        bridge.fake.delay = 0.0
        # A request in flight answers a closed socket; wait for it (INSIGHTS 2026-12-08).
        for t in threading.enumerate():
            if getattr(getattr(t, "_target", None), "__name__", "") == "process_request_thread":
                t.join(timeout=5)


def test_a_job_is_stored_then_a_second_one_reuses_it(project: Project) -> None:
    submit(project.paths, "J1")
    assert wait_for(lambda: project.job("J1").status != "queued", 5) < 2.0  # AC-8, 7.1

    job = project.ended("J1")
    assert (job.status, job.reused, job.error) == ("done", False, None)
    assert job.run_id == job.attempt_run_id
    assert job.link == f"http://localhost:8000/runs/{job.run_id}"
    assert project.leftovers() == [job.run_id]
    index = SqliteRunIndex(project.paths.db)
    assert index.ids() == {job.run_id}
    index.close()

    submit(project.paths, "J2")  # J1 is over, so a new job (edge case 6.3)
    again = project.ended("J2")
    assert (again.status, again.run_id, again.reused) == ("done", job.run_id, True)
    assert project.leftovers() == [job.run_id]

    ends = [(e["event"], e["job_id"], e["run_id"]) for e in project.events() if "job_id" in e]
    assert ends == [
        ("job_started", "J1", job.attempt_run_id),
        ("job_ended", "J1", job.run_id),
        ("job_started", "J2", again.attempt_run_id),
        ("job_ended", "J2", job.run_id),
    ]


def test_cancel_stops_a_running_job_within_5_s(project: Project, bridge: RunningBridge) -> None:
    bridge.fake.delay = 1.0  # every terminal call takes 1 s
    submit(project.paths, "J1")
    wait_for(lambda: project.job("J1").status == "running", 5)
    time.sleep(1.0)  # the child is waiting on the bridge
    _, outcome = project.store.cancel("J1", datetime.now(UTC))
    assert outcome == "requested"
    took = wait_for(lambda: project.job("J1").status != "running", 10)
    assert took < 5.0
    assert project.job("J1").status == "cancelled"
    assert project.leftovers() == []


def test_a_child_killed_by_the_kernel_crashed(project: Project, bridge: RunningBridge) -> None:
    bridge.fake.delay = 1.0
    submit(project.paths, "J1")
    wait_for(lambda: project.job("J1").status == "running", 5)
    wait_for(lambda: Path(f"/proc/{project.worker.pid}/task/{project.worker.pid}/children")
             .read_text().strip() != "", 5)  # fmt: skip
    os.kill(project.child_pid(), signal.SIGKILL)
    job = project.ended("J1", 10)
    assert (job.status, job.error_code, job.error) == (
        "failed", "crashed", "killed (exit 137): out of memory?",
    )  # fmt: skip
    assert project.leftovers() == []


def test_the_worker_imports_no_pyarrow() -> None:
    code = (
        "import sys, backtester.entrypoints.worker; "
        "print(sorted(m for m in sys.modules if m.split('.')[0] == 'pyarrow' "
        "or m.startswith('backtester.app')))"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout == "[]\n"
