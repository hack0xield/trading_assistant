"""`DELETE /api/v1/strategies/{type}/{name}`: a saved config goes with every run stored under it
(B6-open-access AC-9–AC-12, AC-18, AC-19, AC-24, 7.2). Failures come from real file permissions,
so the AC-24 test skips as root."""

import io
import json
import logging
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from api_server import api_client
from fastapi.testclient import TestClient
from test_api_runs import BARS, METRICS, QUALITY, TRADES, record

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.run_files import RunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.jobs.jobs import NewJob
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.index import IndexRow
from backtester.entrypoints.api import JsonLogFormatter

SAMPLE = Path(__file__).resolve().parent.parent / "strategies/sample_ma_cross/eurusd_h1.json"
TYPE = "sample_ma_cross"
URL = f"/api/v1/strategies/{TYPE}"
T0 = datetime(2026, 12, 14, 10, tzinfo=UTC)
R1, R2, R3 = (f"01JFZ{n:021d}" for n in (1, 2, 3))
OTHER_RUN, REPO_RUN = f"01JFZ{4:021d}", f"01JFZ{5:021d}"

as_root = pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")


def config() -> dict:
    return json.loads(SAMPLE.read_text())


class Rig:
    def __init__(self, tmp_path: Path) -> None:
        self.runs, self.db = tmp_path / "runs", tmp_path / "db" / "i.sqlite3"
        self.image, self.saved = tmp_path / "image", tmp_path / "saved"
        (self.image / TYPE).mkdir(parents=True)
        shutil.copy(SAMPLE, self.image / TYPE / "eurusd_h1.json")
        index = SqliteRunIndex(self.db)
        self.api: TestClient = api_client(
            runs_dir=self.runs, db_path=self.db, strategies_dir=self.image,
            saved_strategies_dir=self.saved,
        )  # fmt: skip
        assert self.api.post(f"{URL}/my_copy", json=config()).status_code == 201
        # The runs of `my_copy`, one run saved under another name, one of a repository config.
        for run_id, name, sha in (
            (R1, "my_copy", "1"), (R2, "my_copy", "2"), (R3, "my_copy", "3"),
            (OTHER_RUN, "my_copy_2", "4"), (REPO_RUN, "eurusd_h1", "5"),
        ):  # fmt: skip
            self.add(run_id, name, sha, index)
        index.close()

    def add(self, run_id: str, name: str, sha: str, index: SqliteRunIndex | None = None) -> None:
        """A stored run of config `name`; through `index` when given, else its own connection."""
        RunFiles(self.runs).write(
            run_id, record(run_id), METRICS, TRADES, {Timeframe.H1: BARS}, [], QUALITY, [], []
        )
        own = index is None
        if index is None:
            index = SqliteRunIndex(self.db)
        index.add(
            IndexRow(
                run_id,
                "2026-12-07T10:00:00Z",
                TYPE,
                name,
                "EURUSD",
                "H1",
                "2025-03-03",
                "2025-03-03",
                "admin",
                sha * 64,
                2,
                50.0,
            )  # fmt: skip
        )
        if own:
            index.close()

    def job(
        self, job_id: str, *, name: str = "my_copy", running: bool = False,
        save_as: str | None = None,
    ) -> None:  # fmt: skip
        """A job of `name`, `queued` or claimed `running`; the oldest queued one is claimed."""
        jobs = SqliteJobs(self.db)
        try:
            new = NewJob(job_id, TYPE, name, {"j": job_id}, "2025-03-03", "2025-03-03", 0,
                         False, "admin", T0)  # fmt: skip
            jobs.submit(new, None, T0)
            if running:
                assert jobs.claim_next(T0, 10) is not None
            if save_as is not None:
                jobs.set_save_as(job_id, save_as)
        finally:
            jobs.close()

    def listed(self) -> list[str]:
        return sorted(r["run_id"] for r in self.api.get("/api/v1/runs").json()["runs"])

    def names(self) -> list[str]:
        [ma] = [t for t in self.api.get("/api/v1/strategies").json()["types"] if t["type"] == TYPE]
        return [s["name"] for s in ma["strategies"]]

    def files(self) -> list[str]:
        return sorted(str(p.relative_to(self.saved)) for p in self.saved.rglob("*") if p.is_file())


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


BAD_PATHS = [(TYPE, "nope"), (TYPE, "%2E%2E"), ("%2E%2E", "my_copy"), ("Bad-Type", "my_copy"),
             ("nope_type", "my_copy"), (TYPE, "My_Copy")]  # fmt: skip


def test_ac10_ac11_ac19_a_refused_delete_changes_nothing(rig: Rig) -> None:
    """One client for every refusal: each answers before anything is removed."""
    before = (rig.files(), rig.listed(), rig.names())
    assert before[0] == [f"{TYPE}/my_copy.json"]
    # AC-10: a repository config.
    r = rig.api.delete(f"{URL}/eurusd_h1")
    assert r.status_code == 409
    assert "sample_ma_cross/eurusd_h1" in r.json()["detail"]
    assert (rig.image / TYPE / "eurusd_h1.json").is_file()
    assert rig.api.get(f"{URL}/eurusd_h1").status_code == 200
    assert REPO_RUN in rig.listed()
    # AC-11, 6.12: an unknown name or a bad path.
    for type_, name in BAD_PATHS:
        r = rig.api.delete(f"/api/v1/strategies/{type_}/{name}")
        assert r.status_code == 404, (type_, name)
        assert (rig.files(), rig.listed(), rig.names()) == before, (type_, name)
    r = rig.api.delete(f"{URL}/no%0Ame")
    assert (r.status_code, r.json()) == (404, {"detail": f"no strategy config {TYPE}/no\\x0ame"})
    # AC-19: a running job of another name saving as this one, then also a queued job of it.
    rig.job("J1", name="eurusd_h1", running=True, save_as="my_copy")
    r = rig.api.delete(f"{URL}/my_copy")
    assert (r.status_code, "J1" in r.json()["detail"]) == (409, True)
    rig.job("J2")
    r = rig.api.delete(f"{URL}/my_copy")
    assert r.status_code == 409
    assert "J1" in r.json()["detail"] and "J2" in r.json()["detail"]
    assert (rig.files(), rig.listed(), rig.names()) == before


def test_ac9_ac12_ac18_7_2_a_delete_removes_the_runs_and_the_file_and_logs_them(rig: Rig) -> None:
    rig.job("J1", save_as="other_name")  # AC-19: a job of the name saved as another does not block
    assert rig.names() == ["eurusd_h1", "my_copy", "my_copy_2"]
    assert rig.listed() == sorted([R1, R2, R3, OTHER_RUN, REPO_RUN])
    # 7.2: the JSON log handler `create_app` installs, as under uvicorn; no level is raised here.
    handlers = logging.getLogger().handlers
    [handler] = [h for h in handlers if isinstance(h.formatter, JsonLogFormatter)]
    assert isinstance(handler, logging.StreamHandler)
    out = io.StringIO()
    stream = handler.setStream(out)
    try:
        r = rig.api.delete(f"{URL}/my_copy")
    finally:
        handler.setStream(stream)
    assert (r.status_code, r.content) == (204, b"")
    # AC-9, AC-12: the file and the runs of the name go, nothing else does.
    assert rig.api.get(f"{URL}/my_copy").status_code == 404
    assert rig.files() == []
    assert rig.names() == ["eurusd_h1", "my_copy_2"]  # the name is in the strategy list no more
    for run_id in (R1, R2, R3):
        assert rig.api.get(f"/api/v1/runs/{run_id}").status_code == 404
        assert not (rig.runs / run_id).exists() and not (rig.runs / ".partial" / run_id).exists()
    assert rig.listed() == sorted([OTHER_RUN, REPO_RUN])
    for run_id in (OTHER_RUN, REPO_RUN):
        assert rig.api.get(f"/api/v1/runs/{run_id}").status_code == 200
    lines = [json.loads(s) for s in out.getvalue().splitlines()]
    [line] = [s for s in lines if s["logger"] == "backtester.entrypoints.api_configs"]
    assert line["level"] == "INFO"
    assert json.loads(line["message"]) == {"config": f"{TYPE}/my_copy", "run_ids": [R1, R2, R3]}
    # AC-18: a save under the deleted name answers 201, with no runs.
    r = rig.api.post(f"{URL}/my_copy", json=config())
    assert r.status_code == 201
    [ma] = [t for t in rig.api.get("/api/v1/strategies").json()["types"] if t["type"] == TYPE]
    [again] = [s for s in ma["strategies"] if s["name"] == "my_copy"]
    assert (again["runs"], again["saved"]) == (0, True)
    assert rig.api.get("/api/v1/runs", params={"strategy": "my_copy"}).json()["total"] == 0


@as_root
def test_ac24_a_run_that_cannot_be_deleted_gives_500_and_a_repeat_finishes(rig: Rig) -> None:
    locked = rig.runs / R2 / "locked"
    locked.mkdir()
    (locked / "file").write_text("x")
    locked.chmod(0o555)  # the run moves to `.partial/`, but its files can't be removed
    moved = rig.runs / ".partial" / R2 / "locked"
    try:
        r = rig.api.delete(f"{URL}/my_copy")
        assert r.status_code == 500
        assert r.json()["detail"].startswith(f"delete failed: run {R2}: ")
        assert rig.files() == [f"{TYPE}/my_copy.json"]  # the file stays
        assert rig.api.get(f"{URL}/my_copy").status_code == 200
        assert (rig.runs / R3).is_dir() and R3 in rig.listed()  # the later run stays
        assert R1 not in rig.listed()
    finally:
        moved.chmod(0o755)
    r = rig.api.delete(f"{URL}/my_copy")
    assert r.status_code == 204
    assert rig.files() == [] and rig.listed() == sorted([OTHER_RUN, REPO_RUN])
