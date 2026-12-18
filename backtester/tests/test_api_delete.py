"""Deleting a run and the access probe (B2-run-panels AC-39–AC-42, AC-52, 6.10, 6.13, D-5).

Failures come from real file permissions, so the tests skip as root, who ignores them.
"""

import os
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from api_server import api_client, unchanged
from fastapi.testclient import TestClient
from test_api_delete_config import R1, Rig, config
from test_api_delete_config import URL as CONFIG_URL
from test_api_runs import BARS, BROKERS, METRICS, QUALITY, TRADES, free_port, record

from backtester.adapters.storage.run_delete import DeleteFailed, delete_run
from backtester.adapters.storage.run_files import RunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.index import IndexRow
from backtester.domain.runs.index import index_row as row_of

GONE = "01JFZ0000000000000000002AB"  # the run each test deletes
KEPT = "01JFZ0000000000000000002CD"  # same strategy, another record
MISSING = "01JFZ0000000000000000002ZZ"

as_root = pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")


def index_row(run_id: str, sha: str) -> IndexRow:
    return IndexRow(run_id, "2026-12-07T10:00:00Z", "sample_ma_cross", "eurusd_h1", "EURUSD",
                    "H1", "2025-03-03", "2025-03-03", "admin", sha * 64, 2, 50.0)  # fmt: skip


def make_paths(root: Path) -> tuple[Path, Path]:
    runs, db = root / "runs", root / "db" / "index.sqlite3"
    index = SqliteRunIndex(db)
    for run_id, sha in ((GONE, "a"), (KEPT, "b")):
        RunFiles(runs).write(
            run_id, record(run_id), METRICS, TRADES, {Timeframe.H1: BARS}, [], QUALITY, [], []
        )
        index.add(index_row(run_id, sha))
    index.close()
    return runs, db


def make_api(paths: tuple[Path, Path], root: Path) -> TestClient:
    runs, db = paths
    (root / "strategies" / "sample_ma_cross").mkdir(parents=True)
    return api_client(
        bridge_url=f"http://127.0.0.1:{free_port()}", brokers_dir=BROKERS, runs_dir=runs,
        db_path=db, strategies_dir=root / "strategies",
    )  # fmt: skip


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path]:
    return make_paths(tmp_path)


@pytest.fixture
def api(paths: tuple[Path, Path], tmp_path: Path) -> TestClient:
    return make_api(paths, tmp_path)


@pytest.fixture(scope="module")
def shared(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[tuple[TestClient, tuple[Path, Path]]]:
    """One app for the tests that delete nothing (AC-16)."""
    root = tmp_path_factory.mktemp("delete")
    paths = make_paths(root)
    app = make_api(paths, root)
    with unchanged(root):
        yield app, paths


@pytest.fixture
def read_only() -> Iterator[list[Path]]:
    """Folders a test makes read-only; writable again at teardown, so pytest can remove them."""
    folders: list[Path] = []
    yield folders
    for folder in folders:
        if folder.exists():
            folder.chmod(0o755)


def listed(api: TestClient) -> list[str]:
    return [r["run_id"] for r in api.get("/api/v1/runs").json()["runs"]]


def runs_of_strategy(api: TestClient) -> int:
    [ma] = [
        t for t in api.get("/api/v1/strategies").json()["types"] if t["type"] == "sample_ma_cross"
    ]
    [strategy] = [s for s in ma["strategies"] if s["name"] == "eurusd_h1"]
    return strategy["runs"]


# AC-39


def test_ac39_delete_removes_the_run_from_files_lists_and_tier_counts(
    api: TestClient, paths: tuple[Path, Path]
) -> None:
    runs, _ = paths
    assert (sorted(listed(api)), runs_of_strategy(api)) == ([GONE, KEPT], 2)
    r = api.delete(f"/api/v1/runs/{GONE}")
    assert (r.status_code, r.content) == (204, b"")
    assert api.get(f"/api/v1/runs/{GONE}").status_code == 404
    assert (listed(api), runs_of_strategy(api)) == ([KEPT], 1)
    assert not (runs / GONE).exists() and not (runs / ".partial" / GONE).exists()
    assert api.get(f"/api/v1/runs/{KEPT}").status_code == 200


# AC-40


@pytest.mark.parametrize(
    "run_id", [MISSING, GONE.lower(), ".partial", "01JFZ0000000000000000002AI"]
)
def test_ac40_a_bad_or_unknown_id_is_404_and_deletes_nothing(
    shared: tuple[TestClient, tuple[Path, Path]], run_id: str
) -> None:
    api, (runs, _) = shared
    before = sorted(p.name for p in runs.iterdir())
    r = api.delete(f"/api/v1/runs/{run_id}")
    assert (r.status_code, r.json()) == (404, {"detail": f"run not found: {run_id}"})
    assert sorted(p.name for p in runs.iterdir()) == before
    assert sorted(listed(api)) == [GONE, KEPT]


# AC-41


@as_root
def test_ac41_a_failed_rename_leaves_the_run_as_it_was(
    api: TestClient, paths: tuple[Path, Path], read_only: list[Path]
) -> None:
    runs, _ = paths
    staging = runs / ".partial"
    staging.chmod(0o555)
    read_only.append(staging)
    r = api.delete(f"/api/v1/runs/{GONE}")
    assert r.status_code == 500
    assert r.json()["detail"].startswith("delete failed: ")
    assert "Permission denied" in r.json()["detail"]
    assert api.get(f"/api/v1/runs/{GONE}").status_code == 200
    assert (sorted(listed(api)), runs_of_strategy(api)) == ([GONE, KEPT], 2)


@as_root
def test_ac41_ac52_a_failed_removal_leaves_the_run_unlisted_then_the_next_delete_clears_it(
    api: TestClient, paths: tuple[Path, Path], read_only: list[Path]
) -> None:
    runs, _ = paths
    # A read-only folder inside the run: its file can't be unlinked, though the run moves.
    locked = runs / GONE / "locked"
    locked.mkdir()
    (locked / "file").write_text("x")
    locked.chmod(0o555)
    moved = runs / ".partial" / GONE / "locked"
    read_only.append(moved)
    r = api.delete(f"/api/v1/runs/{GONE}")
    assert r.status_code == 500
    assert r.json()["detail"].startswith("delete failed: ")
    assert api.get(f"/api/v1/runs/{GONE}").status_code == 404
    assert (listed(api), runs_of_strategy(api)) == ([KEPT], 1)
    assert moved.is_dir()  # 6.13
    moved.chmod(0o755)
    r = api.delete(f"/api/v1/runs/{GONE}")
    assert r.status_code == 404
    assert not (runs / ".partial" / GONE).exists()


def test_ac41_a_missing_run_index_fails_and_keeps_the_folder(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    RunFiles(runs).write(GONE, record(GONE), METRICS, [], {Timeframe.H1: BARS}, [], QUALITY, [], [])
    with pytest.raises(DeleteFailed, match="run index"):
        delete_run(runs, tmp_path / "none.sqlite3", GONE)
    assert (runs / GONE).is_dir() and not (tmp_path / "none.sqlite3").exists()


# 6.10


def test_two_deletes_of_one_run_at_once_remove_only_it(
    api: TestClient, paths: tuple[Path, Path]
) -> None:
    runs, _ = paths
    statuses: list[int] = []
    start = threading.Barrier(2)

    def delete() -> None:
        start.wait()
        statuses.append(api.delete(f"/api/v1/runs/{GONE}").status_code)

    threads = [threading.Thread(target=delete) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert sorted(statuses) in ([204, 204], [204, 404])
    assert 204 in statuses
    assert listed(api) == [KEPT] and (runs / KEPT).is_dir() and not (runs / GONE).exists()


# AC-42


def test_ac42_access_says_writes_are_allowed(shared: tuple[TestClient, tuple[Path, Path]]) -> None:
    api = shared[0]
    r = api.get("/api/v1/access")
    assert (r.status_code, r.json()) == (200, {"writes": True})


# B3-live-runner AC-47: a running run is never deleted, alone or with its config

RUNNING = "01JFZ0000000000000000002EF"
RUNNING_2 = "01JFZ0000000000000000002GH"
STOPPED = "01JFZ0000000000000000002JK"


def live_record(run_id: str, name: str, status: str) -> dict:
    rec = record(run_id)
    rec["strategy"] = {**rec["strategy"], "name": name}
    return rec | {
        "mode": "live",
        "status": status,
        "live": {
            "warmup_from": "2025-02-24", "started_utc": "2025-03-03T09:00:00Z",
            "ended_utc": None if status == "running" else "2025-03-03T14:00:00Z",
            "ended": None, "error": None, "magic": 990001,
        },
    }  # fmt: skip


def store_live(
    runs: Path, db: Path, run_id: str, name: str, status: str = "running", *, data: bool = True
) -> None:
    """A live run's folder and index row; with `data` false, the folder as `create` makes it."""
    from backtester.adapters.storage.run_files import LiveRunFiles  # B3-live-runner

    rec = live_record(run_id, name, status)
    files = LiveRunFiles(runs)
    files.create(run_id, rec)
    if data:
        files.update(
            run_id, record=rec, metrics=METRICS, trades=TRADES, bars={Timeframe.H1: BARS},
            elements=[], orders=[], signals=[], equity=[], log=[],
        )  # fmt: skip
    if status != "running":
        files.seal(run_id, rec)
    index = SqliteRunIndex(db)
    index.add(row_of(run_id, rec, METRICS))
    index.close()


def test_ac_47_deleting_a_running_run_answers_409_and_deletes_nothing(
    api: TestClient, paths: tuple[Path, Path]
) -> None:
    runs, db = paths
    store_live(runs, db, RUNNING, "eurusd_h1")
    before = sorted(p.name for p in runs.iterdir())

    r = api.delete(f"/api/v1/runs/{RUNNING}")

    assert r.status_code == 409
    assert RUNNING in r.json()["detail"]
    assert sorted(p.name for p in runs.iterdir()) == before
    assert (runs / RUNNING / "record.json").is_file()
    assert sorted(listed(api)) == sorted([GONE, KEPT, RUNNING])
    assert api.get(f"/api/v1/runs/{RUNNING}").status_code == 200


def test_ac_47_an_ended_live_run_is_deleted(api: TestClient, paths: tuple[Path, Path]) -> None:
    runs, db = paths
    store_live(runs, db, STOPPED, "eurusd_h1", "stopped")

    assert api.delete(f"/api/v1/runs/{STOPPED}").status_code == 204
    assert STOPPED not in listed(api) and not (runs / STOPPED).exists()


class LiveRig(Rig):
    """`Rig` whose saved config `my_copy` has one backtest run (R1) beside the live runs a test
    adds: the other runs of `Rig` cost a folder and an index write each and add nothing here."""

    def __init__(self, tmp_path: Path) -> None:
        self.runs, self.db = tmp_path / "runs", tmp_path / "db" / "i.sqlite3"
        self.image, self.saved = tmp_path / "image", tmp_path / "saved"
        self.image.mkdir(parents=True)
        self.api = api_client(
            runs_dir=self.runs, db_path=self.db, strategies_dir=self.image,
            saved_strategies_dir=self.saved,
        )  # fmt: skip
        assert self.api.post(f"{CONFIG_URL}/my_copy", json=config()).status_code == 201
        self.add(R1, "my_copy", "1")


def test_ac_47_deleting_a_config_with_running_runs_answers_409_naming_them(
    tmp_path: Path,
) -> None:
    rig = LiveRig(tmp_path)
    store_live(rig.runs, rig.db, RUNNING, "my_copy", data=False)
    store_live(rig.runs, rig.db, RUNNING_2, "my_copy", data=False)
    store_live(rig.runs, rig.db, STOPPED, "my_copy", "stopped", data=False)
    before = (rig.files(), rig.listed(), rig.names(), sorted(p.name for p in rig.runs.iterdir()))

    r = rig.api.delete(f"{CONFIG_URL}/my_copy")

    assert r.status_code == 409
    detail = r.json()["detail"]
    assert RUNNING in detail and RUNNING_2 in detail
    assert STOPPED not in detail
    assert (rig.files(), rig.listed(), rig.names(), sorted(p.name for p in rig.runs.iterdir())) == (
        before
    )
