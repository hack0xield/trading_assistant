"""`GET /api/v1/runs/{run_id}/drift` (B3-drift-check AC-7, AC-8, AC-10, AC-23–AC-29, 6.1, 6.2,
7.2, 7.3)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from api_server import api_client
from fastapi.testclient import TestClient
from test_api_runs import BROKERS, METRICS, QUALITY, free_port, record, vm_hwm_kib

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.run_files import LiveRunFiles, RunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.jobs.jobs import JobStatus, NewJob
from backtester.domain.runs.index import IndexRow

SAMPLE = Path(__file__).resolve().parents[1] / "strategies" / "sample_ma_cross" / "eurusd_h1.json"
T = datetime(2025, 3, 3, 9, tzinfo=UTC)  # the live runs' start
START, END = "2025-03-03T09:00:00Z", "2025-03-03T22:00:00Z"
ID = "01JFZ0000000000000000{:05d}"
LIVE, SIGNAL, BACKTEST, FRESH, NO_TRADES, INDEXED = (ID.format(n) for n in range(1, 7))
RENAMED = ID.format(7)
OLDER, NEWER, ONLY, RENAMED_ONLY = (ID.format(n) for n in (11, 12, 13, 14))  # replays
MISSING = ID.format(99)
COSTS = {
    "spread_points": 7, "min_spread_points": 0, "commission_per_lot": 3.5, "slippage_points": 1,
}  # fmt: skip
BAR = {"spread_points": "bar", "min_spread_points": 0, "slippage_points": 0}


def at(minutes: float) -> datetime:
    return T + timedelta(minutes=minutes)


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def sample() -> dict:
    return json.loads(SAMPLE.read_text())


def live_record(
    run_id: str, mode: str = "live", end: str = END, untraded: Sequence[tuple[str, str]] = ()
) -> dict:
    """A live or signal run's record as `app/live.py` stores it; a live config has no Costs."""
    body = record(run_id) | {"mode": mode, "status": "running", "seed": 5}
    body["strategy"] = {"type": "sample_ma_cross", "version": 1, "name": "eurusd_h1"}
    body["config"] = sample() if mode == "signal" else {
        k: v for k, v in sample().items() if k != "costs"
    }  # fmt: skip
    body["period"] = {"from": "2025-03-03", "to": "2025-03-03", "start_utc": START, "end_utc": end}
    body["live"] = {
        "warmup_from": "2025-02-01", "started_utc": START, "ended_utc": None, "ended": None,
        "error": None, "magic": 7, "position": None, "untraded": [list(u) for u in untraded],
    }  # fmt: skip
    return body


def replay_record(run_id: str, of: str, created: str, costs: dict) -> dict:
    body = record(run_id) | {"mode": "backtest", "status": "done", "created_utc": created}
    body["strategy"] = {"type": "sample_ma_cross", "version": 1, "name": "eurusd_h1"}
    body["config"] = sample() | {"costs": costs}
    body["replay"] = {"run_id": of, "cutoff_utc": END}
    return body


def market(oid: int, step: datetime, side: str, fill: datetime, price: float) -> list[OrderEvent]:
    return [
        OrderEvent(oid, step, "placed", "market", side, 1.0),
        OrderEvent(oid, fill, "filled", "market", side, 1.0, fill_price=price),
    ]


def close(time: datetime, side: str, price: float) -> OrderEvent:
    return OrderEvent(None, time, "filled", "position", side, 1.0, fill_price=price)


# The run: a long the replay also took, 3 points worse in, and a short the replay's broker
# rejected. The replay: that long, and a long at a step the run caught up with no order.
RUN_TRADES = [
    Trade(1, at(10.1), 1.08003, at(60.1), 1.081, 1.0, 9.7, 90.0, "signal", commission=-7.0),
    Trade(-1, at(180.05), 1.082, at(240), 1.081, 0.5, 10.0, 46.5, "signal", commission=-3.5),
]
RUN_ORDERS = [
    *market(1, at(10), "buy", at(10.1), 1.08003),
    close(at(60.1), "sell", 1.081),
    *market(2, at(180), "sell", at(180.05), 1.082),
    close(at(240), "buy", 1.081),
]
REPLAY_TRADES = [
    Trade(1, at(10), 1.08, at(60), 1.081, 1.0, 10.0, 93.0, "signal", commission=-7.0),
    Trade(1, at(360), 1.081, at(420), 1.082, 1.0, 10.0, 100.0, "take_profit"),
]
REPLAY_ORDERS = [
    *market(1, at(10), "buy", at(10), 1.08),
    close(at(60), "sell", 1.081),
    OrderEvent(2, at(180), "rejected", "market", "sell", 0.5, reason="insufficient_margin"),
    *market(3, at(360), "buy", at(360), 1.081),
    close(at(420), "sell", 1.082),
]
DOWN = [(iso(at(300)), iso(at(400)))]


def store_live(root: Path, run_id: str, body: dict, trades: list, orders: list) -> None:
    files = LiveRunFiles(root)
    files.create(run_id, body)
    files.update(
        run_id, record=body, metrics=METRICS, trades=trades, bars={}, elements=[],
        orders=orders, signals=[], equity=[], log=[],
    )  # fmt: skip


def store_replay(root: Path, run_id: str, body: dict, trades: list, orders: list) -> None:
    RunFiles(root).write(run_id, body, METRICS, trades, {}, [], QUALITY, orders, [])


def index(db: Path, run_id: str, created: str, replay_of: str | None) -> None:
    store = SqliteRunIndex(db)
    store.add(
        IndexRow(run_id, created, "sample_ma_cross", "eurusd_h1", "EURUSD", "H1", "2025-03-03",
                 "2025-03-03", "admin", run_id[-2:] * 32, 2, 50.0, replay_of=replay_of)
    )  # fmt: skip
    store.close()


def replay_job(db: Path, job_id: str, of: str, created: datetime, done_run: str | None) -> None:
    """A replay job of `of`: `done` with `done_run`'s run, else still queued."""
    store = SqliteJobs(db)
    replay = {"run_id": of, "start_utc": START, "cutoff_utc": END}
    store.submit(
        NewJob(job_id, "sample_ma_cross", "eurusd_h1", sample(), "2025-02-01", "2025-03-03", 5,
               True, "admin", created, replay=replay),
        None, created,
    )  # fmt: skip
    if done_run is not None:
        assert store.claim_next(created, 4) is not None
        store.finish(job_id, JobStatus.DONE, created, run_id=done_run)
    store.close()


@pytest.fixture(scope="module")
def drift_app(tmp_path_factory: pytest.TempPathFactory) -> TestClient:
    """The app on live, signal and backtest runs, their replays, index rows and replay jobs."""
    tmp_path = tmp_path_factory.mktemp("drift")
    runs, db = tmp_path / "runs", tmp_path / "db" / "i.sqlite3"
    runs.mkdir()
    store_live(runs, LIVE, live_record(LIVE, untraded=DOWN), RUN_TRADES, RUN_ORDERS)
    store_live(runs, FRESH, live_record(FRESH), RUN_TRADES, RUN_ORDERS)
    store_live(runs, NO_TRADES, live_record(NO_TRADES, end=START), [], [])
    store_live(runs, SIGNAL, live_record(SIGNAL, "signal"), [], [])
    store_live(runs, INDEXED, live_record(INDEXED), [], [])
    store_replay(runs, BACKTEST, record(BACKTEST), [], [])
    older = replay_record(OLDER, LIVE, "2026-12-15T09:00:00Z", BAR | {"commission_per_lot": 1.0})
    store_replay(runs, OLDER, older, [], [])
    store_replay(
        runs, NEWER, replay_record(NEWER, LIVE, "2026-12-15T10:00:00Z", COSTS), REPLAY_TRADES,
        REPLAY_ORDERS,
    )  # fmt: skip
    only = replay_record(ONLY, INDEXED, "2026-12-15T08:00:00Z", COSTS)
    store_replay(runs, ONLY, only, [], [])
    index(db, OLDER, older["created_utc"], LIVE)
    index(db, NEWER, "2026-12-15T10:00:00Z", LIVE)
    index(db, ONLY, only["created_utc"], INDEXED)
    # 6.2: a run renamed after its replay: the replay's index row keeps the old name
    renamed = live_record(RENAMED)
    renamed["strategy"]["name"] = "renamed"
    store_live(runs, RENAMED, renamed, [], [])
    renamed_only = replay_record(RENAMED_ONLY, RENAMED, "2026-12-15T08:00:00Z", COSTS)
    store_replay(runs, RENAMED_ONLY, renamed_only, [], [])
    index(db, RENAMED_ONLY, renamed_only["created_utc"], RENAMED)
    created = datetime(2026, 12, 15, 10, tzinfo=UTC)
    replay_job(db, "J1", LIVE, created, NEWER)  # 6.1: the newest done job's run is shown
    replay_job(db, "J2", LIVE, created + timedelta(minutes=5), None)  # a later check, queued
    return api_client(runs_dir=runs, db_path=db, web_base_url="https://bt.example")


def drift_of(client: TestClient, run_id: str) -> dict:
    r = client.get(f"/api/v1/runs/{run_id}/drift")
    assert r.status_code == 200, r.text
    return r.json()


def test_drift_ac_8_offer_and_fallbacks(drift_app: TestClient) -> None:
    def drift(run_id: str) -> dict:
        return drift_of(drift_app, run_id)

    # AC-8: no replay yet: the bar Costs with the commission per lot the run's trades paid,
    # 10.5 USD over 2 x 1.5 lots; 0 without a closed trade
    body = drift(FRESH)
    assert body | {"comparison": None} == {
        "run_id": FRESH, "mode": "live", "cutoff_utc": END,
        "offer": BAR | {"commission_per_lot": 3.5}, "job": None, "replay": None,
        "comparison": None,
    }  # fmt: skip
    body = drift(NO_TRADES)
    assert body["offer"] == BAR | {"commission_per_lot": 0.0}
    assert body["cutoff_utc"] is None  # AC-4: no bar ends after its start

    # 6.2: with no done job, the newest indexed replay of the run
    body = drift(INDEXED)
    assert (body["job"], body["replay"]["run_id"]) == (None, ONLY)
    assert body["comparison"]["summary"]["paired"] == 0
    # ... also after the run's rename (its replay is indexed under the old name)
    assert drift(RENAMED)["replay"]["run_id"] == RENAMED_ONLY

    # D-4: a signal run is offered no Costs
    body = drift(SIGNAL)
    assert (body["mode"], body["offer"], body["replay"]) == ("signal", None, None)

    # 404 for a backtest, a replay, no run and a malformed ID
    for run_id in (BACKTEST, NEWER, MISSING, "nope"):
        assert drift_app.get(f"/api/v1/runs/{run_id}/drift").status_code == 404, run_id


def test_drift_ac_7_ac_10_newest_job_replay_and_comparison(drift_app: TestClient) -> None:
    # AC-7, AC-10: the newest done replay's Costs, the newest job, and the comparison
    body = drift_of(drift_app, LIVE)
    assert body["offer"] == COSTS
    assert body["job"] == {"job_id": "J2", "status": "queued", "error": None}
    assert body["replay"] == {
        "run_id": NEWER, "link": f"https://bt.example/runs/{NEWER}", "costs": COSTS,
        "started_utc": "2026-12-15T10:00:00Z", "cutoff_utc": END,
    }  # fmt: skip
    summary = body["comparison"]["summary"]
    assert summary == {
        "cutoff_utc": END, "run_trades": 2, "replay_trades": 2, "paired": 1, "missed": 1,
        "extra": 1,
        "missed_reasons": {"rejected": 0, "not_filled": 0, "run_down": 1, "no_order": 0},
        "extra_reasons": {"rejected": 1, "not_filled": 0, "run_down": 0, "no_order": 0},
        "run_net_usd": 136.5, "replay_net_usd": 193.0, "net_difference_usd": -56.5,
        "paired_usd": -3.0, "missed_usd": -100.0, "extra_usd": 46.5,
        "entry_slippage_points": 3.0, "exit_slippage_points": 0.0, "extra_costs_usd": 0.0,
    }  # fmt: skip
    rows = body["comparison"]["rows"]
    assert [(r["result"], r["reason"]) for r in rows] == [
        ("missed", "run_down"), ("extra", "rejected"), ("paired", None),
    ]  # fmt: skip
    assert rows[2] == {
        "result": "paired", "reason": None, "direction": "long", "step_utc": iso(at(10)),
        "run": {
            "trade": 1, "entry_time": "2025-03-03T09:10:06Z", "entry_price": 1.08003,
            "exit_time": "2025-03-03T10:00:06Z", "exit_price": 1.081, "exit_reason": "signal",
            "volume": 1.0, "net_usd": 90.0,
        },
        "replay": {
            "trade": 1, "entry_time": iso(at(10)), "entry_price": 1.08, "exit_time": iso(at(60)),
            "exit_price": 1.081, "exit_reason": "signal", "volume": 1.0, "net_usd": 93.0,
        },
        "entry_slippage_points": 3.0, "exit_slippage_points": 0.0, "extra_costs_usd": 0.0,
        "net_difference_usd": -3.0,
    }  # fmt: skip


# 7.2, 7.3: 1,000 trades a side within 2 s and the `api` budget of 300 MiB

BIG_RUN, BIG_REPLAY = ID.format(50), ID.format(51)


def big_side(count: int, shift: float) -> tuple[list[Trade], list[OrderEvent]]:
    """`count` longs and shorts, one an hour; every third trade's order is at a step of its own."""
    trades, orders = [], []
    for i in range(count):
        step = at(60 * i + (30 if shift and i % 3 == 0 else 0))
        side = 1 if i % 2 == 0 else -1
        buy, sell = ("buy", "sell") if side == 1 else ("sell", "buy")
        entry, exit_ = step + timedelta(seconds=shift), step + timedelta(minutes=20)
        price = 1.08 + shift / 1e5
        trades.append(Trade(side, entry, price, exit_, 1.081, 1.0, 10.0, 10.0 + i % 7, "signal",
                            commission=-7.0, swap=-0.1))  # fmt: skip
        orders += [*market(i + 1, step, buy, entry, price), close(exit_, sell, 1.081)]
    return trades, orders


@pytest.mark.slow
@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="needs Linux /proc")
def test_7_2_7_3_drift_of_1000_trades_a_side_within_2_s_and_300_mib(tmp_path: Path) -> None:
    runs, db = tmp_path / "runs", tmp_path / "db" / "i.sqlite3"
    runs.mkdir()
    end = iso(at(60 * 1001))
    trades, orders = big_side(1000, 2.0)
    store_live(runs, BIG_RUN, live_record(BIG_RUN, end=end), trades, orders)
    trades, orders = big_side(1000, 0.0)
    replay = replay_record(BIG_REPLAY, BIG_RUN, "2026-12-15T10:00:00Z", COSTS)
    replay["replay"]["cutoff_utc"] = end
    store_replay(runs, BIG_REPLAY, replay, trades, orders)
    index(db, BIG_REPLAY, replay["created_utc"], BIG_RUN)
    SqliteJobs(db).close()  # the jobs table
    port = free_port()
    env = os.environ | {
        "BT_RUNS_DIR": str(runs),
        "BT_BROKERS_DIR": str(BROKERS),
        "BT_DB_PATH": str(db),
        "MT5_BRIDGE_URL": f"http://127.0.0.1:{free_port()}",
    }
    cmd = [sys.executable, "-m", "uvicorn", "--factory", "backtester.entrypoints.api:create_app"]
    cmd += ["--host", "127.0.0.1", "--port", str(port), "--no-access-log"]
    log = (tmp_path / "uvicorn.log").open("w")
    proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 30
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=60) as c:
            while True:
                try:
                    c.get("/api/v1/runs/" + MISSING)
                    break
                except httpx.TransportError:
                    if time.monotonic() > deadline or proc.poll() is not None:
                        raise
                    time.sleep(0.1)
            started = time.monotonic()
            r = c.get(f"/api/v1/runs/{BIG_RUN}/drift")
            took = time.monotonic() - started
            assert r.status_code == 200, r.text
            summary = r.json()["comparison"]["summary"]
            assert (summary["run_trades"], summary["replay_trades"]) == (1000, 1000)
            assert (summary["paired"], summary["missed"], summary["extra"]) == (666, 334, 334)
            assert took < 2.0, took
        assert vm_hwm_kib(proc.pid) < 300 * 1024
    finally:
        proc.terminate()
        proc.wait(15)
        log.close()
