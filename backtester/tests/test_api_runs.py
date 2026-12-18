"""Read endpoints for one run (B1-minimal-chart AC-12–AC-18, 7.1, 7.2, 7.6).

Fixture runs are written by `RunFiles` into `tmp_path`, as `bt run` writes them.
"""

import gzip
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from api_server import api_client, running_api, unchanged
from big_run import ORDER_ROWS, REFUSED_ROWS, write_big_run
from conftest import RunningBridge
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backtester.adapters.storage.run_files import TIME, RunFiles, RunReader
from backtester.adapters.storage.ulid import is_run_id
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import EquityPoint
from backtester.domain.runs.origin import config_origin, defaults_origin, missing_origin
from backtester.domain.strategy.elements import ElementRow
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.domain.strategy.signals import Signal
from backtester.entrypoints.api_runs import runs_router

PROJECT = Path(__file__).resolve().parent.parent
BROKERS = PROJECT / "brokers"

FULL = "01JFZ0000000000000000000AB"
NO_CHART = "01JFZ0000000000000000000CD"
NO_ELEMENTS = "01JFZ0000000000000000000EF"
NO_TRADES = "01JFZ0000000000000000000GH"
MISSING = "01JFZ0000000000000000000ZZ"
TWO_FRAMES = "01JFZ0000000000000000000JK"  # stored by B1-strategy-sdk
EXECUTION = "01JFZ0000000000000000000MN"  # stored by B1-execution
COSTS = "01JFZ0000000000000000000PQ"  # stored by B1-costs-margin

T = datetime(2025, 3, 3, 9, tzinfo=UTC)
T_S = int(T.timestamp())  # 2025-01-01 is 1735689600; + 61 days + 9 h = 1740992400
BARS = [
    Bar(T + timedelta(hours=i), 1.08 + i / 1000, 1.09 + i / 1000, 1.07, 1.085, 100, 7)
    for i in range(6)
]
TRADES = [
    Trade(1, T + timedelta(hours=1), 1.0806, T + timedelta(hours=3), 1.0821, 1.0, 15.0, 150.0,
          "signal"),
    Trade(-1, T + timedelta(hours=3), 1.0821, T + timedelta(hours=5), 1.0831, 1.0, -10.0, -100.0,
          "end_of_run"),
]  # fmt: skip
# (name, bar open time, value), as runs stored before B1-strategy-sdk hold them.
ELEMENTS = [
    ("SMA 3", T + timedelta(hours=2), 1.081),
    ("SMA 2", T + timedelta(hours=1), 1.0805),
    ("SMA 3", T + timedelta(hours=3), 1.082),
    ("SMA 2", T + timedelta(hours=2), 1.0815),
]
QUALITY = {  # B1-market-data plan 1.9
    "range": {"start_utc": "2025-01-01T22:00:00Z", "end_utc": "2025-01-02T22:00:00Z"},
    "trading_calendar": {"profile": "metaquotes-demo", "version": 1},
    "days": {"open": 1, "closed": 0, "unknown": 0, "after_calendar": 0},
    "gaps": [],
    "missing_sessions": [],
    "outliers": [],
    "short_history": None,
}
METRICS = {
    "trades": 2,
    "wins": 1,
    "win_rate": 0.5,
    "net_points": 5.0,
    "net_usd": 50.0,
    "starting_balance": 100000.0,
    "final_balance": 100050.0,
    "max_drawdown_points": 10.0,
    "max_drawdown_usd": 100.0,
}


def record(run_id: str) -> dict:
    """A `record.json` as `run_backtest` writes it (B1-walking-skeleton AC-35)."""
    return {
        "run_id": run_id,
        "created_utc": "2026-12-07T10:00:00Z",
        "strategy": {"type": "sample_ma_cross", "version": "1"},
        "engine_version": "1",
        "app_version": "1a2b3c4",
        "account": {"login": 5012345, "server": "MetaQuotes-Demo"},
        "broker_profile": {"id": "metaquotes-demo", "sha256": "a" * 64},
        "instrument": {
            "symbol": "EURUSD",
            "digits": 5,
            "contract_size": 100000.0,
            "currency_profit": "USD",
        },
        "timeframe": "H1",
        "period": {
            "from": "2025-03-03",
            "to": "2025-03-03",
            "start_utc": "2025-03-02T22:00:00Z",
            "end_utc": "2025-03-03T22:00:00Z",
        },
        "config": {"type": "sample_ma_cross", "symbol": "EURUSD", "params": {"fast": 2}},
        "config_sha256": "b" * 64,
        "seed": 0,
        "bars": {
            "count": 6,
            "first_utc": "2025-03-03T09:00:00Z",
            "last_utc": "2025-03-03T14:00:00Z",
            "sha256": "c" * 64,
        },
    }


OLD_BARS = pa.schema(
    [("time", TIME), ("open", pa.float64()), ("high", pa.float64()), ("low", pa.float64()),
     ("close", pa.float64()), ("tick_volume", pa.int64()), ("spread", pa.int64())]
)  # fmt: skip
OLD_ELEMENTS = pa.schema([("name", pa.string()), ("time", TIME), ("value", pa.float64())])
OLD_TRADES = ["direction", "entry_time", "entry_price", "exit_time", "exit_price", "volume",
              "points", "usd", "exit_reason"]  # fmt: skip


def write_old_run(
    root: Path, run_id: str, rec: dict, trades: list[Trade], bars: list[Bar], elements: list
) -> None:
    """A run as stored before B1-strategy-sdk: no `timeframe` column, no `view` (plan 1.9); and
    before B1-execution: no orders or signals, trades without their B1-execution columns (6.14)."""
    RunFiles(root).write(run_id, rec, METRICS, trades, {Timeframe.H1: bars}, [], QUALITY, [], [])
    folder = root / run_id
    (folder / "orders.parquet").unlink()
    (folder / "signals.parquet").unlink()
    old_trades = pq.read_table(folder / "trades.parquet").select(OLD_TRADES)
    pq.write_table(old_trades, folder / "trades.parquet")
    rows = [
        {"time": b.time_utc, "open": b.open, "high": b.high, "low": b.low, "close": b.close,
         "tick_volume": b.tick_volume, "spread": b.spread}
        for b in bars
    ]  # fmt: skip
    pq.write_table(pa.Table.from_pylist(rows, OLD_BARS), root / run_id / "bars.parquet")
    named = sorted(elements, key=lambda e: (e[0], e[1]))
    table = pa.Table.from_pylist(
        [{"name": n, "time": t, "value": v} for n, t, v in named], OLD_ELEMENTS
    )
    pq.write_table(table, root / run_id / "elements.parquet")


H1_BAR, D1_BAR = timedelta(hours=1), timedelta(days=1)
D1_BARS = [Bar(datetime(2025, 3, 2, 22, tzinfo=UTC), 1.07, 1.1, 1.06, 1.09, 900, 7)]


def two_frames_record() -> dict:
    """`record.json` of a run on H1 and D1, as B1-strategy-sdk writes it (AC-24, AC-33)."""
    rec = record(TWO_FRAMES)
    rec["strategy"]["version"] = 1
    rec["timeframes"] = [
        rec["bars"] | {"timeframe": "H1"},
        {"timeframe": "D1", "count": 1, "first_utc": "2025-03-02T22:00:00Z",
         "last_utc": "2025-03-02T22:00:00Z", "sha256": "d" * 64},
    ]  # fmt: skip
    rec["chart_elements"] = [
        {"name": "SMA 2", "kind": "line"},
        {"name": "E50", "kind": "level"},
        {"name": "Zone", "kind": "zone"},
        {"name": "Roll", "kind": "marker"},
    ]
    return rec


# Keyed by step time: the close of the H1 bar each was recorded on (B1-strategy-sdk D-11).
TWO_FRAMES_ELEMENTS = [
    ElementRow("SMA 2", "line", T + 2 * H1_BAR, "used", value=1.0805),
    ElementRow("SMA 2", "line", T + 2 * H1_BAR, "final", value=1.08),
    ElementRow("SMA 2", "line", T + 3 * H1_BAR, "used", value=1.0815),
    ElementRow("E50", "level", T + 3 * H1_BAR, "used", value=1.075),
    ElementRow("Zone", "zone", T + 3 * H1_BAR, "used", low=1.07, high=1.08),
    ElementRow("Roll", "marker", T + 4 * H1_BAR, "used", value=1.08, text="True"),
]


def write_runs(root: Path) -> None:
    write_old_run(root, FULL, record(FULL), TRADES, BARS, ELEMENTS)
    write_old_run(root, NO_CHART, record(NO_CHART), TRADES, BARS, ELEMENTS)
    (root / NO_CHART / "bars.parquet").unlink()  # stored before B1-minimal-chart (3.6)
    (root / NO_CHART / "elements.parquet").unlink()
    write_old_run(root, NO_ELEMENTS, record(NO_ELEMENTS), TRADES, BARS, [])
    (root / NO_ELEMENTS / "elements.parquet").unlink()
    write_old_run(root, NO_TRADES, record(NO_TRADES), [], BARS, [])
    by_tf = {Timeframe.H1: BARS, Timeframe.D1: D1_BARS}
    RunFiles(root).write(
        TWO_FRAMES, two_frames_record(), METRICS, TRADES, by_tf, TWO_FRAMES_ELEMENTS, QUALITY,
        [], []
    )  # fmt: skip
    rec = two_frames_record() | {"run_id": EXECUTION}
    rec["fill_model"] = {"timeframe": "M1", "same_bar": "worst_case", "version": 1}
    trades = [replace(TRADES[0], initial_sl=1.07, ambiguous=True), TRADES[1]]
    orders = [OrderEvent(1, T + timedelta(hours=1), "placed", "market", "buy", 1.0)]
    signals = [Signal(T + timedelta(hours=1), "cross up", 1.08)]
    RunFiles(root).write(
        EXECUTION, rec, METRICS, trades, by_tf, TWO_FRAMES_ELEMENTS, QUALITY, orders, signals
    )


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def runs(tmp_path: Path) -> Path:
    root = tmp_path / "runs"
    write_runs(root)
    return root


def app_over(runs: Path) -> TestClient:
    """The real app in a `TestClient`; nobody listens at its bridge URL, and only the
    bridge-down test calls it."""
    bridge_url = f"http://127.0.0.1:{free_port()}"
    kwargs = {"bridge_url": bridge_url, "brokers_dir": BROKERS, "version": "abc1234"}
    return api_client(**kwargs, runs_dir=runs)


@pytest.fixture
def own_api(runs: Path) -> TestClient:
    """The app over this test's own `runs`, for a test that writes there (AC-16, 6.6)."""
    return app_over(runs)


@pytest.fixture(scope="module")
def shared_runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """`write_runs` once for the module; the tests over it only read (AC-16)."""
    root = tmp_path_factory.mktemp("shared") / "runs"
    write_runs(root)
    with unchanged(root.parent):
        yield root


@pytest.fixture(scope="module")
def api(shared_runs: Path) -> TestClient:
    return app_over(shared_runs)


# AC-12


def test_ac12_run_gives_record_metrics_and_chart_flag(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{FULL}")
    assert r.status_code == 200
    assert r.json() == {
        "record": record(FULL), "metrics": METRICS, "chart": True, "quality": QUALITY,
        "refused_orders": [], "position": None, "open_positions": None, "terminal_off_since": None,
        "stop_requested": None,
    }  # fmt: skip


def test_ac12_run_stored_before_charts_has_chart_false(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{NO_CHART}")
    assert r.status_code == 200
    assert r.json()["chart"] is False
    assert r.json()["record"] == record(NO_CHART)


def test_ac12_null_win_rate_stays_null(runs: Path, own_api: TestClient) -> None:
    metrics = METRICS | {"trades": 0, "wins": 0, "win_rate": None}
    (runs / NO_TRADES / "metrics.json").write_text(json.dumps(metrics))
    assert own_api.get(f"/api/v1/runs/{NO_TRADES}").json()["metrics"] == metrics


# AC-13


def test_ac13_ip_ac30_trades_in_file_order_with_iso_utc_times(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{FULL}/trades")
    assert r.status_code == 200
    assert r.json() == {
        "trades": [
            {
                "direction": "long",
                "entry_time": "2025-03-03T10:00:00Z",
                "entry_price": 1.0806,
                "exit_time": "2025-03-03T12:00:00Z",
                "exit_price": 1.0821,
                "volume": 1.0,
                "points": 15.0,
                "usd": 150.0,
                "exit_reason": "signal",
                "initial_sl": None,
                "initial_tp": None,
                "number": 1,
                "ambiguous": False,
                "position_id": None,  # B1-independent-positions AC-25: null in netting
                "tag": None,
                "r": None,
            },
            {
                "direction": "short",
                "entry_time": "2025-03-03T12:00:00Z",
                "entry_price": 1.0821,
                "exit_time": "2025-03-03T14:00:00Z",
                "exit_price": 1.0831,
                "volume": 1.0,
                "points": -10.0,
                "usd": -100.0,
                "exit_reason": "end_of_run",
                "initial_sl": None,
                "initial_tp": None,
                "number": 2,
                "ambiguous": False,
                "position_id": None,  # B1-independent-positions AC-25: null in netting
                "tag": None,
                "r": None,
            },
        ],
        "total": 2,
    }


def test_ac13_no_trades_gives_an_empty_list(api: TestClient) -> None:
    assert api.get(f"/api/v1/runs/{NO_TRADES}/trades").json() == {"trades": [], "total": 0}


# B1-costs-margin AC-22: the cost columns stay internal; the metric keys reach the answer since
# B2-run-panels AC-1.


def test_ac22_a_run_with_cost_columns_answers_with_the_old_trade_fields(
    runs: Path, own_api: TestClient
) -> None:
    trades = [replace(t, commission=-3.5, swap=-0.7) for t in TRADES]
    metrics = METRICS | {"commission_usd": -7.0, "swap_usd": -1.4}
    RunFiles(runs).write(
        COSTS, record(COSTS), metrics, trades, {Timeframe.H1: BARS}, [], QUALITY, [], []
    )
    assert "swap" in pq.read_table(runs / COSTS / "trades.parquet").schema.names
    assert own_api.get(f"/api/v1/runs/{COSTS}").json()["metrics"] == metrics
    full = own_api.get(f"/api/v1/runs/{FULL}/trades").json()
    assert own_api.get(f"/api/v1/runs/{COSTS}/trades").json() == full


# AC-14


def test_ac14_run_without_elements_file_gets_an_empty_list(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{NO_ELEMENTS}/chart")
    assert r.status_code == 200
    assert r.json()["elements"] == []
    assert len(r.json()["bars"]["time"]) == 6


def big_run(root: Path, run_id: str, n: int, count: int | None = None) -> None:
    """An M1 run of `n` bars whose `record.json` says `count` bars (default `n`)."""
    bars = [Bar(T + timedelta(minutes=i), 1.1, 1.2, 1.0, 1.15, 1, 0) for i in range(n)]
    step = timedelta(minutes=1)
    elements = [ElementRow("SMA 10", "line", b.time_utc + step, "used", 1.1) for b in bars]
    elements += [ElementRow("SMA 30", "line", b.time_utc + step, "used", 1.2) for b in bars]
    rec = record(run_id) | {"timeframe": "M1"}
    rec["bars"] = rec["bars"] | {"count": n if count is None else count}
    by_tf = {Timeframe.M1: bars}
    RunFiles(root).write(run_id, rec, METRICS, [], by_tf, elements, QUALITY, [], [])


# AC-16


def test_ac16_run_without_bars_has_no_chart(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{NO_CHART}/chart")
    assert r.status_code == 404
    assert r.json() == {"detail": f"no chart data for run {NO_CHART}"}


def test_ac16_trades_still_served_for_a_run_without_bars(api: TestClient) -> None:
    assert len(api.get(f"/api/v1/runs/{NO_CHART}/trades").json()["trades"]) == 2


# AC-17, 6.2, 6.8


ENDPOINTS = ["", "/trades", "/chart"]


@pytest.mark.parametrize("suffix", ENDPOINTS)
def test_ac17_unknown_run_is_404(api: TestClient, suffix: str) -> None:
    r = api.get(f"/api/v1/runs/{MISSING}{suffix}")
    assert r.status_code == 404
    assert r.json() == {"detail": f"run not found: {MISSING}"}


def test_ac17_staging_folder_is_not_a_run(runs: Path, own_api: TestClient) -> None:
    (runs / ".partial" / MISSING).mkdir(parents=True)
    assert own_api.get("/api/v1/runs/.partial").status_code == 404
    assert own_api.get(f"/api/v1/runs/{MISSING}").status_code == 404


class SpyReader:
    """A `RunReader` that records every call, to show that a bad ID reaches no file."""

    def __init__(self, inner: RunReader) -> None:
        self.inner = inner
        self.calls: list[str] = []

    def __getattr__(self, name: str) -> object:
        self.calls.append(name)
        return getattr(self.inner, name)


def app_for(reader: object) -> FastAPI:
    app = FastAPI()
    app.include_router(runs_router(reader))  # type: ignore[arg-type]
    return app


BAD_IDS = [
    FULL.lower(),
    FULL[:-1],
    FULL + "0",
    "01JFZ0000000000000000000AI",  # I is not Crockford
    "01JFZ0000000000000000000AU",  # nor U
    ".partial",
    "%2E%2E",
    "01JFZ00000000000000000%0A0",
    "01JFZ0000000000000000000Ä",
]


@pytest.mark.parametrize(
    ("bad", "suffix"),
    [(bad, "") for bad in BAD_IDS] + [(BAD_IDS[0], "/trades"), (BAD_IDS[0], "/chart")],
)
def test_ac17_malformed_id_reaches_no_filesystem_call(
    shared_runs: Path, bad: str, suffix: str
) -> None:
    spy = SpyReader(RunReader(shared_runs))
    r = TestClient(app_for(spy)).get(f"/api/v1/runs/{bad}{suffix}")
    assert r.status_code == 404
    assert r.json()["detail"].startswith("run not found: ")
    assert spy.calls == []


def test_good_id_goes_to_the_reader(shared_runs: Path) -> None:
    spy = SpyReader(RunReader(shared_runs))
    assert TestClient(app_for(spy)).get(f"/api/v1/runs/{FULL}").status_code == 200
    assert spy.calls


def test_is_run_id() -> None:
    assert is_run_id(FULL)
    assert is_run_id("0123456789ABCDEFGHJKMNPQRS")
    for bad in BAD_IDS + ["", "0" * 25, "0" * 27, "01jfz0000000000000000000ab"]:
        assert not is_run_id(bad), bad


# AC-18


@pytest.mark.slow
def test_ac18_answers_are_the_same_with_the_bridge_up(
    shared_runs: Path, bridge: RunningBridge
) -> None:
    runs = shared_runs
    down = TestClient(app_for(RunReader(runs)))
    kwargs = {"bridge_url": bridge.url, "brokers_dir": BROKERS, "version": "abc1234"}
    with running_api(**kwargs, runs_dir=runs) as url:
        with httpx.Client(base_url=url, trust_env=False, timeout=30) as up:
            for suffix in ENDPOINTS:
                path = f"/api/v1/runs/{FULL}{suffix}"
                a, b = up.get(path), down.get(path)
                assert (a.status_code, a.json()) == (b.status_code, b.json()), suffix


@pytest.mark.slow
def test_ac18_bridge_down_still_serves_runs(api: TestClient) -> None:
    assert api.get("/api/v1/health").status_code == 503  # the bridge is down
    assert api.get(f"/api/v1/runs/{FULL}").status_code == 200


# 7.1: gzip


def test_chart_is_gzipped_when_the_client_accepts_it(runs: Path, own_api: TestClient) -> None:
    big_run(runs, MISSING, 500)  # above GZipMiddleware's 1,024-byte minimum
    path = f"/api/v1/runs/{MISSING}/chart"
    with own_api.stream("GET", path, headers={"Accept-Encoding": "gzip"}) as r:
        raw = b"".join(r.iter_raw())
        assert r.headers["content-encoding"] == "gzip"
    plain = own_api.get(path, headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
    assert json.loads(gzip.decompress(raw)) == plain.json()


# 7.6: one request log line per new endpoint


def test_one_request_log_line_per_run_endpoint(
    api: TestClient, capfd: pytest.CaptureFixture[str]
) -> None:
    capfd.readouterr()
    path = f"/api/v1/runs/{FULL}"
    api.get(path)
    api.get(f"/api/v1/runs/{MISSING}")
    out = capfd.readouterr().out.splitlines()
    lines = [json.loads(x) for x in out if x.startswith("{") and "/api/v1/runs/" in x]
    assert [(e["method"], e["path"], e["status"]) for e in lines] == [
        ("GET", path, 200),
        ("GET", f"/api/v1/runs/{MISSING}", 404),
    ]


# 7.2: memory at the cap


def vm_hwm_kib(pid: int) -> int:
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1])
    raise AssertionError("no VmHWM")


# B1-strategy-sdk AC-41, AC-42, plan 1.9–1.11: runs stored on several timeframes


def test_a_two_timeframe_run_charts_its_lowest_timeframe(api: TestClient) -> None:
    body = api.get(f"/api/v1/runs/{TWO_FRAMES}/chart").json()
    assert (body["timeframe"], len(body["bars"]["time"])) == ("H1", 6)
    assert [e["name"] for e in body["elements"]] == ["SMA 2", "E50", "Zone", "Roll"]


def test_a_two_timeframe_run_gives_its_timeframes_and_elements(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{TWO_FRAMES}")
    assert r.status_code == 200
    assert r.json() == {
        "record": two_frames_record(), "metrics": METRICS, "chart": True, "quality": QUALITY,
        "refused_orders": [], "position": None, "open_positions": None, "terminal_off_since": None,
        "stop_requested": None,
    }  # fmt: skip


def test_an_old_run_record_has_no_new_keys(api: TestClient) -> None:
    body = api.get(f"/api/v1/runs/{FULL}").json()["record"]
    assert "timeframes" not in body and "chart_elements" not in body
    assert body["strategy"]["version"] == "1"


# B1-execution AC-41, plan 1.11, 6.14: the trades endpoint keeps its shape for old and new runs


def test_an_old_run_has_no_orders_or_signals_and_still_opens(
    shared_runs: Path, api: TestClient
) -> None:
    runs = shared_runs
    assert not (runs / FULL / "orders.parquet").exists()
    assert not (runs / FULL / "signals.parquet").exists()
    assert pq.read_table(runs / FULL / "trades.parquet").schema.names == OLD_TRADES
    assert api.get(f"/api/v1/runs/{FULL}").status_code == 200
    assert api.get(f"/api/v1/runs/{FULL}/chart").status_code == 200


def test_a_new_run_gives_trades_with_the_initial_stop_and_no_internal_columns(
    api: TestClient,
) -> None:
    new = api.get(f"/api/v1/runs/{EXECUTION}/trades")
    assert new.status_code == 200
    # FULL's trades, the first with its initial stop, `ambiguous` and R (B2-run-panels AC-3):
    # 15 points over a stop 1.0806 - 1.07 = 1,060 points away; the costs stay internal.
    old = api.get(f"/api/v1/runs/{FULL}/trades").json()
    old["trades"][0] |= {"initial_sl": 1.07, "ambiguous": True, "r": 0.01}
    assert new.json() == old


def test_a_new_run_opens_with_its_fill_model(api: TestClient) -> None:
    # B2-run-panels AC-2: `fill_model` reaches the record.
    r = api.get(f"/api/v1/runs/{EXECUTION}")
    assert r.status_code == 200
    fill_model = {"timeframe": "M1", "same_bar": "worst_case", "version": 1}
    assert r.json()["record"] == two_frames_record() | {
        "run_id": EXECUTION,
        "fill_model": fill_model,
    }
    assert api.get(f"/api/v1/runs/{EXECUTION}/chart").json() == (
        api.get(f"/api/v1/runs/{TWO_FRAMES}/chart").json()
    )


# B1-run-store AC-40, B2-run-panels AC-1, AC-2: the record and metrics keys reach the API


def test_a_run_with_name_and_requester_answers_with_every_record_and_metrics_key(
    runs: Path, own_api: TestClient
) -> None:
    new = "01JFZ0000000000000000000RS"
    rec = record(new)
    rec["strategy"]["name"] = "my_strategy"
    rec |= {"requester": "ann", "rerun_of": FULL, "record_sha256": "e" * 64}
    metrics = METRICS | {"losses": 1, "gross_profit_usd": 150.0, "worst_day": None}
    RunFiles(runs).write(new, rec, metrics, TRADES, {Timeframe.H1: BARS}, [], QUALITY, [], [])
    body = own_api.get(f"/api/v1/runs/{new}").json()
    assert body == {
        "record": rec, "metrics": metrics, "chart": True, "quality": QUALITY, "refused_orders": [],
        "position": None, "open_positions": None, "terminal_off_since": None,
        "stop_requested": None,
    }  # fmt: skip


# B2-run-viewer AC-5–AC-8, AC-59, AC-60: trades with four reasons, orders and equity columns

ORDER_COLUMNS = ["order_id", "time", "event", "type", "side", "volume", "price", "sl", "tp",
                 "expires", "oco", "fill_price", "reason", "position_id", "tag"]  # fmt: skip
ORDERS_RUN = "01JFZ0000000000000000000QR"
REASONS = ("signal", "stop_loss", "take_profit", "end_of_run")


def order(i: int, kind: str, event: str = "placed", **kw: object) -> OrderEvent:
    return OrderEvent(i, T + timedelta(minutes=i), event, kind, "buy", 1.0, **kw)  # type: ignore[arg-type]


def write_orders_run(root: Path, orders: list[OrderEvent], equity: list | None = None) -> None:
    RunFiles(root).write(
        ORDERS_RUN, record(ORDERS_RUN), METRICS, [], {Timeframe.H1: BARS}, [], QUALITY, orders, [],
        equity or [],
    )  # fmt: skip


def test_trades_give_all_four_exit_reasons_and_the_initial_stop_and_target(
    runs: Path, own_api: TestClient
) -> None:
    rid = "01JFZ0000000000000000000TR"
    trades = [
        replace(TRADES[0], exit_reason=r, initial_sl=1.07 if i % 2 else None, initial_tp=1.1)
        for i, r in enumerate(REASONS)
    ]
    RunFiles(runs).write(
        rid, record(rid), METRICS, trades, {Timeframe.H1: BARS}, [], QUALITY, [], []
    )
    body = own_api.get(f"/api/v1/runs/{rid}/trades").json()["trades"]
    assert [t["exit_reason"] for t in body] == list(REASONS)
    assert [t["initial_sl"] for t in body] == [None, 1.07, None, 1.07]
    assert {t["initial_tp"] for t in body} == {1.1}


def test_trades_of_a_run_stored_before_the_initial_columns_have_nulls(api: TestClient) -> None:
    body = api.get(f"/api/v1/runs/{FULL}/trades").json()["trades"]
    assert [(t["initial_sl"], t["initial_tp"]) for t in body] == [(None, None)] * 2


def test_requester_and_name_reach_the_record(runs: Path, own_api: TestClient) -> None:
    rid = "01JFZ0000000000000000000NM"
    rec = record(rid)
    rec["strategy"]["name"] = "eurusd_h1"
    rec["requester"] = "ann"
    RunFiles(runs).write(rid, rec, METRICS, [], {Timeframe.H1: BARS}, [], QUALITY, [], [])
    body = own_api.get(f"/api/v1/runs/{rid}").json()["record"]
    assert (body["strategy"]["name"], body["requester"]) == ("eurusd_h1", "ann")
    old = own_api.get(f"/api/v1/runs/{FULL}").json()["record"]
    assert "name" not in old["strategy"] and "requester" not in old


def test_ip_ac30_orders_as_columns_in_file_order_with_unix_seconds(
    runs: Path, own_api: TestClient
) -> None:
    placed = order(
        1, "limit", price=1.08, sl=1.07, tp=1.09, oco="g1", expires=T + timedelta(hours=2)
    )
    filled = order(2, "limit", "filled", price=1.08, fill_price=1.0801)
    write_orders_run(runs, [placed, filled, order(3, "close", "placed", reason="signal")])
    r = own_api.get(f"/api/v1/runs/{ORDERS_RUN}/orders")
    assert r.status_code == 200
    cols = r.json()["orders"]
    assert list(cols) == ORDER_COLUMNS
    assert {len(v) for v in cols.values()} == {3}
    assert cols["time"] == [T_S + 60, T_S + 120, T_S + 180]
    assert cols["expires"] == [T_S + 7200, None, None]
    assert cols["event"] == ["placed", "filled", "placed"]
    assert cols["price"] == [1.08, 1.08, None] and cols["fill_price"] == [None, 1.0801, None]
    assert cols["oco"] == ["g1", None, None] and cols["reason"] == [None, None, "signal"]


def test_orders_filtered_by_type_keep_file_order(runs: Path, own_api: TestClient) -> None:
    write_orders_run(
        runs,
        [
            order(1, "limit"),
            order(2, "market"),
            order(3, "stop"),
            order(4, "close"),
            order(5, "limit"),
        ],
    )
    url = f"/api/v1/runs/{ORDERS_RUN}/orders"
    both = own_api.get(url, params=[("type", "limit"), ("type", "stop")]).json()["orders"]
    assert both["order_id"] == [1, 3, 5] and both["type"] == ["limit", "stop", "limit"]
    assert own_api.get(url, params={"type": "close"}).json()["orders"]["order_id"] == [4]
    assert len(own_api.get(url).json()["orders"]["order_id"]) == 5
    empty = own_api.get(url, params={"type": "position"}).json()["orders"]
    assert list(empty) == ORDER_COLUMNS and {len(v) for v in empty.values()} == {0}


def test_orders_of_a_run_without_the_file_are_empty_lists(api: TestClient) -> None:
    body = api.get(f"/api/v1/runs/{FULL}/orders").json()
    assert body == {"orders": {c: [] for c in ORDER_COLUMNS}, "total": 0}


def test_orders_unknown_run_is_404_and_a_bad_id_too(api: TestClient) -> None:
    assert api.get(f"/api/v1/runs/{MISSING}/orders").status_code == 404
    assert api.get(f"/api/v1/runs/{MISSING}/equity").status_code == 404
    assert api.get("/api/v1/runs/not-an-id/orders").status_code == 404


@pytest.mark.parametrize("value", ["pending", "LIMIT", "", "limit,stop"])
def test_orders_unknown_order_type_is_422(runs: Path, own_api: TestClient, value: str) -> None:
    write_orders_run(runs, [order(1, "limit")])
    r = own_api.get(
        f"/api/v1/runs/{ORDERS_RUN}/orders", params=[("type", "limit"), ("type", value)]
    )
    assert r.status_code == 422
    assert r.json() == {"detail": f"unknown order type: {value}"}


def test_equity_as_columns_in_file_order(runs: Path, own_api: TestClient) -> None:
    points = [
        EquityPoint(T + timedelta(hours=3), 100150.0, 0.0),
        EquityPoint(T + timedelta(hours=5), 100050.0, 100.0),
    ]
    write_orders_run(runs, [], points)
    body = own_api.get(f"/api/v1/runs/{ORDERS_RUN}/equity").json()
    assert body == {
        "time": [T_S + 3 * 3600, T_S + 5 * 3600],
        "balance": [100150.0, 100050.0],
        "drawdown_usd": [0.0, 100.0],
    }


def test_equity_of_a_run_without_the_file_is_empty_lists(runs: Path, own_api: TestClient) -> None:
    (runs / FULL / "equity.parquet").unlink()
    assert own_api.get(f"/api/v1/runs/{FULL}/equity").json() == {
        "time": [], "balance": [], "drawdown_usd": []
    }  # fmt: skip


@contextmanager
def api_process(tmp_path: Path, root: Path) -> Iterator[tuple[httpx.Client, int]]:
    """The API under uvicorn in its own process on the runs in `root`, once it answers: a client
    for it and its PID, so a test reads the process's `VmHWM`."""
    port = free_port()
    env = os.environ | {
        "BT_RUNS_DIR": str(root),
        "BT_BROKERS_DIR": str(BROKERS),
        "BT_DB_PATH": str(tmp_path / "none.sqlite3"),
        "MT5_BRIDGE_URL": f"http://127.0.0.1:{free_port()}",
    }
    cmd = [sys.executable, "-m", "uvicorn", "--factory", "backtester.entrypoints.api:create_app"]
    cmd += ["--host", "127.0.0.1", "--port", str(port), "--no-access-log"]
    log = (tmp_path / "uvicorn.log").open("w")
    proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        end = time.monotonic() + 30
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=60) as c:
            while True:
                try:
                    c.get("/api/v1/runs/" + MISSING)
                    break
                except httpx.TransportError:
                    if time.monotonic() > end or proc.poll() is not None:
                        raise
                    time.sleep(0.1)
            yield c, proc.pid
    finally:
        proc.terminate()
        proc.wait(15)
        log.close()


@pytest.mark.slow
@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="needs Linux /proc")
def test_api_serves_all_orders_of_a_5_year_run_within_300_mib(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    write_big_run(root, ORDERS_RUN, orders=ORDER_ROWS)
    with api_process(tmp_path, root) as (c, pid):
        for _ in range(2):
            r = c.get(f"/api/v1/runs/{ORDERS_RUN}/orders")
            assert r.status_code == 200
            assert len(r.json()["orders"]["order_id"]) == ORDER_ROWS
        r = c.get(f"/api/v1/runs/{ORDERS_RUN}/orders", params=[("type", "limit")])
        assert r.json()["orders"]["order_id"] == []
        assert vm_hwm_kib(pid) < 300 * 1024


# B6-crowded-markers AC-10, AC-11, 6.9, 6.10, 7.1: refused orders on the run endpoint


def test_refused_orders_counted_per_reason_by_count_then_reason(
    runs: Path, own_api: TestClient
) -> None:
    def refused(i: int, reason: str | None, kind: str = "market") -> OrderEvent:
        return order(i, kind, "rejected", reason=reason)

    position_change = OrderEvent(
        None, T + timedelta(minutes=9), "rejected", "position", "buy", 1.0, sl=1.09,
        reason="invalid_stops",
    )  # fmt: skip
    write_orders_run(
        runs,
        [
            refused(1, "insufficient_margin"),
            order(2, "market", "filled", fill_price=1.08),
            refused(3, None),  # null: counted as `unknown`
            refused(4, "no_position", "close"),
            refused(5, "insufficient_margin"),
            refused(6, "unknown"),  # merges with the null one
            refused(7, "opposite_position"),
            refused(8, "insufficient_margin"),
            position_change,  # 6.10
            order(10, "close", "placed", reason="signal"),
            order(11, "market", "cancelled", reason="insufficient_margin"),
        ],
    )
    r = own_api.get(f"/api/v1/runs/{ORDERS_RUN}")
    assert r.status_code == 200
    assert r.json()["refused_orders"] == [
        {"reason": "insufficient_margin", "count": 3},
        {"reason": "unknown", "count": 2},
        {"reason": "invalid_stops", "count": 1},
        {"reason": "no_position", "count": 1},
        {"reason": "opposite_position", "count": 1},
    ]


def test_refused_orders_empty_for_a_run_without_orders_file(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{FULL}")
    assert r.status_code == 200
    assert r.json()["refused_orders"] == []


def test_refused_orders_empty_for_a_run_without_rejected_rows(
    runs: Path, own_api: TestClient
) -> None:
    write_orders_run(runs, [order(1, "market"), order(2, "market", "filled", fill_price=1.08)])
    assert own_api.get(f"/api/v1/runs/{ORDERS_RUN}").json()["refused_orders"] == []
    assert own_api.get(f"/api/v1/runs/{EXECUTION}").json()["refused_orders"] == []


@pytest.mark.slow
@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="needs Linux /proc")
def test_refused_orders_of_a_5_year_run_within_300_mib_and_1_s(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    write_big_run(root, ORDERS_RUN, orders=ORDER_ROWS, rejected=REFUSED_ROWS)
    with api_process(tmp_path, root) as (c, pid):
        assert c.get(f"/api/v1/runs/{ORDERS_RUN}").status_code == 200  # warm-up
        start = time.monotonic()
        r = c.get(f"/api/v1/runs/{ORDERS_RUN}")
        elapsed = time.monotonic() - start
        assert r.status_code == 200
        # 65,917 rows cycling through 4 reasons: 16,480 + 3 × 16,479.
        assert r.json()["refused_orders"] == [
            {"reason": "insufficient_margin", "count": 16_480},
            {"reason": "invalid_stops", "count": 16_479},
            {"reason": "no_position", "count": 16_479},
            {"reason": "unknown", "count": 16_479},
        ]
        assert elapsed < 1.0
        assert vm_hwm_kib(pid) < 300 * 1024


# run-origin-2026-12-13 AC-5, AC-10

SAMPLE_CONFIG = Path(__file__).resolve().parents[1] / "strategies" / "sample_ma_cross"


def origin_api(tmp_path: Path, runs: Path, origin: dict | None) -> tuple[TestClient, Path]:
    """The app over a `strategies/` copy of `eurusd_h1`, with the run `FULL` given `origin`."""
    root = tmp_path / "strategies"
    (root / "sample_ma_cross").mkdir(parents=True)
    path = root / "sample_ma_cross" / "eurusd_h1.json"
    path.write_text((SAMPLE_CONFIG / "eurusd_h1.json").read_text())
    if origin is not None:
        file = runs / FULL / "record.json"
        file.write_text(json.dumps(json.loads(file.read_text()) | {"origin": origin}))
    client = api_client(
        bridge_url=f"http://127.0.0.1:{free_port()}",
        brokers_dir=BROKERS,
        version="abc1234",
        runs_dir=runs,
        strategies_dir=root,
        saved_strategies_dir=tmp_path / "saved",
    )
    return client, path


def test_ac5_a_run_stored_before_has_no_origin_and_no_base_now(api: TestClient) -> None:
    body = api.get(f"/api/v1/runs/{FULL}").json()
    assert "origin" not in body["record"]
    assert "base_now" not in body


def test_ac10_base_now_same_changed_and_gone(tmp_path: Path, runs: Path) -> None:
    origin = config_origin(
        "eurusd_h1", json.loads((SAMPLE_CONFIG / "eurusd_h1.json").read_text()), STRATEGY_TYPES
    )
    client, path = origin_api(tmp_path, runs, origin)
    body = client.get(f"/api/v1/runs/{FULL}").json()
    assert body["record"]["origin"] == origin  # AC-1's keys
    assert body["base_now"] == "same"
    data = json.loads(path.read_text())
    path.write_text(json.dumps(data | {"params": data["params"] | {"fast": 11}}))
    assert client.get(f"/api/v1/runs/{FULL}").json()["base_now"] == "changed"
    path.write_text("not json")
    assert client.get(f"/api/v1/runs/{FULL}").json()["base_now"] == "changed"
    path.unlink()
    assert client.get(f"/api/v1/runs/{FULL}").json()["base_now"] == "gone"


def test_ac10_defaults_origin_changed_when_the_types_defaults_differ(
    tmp_path: Path, runs: Path
) -> None:
    same = defaults_origin(STRATEGY_TYPES["sample_ma_cross"])
    client, _ = origin_api(tmp_path, runs, same)
    assert client.get(f"/api/v1/runs/{FULL}").json()["base_now"] == "same"
    other = same | {"config": same["config"] | {"params": {"fast": 99}}}
    (runs / FULL / "record.json").write_text(
        json.dumps(json.loads((runs / FULL / "record.json").read_text()) | {"origin": other})
    )
    assert client.get(f"/api/v1/runs/{FULL}").json()["base_now"] == "changed"


def test_ac10_a_base_not_found_has_a_null_base_now(tmp_path: Path, runs: Path) -> None:
    client, _ = origin_api(tmp_path, runs, missing_origin("eurusd_h1"))
    body = client.get(f"/api/v1/runs/{FULL}").json()
    assert body["record"]["origin"]["found"] is False
    assert body["base_now"] is None
