"""`GET /api/v1/runs/{run_id}/summary` and `GET /api/v1/runs/compare` (B4-api AC-8–AC-16, AC-38,
6.4–6.6, 7.1).

Fixture runs are written by `RunFiles` and indexed by `SqliteRunIndex`, as `bt run` does.
"""

import json
import os
import shutil
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from api_server import api_client, unchanged
from big_run import FIVE_YEARS_M1, LOG_ROWS, TRADE_ROWS, write_big_run
from big_run import START as BIG_START
from big_run import record as big_record
from fastapi.testclient import TestClient
from test_api_runs import BROKERS, free_port

from backtester.adapters.storage.run_files import RunFiles, RunReader
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe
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


def make_paths(root: Path) -> tuple[Path, Path]:
    runs, db = root / "runs", root / "db" / "index.sqlite3"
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


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path]:
    """Its own runs, for the tests that change them."""
    return make_paths(tmp_path)


@dataclass
class Shared:
    """Read-only runs and the apps over them, for the whole module (AC-16)."""

    paths: tuple[Path, Path]
    app: TestClient
    no_link: TestClient


@pytest.fixture(scope="module")
def shared(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Shared]:
    root = tmp_path_factory.mktemp("summary")
    paths = make_paths(root)
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("BT_TIER_N", "1")  # read when the app is built
        app, no_link = client(paths), client(paths, None)
    with unchanged(root):
        yield Shared(paths, app, no_link)


@pytest.fixture(autouse=True)
def _tier_n(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BT_TIER_N", "1")  # eurusd_c has 2 distinct runs: popular above 1


def client(paths: tuple[Path, Path], base: str | None = BASE) -> TestClient:
    runs, db = paths
    return api_client(runs_dir=runs, db_path=db, web_base_url=base)


def test_a_summary_holds_the_stored_values(shared: Shared) -> None:
    r = shared.app.get(f"/api/v1/runs/{A}/summary")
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
            "max_open_positions": None, "peak_open_risk_usd": None,
        },
        "warnings": 2,
        "short_history": True,
        "params": {"take_profit": "mz0", "depth": 2},
        "since": None,
    }  # fmt: skip


def test_an_old_run_answers_nulls_where_it_has_nothing(shared: Shared) -> None:
    body = shared.no_link.get(f"/api/v1/runs/{OLD}/summary").json()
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
        "max_consecutive_losses": None, "max_open_positions": None, "peak_open_risk_usd": None,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("run_id", "detail"),
    [(MISSING, f"no run {MISSING}"), ("not-a-run", "no run not-a-run"),
     ("bad%0Aid", "no run bad\\x0aid")],
)  # fmt: skip
def test_an_unknown_or_malformed_run_answers_404(shared: Shared, run_id: str, detail: str) -> None:
    r = shared.app.get(f"/api/v1/runs/{run_id}/summary")
    assert (r.status_code, r.json()) == (404, {"detail": detail})


def test_since_on_a_backtest_is_refused(shared: Shared) -> None:
    r = shared.app.get(f"/api/v1/runs/{A}/summary", params={"since": "2026-12-01T00:00:00Z"})
    assert (r.status_code, r.json()) == (
        422, {"detail": "since applies to live and signal runs only"}
    )  # fmt: skip


def test_since_on_a_live_run_is_taken(shared: Shared) -> None:
    r = shared.app.get(f"/api/v1/runs/{LIVE}/summary", params={"since": "2026-12-01T00:00:00Z"})
    assert r.status_code == 200
    assert (r.json()["mode"], r.json()["status"]) == ("live", "running")


BAD_SINCE = ("2026-12-01T00:00:00", "2026-12-01T02:00:00+02:00", "2026-12-01",
             "2026-13-01T00:00:00Z", "2026-12-01T00:00:00.123Z")  # fmt: skip


def test_a_malformed_since_names_since_whatever_the_run(shared: Shared) -> None:
    c = shared.app  # one app for every case: building it is most of a case's time
    cases = [(A, since) for since in BAD_SINCE] + [(LIVE, BAD_SINCE[0]), (MISSING, BAD_SINCE[0])]
    for run_id, since in cases:
        r = c.get(f"/api/v1/runs/{run_id}/summary", params={"since": since})
        assert r.status_code == 422, (run_id, since)
        assert r.json()["detail"].startswith("since: "), (run_id, since)


def test_summary_and_comparison_answer_every_requester(shared: Shared) -> None:
    c = shared.app
    r = c.get(f"/api/v1/runs/{B}/summary", headers={"X-Requester": "tg-1001"})
    assert (r.status_code, r.json()["requester"]) == (200, "tg-2002")
    r = c.get("/api/v1/runs/compare", params={"ids": f"{A},{B}"}, headers={"X-Requester": "x"})
    assert [run["requester"] for run in r.json()["runs"]] == ["tg-1001", "tg-2002"]


def test_a_comparison_keeps_the_order_of_ids_and_shows_what_differs(
    shared: Shared,
) -> None:
    r = shared.app.get("/api/v1/runs/compare", params={"ids": f"{B},{OLD},{A}"})
    assert r.status_code == 200
    body = r.json()
    assert [run["run_id"] for run in body["runs"]] == [B, OLD, A]
    assert all("params" not in run for run in body["runs"])
    summary = shared.app.get(f"/api/v1/runs/{A}/summary").json()
    del summary["params"], summary["since"]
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
    shared: Shared,
) -> None:
    r = shared.app.get("/api/v1/runs/compare", params={"ids": f"{A},{B}"})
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
def test_a_bad_count_or_a_repeated_id_answers_422(shared: Shared, ids: str, detail: str) -> None:
    r = shared.app.get("/api/v1/runs/compare", params={"ids": ids})
    assert (r.status_code, r.json()) == (422, {"detail": detail})


def test_compare_without_ids_is_not_read_as_a_run(shared: Shared) -> None:
    r = shared.app.get("/api/v1/runs/compare")
    assert (r.status_code, r.json()) == (422, {"detail": "ids: Field required"})


def test_compare_names_the_first_unknown_run(shared: Shared) -> None:
    r = shared.app.get("/api/v1/runs/compare", params={"ids": f"{A},bad\x01,{MISSING}"})
    assert (r.status_code, r.json()) == (404, {"detail": "no run bad\\x01"})


def test_a_run_deleted_after_the_list_answers_404(paths: tuple[Path, Path]) -> None:
    c = client(paths)
    listed = [row["run_id"] for row in c.get("/api/v1/runs").json()["runs"]]
    assert B in listed
    shutil.rmtree(paths[0] / B)  # 6.4
    r = c.get("/api/v1/runs/compare", params={"ids": f"{A},{B}"})
    assert (r.status_code, r.json()) == (404, {"detail": f"no run {B}"})


def test_summary_answers_503_without_the_index(shared: Shared) -> None:
    c = api_client(runs_dir=shared.paths[0], db_path=shared.paths[0].parent / "none.sqlite3")
    r = c.get(f"/api/v1/runs/{A}/summary")
    assert (r.status_code, r.json()) == (503, {"detail": "run index unavailable"})


def test_log_counts_count_every_level(shared: Shared) -> None:
    reader = RunReader(shared.paths[0])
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


# B3-live-runner AC-43, AC-44: a live run while it runs, its folder growing, and once it ends
# (D-1). Each update stores what the run has from its start up to its last closed M1 bar, then
# indexes it, as the live run does.

RUNNING = "01JFZ0000000000000000000E5"
MIN = timedelta(minutes=1)
LIVE_START_S = int(BIG_START.timestamp())
FAILED_ERROR = "strategy sample_ma_cross failed at 2021-01-04T01:00:00+00:00: boom"


def live_record(run_id: str, minutes: int, status: str = "running", error: str | None = None):
    rec = big_record(run_id, minutes)
    rec["strategy"]["name"] = "eurusd_m1"
    ended = None if status == "running" else "2021-01-04T02:00:00Z"
    rec |= {
        "mode": "live",
        "status": status,
        "live": {
            "warmup_from": "2020-12-28",
            "started_utc": "2021-01-04T00:00:00Z",
            "ended_utc": ended,
            "ended": None if status == "running" else ("stop" if status == "stopped" else "error"),
            "error": error,
            "magic": 990123,
        },
    }
    return rec


def live_bars(minutes: int) -> list[Bar]:
    return [
        Bar(BIG_START + i * MIN, 1.1 + i / 1e5, 1.1002 + i / 1e5, 1.0998 + i / 1e5,
            1.1001 + i / 1e5, 1, 3)
        for i in range(minutes)
    ]  # fmt: skip


def live_trades(n: int) -> list[Trade]:
    """One trade every 30 minutes from minute 1."""
    out = []
    for k in range(n):
        entry, exit_ = BIG_START + (1 + 30 * k) * MIN, BIG_START + (20 + 30 * k) * MIN
        out.append(Trade(1, entry, 1.1, exit_, 1.1010, 1.0, 10.0, 100.0, "signal"))
    return out


def live_orders(trades: list[Trade]) -> list[OrderEvent]:
    out = []
    for k, t in enumerate(trades):
        out.append(
            OrderEvent(
                2 * k + 1, t.entry_time, "filled", "market", "buy", 1.0, fill_price=t.entry_price
            )
        )
        out.append(
            OrderEvent(
                2 * k + 2, t.exit_time, "filled", "close", "sell", 1.0, fill_price=t.exit_price
            )
        )
    return out  # fmt: skip


def live_metrics(trades: int) -> dict:
    return A_METRICS | {"trades": trades, "net_usd": 100.0 * trades}


def store_live(runs: Path, db: Path, rec: dict, trades: int, *, first: bool = False) -> None:
    from backtester.adapters.storage.run_files import LiveRunFiles  # B3-live-runner

    files = LiveRunFiles(runs)
    if first:
        files.create(RUNNING, rec)
    made = live_trades(trades)
    files.update(
        RUNNING, record=rec, metrics=live_metrics(trades), trades=made,
        bars={Timeframe.M1: live_bars(rec["bars"]["count"])}, elements=[],
        orders=live_orders(made), signals=[], equity=[], log=[],
    )  # fmt: skip
    index = SqliteRunIndex(db)
    index.add(index_row(RUNNING, rec, live_metrics(trades)))
    index.close()


def live_client(paths: tuple[Path, Path]) -> TestClient:
    runs, db = paths
    return api_client(
        runs_dir=runs, db_path=db, web_base_url=BASE, brokers_dir=BROKERS,
        bridge_url=f"http://127.0.0.1:{free_port()}",
    )  # fmt: skip


def shown(c: TestClient, minutes: int) -> tuple:
    """What the API shows of RUNNING: its summary's mode, status and trades, its trade and order
    totals, and its chart's bar times over the whole stored range."""
    summary = c.get(f"/api/v1/runs/{RUNNING}/summary").json()
    trades = c.get(f"/api/v1/runs/{RUNNING}/trades").json()
    orders = c.get(f"/api/v1/runs/{RUNNING}/orders").json()
    chart = c.get(
        f"/api/v1/runs/{RUNNING}/chart",
        params={"from": LIVE_START_S, "to": LIVE_START_S + minutes * 60},
    ).json()
    return (
        (summary["mode"], summary["status"], summary["metrics"]["trades"]),
        trades["total"],
        orders["total"],
        chart["bars"]["time"],
    )


def test_ac_43_a_running_run_shows_what_it_stored_up_to_its_last_m1_bar(
    paths: tuple[Path, Path],
) -> None:
    runs, db = paths
    c = live_client(paths)

    store_live(runs, db, live_record(RUNNING, 30), 1, first=True)
    first = shown(c, 90)
    store_live(runs, db, live_record(RUNNING, 90), 3)
    then = shown(c, 90)

    assert first == (
        ("live", "running", 1), 1, 2, [LIVE_START_S + 60 * i for i in range(30)]
    )  # fmt: skip
    assert then == (
        ("live", "running", 3), 3, 6, [LIVE_START_S + 60 * i for i in range(90)]
    )  # fmt: skip
    body = c.get(f"/api/v1/runs/{RUNNING}/trades").json()
    assert [t["number"] for t in body["trades"]] == [1, 2, 3]


@pytest.mark.parametrize(("status", "error"), [("stopped", None), ("failed", FAILED_ERROR)])
def test_ac_44_an_ended_run_shows_its_status_and_a_failed_ones_error(
    paths: tuple[Path, Path], status: str, error: str | None
) -> None:
    from backtester.adapters.storage.run_files import LiveRunFiles  # B3-live-runner

    runs, db = paths
    store_live(runs, db, live_record(RUNNING, 60), 2, first=True)
    ended = live_record(RUNNING, 60, status, error)
    LiveRunFiles(runs).seal(RUNNING, ended)
    index = SqliteRunIndex(db)
    index.add(index_row(RUNNING, ended, live_metrics(2)))
    index.close()
    c = live_client(paths)

    [row] = [r for r in c.get("/api/v1/runs").json()["runs"] if r["run_id"] == RUNNING]
    summary = c.get(f"/api/v1/runs/{RUNNING}/summary").json()
    record = c.get(f"/api/v1/runs/{RUNNING}").json()["record"]

    assert (row["mode"], row["status"]) == ("live", status)
    assert (summary["mode"], summary["status"]) == ("live", status)
    assert record["status"] == status
    assert record["live"]["error"] == error
    assert c.get(f"/api/v1/runs/{RUNNING}/trades").json()["total"] == 2


# B1-independent-positions AC-31, AC-55: a hedging backtest's two position metrics, and the
# `since` open positions of live runs, on one app (`api_client` costs about 0.07 s each)

HEDGED = "01JFZ0000000000000000000F6"  # a hedging backtest
HELD = "01JFZ0000000000000000000G7"  # a running hedging live run holding positions
FLAT = "01JFZ0000000000000000000H8"  # a running hedging live run holding none
SEALED = "01JFZ0000000000000000000J9"  # a stopped hedging live run, its last open positions kept
NETTED = "01JFZ0000000000000000000K0"  # a running netting live run
OPEN = {"count": 2, "floating_usd": -7.25, "as_of": "2021-01-04T00:29:00Z"}
POSITION_METRICS = {"max_open_positions": 3, "peak_open_risk_usd": 412.5}


@pytest.fixture(scope="module")
def hedged(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    from backtester.adapters.storage.run_files import LiveRunFiles  # B3-live-runner

    root = tmp_path_factory.mktemp("hedged")
    runs, db = root / "runs", root / "db" / "index.sqlite3"
    index = SqliteRunIndex(db)
    rec = mz_record(HEDGED, "tg-1001", "mz0", 1.0)
    rec["config"]["account"] = {"mode": "hedging"}
    RunFiles(runs).write(HEDGED, rec, A_METRICS | POSITION_METRICS, [], {}, [], {}, [], [], (), ())
    index.add(index_row(HEDGED, rec, A_METRICS | POSITION_METRICS))
    files = LiveRunFiles(runs)
    for run_id, status, mode, open_positions in (
        (HELD, "running", "hedging", OPEN), (FLAT, "running", "hedging", None),
        (SEALED, "stopped", "hedging", OPEN), (NETTED, "running", "netting", None),
    ):  # fmt: skip
        live = live_record(run_id, 30, status)
        live["config"]["account"] = {"mode": mode}
        if mode == "hedging":
            live["live"]["open_positions"] = open_positions
        files.create(run_id, live_record(run_id, 30))
        files.update(
            run_id, record=live, metrics=live_metrics(0), trades=[],
            bars={Timeframe.M1: live_bars(30)}, elements=[], orders=[], signals=[], equity=[],
            log=[],
        )  # fmt: skip
        if status != "running":
            files.seal(run_id, live)
        index.add(index_row(run_id, live, live_metrics(0)))
    index.close()
    return api_client(runs_dir=runs, db_path=db, web_base_url=BASE)


def test_ip_ac31_summary_and_compare_hold_the_position_metrics(hedged: TestClient) -> None:
    metrics = hedged.get(f"/api/v1/runs/{HEDGED}/summary").json()["metrics"]
    assert {k: metrics[k] for k in POSITION_METRICS} == POSITION_METRICS
    body = hedged.get("/api/v1/runs/compare", params={"ids": f"{HEDGED},{NETTED}"}).json()
    assert [{k: run["metrics"][k] for k in POSITION_METRICS} for run in body["runs"]] == [
        POSITION_METRICS,
        {"max_open_positions": None, "peak_open_risk_usd": None},  # a run without them
    ]


def test_ip_ac55_the_since_object_holds_the_open_positions(hedged: TestClient) -> None:
    since = {"since": "2021-01-04T00:00:00Z"}
    got = {
        run_id: hedged.get(f"/api/v1/runs/{run_id}/summary", params=since).json()["since"]
        for run_id in (HELD, FLAT, SEALED, NETTED)
    }
    assert got[HELD]["open_positions"] == OPEN
    assert got[HELD]["position"] is None
    # none held, not running, netting
    assert [got[r]["open_positions"] for r in (FLAT, SEALED, NETTED)] == [None, None, None]
    assert hedged.get(f"/api/v1/runs/{HEDGED}/summary").json()["since"] is None
