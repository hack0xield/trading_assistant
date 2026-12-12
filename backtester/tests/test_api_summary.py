"""`GET /api/v1/runs/{run_id}/summary` and `GET /api/v1/runs/compare` (B4-api AC-8–AC-16, AC-38,
6.4–6.6, 7.1).

Fixture runs are written by `RunFiles` and indexed by `SqliteRunIndex`, as `bt run` does.
"""

import json
import os
import shutil
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from api_server import api_client
from big_run import FIVE_YEARS_M1, LOG_ROWS, TRADE_ROWS, write_big_run
from fastapi.testclient import TestClient

from backtester.adapters.storage.run_files import RunFiles, RunReader
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.runs.index import index_row
from backtester.domain.runs.log import LogRow

A = "01JFZ0000000000000000000A1"  # margin_zone_e50/eurusd_c, tg-1001, short history accepted
B = "01JFZ0000000000000000000B2"  # the same strategy, tg-2002, other params and volume
OLD = "01JFZ0000000000000000000C3"  # stored before B1-run-store and B1-strategy-sdk (6.5)
LIVE = "01JFZ0000000000000000000D4"  # a live run, as B3 will store one (D-3)
MISSING = "01JFZ0000000000000000000ZZ"
BASE = "https://bt.example"
T = datetime(2024, 3, 4, 9, tzinfo=UTC)


def mz_record(run_id: str, requester: str, take_profit: str, volume: float) -> dict:
    return {
        "run_id": run_id,
        "created_utc": "2026-12-07T10:00:00Z",
        "strategy": {"type": "margin_zone_e50", "version": 1, "name": "eurusd_c"},
        "instrument": {"symbol": "EURUSD"},
        "timeframe": "M1",
        "period": {"from": "2024-01-02", "to": "2024-12-31"},
        "requester": requester,
        "config": {
            "type": "margin_zone_e50",
            "instruments": ["EURUSD"],
            "timeframes": ["M1", "H4"],
            "risk": {"volume": volume},
            "params": {"take_profit": take_profit, "depth": 2},
        },
    }


def old_record() -> dict:
    return {
        "run_id": OLD,
        "created_utc": "2025-03-03T10:00:00Z",
        "strategy": {"type": "sample_ma_cross", "version": "1"},
        "instrument": {"symbol": "EURUSD"},
        "timeframe": "H1",
        "period": {"from": "2025-03-03", "to": "2025-03-07"},
        "config": {"type": "sample_ma_cross", "symbol": "EURUSD", "params": {"fast": 2}},
    }


A_METRICS = {
    "trades": 7, "wins": 4, "win_rate": 4 / 7, "net_points": 99.0, "net_usd": 123.456789,
    "starting_balance": 100000.0, "final_balance": 100123.456789, "max_drawdown_points": 21.0,
    "max_drawdown_usd": 210.5, "profit_factor": 1.75, "avg_r": 0.3333333,
    "expectancy_usd": 17.636684, "max_drawdown_pct": 0.21, "max_consecutive_losses": 2,
}  # fmt: skip
B_METRICS = A_METRICS | {"trades": 3, "net_usd": -40.0, "profit_factor": 0.5}
OLD_METRICS = {
    "trades": 2, "wins": 1, "win_rate": 0.5, "net_points": 5.0, "net_usd": 50.0,
    "starting_balance": 100000.0, "final_balance": 100050.0, "max_drawdown_points": 10.0,
    "max_drawdown_usd": 100.0,
}  # fmt: skip
SHORT = {"requested_start_utc": "2024-01-01T22:00:00Z", "history_start_utc": "2024-02-01T22:00:00Z",
         "accepted": True}  # fmt: skip


def log(*levels: str) -> list[LogRow]:
    return [
        LogRow(T + timedelta(minutes=i), level, "price_data", "gap", None, None, None)
        for i, level in enumerate(levels)
    ]


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path]:
    runs, db = tmp_path / "runs", tmp_path / "db" / "index.sqlite3"
    files = RunFiles(runs)
    stored = [
        (A, mz_record(A, "tg-1001", "mz0", 1.0), A_METRICS, {"short_history": SHORT},
         log("info", "warning", "error", "warning")),
        (B, mz_record(B, "tg-2002", "e50", 2.0), B_METRICS, {"short_history": None},
         log("warning")),
        (OLD, old_record(), OLD_METRICS, {}, ()),
        (LIVE, mz_record(LIVE, "tg-1001", "mz0", 1.0) | {"mode": "live", "status": "running"},
         A_METRICS, {}, ()),
    ]  # fmt: skip
    index = SqliteRunIndex(db)
    for run_id, rec, metrics, quality, rows in stored:
        files.write(run_id, rec, metrics, [], {}, [], quality, [], [], (), rows)
        index.add(index_row(run_id, rec, metrics))
    index.close()
    (runs / OLD / "log.parquet").unlink()  # stored before run logs
    return runs, db


@pytest.fixture(autouse=True)
def _tier_n(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BT_TIER_N", "1")  # eurusd_c has 2 distinct runs: popular above 1


def client(paths: tuple[Path, Path], base: str | None = BASE) -> TestClient:
    runs, db = paths
    return api_client(runs_dir=runs, db_path=db, web_base_url=base)


def test_a_summary_holds_the_stored_values(paths: tuple[Path, Path]) -> None:
    r = client(paths).get(f"/api/v1/runs/{A}/summary")
    assert r.status_code == 200
    assert r.json() == {
        "run_id": A,
        "link": f"{BASE}/runs/{A}",
        "type": "margin_zone_e50",
        "strategy": "eurusd_c",
        "symbol": "EURUSD",
        "timeframes": ["M1", "H4"],
        "from": "2024-01-02",
        "to": "2024-12-31",
        "requester": "tg-1001",
        "created_utc": "2026-12-07T10:00:00Z",
        "mode": "backtest",
        "status": "done",
        "tier": "popular",
        "metrics": {
            "trades": 7, "win_rate": 4 / 7, "net_usd": 123.456789, "profit_factor": 1.75,
            "avg_r": 0.3333333, "expectancy_usd": 17.636684, "max_drawdown_usd": 210.5,
            "max_drawdown_pct": 0.21, "max_consecutive_losses": 2,
        },
        "warnings": 2,
        "short_history": True,
        "params": {"take_profit": "mz0", "depth": 2},
    }  # fmt: skip


def test_an_old_run_answers_nulls_where_it_has_nothing(paths: tuple[Path, Path]) -> None:
    body = client(paths, None).get(f"/api/v1/runs/{OLD}/summary").json()
    assert body["requester"] is None
    assert body["link"] is None
    assert body["strategy"] == "-"
    assert body["timeframes"] == ["H1"]
    assert body["tier"] == "rare"
    assert (body["warnings"], body["short_history"]) == (0, False)
    assert body["params"] == {"fast": 2}
    assert body["metrics"] == {
        "trades": 2, "win_rate": 0.5, "net_usd": 50.0, "profit_factor": None, "avg_r": None,
        "expectancy_usd": None, "max_drawdown_usd": 100.0, "max_drawdown_pct": None,
        "max_consecutive_losses": None,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("run_id", "detail"),
    [(MISSING, f"no run {MISSING}"), ("not-a-run", "no run not-a-run"),
     ("bad%0Aid", "no run bad\\x0aid")],
)  # fmt: skip
def test_an_unknown_or_malformed_run_answers_404(
    paths: tuple[Path, Path], run_id: str, detail: str
) -> None:
    r = client(paths).get(f"/api/v1/runs/{run_id}/summary")
    assert (r.status_code, r.json()) == (404, {"detail": detail})


def test_since_on_a_backtest_is_refused(paths: tuple[Path, Path]) -> None:
    r = client(paths).get(f"/api/v1/runs/{A}/summary", params={"since": "2026-12-01T00:00:00Z"})
    assert (r.status_code, r.json()) == (
        422, {"detail": "since applies to live and signal runs only"}
    )  # fmt: skip


def test_since_on_a_live_run_is_taken(paths: tuple[Path, Path]) -> None:
    r = client(paths).get(f"/api/v1/runs/{LIVE}/summary", params={"since": "2026-12-01T00:00:00Z"})
    assert r.status_code == 200
    assert (r.json()["mode"], r.json()["status"]) == ("live", "running")


BAD_SINCE = ("2026-12-01T00:00:00", "2026-12-01T02:00:00+02:00", "2026-12-01",
             "2026-13-01T00:00:00Z", "2026-12-01T00:00:00.123Z")  # fmt: skip


def test_a_malformed_since_names_since_whatever_the_run(paths: tuple[Path, Path]) -> None:
    c = client(paths)  # one app for every case: building it is most of a case's time
    cases = [(A, since) for since in BAD_SINCE] + [(LIVE, BAD_SINCE[0]), (MISSING, BAD_SINCE[0])]
    for run_id, since in cases:
        r = c.get(f"/api/v1/runs/{run_id}/summary", params={"since": since})
        assert r.status_code == 422, (run_id, since)
        assert r.json()["detail"].startswith("since: "), (run_id, since)


def test_summary_and_comparison_answer_every_requester(paths: tuple[Path, Path]) -> None:
    c = client(paths)
    r = c.get(f"/api/v1/runs/{B}/summary", headers={"X-Requester": "tg-1001"})
    assert (r.status_code, r.json()["requester"]) == (200, "tg-2002")
    r = c.get("/api/v1/runs/compare", params={"ids": f"{A},{B}"}, headers={"X-Requester": "x"})
    assert [run["requester"] for run in r.json()["runs"]] == ["tg-1001", "tg-2002"]


def test_a_comparison_keeps_the_order_of_ids_and_shows_what_differs(
    paths: tuple[Path, Path],
) -> None:
    r = client(paths).get("/api/v1/runs/compare", params={"ids": f"{B},{OLD},{A}"})
    assert r.status_code == 200
    body = r.json()
    assert [run["run_id"] for run in body["runs"]] == [B, OLD, A]
    assert all("params" not in run for run in body["runs"])
    summary = client(paths).get(f"/api/v1/runs/{A}/summary").json()
    del summary["params"]
    assert body["runs"][2] == summary
    assert body["config_diff"] == {  # 6.6: two types, so `type` differs too
        "instruments": [["EURUSD"], None, ["EURUSD"]],
        "params.depth": [2, None, 2],
        "params.fast": [None, 2, None],
        "params.take_profit": ["e50", None, "mz0"],
        "risk.volume": [2.0, None, 1.0],
        "symbol": [None, "EURUSD", None],
        "timeframes": [["M1", "H4"], None, ["M1", "H4"]],
        "type": ["margin_zone_e50", "sample_ma_cross", "margin_zone_e50"],
    }


def test_a_comparison_of_one_strategy_lists_only_the_changed_values(
    paths: tuple[Path, Path],
) -> None:
    r = client(paths).get("/api/v1/runs/compare", params={"ids": f"{A},{B}"})
    assert r.json()["config_diff"] == {
        "params.take_profit": ["mz0", "e50"],
        "risk.volume": [1.0, 2.0],
    }


@pytest.mark.parametrize(
    ("ids", "detail"),
    [
        (A, "ids: takes 2 to 10 run IDs, got 1"),
        (",".join([A, B, OLD, LIVE, *[f"01JFZ00000000000000000000{i}" for i in range(7)]]),
         "ids: takes 2 to 10 run IDs, got 11"),
        (f"{A},{B},{A}", f"ids: {A} is given twice"),
    ],
)  # fmt: skip
def test_a_bad_count_or_a_repeated_id_answers_422(
    paths: tuple[Path, Path], ids: str, detail: str
) -> None:
    r = client(paths).get("/api/v1/runs/compare", params={"ids": ids})
    assert (r.status_code, r.json()) == (422, {"detail": detail})


def test_compare_without_ids_is_not_read_as_a_run(paths: tuple[Path, Path]) -> None:
    r = client(paths).get("/api/v1/runs/compare")
    assert (r.status_code, r.json()) == (422, {"detail": "ids: Field required"})


def test_compare_names_the_first_unknown_run(paths: tuple[Path, Path]) -> None:
    r = client(paths).get("/api/v1/runs/compare", params={"ids": f"{A},bad\x01,{MISSING}"})
    assert (r.status_code, r.json()) == (404, {"detail": "no run bad\\x01"})


def test_a_run_deleted_after_the_list_answers_404(paths: tuple[Path, Path]) -> None:
    c = client(paths)
    listed = [row["run_id"] for row in c.get("/api/v1/runs").json()["runs"]]
    assert B in listed
    shutil.rmtree(paths[0] / B)  # 6.4
    r = c.get("/api/v1/runs/compare", params={"ids": f"{A},{B}"})
    assert (r.status_code, r.json()) == (404, {"detail": f"no run {B}"})


def test_summary_answers_503_without_the_index(paths: tuple[Path, Path], tmp_path: Path) -> None:
    c = api_client(runs_dir=paths[0], db_path=tmp_path / "none.sqlite3")
    r = c.get(f"/api/v1/runs/{A}/summary")
    assert (r.status_code, r.json()) == (503, {"detail": "run index unavailable"})


def test_log_counts_count_every_level(paths: tuple[Path, Path]) -> None:
    reader = RunReader(paths[0])
    assert reader.log_counts(A) == {"info": 1, "warning": 2, "error": 1}
    assert reader.log_counts(OLD) == {"info": 0, "warning": 0, "error": 0}


@pytest.mark.slow
def test_summary_and_comparison_of_5_year_runs_are_quick_and_small(tmp_path: Path) -> None:
    """7.1: a summary within 1 s and under 4096 bytes without `params`; 10 runs within 3 s."""
    runs, db = tmp_path / "runs", tmp_path / "db" / "index.sqlite3"
    first = "01JFZ00000000000000000BG00"
    folder = write_big_run(runs, first, bars=FIVE_YEARS_M1, trades=TRADE_ROWS, log=LOG_ROWS)
    ids = [first] + [f"01JFZ00000000000000000BG{i:02d}" for i in range(1, 10)]
    for run_id in ids[1:]:
        shutil.copytree(folder, runs / run_id, copy_function=os.link)
    index = SqliteRunIndex(db)
    reader = RunReader(runs)
    for run_id in ids:
        index.add(index_row(run_id, reader.record(run_id), reader.metrics(run_id)))
    index.close()
    c = api_client(runs_dir=runs, db_path=db, web_base_url=BASE)
    start = time.perf_counter()
    r = c.get(f"/api/v1/runs/{first}/summary")
    assert time.perf_counter() - start < 1.0
    assert r.status_code == 200
    assert r.json()["warnings"] == LOG_ROWS // 2
    body = r.json()
    del body["params"]
    assert len(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()) < 4096
    start = time.perf_counter()
    r = c.get("/api/v1/runs/compare", params={"ids": ",".join(ids)})
    assert time.perf_counter() - start < 3.0
    assert r.status_code == 200 and len(r.json()["runs"]) == 10
