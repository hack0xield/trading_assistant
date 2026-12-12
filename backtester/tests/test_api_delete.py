"""Deleting a run and the access probe (B2-run-panels AC-39–AC-42, AC-52, 6.10, 6.13, D-5).

Failures come from real file permissions, so the tests skip as root, who ignores them.
"""

import os
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from api_server import api_client
from fastapi.testclient import TestClient
from test_api_runs import BARS, BROKERS, METRICS, QUALITY, TRADES, free_port, record

from backtester.adapters.storage.run_delete import DeleteFailed, delete_run
from backtester.adapters.storage.run_files import RunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.index import IndexRow

GONE = "01JFZ0000000000000000002AB"  # the run each test deletes
KEPT = "01JFZ0000000000000000002CD"  # same strategy, another record
MISSING = "01JFZ0000000000000000002ZZ"

as_root = pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")


def index_row(run_id: str, sha: str) -> IndexRow:
    return IndexRow(run_id, "2026-12-07T10:00:00Z", "sample_ma_cross", "eurusd_h1", "EURUSD",
                    "H1", "2025-03-03", "2025-03-03", "admin", sha * 64, 2, 50.0)  # fmt: skip


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path]:
    runs, db = tmp_path / "runs", tmp_path / "db" / "index.sqlite3"
    index = SqliteRunIndex(db)
    for run_id, sha in ((GONE, "a"), (KEPT, "b")):
        RunFiles(runs).write(
            run_id, record(run_id), METRICS, TRADES, {Timeframe.H1: BARS}, [], QUALITY, [], []
        )
        index.add(index_row(run_id, sha))
    index.close()
    return runs, db


@pytest.fixture
def api(paths: tuple[Path, Path], tmp_path: Path) -> TestClient:
    runs, db = paths
    (tmp_path / "strategies" / "sample_ma_cross").mkdir(parents=True)
    return api_client(
        bridge_url=f"http://127.0.0.1:{free_port()}", brokers_dir=BROKERS, runs_dir=runs,
        db_path=db, strategies_dir=tmp_path / "strategies",
    )  # fmt: skip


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
    api: TestClient, paths: tuple[Path, Path], run_id: str
) -> None:
    runs, _ = paths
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


def test_ac42_access_says_writes_are_allowed(api: TestClient) -> None:
    r = api.get("/api/v1/access")
    assert (r.status_code, r.json()) == (200, {"writes": True})
