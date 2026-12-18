"""`POST /api/v1/live-runs` and `POST /api/v1/runs/{run_id}/stop` (B3-live-launcher AC-17, AC-18,
AC-20–AC-23, AC-29–AC-31, AC-41)."""

from __future__ import annotations

import io
import json
import logging
import shutil
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from api_server import api_client, unchanged
from fakes import FakeOrderTerminal
from fastapi.testclient import TestClient

from backtester.adapters.mt5.client import Mt5Error, Mt5Unavailable
from backtester.adapters.storage.live_runs import SqliteLiveRuns
from backtester.entrypoints.api import JsonLogFormatter
from backtester.entrypoints.contract import OPERATIONS

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 14, 9, 0, 0, tzinfo=UTC)
GOOD = {"mode": "live", "strategy": "sample_ma_cross/eurusd_h1"}
MISSING = "01JFZ0000000000000000000MV"


def write_page(runs: Path, run_id: str, status: str) -> None:
    """The run folder with a record of `status`, as the live process writes it."""
    folder = runs / run_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "record.json").write_text(json.dumps({"run_id": run_id, "status": status}))


class Rig:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MT5_LOGIN", "5012345")
        monkeypatch.setenv("MT5_SERVER", "MetaQuotes-Demo")
        self.db = tmp_path / "db" / "bt.sqlite3"
        self.db.parent.mkdir()
        configs = tmp_path / "strategies" / "sample_ma_cross"
        configs.mkdir(parents=True)
        shutil.copy(ROOT / "strategies/sample_ma_cross/eurusd_h1.json", configs)
        self.terminal = FakeOrderTerminal()
        self.slept = 0.0
        self.claim = True
        self.runs = tmp_path / "runs"
        self.write_folder = True  # the live service writes the run folder when it takes the run
        self.folder_after = 0.0  # ... once the start has slept this long
        self.refuse: str | None = None  # the live process refuses the run with this error:
        self.refuse_after = 0.0  # its folder gets a `failed` record, its row this long after
        self.fail: Exception | None = None
        self.client: TestClient = api_client(
            db_path=self.db,
            strategies_dir=tmp_path / "strategies",
            saved_strategies_dir=tmp_path / "saved",
            runs_dir=tmp_path / "runs",
            brokers_dir=ROOT / "brokers",
            web_base_url="http://ui.test",
            now=lambda: NOW,
            live_terminal=self.make_terminal,
            live_sleep=self.sleep,
            live_monotonic=lambda: self.slept,
        )

    def make_terminal(self, profile):
        if self.fail is not None:
            raise self.fail
        return self.terminal

    def sleep(self, seconds: float) -> None:
        self.slept += seconds
        if self.claim:
            store = SqliteLiveRuns(self.db)
            for row in store.active():
                store.claim(row.run_id, NOW)
                if self.write_folder and self.slept >= self.folder_after:
                    status = "running" if self.refuse is None else "failed"
                    write_page(self.runs, row.run_id, status)
                if self.refuse is not None and self.slept >= self.refuse_after:
                    store.finish(row.run_id, "failed", self.refuse, NOW)
            store.close()

    def rows(self):
        store = SqliteLiveRuns(self.db)
        try:
            return store.all()
        finally:
            store.close()


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Rig:
    return Rig(tmp_path, monkeypatch)


@pytest.fixture(scope="module")
def idle(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Rig]:
    """One rig for the tests whose request is refused before any run is stored (AC-16)."""
    root = tmp_path_factory.mktemp("live")
    with pytest.MonkeyPatch.context() as mp:
        rig = Rig(root, mp)
        with unchanged(root / "strategies"):
            yield rig


def test_ac_17_a_valid_start_creates_the_run_and_answers_201(rig: Rig) -> None:
    r = rig.client.post(
        "/api/v1/live-runs", json=GOOD | {"signals": True}, headers={"X-Requester": "bob"}
    )
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"run_id", "link", "detail"} and body["detail"] is None
    assert body["link"] == f"http://ui.test/runs/{body['run_id']}"
    [row] = rig.rows()
    assert (row.run_id, row.mode, row.status, row.requester, row.signals) == (
        body["run_id"], "live", "running", "bob", True
    )  # fmt: skip
    assert row.warmup_from == "2026-09-15"  # 90 days before the start
    assert rig.client.post("/api/v1/live-runs", json=GOOD | {"mode": "signal"}).status_code == 201
    assert rig.rows()[-1].requester == "admin" or rig.rows()[0].requester == "admin"


def test_start_ac_7_a_run_that_failed_after_the_take_answers_422_with_its_error(
    rig: Rig,
) -> None:
    rig.write_folder = False
    rig.refuse = "boom\x1b[31m"
    r = rig.client.post("/api/v1/live-runs", json=GOOD)
    [row] = rig.rows()
    assert row.status == "failed"
    detail = r.json()["detail"]
    assert r.status_code == 422 and row.run_id in detail and "boom" in detail
    assert "\x1b" not in detail


def test_start_ac_7_a_refused_run_whose_failed_folder_comes_before_its_row_answers_422(
    rig: Rig,
) -> None:
    # live-start AC-6: the refused run's folder and index row are written before its row ends
    rig.refuse, rig.refuse_after = "no broker profile for 5012345 on MetaQuotes-Demo", 2.0
    r = rig.client.post("/api/v1/live-runs", json=GOOD)
    [row] = rig.rows()
    assert (rig.runs / row.run_id / "record.json").is_file() and row.status == "failed"
    detail = r.json()["detail"]
    assert r.status_code == 422 and row.run_id in detail and "no broker profile" in detail
    assert 2 <= rig.slept < 3


def test_start_ac_1_the_start_waits_for_the_run_folder_and_answers_201(rig: Rig) -> None:
    rig.folder_after = 3.0  # the folder appears after the take
    r = rig.client.post("/api/v1/live-runs", json=GOOD)
    assert r.status_code == 201
    run_id = r.json()["run_id"]
    assert (rig.runs / run_id).is_dir() and r.json()["link"].endswith(run_id)
    assert 3 <= rig.slept < 4


def test_start_ac_3_a_run_with_no_folder_after_60_s_answers_202_and_goes_on(rig: Rig) -> None:
    rig.write_folder = False
    r = rig.client.post("/api/v1/live-runs", json=GOOD)
    [row] = rig.rows()
    body = r.json()
    assert r.status_code == 202
    assert (body["run_id"], body["link"]) == (row.run_id, None)
    assert "still starting" in body["detail"] and "Live now" in body["detail"]
    assert row.status == "running"  # the run goes on
    assert 60 <= rig.slept < 63


def test_ac_18_the_record_holds_the_merged_config_and_the_config_name(rig: Rig) -> None:
    r = rig.client.post(
        "/api/v1/live-runs",
        json=GOOD | {"overrides": {"params": {"fast": 5}, "costs": {"spread_points": 3}}},
    )
    assert r.status_code == 201
    [row] = rig.rows()
    assert (row.name, row.config["params"]["fast"]) == ("eurusd_h1", 5)
    assert "costs" not in row.config  # a live run's config holds no costs (AC-49)
    whole = json.loads((ROOT / "strategies/sample_ma_cross/eurusd_h1.json").read_text())
    r = rig.client.post("/api/v1/live-runs", json={"mode": "signal", "config": whole})
    assert r.status_code == 201
    signal = {x.run_id: x for x in rig.rows()}[r.json()["run_id"]]
    assert (signal.name, signal.config["costs"]["spread_points"]) == ("", 10)


@pytest.mark.parametrize(
    ("body", "field"),
    [
        (GOOD | {"overrides": {"params": {"fast": "x"}}}, "overrides: params"),
        (GOOD | {"overrides": {"period": {}}}, "overrides.period"),
        (GOOD | {"strategy": "sample_ma_cross/nope"}, "no strategy config"),
        ({"mode": "live"}, "strategy"),
        (GOOD | {"config": {"type": "sample_ma_cross"}}, "strategy"),
        ({"mode": "live", "config": {"type": "sample_ma_cross"}}, "config:"),
        ({"mode": "paper", "strategy": GOOD["strategy"]}, "mode:"),
        (GOOD | {"extra": 1}, "extra:"),
        (GOOD | {"strategy": "bad name"}, "strategy:"),
    ],
)
def test_ac_20_an_invalid_request_is_422_and_creates_no_run(
    idle: Rig, body: dict, field: str
) -> None:
    r = idle.client.post("/api/v1/live-runs", json=body)
    assert r.status_code == 422
    assert field in r.json()["detail"]
    assert idle.rows() == []


def test_ac_20_a_bad_requester_is_422(idle: Rig) -> None:
    r = idle.client.post("/api/v1/live-runs", json=GOOD, headers={"X-Requester": "Bad Name"})
    assert (r.status_code, r.json()["detail"]) == (422, "bad X-Requester")


BAD_COSTS = [
    None,
    {"spread_points": -1},
    {"spread_points": "abc"},
    {"spread_points": 1, "min_spread_points": 5},
]


def costs_file(rig: Rig, costs: dict | None) -> str:
    """A copy of eurusd_h1 with `costs` (left out when None); its `strategy` value."""
    data = json.loads((ROOT / "strategies/sample_ma_cross/eurusd_h1.json").read_text())
    data.pop("costs")
    if costs is not None:
        data["costs"] = costs
    folder = rig.db.parent.parent / "strategies" / "sample_ma_cross"
    (folder / "odd_costs.json").write_text(json.dumps(data))
    return "sample_ma_cross/odd_costs"


@pytest.mark.parametrize("costs", [None, {"spread_points": -1}])
def test_ac_48_ac_49_a_live_start_ignores_and_drops_any_costs(rig: Rig, costs: dict | None) -> None:
    strategy = costs_file(rig, costs)
    whole = json.loads((ROOT / "strategies/sample_ma_cross/eurusd_h1.json").read_text())
    whole.pop("costs")
    if costs is not None:
        whole["costs"] = costs
    bodies = [
        {"mode": "live", "strategy": strategy},
        GOOD | {"overrides": {"costs": costs}},  # a null deletes the file's costs
        {"mode": "live", "config": whole},
    ]
    for body in bodies:
        r = rig.client.post("/api/v1/live-runs", json=body)
        assert r.status_code == 201, (body, r.json())
    assert len(rig.rows()) == 3
    assert all("costs" not in row.config for row in rig.rows())


def test_ac_48_a_live_start_still_checks_every_other_field(idle: Rig) -> None:
    body = GOOD | {"overrides": {"costs": {"spread_points": -1}, "params": {"fast": "x"}}}
    r = idle.client.post("/api/v1/live-runs", json=body)
    assert r.status_code == 422 and "params" in r.json()["detail"]
    assert idle.rows() == []


@pytest.mark.parametrize("costs", [c for c in BAD_COSTS if c != {"spread_points": "abc"}])
def test_ac_50_a_signal_start_with_bad_costs_is_422_naming_them(
    rig: Rig, costs: dict | None
) -> None:
    strategy = costs_file(rig, costs)
    whole = json.loads((ROOT / "strategies/sample_ma_cross/eurusd_h1.json").read_text())
    whole.pop("costs")
    if costs is not None:
        whole["costs"] = costs
    bodies = [
        {"mode": "signal", "strategy": strategy},
        {"mode": "signal", "config": whole},
        {"mode": "signal", "strategy": GOOD["strategy"], "overrides": {"costs": costs}},
    ]
    for body in bodies:
        r = rig.client.post("/api/v1/live-runs", json=body)
        assert r.status_code == 422, body
        assert "costs" in r.json()["detail"]
    assert rig.rows() == []


def test_ac_21_a_refused_check_is_422_with_the_cli_message(rig: Rig) -> None:
    rig.terminal.info["trade_mode"] = 2
    r = rig.client.post("/api/v1/live-runs", json=GOOD)
    assert r.status_code == 422
    assert "is not a demo account" in r.json()["detail"]
    assert rig.rows() == [] and rig.terminal.ops() == ["account"]
    # a signal run starts whatever the trade mode (B3-live-runner AC-7)
    assert rig.client.post("/api/v1/live-runs", json=GOOD | {"mode": "signal"}).status_code == 201


def test_ac_21_another_account_is_422(rig: Rig) -> None:
    rig.terminal.info["login"] = 99
    r = rig.client.post("/api/v1/live-runs", json=GOOD)
    assert r.status_code == 422 and "not 5012345" in r.json()["detail"]
    assert rig.rows() == []


@pytest.mark.parametrize("error", [Mt5Unavailable("down"), Mt5Error("MT5 not connected")])
def test_ac_22_an_unanswering_terminal_is_503_naming_mt5(rig: Rig, error: Exception) -> None:
    rig.fail = error
    r = rig.client.post("/api/v1/live-runs", json=GOOD)
    assert r.status_code == 503 and "MT5" in r.json()["detail"]
    assert rig.rows() == []


def test_ac_23_a_run_the_service_does_not_take_is_503_and_abandoned(rig: Rig) -> None:
    rig.claim = False
    r = rig.client.post("/api/v1/live-runs", json=GOOD)
    assert r.status_code == 503
    assert "live service is not running" in r.json()["detail"]
    [row] = rig.rows()
    assert row.status == "abandoned"
    assert 30 <= rig.slept < 31


def started(rig: Rig) -> str:
    return rig.client.post("/api/v1/live-runs", json=GOOD).json()["run_id"]


def test_ac_29_a_stop_stores_the_request_and_answers_202(rig: Rig) -> None:
    run_id = started(rig)
    r = rig.client.post(f"/api/v1/runs/{run_id}/stop", json={"keep_positions": True})
    assert r.status_code == 202
    assert r.json() == {"run_id": run_id, "stop_requested": "2026-12-14T09:00:00Z"}
    store = SqliteLiveRuns(rig.db)
    request = store.stop_request(run_id)
    store.close()
    assert request is not None and request.keep_positions is True


def test_ac_30_a_second_stop_is_202_and_changes_nothing(rig: Rig) -> None:
    run_id = started(rig)
    rig.client.post(f"/api/v1/runs/{run_id}/stop", json={"keep_positions": True})
    r = rig.client.post(f"/api/v1/runs/{run_id}/stop", json={"keep_positions": False})
    assert r.status_code == 202
    assert r.json()["stop_requested"] == "2026-12-14T09:00:00Z"
    store = SqliteLiveRuns(rig.db)
    request = store.stop_request(run_id)
    store.close()
    assert request is not None and request.keep_positions is True


def test_ac_31_a_run_that_is_not_running_is_409_naming_it(rig: Rig) -> None:
    run_id = started(rig)
    store = SqliteLiveRuns(rig.db)
    store.finish(run_id, "stopped", None, NOW)
    store.close()
    r = rig.client.post(f"/api/v1/runs/{run_id}/stop", json={"keep_positions": False})
    assert r.status_code == 409
    assert r.json()["detail"] == f"run {run_id} is stopped, not running"


@pytest.mark.parametrize("run_id", [MISSING, "nope", "bad%07id"])
def test_ac_31_an_unknown_or_malformed_run_is_404(idle: Rig, run_id: str) -> None:
    r = idle.client.post(f"/api/v1/runs/{run_id}/stop", json={"keep_positions": False})
    assert r.status_code == 404
    assert r.json()["detail"] == "no live or signal run " + run_id.replace("%07", "\\x07")


def test_ac_31_a_bad_stop_body_is_422(rig: Rig) -> None:
    run_id = started(rig)
    assert rig.client.post(f"/api/v1/runs/{run_id}/stop", json={}).status_code == 422
    assert (
        rig.client.post(
            f"/api/v1/runs/{run_id}/stop", json={"keep_positions": True, "x": 1}
        ).status_code
        == 422
    )


def test_ac_41_the_endpoints_are_outside_the_contract_and_mcp() -> None:
    contract = (ROOT / "contract/v1.json").read_text() + (ROOT / "contract/mcp-v1.json").read_text()
    assert "live-runs" not in contract and "/stop" not in contract
    assert not any("live-runs" in str(op) or "stop" in str(op) for op in OPERATIONS)
    # The app's schema, as `test_openapi_schema.py` keeps `web/openapi.json` equal to it.
    paths = json.loads((ROOT / "web/openapi.json").read_text())["paths"]
    assert "/api/v1/live-runs" in paths and "/api/v1/runs/{run_id}/stop" in paths


def test_start_and_stop_each_log_one_json_line(rig: Rig) -> None:
    [handler] = [
        h for h in logging.getLogger().handlers if isinstance(h.formatter, JsonLogFormatter)
    ]
    assert isinstance(handler, logging.StreamHandler)
    out = io.StringIO()
    old = handler.setStream(out)
    try:
        run_id = started(rig)
        rig.client.post(f"/api/v1/runs/{run_id}/stop", json={"keep_positions": False})
    finally:
        handler.setStream(old)
    lines = [json.loads(s) for s in out.getvalue().splitlines()]
    events = [json.loads(s["message"]) for s in lines if s["logger"].endswith("api_live")]
    assert [e["event"] for e in events] == ["live_start", "live_stop"]
    assert events[0]["run_id"] == run_id == events[1]["run_id"]
