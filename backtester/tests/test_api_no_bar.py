"""The API on a live run with no bar yet, read from the folder the live runner writes at its start
(live-start AC-9–AC-11, plan 1.8 (g)).

The runner starts at 09:00:30 on the rig's clock, which does not move, so it stores no bar: its
folder holds the record, an empty `metrics.json` and empty tables, as a real run's folder does
until the first bar of its lowest timeframe closes."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from api_server import api_client
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_live_run import RUN_ID, Live

from backtester.adapters.storage.run_files import LiveRunFiles, RunReader
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.entrypoints.api_stream import stream_router

CONFIG = json.loads(Path("strategies/sample_ma_cross/eurusd_m1.json").read_text())


class Started(Exception):
    """Raised at the first stop check, which comes after the warm-up: the run as it started."""


def _started() -> None:
    raise Started


@pytest.fixture(scope="module")
def started(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[TestClient, Path]]:
    root = tmp_path_factory.mktemp("no-bar")
    runs, db = root / "runs", root / "db" / "backtester.sqlite3"
    runs.mkdir()
    index = SqliteRunIndex(db)
    live = Live(runs=LiveRunFiles(runs), index=index)  # type: ignore[arg-type]
    live.stop = _started  # type: ignore[method-assign]
    with pytest.raises(Started):
        live.run(strategy=STRATEGY_TYPES["sample_ma_cross"], config=CONFIG)
    index.close()
    yield api_client(runs_dir=runs, db_path=db), runs


def test_start_ac_9_the_run_answers_with_no_bar_and_the_metrics_of_no_trade(
    started: tuple[TestClient, Path],
) -> None:
    client, runs = started
    assert json.loads((runs / RUN_ID / "metrics.json").read_text()) == {}  # as the runner wrote
    r = client.get(f"/api/v1/runs/{RUN_ID}")
    assert r.status_code == 200, r.text
    body = r.json()
    record = body["record"]
    assert (record["mode"], record["status"]) == ("live", "running")
    bars = record["bars"]
    assert (bars["count"], bars["first_utc"], bars["last_utc"]) == (0, None, None)
    metrics = body["metrics"]
    assert {k: metrics[k] for k in NO_TRADE} == NO_TRADE
    assert body["chart"] is True


# AC-9: the run's balance is the config's default, 100,000 USD.
NO_TRADE = {
    "trades": 0,
    "wins": 0,
    "win_rate": None,
    "net_points": 0.0,
    "net_usd": 0.0,
    "starting_balance": 100_000.0,
    "final_balance": 100_000.0,
    "max_drawdown_points": 0.0,
    "max_drawdown_usd": 0.0,
}


def test_start_ac_10_the_chart_answers_the_lowest_timeframe_with_no_bar_and_no_value(
    started: tuple[TestClient, Path],
) -> None:
    client, _ = started
    r = client.get(f"/api/v1/runs/{RUN_ID}/chart")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["timeframe"] == "M1"
    assert body["bars"]["time"] == [] and all(v == [] for v in body["bars"].values())
    elements = body["elements"]
    assert [e["name"] for e in elements] == ["SMA 10", "SMA 30"]  # declared, with no value
    for element in elements:
        assert element["has_final"] is False
        views = [element["used"], element["final"]]
        for edge in ("before", "after"):
            if element.get(edge) is not None:
                views += [element[edge]["used"], element[edge]["final"]]
        assert all(v in ([], None) for view in views for v in view.values()), element


def test_start_ac_11_every_other_endpoint_answers_the_run(
    started: tuple[TestClient, Path],
) -> None:
    client, runs = started
    paths = [
        f"/api/v1/runs/{RUN_ID}/{tail}"
        for tail in ("summary", "equity", "trades", "orders", "signals", "log", "drift")
    ]
    for path in [*paths, "/api/v1/runs"]:
        r = client.get(path)
        assert r.status_code == 200, (path, r.text)
    listed = client.get("/api/v1/runs").json()["runs"]
    assert [(row["run_id"], row["status"]) for row in listed] == [(RUN_ID, "running")]
    app = FastAPI()  # the stream's first message, then the stream ends as at a shutdown
    app.include_router(stream_router(RunReader(runs), exiting=lambda: True))
    with TestClient(app) as stream:
        r = stream.get(f"/api/v1/runs/{RUN_ID}/stream")
    assert r.status_code == 200 and '"status":"running"' in r.text.replace(" ", "")


def test_start_ac_9_the_metrics_of_no_trade_take_the_config_s_balance(tmp_path: Path) -> None:
    runs, db = tmp_path / "runs", tmp_path / "db" / "backtester.sqlite3"
    runs.mkdir()
    index = SqliteRunIndex(db)
    live = Live(runs=LiveRunFiles(runs), index=index)  # type: ignore[arg-type]
    live.stop = _started  # type: ignore[method-assign]
    config = CONFIG | {"account": {"balance": 25_000, "leverage": 100}}
    with pytest.raises(Started):
        live.run(strategy=STRATEGY_TYPES["sample_ma_cross"], config=config)
    index.close()
    body = api_client(runs_dir=runs, db_path=db).get(f"/api/v1/runs/{RUN_ID}").json()
    assert body["record"]["config"]["account"]["balance"] == 25_000
    metrics = body["metrics"]
    assert {k: metrics[k] for k in NO_TRADE} == NO_TRADE | {
        "starting_balance": 25_000.0,
        "final_balance": 25_000.0,
    }
