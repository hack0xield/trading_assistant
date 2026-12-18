"""`POST /api/v1/strategies/{type}/{name}` (B4-launcher AC-30, AC-32–AC-35; run-origin-2026-12-13
AC-14, AC-17–AC-20, AC-26, 6.11, 6.14)."""

import json
import os
import shutil
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from api_server import api_client, unchanged
from fastapi.testclient import TestClient
from test_api_runs import BARS, METRICS, QUALITY, TRADES, record

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.run_files import RunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.jobs.jobs import JobStatus, NewJob
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.index import index_row
from backtester.domain.runs.origin import renamed_record

SAMPLE = Path(__file__).resolve().parent.parent / "strategies/sample_ma_cross/eurusd_h1.json"
URL = "/api/v1/strategies/sample_ma_cross"


@pytest.fixture
def saved(tmp_path: Path) -> Path:
    return tmp_path / "saved"


def make_client(root: Path, saved: Path) -> TestClient:
    image = root / "image"
    (image / "sample_ma_cross").mkdir(parents=True)
    shutil.copy(SAMPLE, image / "sample_ma_cross" / "eurusd_h1.json")
    db = root / "db" / "i.sqlite3"
    SqliteRunIndex(db).close()
    return api_client(db_path=db, strategies_dir=image, saved_strategies_dir=saved)


@pytest.fixture
def client(tmp_path: Path, saved: Path) -> TestClient:
    return make_client(tmp_path, saved)


@pytest.fixture(scope="module")
def idle(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[TestClient, Path]]:
    """One app for the tests whose request is refused: nothing may be stored (AC-16)."""
    root = tmp_path_factory.mktemp("save")
    saved = root / "saved"
    app = make_client(root, saved)
    with unchanged(root):
        yield app, saved


def config() -> dict:
    return json.loads(SAMPLE.read_text())


def files(saved: Path) -> list[str]:
    return sorted(str(p.relative_to(saved)) for p in saved.rglob("*") if p.is_file())


def test_ac30_a_saved_config_is_listed_read_and_run(client: TestClient, saved: Path) -> None:
    r = client.post(f"{URL}/my_copy", json=config())
    assert (r.status_code, r.json()) == (201, {"config": "strategies/sample_ma_cross/my_copy.json"})
    types = client.get("/api/v1/strategies").json()["types"]
    rows = {s["name"]: s for t in types for s in t["strategies"]}
    assert rows["my_copy"] == {
        "name": "my_copy",
        "config": "strategies/sample_ma_cross/my_copy.json",
        "runs": 0,
        "tier": "untested",
        "saved": True,
    }
    assert client.get(f"{URL}/my_copy").json() == config()
    job = client.post(
        "/api/v1/jobs",
        json={"strategy": "sample_ma_cross/my_copy", "from": "2025-03-03", "to": "2025-03-07"},
    )
    assert job.status_code == 201
    assert job.json()["strategy"] == "sample_ma_cross/my_copy"
    assert files(saved) == ["sample_ma_cross/my_copy.json"]


RULE = ": must match ^[a-z0-9][a-z0-9_]{0,63}$"
BAD_NAMES = [
    ("", 404, "Not Found"),  # an empty name is no route
    ("Upper", 422, "name Upper" + RULE),
    ("_x", 422, "name _x" + RULE),
    ("a-b", 422, "name a-b" + RULE),
    ("a.b", 422, "name a.b" + RULE),
    ("a b", 422, "name a b" + RULE),
    ("x" * 65, 422, "name " + "x" * 65 + RULE),
    ("a%00b", 422, "name a\\x00b" + RULE),
    ("é", 422, "name é" + RULE),
]


def test_ac32_a_bad_name_answers_422_and_stores_nothing(idle: tuple[TestClient, Path]) -> None:
    client, saved = idle
    for name, status, detail in BAD_NAMES:
        r = client.post(f"{URL}/{name}", json=config())
        assert (r.status_code, r.json()["detail"]) == (status, detail), name
        assert not saved.exists() or files(saved) == [], name


def test_ac32_a_name_of_64_characters_is_fine(client: TestClient) -> None:
    assert client.post(f"{URL}/{'x' * 64}", json=config()).status_code == 201


def test_ac32_traversal_in_a_name_or_type_builds_no_path(idle: tuple[TestClient, Path]) -> None:
    client, saved = idle
    for url in (f"{URL}/..%2Fevil", "/api/v1/strategies/..%2Fx/a", "/api/v1/strategies/nope/a"):
        assert client.post(url, json=config()).status_code in (404, 422)
    assert not saved.exists() or files(saved) == []


def test_ac33_an_existing_name_answers_409_in_the_image_and_saved(
    client: TestClient, saved: Path
) -> None:
    r = client.post(f"{URL}/eurusd_h1", json=config() | {"risk": {"volume": 2.0}})
    assert r.status_code == 409
    assert "sample_ma_cross/eurusd_h1" in r.json()["detail"]
    assert files(saved) == []
    assert client.post(f"{URL}/mine", json=config()).status_code == 201
    first = (saved / "sample_ma_cross" / "mine.json").read_text()
    again = client.post(f"{URL}/mine", json=config() | {"risk": {"volume": 2.0}})
    assert again.status_code == 409
    assert (saved / "sample_ma_cross" / "mine.json").read_text() == first


def test_ac34_a_config_failing_its_schema_answers_422_naming_the_field(
    idle: tuple[TestClient, Path],
) -> None:
    client, saved = idle
    bad = config() | {"risk": {"volume": "lots"}}
    r = client.post(f"{URL}/bad", json=bad)
    assert r.status_code == 422
    assert "risk" in r.json()["detail"]
    other = client.post(f"{URL}/bad", json=config() | {"type": "zeta"})
    assert other.status_code == 422
    assert client.post(f"{URL}/bad", json=[1]).status_code == 422
    assert not saved.exists() or files(saved) == []


def test_ac35_the_image_file_is_listed_once_and_read(client: TestClient, saved: Path) -> None:
    (saved / "sample_ma_cross").mkdir(parents=True)
    (saved / "sample_ma_cross" / "eurusd_h1.json").write_text('{"type": "other"}')
    types = client.get("/api/v1/strategies").json()["types"]
    names = [s["name"] for t in types if t["type"] == "sample_ma_cross" for s in t["strategies"]]
    assert names.count("eurusd_h1") == 1
    assert client.get(f"{URL}/eurusd_h1").json() == config()


# run-origin-2026-12-13: Save as config… renames the run (AC-14, AC-17–AC-20, AC-26, D-3)

A = "01JFZ0000000000000000004AB"  # same record as B
B = "01JFZ0000000000000000004CD"
C = "01JFZ0000000000000000004EF"  # another record
MISSING = "01JFZ0000000000000000004ZZ"
T0 = datetime(2026, 12, 13, 10, tzinfo=UTC)

as_root = pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")


def run_record(run_id: str) -> dict:
    out = record(run_id)
    out["strategy"]["name"] = "eurusd_h1"
    out["seed"] = 1 if run_id == C else 0
    return out


@dataclass
class Rig:
    api: TestClient
    runs: Path
    db: Path
    saved: Path

    def record(self, run_id: str) -> dict:
        return json.loads((self.runs / run_id / "record.json").read_text())

    def row(self, run_id: str) -> tuple:
        con = sqlite3.connect(self.db)
        try:
            return con.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        finally:
            con.close()

    def counts(self) -> dict[str, tuple[int, str]]:
        types = self.api.get("/api/v1/strategies").json()["types"]
        [ma] = [t for t in types if t["type"] == "sample_ma_cross"]
        return {s["name"]: (s["runs"], s["tier"]) for s in ma["strategies"]}

    def listed(self, name: str) -> list[str]:
        body = self.api.get(f"/api/v1/runs?strategy={name}").json()
        return sorted(r["run_id"] for r in body["runs"])

    def save(self, name: str, query: str = "") -> httpx.Response:
        return self.api.post(f"{URL}/{name}{query}", json=config())

    def job(self, job_id: str, status: JobStatus | None, run_id: str | None = None) -> None:
        """A job of `eurusd_h1` left `queued`, or set `running` and maybe ended `status`; the
        oldest queued job is the one claimed, so no other job may be left queued before."""
        jobs = SqliteJobs(self.db)
        try:
            new = NewJob(job_id, "sample_ma_cross", "eurusd_h1", {"j": job_id}, "2025-03-03",
                         "2025-03-03", 0, False, "admin", T0)  # fmt: skip
            jobs.submit(new, None, T0)
            if status is not None:
                assert jobs.claim_next(T0, 10) is not None
                if status != JobStatus.RUNNING:
                    fields = {} if run_id is None else {"run_id": run_id, "reused": False}
                    assert jobs.finish(job_id, status, T0, **fields)
        finally:
            jobs.close()

    def save_as(self, job_id: str) -> str | None:
        jobs = SqliteJobs(self.db)
        try:
            job = jobs.get(job_id)
            assert job is not None
            return job.save_as
        finally:
            jobs.close()


@pytest.fixture
def rig(tmp_path: Path, saved: Path, monkeypatch: pytest.MonkeyPatch) -> Rig:
    monkeypatch.delenv("BT_TIER_N", raising=False)
    image = tmp_path / "image"
    (image / "sample_ma_cross").mkdir(parents=True)
    shutil.copy(SAMPLE, image / "sample_ma_cross" / "eurusd_h1.json")
    runs, db = tmp_path / "runs", tmp_path / "db" / "index.sqlite3"
    index = SqliteRunIndex(db)
    for run_id in (A, B, C):
        RunFiles(runs).write(
            run_id, run_record(run_id), METRICS, TRADES, {Timeframe.H1: BARS}, [], QUALITY, [], []
        )
        index.add(index_row(run_id, run_record(run_id), METRICS))
    index.close()
    api = api_client(db_path=db, runs_dir=runs, strategies_dir=image, saved_strategies_dir=saved)
    return Rig(api, runs, db, saved)


def test_ac14_ac19_6_11_6_14_a_saved_run_moves_to_the_new_name(rig: Rig) -> None:
    assert rig.counts()["eurusd_h1"] == (2, "rare")  # A and B count once
    others = {i: (rig.runs / C / i).read_bytes() for i in ("metrics.json", "trades.parquet")}
    r = rig.save("test1", f"?run_id={A}")
    assert (r.status_code, r.json()) == (201, {"config": "strategies/sample_ma_cross/test1.json"})
    assert rig.record(A) == renamed_record(run_record(A), "test1")  # AC-14
    assert rig.record(A)["config"]["period"] == {"from": "2025-03-03", "to": "2025-03-03"}
    assert rig.row(A)[3] == "test1"
    assert rig.api.get(f"/api/v1/runs/{A}").json()["record"]["strategy"]["name"] == "test1"
    counts = rig.counts()
    assert counts["test1"] == (1, "rare")
    assert counts["eurusd_h1"] == (2, "rare")  # 6.14: B keeps A's record under eurusd_h1
    assert rig.record(B) == run_record(B)
    assert rig.save("test2", f"?run_id={C}").status_code == 201
    assert rig.counts()["eurusd_h1"] == (1, "rare")  # 6.11: only C moved
    assert {i: (rig.runs / C / i).read_bytes() for i in others} == others
    assert rig.save("test3", f"?run_id={A}").status_code == 201  # AC-19
    assert rig.record(A) == renamed_record(run_record(A), "test3")
    assert (rig.counts()["test1"], rig.counts()["test3"]) == ((0, "untested"), (1, "rare"))
    assert rig.listed("test1") == [] and rig.listed("test3") == [A]


def test_ac20_ac18_the_config_is_stored_and_no_run_renamed(rig: Rig) -> None:
    for name, query in (
        ("gone", f"?run_id={MISSING}"),  # AC-20
        ("launch", ""),  # AC-18: Launch sends no run or job
        ("nojob", "?job_id=J404"),
    ):
        assert rig.save(name, query).status_code == 201, name
        assert (rig.saved / "sample_ma_cross" / f"{name}.json").is_file()
    rig.job("J1", JobStatus.FAILED)
    rig.job("J2", JobStatus.CANCELLED)
    for job_id in ("J1", "J2"):  # AC-18
        assert rig.save(f"from_{job_id.lower()}", f"?job_id={job_id}").status_code == 201
        assert rig.save_as(job_id) is None
    assert [rig.record(i) for i in (A, B, C)] == [run_record(i) for i in (A, B, C)]
    assert rig.listed("eurusd_h1") == [A, B, C]


def test_ac17_a_queued_or_running_job_keeps_the_name_a_done_job_renames_now(rig: Rig) -> None:
    rig.job("J2", JobStatus.RUNNING)
    rig.job("J3", JobStatus.DONE, run_id=C)
    rig.job("J1", None)  # last, so no claim takes it
    assert rig.save("test1", "?job_id=J1").status_code == 201
    assert rig.save("test2", "?job_id=J2").status_code == 201
    assert (rig.save_as("J1"), rig.save_as("J2")) == ("test1", "test2")
    assert rig.listed("eurusd_h1") == [A, B, C]  # renamed only when the job ends done
    assert rig.save("test3", "?job_id=J3").status_code == 201
    assert rig.save_as("J3") is None
    assert rig.record(C) == renamed_record(run_record(C), "test3")
    assert rig.listed("test3") == [C]


def test_a_bad_run_id_or_both_ids_answer_422_and_store_nothing(rig: Rig) -> None:
    for query, detail in (
        ("?run_id=..%2Fx", "run_id ../x: not a run ID"),
        (f"?run_id={A.lower()}", f"run_id {A.lower()}: not a run ID"),
        (f"?run_id={A}&job_id=J1", "run_id and job_id: give one, not both"),
    ):
        r = rig.save("test1", query)
        assert (r.status_code, r.json()["detail"]) == (422, detail), query
    assert not rig.saved.exists() or files(rig.saved) == []
    assert rig.record(A) == run_record(A)


def test_a_run_or_job_of_another_type_answers_422_and_stores_nothing(rig: Rig) -> None:
    other = rig.record(C)
    other["strategy"]["type"] = "margin_zone_e50"
    (rig.runs / C / "record.json").write_text(json.dumps(other))
    jobs = SqliteJobs(rig.db)
    try:
        jobs.submit(NewJob("J9", "margin_zone_e50", "eurusd_a", {"j": "J9"}, "2025-03-03",
                           "2025-03-03", 0, False, "admin", T0), None, T0)  # fmt: skip
    finally:
        jobs.close()
    for query, detail in (
        (f"?run_id={C}", f"run {C} is of strategy type margin_zone_e50, not sample_ma_cross"),
        ("?job_id=J9", "job J9 is of strategy type margin_zone_e50, not sample_ma_cross"),
    ):
        r = rig.save("test1", query)
        assert (r.status_code, r.json()["detail"]) == (422, detail), query
    assert not rig.saved.exists() or files(rig.saved) == []
    assert rig.record(C) == other
    assert rig.save_as("J9") is None
    assert rig.listed("eurusd_h1") == [A, B, C]


@as_root
def test_ac26_a_run_that_cannot_be_renamed_keeps_its_name_and_the_config(rig: Rig) -> None:
    before = rig.row(A)
    (rig.runs / A).chmod(0o555)
    try:
        r = rig.save("test1", f"?run_id={A}")
    finally:
        (rig.runs / A).chmod(0o755)
    assert r.status_code == 500
    assert r.json()["detail"].startswith(f"config saved, but run {A} was not renamed: ")
    assert files(rig.saved) == ["sample_ma_cross/test1.json"]  # 6.15: the config stays
    assert rig.record(A) == run_record(A)
    assert rig.row(A) == before
    assert sorted(p.name for p in (rig.runs / A).iterdir()) == sorted(
        p.name for p in (rig.runs / B).iterdir()
    )  # no temp file left
