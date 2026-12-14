"""A rerun and a Save as config… of a live run whose record holds no Costs (B3-live-launcher D-9,
AC-52, AC-53, AC-56, AC-57, 6.19)."""

import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from api_server import api_client
from fastapi.testclient import TestClient
from test_api_runs import BARS, METRICS, QUALITY, TRADES, record

from backtester.adapters.storage.run_files import RunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.app.backtest import RunRequest
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.index import index_row
from backtester.domain.strategy.config import BAR_COSTS, config_dict, rerun_config
from backtester.entrypoints import cli

SAMPLE = Path(__file__).resolve().parents[1] / "strategies" / "sample_ma_cross" / "eurusd_h1.json"
LIVE = "01JFZ0000000000000000005AB"
SIGNAL = "01JFZ0000000000000000005CD"
BACKTEST = "01JFZ0000000000000000005EF"
OLD_LIVE = "01JFZ0000000000000000005GH"  # stored before D-8, with its config's Costs
D9 = {
    "spread_points": "bar",
    "min_spread_points": 0,
    "commission_per_lot": 0.0,
    "slippage_points": 0,
}
OWN = {"spread_points": 7, "min_spread_points": 0, "commission_per_lot": 3.5, "slippage_points": 1}


def sample() -> dict:
    return json.loads(SAMPLE.read_text())


def no_costs() -> dict:
    return {k: v for k, v in sample().items() if k != "costs"}


def run_record(run_id: str) -> dict:
    """A record of `run_id` as each kind of run stores it."""
    out = record(run_id)
    out["strategy"] = {"type": "sample_ma_cross", "version": "1", "name": "eurusd_h1"}
    out["seed"] = 5
    if run_id == LIVE:
        out |= {"mode": "live", "status": "stopped", "config": no_costs()}
    elif run_id == OLD_LIVE:
        out |= {"mode": "live", "status": "stopped", "config": sample() | {"costs": OWN}}
    elif run_id == SIGNAL:
        out |= {"mode": "signal", "status": "stopped", "config": sample() | {"costs": OWN}}
    else:
        out["config"] = sample() | {"costs": OWN}
    return out


# The helper both servers' rerun paths and the UI's rule share (AC-52, AC-57).


def test_ac_52_ac_57_the_bar_costs_are_d9s_object() -> None:
    assert BAR_COSTS == D9


@pytest.mark.parametrize(
    ("run_id", "costs"),
    [(LIVE, D9), (OLD_LIVE, OWN), (SIGNAL, OWN), (BACKTEST, OWN)],
)
def test_ac_52_ac_57_rerun_config_fills_only_a_live_record_with_no_costs(
    run_id: str, costs: dict
) -> None:
    rec = run_record(run_id)
    before = json.dumps(rec, sort_keys=True)
    config = rerun_config(rec)
    assert config["costs"] == costs
    assert {k: v for k, v in config.items() if k != "costs"} == {
        k: v for k, v in rec["config"].items() if k != "costs"
    }
    assert json.dumps(rec, sort_keys=True) == before  # the record is not changed


# `POST /api/v1/jobs` with `rerun_of` (AC-52, AC-57, 6.19)


@pytest.fixture
def runs(tmp_path: Path) -> Path:
    root = tmp_path / "runs"
    for run_id in (LIVE, SIGNAL, BACKTEST, OLD_LIVE):
        RunFiles(root).write(
            run_id, run_record(run_id), METRICS, TRADES, {Timeframe.H1: BARS}, [], QUALITY, [], []
        )
    return root


@pytest.fixture
def db(tmp_path: Path, runs: Path) -> Path:
    path = tmp_path / "db" / "index.sqlite3"
    index = SqliteRunIndex(path)
    for run_id in (LIVE, SIGNAL, BACKTEST, OLD_LIVE):
        index.add(index_row(run_id, run_record(run_id), METRICS))
    index.close()
    return path


@pytest.fixture
def client(tmp_path: Path, runs: Path, db: Path) -> TestClient:
    image = tmp_path / "image"
    (image / "sample_ma_cross").mkdir(parents=True)
    shutil.copy(SAMPLE, image / "sample_ma_cross" / "eurusd_h1.json")
    return api_client(
        db_path=db, runs_dir=runs, strategies_dir=image, saved_strategies_dir=tmp_path / "saved"
    )


def stored_config(db: Path, job_id: str) -> dict:
    with sqlite3.connect(db) as c:
        row = c.execute("SELECT config_json FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    return json.loads(row[0])


def test_ac_52_ac_57_rerun_of_fills_the_bar_costs_of_a_live_run_only(
    client: TestClient, db: Path
) -> None:
    r = client.post("/api/v1/jobs", json={"rerun_of": LIVE})
    assert r.status_code == 201, r.json()
    assert r.json()["config"]["costs"] == D9
    assert r.json()["overrides"] is None
    assert stored_config(db, r.json()["job_id"])["costs"] == D9
    for run_id in (SIGNAL, BACKTEST, OLD_LIVE):
        r = client.post("/api/v1/jobs", json={"rerun_of": run_id})
        # the same config, period and seed: the second and third are the first's twin (200)
        assert r.status_code in (200, 201), (run_id, r.json())
        assert r.json()["config"]["costs"] == OWN, run_id


def test_ac_52_overrides_apply_over_the_bar_costs(client: TestClient) -> None:
    body = {"rerun_of": LIVE, "overrides": {"costs": {"spread_points": 10}}}
    r = client.post("/api/v1/jobs", json=body)
    assert r.status_code == 201, r.json()
    assert r.json()["config"]["costs"] == D9 | {"spread_points": 10}


def test_ac_52_6_19_a_null_costs_override_removes_the_bar_costs(client: TestClient) -> None:
    r = client.post("/api/v1/jobs", json={"rerun_of": LIVE, "overrides": {"costs": None}})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("rerun_of: config costs")


# Save as config… (AC-56): the UI sends the bar Costs; the record keeps none.


def test_ac_56_a_live_run_saved_with_the_bar_costs_keeps_a_record_with_no_costs(
    client: TestClient, runs: Path, tmp_path: Path
) -> None:
    body = no_costs() | {"costs": D9, "period": {"from": "2025-03-03", "to": "2025-03-03"}}
    r = client.post(f"/api/v1/strategies/sample_ma_cross/mine?run_id={LIVE}", json=body)
    assert (r.status_code, r.json()) == (201, {"config": "strategies/sample_ma_cross/mine.json"})
    saved = json.loads((tmp_path / "saved" / "sample_ma_cross" / "mine.json").read_text())
    assert saved["costs"] == D9
    stored = json.loads((runs / LIVE / "record.json").read_text())
    assert stored["strategy"]["name"] == "mine"
    assert "costs" not in stored["config"]


# `bt rerun` (AC-52, AC-53, AC-57): the config it runs, up to the run itself.


@pytest.fixture
def ran(runs: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[RunRequest]:
    taken: list[RunRequest] = []

    def execute(request: RunRequest, *_: object) -> int:
        taken.append(request)
        return 0

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BT_RUNS_DIR", str(runs))
    monkeypatch.setenv("BT_SAVED_STRATEGIES_DIR", str(tmp_path / "saved"))
    monkeypatch.setenv("MT5_LOGIN", "5012345")
    monkeypatch.setenv("MT5_SERVER", "MetaQuotes-Demo")
    monkeypatch.delenv("BT_TIMEZONE", raising=False)
    monkeypatch.setattr(cli, "_execute", execute)
    return taken


def costs_of(request: RunRequest) -> dict:
    return config_dict(request.config)["costs"]


def test_ac_52_bt_rerun_of_a_live_run_runs_with_the_bar_costs(ran: list[RunRequest]) -> None:
    assert cli.main(["rerun", LIVE]) == 0
    assert [costs_of(r) for r in ran] == [D9]


@pytest.mark.parametrize(
    ("sets", "costs"),
    [
        (["costs.spread_points=10"], D9 | {"spread_points": 10}),
        (["costs.commission_per_lot=3.5"], D9 | {"commission_per_lot": 3.5}),
        (["costs.min_spread_points=2", "costs.slippage_points=1"],
         D9 | {"min_spread_points": 2, "slippage_points": 1}),
    ],
)  # fmt: skip
def test_ac_53_set_names_a_field_of_the_bar_costs(
    ran: list[RunRequest], sets: list[str], costs: dict
) -> None:
    argv = ["rerun", LIVE]
    for item in sets:
        argv += ["--set", item]
    assert cli.main(argv) == 0
    assert [costs_of(r) for r in ran] == [costs]


@pytest.mark.parametrize("run_id", [SIGNAL, BACKTEST, OLD_LIVE])
def test_ac_57_bt_rerun_keeps_the_costs_a_record_holds(ran: list[RunRequest], run_id: str) -> None:
    assert cli.main(["rerun", run_id]) == 0
    assert [costs_of(r) for r in ran] == [OWN]
