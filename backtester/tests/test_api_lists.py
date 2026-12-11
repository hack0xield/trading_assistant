"""`GET /api/v1/strategies` and `GET /api/v1/runs` (B2-run-viewer AC-1–AC-4, 6.2, 6.3)."""

import sqlite3
from pathlib import Path

import pytest
from api_server import api_client
from fastapi.testclient import TestClient

from backtester.adapters.storage.run_index import ReadOnlyRunIndex, SqliteRunIndex
from backtester.domain.runs.index import IndexRow


def row(n: int, type: str, name: str, sha: str, created: str = "2026-12-07T10:00:00Z") -> IndexRow:
    return IndexRow(
        f"{n:026d}", created, type, name, "EURUSD", "M1", "2025-01-02", "2025-01-20", "admin",
        sha * 64, n, n / 2,
    )  # fmt: skip


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "db" / "index.sqlite3"
    index = SqliteRunIndex(path)
    for r in (
        row(1, "sample_ma_cross", "eurusd_h1", "a", "2026-12-07T10:00:00Z"),
        row(2, "sample_ma_cross", "eurusd_h1", "a", "2026-12-07T11:00:00Z"),
        row(3, "sample_ma_cross", "eurusd_h1", "b", "2026-12-07T12:00:00Z"),
        row(4, "sample_ma_cross", "", "c", "2026-12-07T13:00:00Z"),
        row(5, "zeta", "gone", "d", "2026-12-07T14:00:00Z"),
    ):
        index.add(r)
    index.close()
    return path


@pytest.fixture
def configs(tmp_path: Path) -> Path:
    root = tmp_path / "strategies"
    for type_, name in (
        ("sample_ma_cross", "gbpusd_h1"),
        ("sample_ma_cross", "eurusd_h1"),
        ("alpha", "x"),
    ):
        (root / type_).mkdir(parents=True, exist_ok=True)
        (root / type_ / f"{name}.json").write_text("{}")
    return root


@pytest.fixture(autouse=True)
def _no_tier_n(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BT_TIER_N", raising=False)


def client(db: Path, configs: Path) -> TestClient:
    return api_client(db_path=db, strategies_dir=configs)


def test_strategies_sorted_with_counts_tiers_and_dash_names(db: Path, configs: Path) -> None:
    body = client(db, configs).get("/api/v1/strategies").json()
    by_type = {t["type"]: t for t in body["types"]}
    assert [t["type"] for t in body["types"]] == sorted(by_type)
    ma = by_type["sample_ma_cross"]
    assert ma["version"] == 1 and ma["runs"] == 4  # rows, not distinct records
    assert ma["strategies"] == [
        {"name": "-", "config": None, "runs": 1, "tier": "rare"},
        {
            "name": "eurusd_h1", "config": "strategies/sample_ma_cross/eurusd_h1.json",
            "runs": 2, "tier": "rare",
        },
        {
            "name": "gbpusd_h1", "config": "strategies/sample_ma_cross/gbpusd_h1.json",
            "runs": 0, "tier": "untested",
        },
    ]  # fmt: skip
    assert by_type["alpha"]["strategies"][0]["tier"] == "untested"


def test_strategies_config_is_null_for_a_renamed_config_and_version_for_a_removed_type(
    db: Path, configs: Path
) -> None:
    body = client(db, configs).get("/api/v1/strategies").json()
    zeta = next(t for t in body["types"] if t["type"] == "zeta")
    assert zeta["version"] is None and zeta["runs"] == 1
    assert zeta["strategies"] == [{"name": "gone", "config": None, "runs": 1, "tier": "rare"}]


def test_strategies_tiers_follow_bt_tier_n(
    db: Path, configs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BT_TIER_N", "1")
    body = client(db, configs).get("/api/v1/strategies").json()
    ma = next(t for t in body["types"] if t["type"] == "sample_ma_cross")
    tiers = {s["name"]: s["tier"] for s in ma["strategies"]}
    assert tiers["eurusd_h1"] == "popular" and tiers["-"] == "rare"


def test_runs_newest_first_with_filters_and_paging(db: Path, configs: Path) -> None:
    c = client(db, configs)
    body = c.get("/api/v1/runs").json()
    assert body["total"] == 5
    assert [r["run_id"][-1] for r in body["runs"]] == ["5", "4", "3", "2", "1"]
    assert body["runs"][0] == {
        "run_id": f"{5:026d}", "created_utc": "2026-12-07T14:00:00Z", "type": "zeta",
        "strategy": "gone", "symbol": "EURUSD", "timeframe": "M1", "first_day": "2025-01-02",
        "last_day": "2025-01-20", "requester": "admin", "trades": 5, "net_usd": 2.5,
    }  # fmt: skip
    page = c.get("/api/v1/runs?type=sample_ma_cross&limit=2&offset=1").json()
    assert page["total"] == 4
    assert [r["run_id"][-1] for r in page["runs"]] == ["3", "2"]
    named = c.get("/api/v1/runs?type=sample_ma_cross&strategy=eurusd_h1").json()
    assert named["total"] == 3
    dash = c.get("/api/v1/runs?type=sample_ma_cross&strategy=-").json()
    assert [r["run_id"][-1] for r in dash["runs"]] == ["4"] and dash["runs"][0]["strategy"] == "-"
    assert c.get("/api/v1/runs?type=nope").json() == {"runs": [], "total": 0}


@pytest.mark.parametrize("query", ["limit=0", "limit=201", "offset=-1"])
def test_runs_refuse_a_bad_limit_or_offset(db: Path, configs: Path, query: str) -> None:
    assert client(db, configs).get(f"/api/v1/runs?{query}").status_code == 422


@pytest.mark.parametrize("path", ["/api/v1/strategies", "/api/v1/runs"])
def test_runs_unavailable_when_the_index_is_missing(
    tmp_path: Path, configs: Path, path: str
) -> None:
    c = client(tmp_path / "none.sqlite3", configs)
    r = c.get(path)
    assert r.status_code == 503 and r.json() == {"detail": "run index unavailable"}
    assert not (tmp_path / "none.sqlite3").exists()  # the API creates nothing


@pytest.mark.parametrize("path", ["/api/v1/strategies", "/api/v1/runs"])
def test_runs_unavailable_when_the_index_is_corrupt(
    tmp_path: Path, configs: Path, path: str
) -> None:
    bad = tmp_path / "bad.sqlite3"
    bad.write_bytes(b"not a database" * 100)
    r = client(bad, configs).get(path)
    assert r.status_code == 503 and r.json() == {"detail": "run index unavailable"}


def test_readonly_connection_refuses_a_write_and_leaves_the_file_unchanged(db: Path) -> None:
    before = db.read_bytes()
    index = ReadOnlyRunIndex(db)
    try:
        with pytest.raises(sqlite3.OperationalError, match="attempt to write a readonly database"):
            index._db.execute("DELETE FROM runs")
        assert index.total() == 5
    finally:
        index.close()
    assert db.read_bytes() == before


def test_readonly_index_reads_while_the_writer_is_open(db: Path) -> None:
    writer = SqliteRunIndex(db)
    try:
        writer.add(row(6, "zeta", "gone", "e"))
        reader = ReadOnlyRunIndex(db)
        assert reader.total("zeta", "gone") == 2
        assert reader.type_runs()["zeta"] == 2
        reader.close()
    finally:
        writer.close()
