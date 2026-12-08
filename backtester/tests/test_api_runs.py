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
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from api_server import running_api
from conftest import RunningBridge
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backtester.adapters.storage.run_files import RunFiles, RunReader
from backtester.adapters.storage.ulid import is_run_id
from backtester.domain.execution.simulated import Trade
from backtester.domain.market.broker import Bar
from backtester.domain.strategy.base import Recorded
from backtester.entrypoints.api_runs import runs_router

PROJECT = Path(__file__).resolve().parent.parent
BROKERS = PROJECT / "brokers"

FULL = "01JFZ0000000000000000000AB"
NO_CHART = "01JFZ0000000000000000000CD"
NO_ELEMENTS = "01JFZ0000000000000000000EF"
NO_TRADES = "01JFZ0000000000000000000GH"
MISSING = "01JFZ0000000000000000000ZZ"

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
ELEMENTS = [
    Recorded("SMA 3", T + timedelta(hours=2), 1.081),
    Recorded("SMA 2", T + timedelta(hours=1), 1.0805),
    Recorded("SMA 3", T + timedelta(hours=3), 1.082),
    Recorded("SMA 2", T + timedelta(hours=2), 1.0815),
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


def write_runs(root: Path) -> None:
    files = RunFiles(root)
    files.write(FULL, record(FULL), METRICS, TRADES, BARS, ELEMENTS, QUALITY)
    files.write(NO_CHART, record(NO_CHART), METRICS, TRADES, BARS, ELEMENTS, QUALITY)
    (root / NO_CHART / "bars.parquet").unlink()  # stored before B1-minimal-chart (3.6)
    (root / NO_CHART / "elements.parquet").unlink()
    files.write(NO_ELEMENTS, record(NO_ELEMENTS), METRICS, TRADES, BARS, [], QUALITY)
    (root / NO_ELEMENTS / "elements.parquet").unlink()
    files.write(NO_TRADES, record(NO_TRADES), METRICS, [], BARS, [], QUALITY)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def runs(tmp_path: Path) -> Path:
    root = tmp_path / "runs"
    write_runs(root)
    return root


@pytest.fixture
def api(runs: Path) -> Iterator[httpx.Client]:
    """The real app under uvicorn; nobody listens at its bridge URL."""
    bridge_url = f"http://127.0.0.1:{free_port()}"
    kwargs = {"bridge_url": bridge_url, "brokers_dir": BROKERS, "version": "abc1234"}
    with running_api(**kwargs, runs_dir=runs) as url:
        with httpx.Client(base_url=url, trust_env=False, timeout=30) as client:
            yield client


# AC-12


def test_ac12_run_gives_record_metrics_and_chart_flag(api: httpx.Client) -> None:
    r = api.get(f"/api/v1/runs/{FULL}")
    assert r.status_code == 200
    assert r.json() == {"record": record(FULL), "metrics": METRICS, "chart": True}


def test_ac12_run_stored_before_charts_has_chart_false(api: httpx.Client) -> None:
    r = api.get(f"/api/v1/runs/{NO_CHART}")
    assert r.status_code == 200
    assert r.json()["chart"] is False
    assert r.json()["record"] == record(NO_CHART)


def test_ac12_null_win_rate_stays_null(runs: Path, api: httpx.Client) -> None:
    metrics = METRICS | {"trades": 0, "wins": 0, "win_rate": None}
    (runs / NO_TRADES / "metrics.json").write_text(json.dumps(metrics))
    assert api.get(f"/api/v1/runs/{NO_TRADES}").json()["metrics"] == metrics


# AC-13


def test_ac13_trades_in_file_order_with_iso_utc_times(api: httpx.Client) -> None:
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
            },
        ]
    }


def test_ac13_no_trades_gives_an_empty_list(api: httpx.Client) -> None:
    assert api.get(f"/api/v1/runs/{NO_TRADES}/trades").json() == {"trades": []}


# AC-14


def test_ac14_chart_as_columns_with_unix_seconds(api: httpx.Client) -> None:
    r = api.get(f"/api/v1/runs/{FULL}/chart")
    assert r.status_code == 200
    assert r.json() == {
        "bars": {
            "time": [T_S + 3600 * i for i in range(6)],
            "open": [b.open for b in BARS],
            "high": [b.high for b in BARS],
            "low": [1.07] * 6,
            "close": [1.085] * 6,
        },
        "elements": [
            {"name": "SMA 2", "time": [T_S + 3600, T_S + 7200], "value": [1.0805, 1.0815]},
            {"name": "SMA 3", "time": [T_S + 7200, T_S + 10800], "value": [1.081, 1.082]},
        ],
    }
    assert T_S == 1740992400


def test_ac14_run_without_elements_file_gets_an_empty_list(api: httpx.Client) -> None:
    r = api.get(f"/api/v1/runs/{NO_ELEMENTS}/chart")
    assert r.status_code == 200
    assert r.json()["elements"] == []
    assert len(r.json()["bars"]["time"]) == 6


def big_run(root: Path, run_id: str, n: int) -> None:
    bars = [Bar(T + timedelta(minutes=i), 1.1, 1.2, 1.0, 1.15, 1, 0) for i in range(n)]
    elements = [Recorded("SMA 10", b.time_utc, 1.1) for b in bars]
    elements += [Recorded("SMA 30", b.time_utc, 1.2) for b in bars]
    RunFiles(root).write(run_id, record(run_id), METRICS, [], bars, elements, QUALITY)


@pytest.fixture(scope="module")
def big_runs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("big") / "runs"
    big_run(root, "01JFZ00000000000000000CAP0", 200_000)
    big_run(root, "01JFZ00000000000000000CAP1", 200_001)
    return root


def test_ac14_chart_at_the_cap_is_served(big_runs: Path) -> None:
    client = TestClient(app_for(RunReader(big_runs)))
    r = client.get("/api/v1/runs/01JFZ00000000000000000CAP0/chart")
    assert r.status_code == 200
    body = r.json()
    assert len(body["bars"]["time"]) == 200_000
    assert [(e["name"], len(e["value"])) for e in body["elements"]] == [
        ("SMA 10", 200_000),
        ("SMA 30", 200_000),
    ]


# AC-15


def test_ac15_chart_above_the_cap_is_refused(big_runs: Path) -> None:
    client = TestClient(app_for(RunReader(big_runs)))
    r = client.get("/api/v1/runs/01JFZ00000000000000000CAP1/chart")
    assert r.status_code == 422
    assert r.json() == {
        "detail": "run has 200001 bars; charts above 200,000 bars come with range loading"
    }


# AC-16


def test_ac16_run_without_bars_has_no_chart(api: httpx.Client) -> None:
    r = api.get(f"/api/v1/runs/{NO_CHART}/chart")
    assert r.status_code == 404
    assert r.json() == {"detail": f"no chart data for run {NO_CHART}"}


def test_ac16_trades_still_served_for_a_run_without_bars(api: httpx.Client) -> None:
    assert len(api.get(f"/api/v1/runs/{NO_CHART}/trades").json()["trades"]) == 2


# AC-17, 6.2, 6.8


ENDPOINTS = ["", "/trades", "/chart"]


@pytest.mark.parametrize("suffix", ENDPOINTS)
def test_ac17_unknown_run_is_404(api: httpx.Client, suffix: str) -> None:
    r = api.get(f"/api/v1/runs/{MISSING}{suffix}")
    assert r.status_code == 404
    assert r.json() == {"detail": f"run not found: {MISSING}"}


@pytest.mark.parametrize("suffix", ENDPOINTS)
def test_ac17_lower_case_id_is_404_even_when_its_folder_exists(
    runs: Path, api: httpx.Client, suffix: str
) -> None:
    lower = FULL.lower()
    (runs / lower).mkdir()
    for name in ("record.json", "metrics.json", "trades.parquet", "bars.parquet"):
        (runs / lower / name).write_bytes((runs / FULL / name).read_bytes())
    r = api.get(f"/api/v1/runs/{lower}{suffix}")
    assert r.status_code == 404
    assert r.json() == {"detail": f"run not found: {lower}"}


def test_ac17_staging_folder_is_not_a_run(runs: Path, api: httpx.Client) -> None:
    (runs / ".partial" / MISSING).mkdir(parents=True)
    assert api.get("/api/v1/runs/.partial").status_code == 404
    assert api.get(f"/api/v1/runs/{MISSING}").status_code == 404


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


@pytest.mark.parametrize("bad", BAD_IDS)
@pytest.mark.parametrize("suffix", ENDPOINTS)
def test_ac17_malformed_id_reaches_no_filesystem_call(runs: Path, bad: str, suffix: str) -> None:
    spy = SpyReader(RunReader(runs))
    r = TestClient(app_for(spy)).get(f"/api/v1/runs/{bad}{suffix}")
    assert r.status_code == 404
    assert r.json()["detail"].startswith("run not found: ")
    assert spy.calls == []


def test_good_id_goes_to_the_reader(runs: Path) -> None:
    spy = SpyReader(RunReader(runs))
    assert TestClient(app_for(spy)).get(f"/api/v1/runs/{FULL}").status_code == 200
    assert spy.calls


def test_is_run_id() -> None:
    assert is_run_id(FULL)
    assert is_run_id("0123456789ABCDEFGHJKMNPQRS")
    for bad in BAD_IDS + ["", "0" * 25, "0" * 27, "01jfz0000000000000000000ab"]:
        assert not is_run_id(bad), bad


# AC-18


def test_ac18_answers_are_the_same_with_the_bridge_up(runs: Path, bridge: RunningBridge) -> None:
    down = TestClient(app_for(RunReader(runs)))
    kwargs = {"bridge_url": bridge.url, "brokers_dir": BROKERS, "version": "abc1234"}
    with running_api(**kwargs, runs_dir=runs) as url:
        with httpx.Client(base_url=url, trust_env=False, timeout=30) as up:
            for suffix in ENDPOINTS:
                path = f"/api/v1/runs/{FULL}{suffix}"
                a, b = up.get(path), down.get(path)
                assert (a.status_code, a.json()) == (b.status_code, b.json()), suffix


@pytest.mark.parametrize("suffix", ENDPOINTS)
def test_ac18_bridge_down_still_serves_runs(api: httpx.Client, suffix: str) -> None:
    assert api.get("/api/v1/health").status_code == 503  # the bridge is down
    assert api.get(f"/api/v1/runs/{FULL}{suffix}").status_code == 200


# 7.1: gzip


def test_chart_is_gzipped_when_the_client_accepts_it(runs: Path, api: httpx.Client) -> None:
    big_run(runs, MISSING, 500)  # above GZipMiddleware's 1,024-byte minimum
    path = f"/api/v1/runs/{MISSING}/chart"
    with api.stream("GET", path, headers={"Accept-Encoding": "gzip"}) as r:
        raw = b"".join(r.iter_raw())
        assert r.headers["content-encoding"] == "gzip"
    plain = api.get(path, headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers
    assert json.loads(gzip.decompress(raw)) == plain.json()


# 7.6: one request log line per new endpoint


@pytest.mark.parametrize("suffix", ENDPOINTS)
def test_one_request_log_line_per_run_endpoint(
    api: httpx.Client, capfd: pytest.CaptureFixture[str], suffix: str
) -> None:
    capfd.readouterr()
    path = f"/api/v1/runs/{FULL}{suffix}"
    api.get(path)
    api.get(f"/api/v1/runs/{MISSING}{suffix}")
    lines: list[dict] = []
    end = time.monotonic() + 5
    while len(lines) < 2 and time.monotonic() < end:
        out = capfd.readouterr().out.splitlines()
        lines += [json.loads(x) for x in out if x.startswith("{") and "/api/v1/runs/" in x]
        time.sleep(0.02)
    assert [(e["method"], e["path"], e["status"]) for e in lines] == [
        ("GET", path, 200),
        ("GET", f"/api/v1/runs/{MISSING}{suffix}", 404),
    ]


# 7.2: memory at the cap


def vm_hwm_kib(pid: int) -> int:
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1])
    raise AssertionError("no VmHWM")


@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="needs Linux /proc")
def test_api_serves_a_chart_at_the_cap_within_300_mib(big_runs: Path, tmp_path: Path) -> None:
    port = free_port()
    env = os.environ | {
        "BT_RUNS_DIR": str(big_runs),
        "BT_BROKERS_DIR": str(BROKERS),
        "MT5_BRIDGE_URL": f"http://127.0.0.1:{free_port()}",
    }
    cmd = [sys.executable, "-m", "uvicorn", "--factory", "backtester.entrypoints.api:create_app"]
    cmd += ["--host", "127.0.0.1", "--port", str(port), "--no-access-log"]
    log = (tmp_path / "uvicorn.log").open("w")
    proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        url = f"http://127.0.0.1:{port}"
        end = time.monotonic() + 30
        with httpx.Client(base_url=url, trust_env=False, timeout=60) as client:
            while True:
                try:
                    client.get("/api/v1/runs/" + MISSING)
                    break
                except httpx.TransportError:
                    if time.monotonic() > end or proc.poll() is not None:
                        raise
                    time.sleep(0.1)
            for _ in range(2):
                r = client.get("/api/v1/runs/01JFZ00000000000000000CAP0/chart")
                assert r.status_code == 200
                assert len(r.json()["bars"]["time"]) == 200_000
        assert vm_hwm_kib(proc.pid) < 300 * 1024
    finally:
        proc.terminate()
        proc.wait(15)
        log.close()
