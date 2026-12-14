"""`GET /api/v1/strategies` and `GET /api/v1/runs` (B2-run-viewer AC-1–AC-4, 6.2, 6.3)."""

import json
import sqlite3
from pathlib import Path

import pytest
from api_server import api_client
from fastapi.testclient import TestClient

from backtester.adapters.storage.run_index import ReadOnlyRunIndex, RunFilter, SqliteRunIndex
from backtester.adapters.storage.run_rename import rename_run
from backtester.domain.runs.index import IndexRow, index_row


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
        {"name": "-", "config": None, "runs": 1, "tier": "rare", "saved": None},
        {
            "name": "eurusd_h1", "config": "strategies/sample_ma_cross/eurusd_h1.json",
            "runs": 2, "tier": "rare", "saved": False,
        },
        {
            "name": "gbpusd_h1", "config": "strategies/sample_ma_cross/gbpusd_h1.json",
            "runs": 0, "tier": "untested", "saved": False,
        },
    ]  # fmt: skip
    assert by_type["alpha"]["strategies"][0]["tier"] == "untested"


def test_strategies_config_is_null_for_a_renamed_config_and_version_for_a_removed_type(
    db: Path, configs: Path
) -> None:
    body = client(db, configs).get("/api/v1/strategies").json()
    zeta = next(t for t in body["types"] if t["type"] == "zeta")
    assert zeta["version"] is None and zeta["runs"] == 1
    assert zeta["strategies"] == [
        {"name": "gone", "config": None, "runs": 1, "tier": "rare", "saved": None}
    ]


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
        "link": None, "mode": "backtest", "status": "done",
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
        assert reader.total(RunFilter(type="zeta", name="gone")) == 2
        assert reader.type_runs()["zeta"] == 2
        reader.close()
    finally:
        writer.close()


# B4-api AC-2–AC-8


def full_row(n: int, created: str, **kw: object) -> IndexRow:
    base: dict = dict(
        run_id=f"{n:026d}", created_utc=created, type="sample_ma_cross", name="eurusd_h1",
        symbol="EURUSD", timeframe="H1", first_day="2025-01-05", last_day="2025-01-20",
        requester="admin", record_sha256=f"{n:064d}", trades=n, net_usd=float(n),
    )  # fmt: skip
    return IndexRow(**{**base, **kw})


@pytest.fixture
def many(tmp_path: Path) -> Path:
    path = tmp_path / "db" / "many.sqlite3"
    index = SqliteRunIndex(path)
    for r in (
        full_row(1, "2026-12-07T10:00:00Z"),
        full_row(2, "2026-12-07T10:00:00.500Z", symbol="GBPUSD", timeframe="M15", net_usd=5.0),
        full_row(3, "2026-12-07T10:00:01Z", requester="tg-7", net_usd=5.0, first_day="2025-02-01",
                 last_day="2025-02-10"),
        full_row(4, "2026-12-08T00:00:00Z", type="other", name="x", net_usd=-3.0,
                 first_day="2024-01-01", last_day="2024-12-31"),
    ):  # fmt: skip
        index.add(r)
    index.close()
    return path


def ids(c: TestClient, query: str) -> list[int]:
    r = c.get(f"/api/v1/runs?{query}")
    assert r.status_code == 200, r.text
    return [int(x["run_id"]) for x in r.json()["runs"]]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("type=other", [4]),
        ("strategy=x", [4]),
        ("symbol=GBPUSD", [2]),
        ("timeframe=M15", [2]),
        ("requester=tg-7", [3]),
        ("from=2025-01-20", [3, 2, 1]),
        ("to=2025-01-04", [4]),
        ("from=2025-02-10&to=2025-02-10", [3]),
        ("from=2024-12-31&to=2025-01-05", [4, 2, 1]),
        ("mode=backtest", [4, 3, 2, 1]),
        ("status=done", [4, 3, 2, 1]),
        ("type=sample_ma_cross&symbol=EURUSD&requester=admin", [1]),
        ("type=sample_ma_cross&strategy=eurusd_h1&from=2025-02-01&to=2025-03-01", [3]),
    ],
)
def test_runs_filters_alone_and_combined(many: Path, configs: Path, query: str, expected) -> None:
    c = client(many, configs)
    assert ids(c, query) == expected
    assert c.get(f"/api/v1/runs?{query}").json()["total"] == len(expected)


def test_created_after_compares_times_with_and_without_milliseconds(
    many: Path, configs: Path
) -> None:
    c = client(many, configs)
    # Row 2 is 10:00:00.500Z: as text "...00.500Z" sorts before "...00Z"; as a time it is after.
    assert ids(c, "created_after=2026-12-07T10:00:00Z") == [4, 3, 2]
    assert ids(c, "created_after=2026-12-07T10:00:01Z") == [4]
    assert ids(c, "created_after=2026-12-08T00:00:00Z") == []
    assert ids(c, "sort=created") == [4, 3, 2, 1]


def test_sort_by_net_profit_ties_newest_first(many: Path, configs: Path) -> None:
    c = client(many, configs)
    assert ids(c, "sort=net_usd") == [3, 2, 1, 4]  # 3 and 2 tie on 5.0; 3 is newer
    assert ids(c, "sort=net_usd&limit=2&offset=1") == [2, 1]


@pytest.mark.parametrize("query", ["mode=live", "mode=signal", "status=running", "status=failed"])
def test_other_modes_and_statuses_give_an_empty_page(many: Path, configs: Path, query: str) -> None:
    assert client(many, configs).get(f"/api/v1/runs?{query}").json() == {"runs": [], "total": 0}


@pytest.mark.parametrize(
    ("query", "name"),
    [
        ("type=A", "type"), ("strategy=A%20b", "strategy"), ("symbol=a/b", "symbol"),
        ("timeframe=M2", "timeframe"), ("requester=Bob", "requester"), ("from=2025-1-1", "from"),
        ("from=2025-13-01", "from"), ("to=nope", "to"), ("to=2025-02-30", "to"),
        ("created_after=2026-12-07T10:00:00", "created_after"),
        ("created_after=2026-12-07T10:00:00%2B02:00", "created_after"),
        ("created_after=2026-12-07T25:00:00Z", "created_after"),
        ("mode=paper", "mode"), ("status=ok", "status"), ("sort=profit", "sort"),
        ("limit=0", "limit"), ("offset=-1", "offset"),
    ],
)  # fmt: skip
def test_a_bad_filter_answers_422_naming_the_parameter(
    many: Path, configs: Path, query: str, name: str
) -> None:
    r = client(many, configs).get(f"/api/v1/runs?{query}")
    assert r.status_code == 422
    assert r.json()["detail"].startswith(f"{name}: "), r.json()


def test_a_filter_value_is_never_sql(many: Path, configs: Path) -> None:
    c = client(many, configs)
    assert c.get("/api/v1/runs?symbol=x'%20OR%20'1'='1").status_code == 422
    assert c.get("/api/v1/runs").json()["total"] == 4


def test_the_run_list_answers_every_requester(many: Path, configs: Path) -> None:
    c = client(many, configs)
    rows = c.get("/api/v1/runs").json()["runs"]
    assert {r["requester"] for r in rows} == {"admin", "tg-7"}
    assert c.get("/api/v1/runs", headers={"X-Requester": "tg-7"}).json()["total"] == 4


def test_rows_carry_a_link_when_the_base_url_is_set(
    many: Path, configs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = api_client(db_path=many, strategies_dir=configs, web_base_url="https://bt.example")
    row0 = c.get("/api/v1/runs?limit=1").json()["runs"][0]
    assert row0["link"] == f"https://bt.example/runs/{row0['run_id']}"
    monkeypatch.setenv("WEB_BASE_URL", "http://h:3000/")
    c = api_client(db_path=many, strategies_dir=configs)
    row0 = c.get("/api/v1/runs?limit=1").json()["runs"][0]
    assert row0["link"] == f"http://h:3000/runs/{row0['run_id']}"


def test_a_stored_config_is_read_as_it_is(many: Path, configs: Path) -> None:
    (configs / "alpha" / "x.json").write_text('{"type": "alpha", "z": [1, 2.50], "a": {"b": null}}')
    r = client(many, configs).get("/api/v1/strategies/alpha/x")
    assert r.status_code == 200
    assert r.json() == {"type": "alpha", "z": [1, 2.5], "a": {"b": None}}
    assert list(r.json()) == ["type", "z", "a"]


@pytest.mark.parametrize(
    "path",
    [
        "alpha/missing", "nope/x", "Alpha/x", "alpha/X", "alpha/a.b",
        "alpha/%2e%2e", "alpha/bad", "alpha/list", "alpha/nan", "alpha/%00",
    ],
)  # fmt: skip
def test_a_missing_or_unreadable_config_answers_404(many: Path, configs: Path, path: str) -> None:
    (configs / "alpha" / "bad.json").write_text("{not json")
    (configs / "alpha" / "list.json").write_text("[1]")
    (configs / "alpha" / "nan.json").write_text('{"a": NaN}')
    (configs / "x.json").write_text("{}")
    r = client(many, configs).get(f"/api/v1/strategies/{path}")
    assert r.status_code == 404
    assert r.json()["detail"].startswith("no strategy config ")
    assert "\x00" not in r.text and "\n" not in r.json()["detail"]


# run-origin-2026-12-13 AC-15


def test_a_renamed_run_is_listed_and_counted_under_its_new_name(tmp_path: Path) -> None:
    runs, db, root = tmp_path / "runs", tmp_path / "db" / "index.sqlite3", tmp_path / "configs"
    (root / "margin_zone_e50").mkdir(parents=True)
    for name in ("eurusd_a", "test1"):
        (root / "margin_zone_e50" / f"{name}.json").write_text("{}")
    index = SqliteRunIndex(db)
    for n in (1, 2):  # two records of eurusd_a
        run_id = f"01JFZ00000000000000000060{n}"
        record = {
            "run_id": run_id, "created_utc": f"2026-12-07T1{n}:00:00Z",
            "strategy": {"type": "margin_zone_e50", "version": 1, "name": "eurusd_a"},
            "instrument": {"symbol": "EURUSD"}, "timeframe": "M1",
            "period": {"from": "2025-01-02", "to": "2025-01-20"},
            "config": {"type": "margin_zone_e50", "n": n},
        }  # fmt: skip
        metrics = {"trades": n, "net_usd": 1.0}
        (runs / run_id).mkdir(parents=True)
        (runs / run_id / "record.json").write_text(json.dumps(record))
        (runs / run_id / "metrics.json").write_text(json.dumps(metrics))
        index.add(index_row(run_id, record, metrics))
    index.close()
    c = client(db, root)

    def state() -> tuple[dict, list[str], list[str]]:
        [mz] = [
            t for t in c.get("/api/v1/strategies").json()["types"] if t["type"] == "margin_zone_e50"
        ]
        counts = {s["name"]: (s["runs"], s["tier"]) for s in mz["strategies"]}
        listed = [
            [r["run_id"][-1] for r in c.get(f"/api/v1/runs?strategy={name}").json()["runs"]]
            for name in ("eurusd_a", "test1")
        ]
        return counts, *listed

    assert state() == ({"eurusd_a": (2, "rare"), "test1": (0, "untested")}, ["2", "1"], [])
    assert rename_run(runs, db, "01JFZ000000000000000000601", "test1")
    assert state() == ({"eurusd_a": (1, "rare"), "test1": (1, "rare")}, ["2"], ["1"])
