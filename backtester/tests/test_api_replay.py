"""`POST /api/v1/runs/{run_id}/replay` and a replay's record through `GET /api/v1/runs/{run_id}`
(B3-drift-check AC-10, AC-12, AC-15, AC-16, AC-22, D-4, 6.16, 9.1)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from api_server import api_client
from fastapi.testclient import TestClient
from test_api_drift import (
    COSTS,
    END,
    START,
    live_record,
    replay_record,
    sample,
    store_live,
    store_replay,
)
from test_api_runs import record
from test_replay_jobs import changed

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.runs.origin import replay_origin
from backtester.domain.strategy.config import config_dict, parse_config
from backtester.domain.strategy.registry import STRATEGY_TYPES

ID = "01JFZ00000000000000000R{:03d}"
LIVE, SIGNAL, BACKTEST, OLD_TYPE, NOTHING_YET, REPLAY = (ID.format(n) for n in range(1, 7))
MISSING = ID.format(99)


# The live run's recorded config as `app/live.py` stores it: resolved, with no Costs
RECORDED = config_dict(parse_config(sample(), STRATEGY_TYPES).config, live=True)


def jobs_count(db: Path) -> int:
    with sqlite3.connect(db) as c:
        return c.execute("SELECT count(*) FROM jobs").fetchone()[0]


@pytest.fixture
def stored(tmp_path: Path) -> tuple[TestClient, Path]:
    """The app on a live, a signal, a backtest, an old-version and a no-bar-yet run."""
    runs, db = tmp_path / "runs", tmp_path / "db" / "i.sqlite3"
    runs.mkdir()
    store_live(runs, LIVE, live_record(LIVE) | {"config": RECORDED}, [], [])
    store_live(runs, SIGNAL, live_record(SIGNAL, "signal"), [], [])
    old = live_record(OLD_TYPE)
    old["strategy"]["version"] = 0
    store_live(runs, OLD_TYPE, old, [], [])
    store_live(runs, NOTHING_YET, live_record(NOTHING_YET, end=START), [], [])
    store_replay(runs, BACKTEST, record(BACKTEST), [], [])
    SqliteRunIndex(db).close()
    return api_client(runs_dir=runs, db_path=db), db


def test_replay_ac_10_ac_12_ac_15_ac_16_d_4_jobs_and_refusals(
    stored: tuple[TestClient, Path],
) -> None:
    client, db = stored

    def post(run_id: str, body: dict, **headers: str):
        return client.post(f"/api/v1/runs/{run_id}/replay", json=body, headers=headers)

    # AC-15, D-4, 9.1 and 404s first: none stores a job
    r = post(OLD_TYPE, {"costs": COSTS})
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "strategy type sample_ma_cross is version 1 now; the run recorded version 0"
    )
    refusals = [
        (LIVE, {}, 422, "costs: required to replay a live run"),
        (LIVE, {"costs": None}, 422, "costs: required to replay a live run"),
        (SIGNAL, {"costs": COSTS}, 422, "costs: a signal run is replayed with its own Costs"),
        (LIVE, {"costs": COSTS | {"slippage_points": -1}}, 422, "costs.slippage_points: "),
        (LIVE, {"costs": COSTS | {"fee": 1}}, 422, "costs.fee: "),
        (LIVE, {"costs": {"spread_points": 0, "min_spread_points": 3}}, 422, "costs.min_spread"),
        (NOTHING_YET, {"costs": COSTS}, 422, "nothing to compare yet"),
        (BACKTEST, {"costs": COSTS}, 404, f"no live or signal run {BACKTEST}"),
        (MISSING, {"costs": COSTS}, 404, f"no live or signal run {MISSING}"),
        ("nope", {"costs": COSTS}, 404, "no live or signal run nope"),
    ]
    for run_id, body, status, detail in refusals:
        r = post(run_id, body)
        assert (r.status_code, r.json()["detail"][: len(detail)]) == (status, detail), body
    assert post(LIVE, {"costs": COSTS}, **{"X-Requester": "Bad Name"}).status_code == 422
    assert jobs_count(db) == 0

    # AC-10, AC-12: a live run's job: its type, name, seed, warm-up day, last day and recorded
    # config with the dialog's Costs; requester `admin` (6.16)
    r = post(LIVE, {"costs": COSTS})
    assert r.status_code == 201, r.text
    job = r.json()
    config = {k: v for k, v in sample().items() if k != "costs"} | {"costs": COSTS}
    assert (job["status"], job["strategy"], job["from"], job["to"], job["seed"]) == (
        "queued", "sample_ma_cross/eurusd_h1", "2025-02-01", "2025-03-03", 5,
    )  # fmt: skip
    assert (job["requester"], job["rerun_of"], job["overrides"]) == ("admin", None, None)
    assert job["config"] == config_dict(parse_config(config, STRATEGY_TYPES).config)
    assert job["config"]["costs"] == COSTS
    stored = SqliteJobs(db).get(job["job_id"])
    assert stored is not None
    assert stored.replay == {"run_id": LIVE, "start_utc": START, "cutoff_utc": END}
    # AC-22: the origin's base is the live run's recorded config, so the dialog's Costs show
    assert stored.origin == replay_origin(LIVE, RECORDED)
    assert changed(stored.origin["config"], job["config"]) == [
        "costs.commission_per_lot", "costs.min_spread_points", "costs.slippage_points",
        "costs.spread_points",
    ]  # fmt: skip

    # AC-16: a second start while it is queued answers that job and stores none
    r = post(LIVE, {"costs": COSTS | {"slippage_points": 3}})
    assert (r.status_code, r.json()["job_id"]) == (200, job["job_id"])
    assert jobs_count(db) == 1

    # D-4: a signal run replays with its own Costs; the requester from `X-Requester`
    r = post(SIGNAL, {"costs": None}, **{"X-Requester": "agent-1"})
    assert r.status_code == 201, r.text
    assert r.json()["config"] == config_dict(parse_config(sample(), STRATEGY_TYPES).config)
    assert r.json()["requester"] == "agent-1"
    assert jobs_count(db) == 2


def test_record_ac_22_a_replays_record_and_origin(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    runs.mkdir()
    body = replay_record(REPLAY, LIVE, "2026-12-15T10:00:00Z", COSTS)
    body["origin"] = replay_origin(LIVE, RECORDED)
    store_replay(runs, REPLAY, body, [], [])
    got = api_client(runs_dir=runs).get(f"/api/v1/runs/{REPLAY}")
    assert got.status_code == 200, got.text
    out = got.json()
    assert out["record"]["replay"] == {"run_id": LIVE, "cutoff_utc": END}
    assert (out["record"]["origin"]["kind"], out["record"]["origin"]["name"]) == ("replay", LIVE)
    assert out["record"]["origin"]["config"] == RECORDED
    assert out["base_now"] is None  # 1.6: its base is a run's record, not a file
