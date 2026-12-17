"""The run's record, metrics and quality, and its paged trades, orders, signals and log
(B2-run-panels AC-1–AC-8, AC-51, 6.2, 6.3, 6.7, 7.1), and newest first (B6-table-navigation
AC-3–AC-6, 6.10, 7.1).

The fixture runs are written once per module by `RunFiles`, as `bt run` writes them; only the
`OLD` run is cut down to a run stored before B1-execution and B1-market-data.
"""

import os
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pyarrow.parquet as pq
import pytest
from api_server import api_client
from big_run import LOG_LEVELS, LOG_ROWS, ORDER_ROWS, SIGNAL_ROWS, TRADE_ROWS, write_big_run
from fastapi.testclient import TestClient
from test_api_runs import (
    BARS,
    BROKERS,
    METRICS,
    QUALITY,
    TRADES,
    SpyReader,
    app_for,
    free_port,
    record,
    vm_hwm_kib,
    write_old_run,
)

from backtester.adapters.storage.run_files import RunFiles, RunReader
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.log import LogRow
from backtester.domain.strategy.signals import Signal

NEW = "01JFZ0000000000000000001AB"
OLD = "01JFZ0000000000000000001CD"  # stored before B1-execution and B1-market-data
SPLIT = "01JFZ0000000000000000001EF"  # trades.parquet in row groups of 2 rows
MISSING = "01JFZ0000000000000000001ZZ"
BIG = "01JFZ0000000000000000001GH"

T = datetime(2025, 3, 3, 9, tzinfo=UTC)
M = timedelta(minutes=1)


def trade(points: float, entry: float, sl: float | None, direction: int = 1) -> Trade:
    return Trade(direction, T, entry, T + M, entry, 1.0, points, points * 10, "signal",
                 initial_sl=sl)  # fmt: skip


# R by hand (AC-3), EURUSD with 5 digits, a point 0.00001:
NEW_TRADES = [
    replace(trade(30.0, 1.08, 1.0798), ambiguous=True),  # +30 points on a 20-point stop: 1.5
    trade(-25.0, 1.08, 1.0805, -1),  # -25 points on a 50-point stop: -0.5
    trade(10.0, 1.08, None),  # no stop: null
    trade(10.0, 1.08, 1.08),  # a stop at the entry, zero distance: null
    trade(-10.0, 1.08, 1.0797),  # -10 points on a 30-point stop: -0.33
]
NEW_R = [1.5, -0.5, None, None, -0.33]
ORDERS = [
    OrderEvent(i + 1, T + i * M, "placed", kind, "buy", 1.0)
    for i, kind in enumerate(["market", "limit", "market", "stop", "market"])
]
SIGNALS = [
    Signal(T, "cross up", 1.08, "SMA 2 above SMA 3"),
    Signal(T + M, "cross down", None, None),
    Signal(T + 2 * M, "flat", 1.0805, "x"),
]
LOG = [
    LogRow(T, "warning", "reference_data", "dataset late", None, None, None),
    LogRow(T, "info", "price_data", "No session.", None, None, None),
    LogRow(T + M, "warning", "execution", "both inside", 1, None, None),
    LogRow(T + 2 * M, "error", "run", "failed", None, 7, 2),
    LogRow(T + 3 * M, "info", "price_data", "No session.", None, None, None),
]
QUALITY_FULL = QUALITY | {
    "gaps": [
        {"start_utc": "2025-01-02T10:00:00Z", "end_utc": "2025-01-02T12:05:00Z", "minutes": 125}
    ],
    "missing_sessions": ["2025-01-01"],
    "outliers": [{"time_utc": "2025-01-02T13:00:00Z", "reason": "range"}],
    "short_history": {
        "requested_start_utc": "2025-01-01T22:00:00Z",
        "history_start_utc": "2025-01-02T22:00:00Z",
        "accepted": True,
    },
    "future_key": {"kept": [1, 2]},
}
# Every key `metrics` writes, and one a later spec may add.
METRICS_FULL = METRICS | {
    "losses": 1, "gross_profit_usd": 150.0, "gross_loss_usd": 100.0, "profit_factor": 1.5,
    "expectancy_usd": 25.0, "expectancy_points": 2.5, "avg_r": 0.42, "r_trades": 2,
    "max_drawdown_pct": 0.1, "max_consecutive_losses": 1,
    "worst_day": {"day": "2025-03-03", "usd": -100.0}, "commission_usd": -7.0,
    "swap_usd": -1.4, "future_metric": [1, None],
}  # fmt: skip
RECORD_KEYS = {  # B1-run-store, B1-execution
    "data_snapshot": {
        "id": "f" * 64,
        "months": [
            {"month": "2025-03", "version": 2, "sha256": "1" * 64, "stored": True},
            {"month": "2025-04", "version": None, "sha256": "2" * 64, "stored": False},
        ],
    },  # fmt: skip
    "datasets": [
        {
            "name": "instrument_specs",
            "profile": "metaquotes-demo",
            "version": 3,
            "rows_sha256": "3" * 64,
            "earliest_used": False,
        },
    ],  # fmt: skip
    "fill_model": {"timeframe": "M1", "same_bar": "worst_case", "version": 1},
    "rerun_of": "01JFZ0000000000000000000AB",
    "record_sha256": "e" * 64,
}


def write_runs(root: Path) -> None:
    rec = record(NEW) | RECORD_KEYS
    RunFiles(root).write(
        NEW, rec, METRICS_FULL, NEW_TRADES, {Timeframe.H1: BARS}, [], QUALITY_FULL, ORDERS,
        SIGNALS, (), LOG,
    )  # fmt: skip
    write_old_run(root, OLD, record(OLD), TRADES, BARS, [])
    (root / OLD / "quality.json").unlink()
    (root / OLD / "log.parquet").unlink()
    RunFiles(root).write(
        SPLIT, record(SPLIT), METRICS, NEW_TRADES, {Timeframe.H1: BARS}, [], QUALITY, [], []
    )
    path = root / SPLIT / "trades.parquet"
    pq.write_table(pq.read_table(path), path, row_group_size=2)


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    runs = tmp_path_factory.mktemp("tables") / "runs"
    write_runs(runs)
    return runs


@pytest.fixture(scope="module")
def api(root: Path) -> TestClient:
    url = f"http://127.0.0.1:{free_port()}"
    return api_client(bridge_url=url, brokers_dir=BROKERS, version="abc1234", runs_dir=root)


def get(api: TestClient, path: str, **params: object) -> dict:
    r = api.get(path, params=params)
    assert r.status_code == 200, r.text
    return r.json()


# AC-1, AC-2, AC-51


def test_ac1_ac2_ac51_run_answers_every_metric_record_key_and_its_quality(
    api: TestClient,
) -> None:
    body = get(api, f"/api/v1/runs/{NEW}")
    assert body["metrics"] == METRICS_FULL
    assert body["record"] == record(NEW) | RECORD_KEYS
    assert body["quality"] == QUALITY_FULL


def test_ac51_a_run_without_quality_answers_without_it(api: TestClient) -> None:
    body = get(api, f"/api/v1/runs/{OLD}")  # 6.3
    assert set(body) == {
        "record",
        "metrics",
        "chart",
        "refused_orders",
        "position",
        "open_positions",
        "terminal_off_since",
        "stop_requested",
    }
    assert body["metrics"] == METRICS


# AC-3, AC-4


def test_ac3_trades_have_their_number_ambiguity_and_rounded_r(api: TestClient) -> None:
    body = get(api, f"/api/v1/runs/{NEW}/trades")
    assert body["total"] == 5
    rows = body["trades"]
    assert [t["number"] for t in rows] == [1, 2, 3, 4, 5]
    assert [t["r"] for t in rows] == NEW_R
    assert [t["ambiguous"] for t in rows] == [True, False, False, False, False]
    assert "commission" not in rows[0] and "swap" not in rows[0]


def test_ac3_an_old_run_has_no_ambiguous_trade_and_no_r(api: TestClient) -> None:
    rows = get(api, f"/api/v1/runs/{OLD}/trades")["trades"]  # 6.2
    assert [(t["number"], t["ambiguous"], t["r"]) for t in rows] == [(1, False, None),
                                                                     (2, False, None)]  # fmt: skip


@pytest.mark.parametrize(
    ("offset", "limit", "numbers"),
    [(0, 2, [1, 2]), (1, 3, [2, 3, 4]), (4, 50, [5]), (5, 1, []), (40, 500, [])],
)
@pytest.mark.parametrize("run", [NEW, SPLIT])
def test_ac4_trades_page_from_offset_with_the_total(
    api: TestClient, run: str, offset: int, limit: int, numbers: list[int]
) -> None:
    body = get(api, f"/api/v1/runs/{run}/trades", offset=offset, limit=limit)
    assert [t["number"] for t in body["trades"]] == numbers
    assert [t["r"] for t in body["trades"]] == [NEW_R[n - 1] for n in numbers]
    assert body["total"] == 5


def test_ac4_trades_offset_without_limit_gives_the_rest(api: TestClient) -> None:
    body = get(api, f"/api/v1/runs/{SPLIT}/trades", offset=3)
    assert ([t["number"] for t in body["trades"]], body["total"]) == ([4, 5], 5)


def test_ac4_orders_page_after_the_type_filter(api: TestClient) -> None:
    url = f"/api/v1/runs/{NEW}/orders"
    assert get(api, url)["total"] == 5
    page = get(api, url, offset=1, limit=2)
    assert (page["orders"]["order_id"], page["total"]) == ([2, 3], 5)
    assert page["orders"]["time"] == [int((T + M).timestamp()), int((T + 2 * M).timestamp())]
    market = api.get(url, params=[("type", "market"), ("offset", "1"), ("limit", "5")]).json()
    assert (market["orders"]["order_id"], market["total"]) == ([3, 5], 3)
    past = get(api, url, offset=9, limit=5)  # 6.7
    assert (past["orders"]["order_id"], past["total"]) == ([], 5)
    assert get(api, f"/api/v1/runs/{OLD}/orders", limit=5)["total"] == 0


# AC-5


def test_ac5_signals_page_with_number_and_iso_time(api: TestClient) -> None:
    body = get(api, f"/api/v1/runs/{NEW}/signals", offset=1, limit=2)
    assert body == {
        "signals": [
            {"number": 2, "time": "2025-03-03T09:01:00Z", "name": "cross down", "price": None,
             "text": None},
            {"number": 3, "time": "2025-03-03T09:02:00Z", "name": "flat", "price": 1.0805,
             "text": "x"},
        ],
        "total": 3,
    }  # fmt: skip
    assert len(get(api, f"/api/v1/runs/{NEW}/signals")["signals"]) == 3  # limit 50 by default
    assert get(api, f"/api/v1/runs/{NEW}/signals", offset=3) == {"signals": [], "total": 3}


def test_ac5_a_run_without_signals_gets_an_empty_list(api: TestClient) -> None:
    assert get(api, f"/api/v1/runs/{OLD}/signals") == {"signals": [], "total": 0}


# AC-6


def test_ac6_log_at_info_gives_every_row_and_the_counts(api: TestClient) -> None:
    body = get(api, f"/api/v1/runs/{NEW}/log")
    assert body["recorded"] is True
    assert body["counts"] == {"info": 2, "warning": 2, "error": 1}
    assert body["total"] == 5
    assert [r["message"] for r in body["log"]] == [r.message for r in LOG]
    assert body["log"][3] == {
        "time": "2025-03-03T09:02:00Z", "level": "error", "source": "run", "message": "failed",
        "trade": None, "order_id": 7, "signal": 2,
    }  # fmt: skip
    assert body["log"][2]["trade"] == 1


@pytest.mark.parametrize(
    ("level", "messages"),
    [("warning", ["dataset late", "both inside", "failed"]), ("error", ["failed"])],
)
def test_ac6_a_level_shows_its_rows_and_those_above(
    api: TestClient, level: str, messages: list[str]
) -> None:
    body = get(api, f"/api/v1/runs/{NEW}/log", level=level)
    assert [r["message"] for r in body["log"]] == messages
    assert body["total"] == len(messages)
    assert body["counts"] == {"info": 2, "warning": 2, "error": 1}


def test_ac6_log_pages_at_a_level(api: TestClient) -> None:
    body = get(api, f"/api/v1/runs/{NEW}/log", level="warning", offset=1, limit=1)
    assert ([r["message"] for r in body["log"]], body["total"]) == (["both inside"], 3)
    past = get(api, f"/api/v1/runs/{NEW}/log", offset=5)  # 6.7
    assert (past["log"], past["total"]) == ([], 5)


def test_ac6_a_run_without_a_log_is_not_recorded(api: TestClient) -> None:
    assert get(api, f"/api/v1/runs/{OLD}/log") == {
        "recorded": False, "counts": {"info": 0, "warning": 0, "error": 0}, "log": [], "total": 0
    }  # fmt: skip


# AC-7


BAD_PARAMS = [
    ("trades", {"limit": 0}),
    ("trades", {"limit": 501}),
    ("trades", {"offset": -1}),
    ("orders", {"limit": "x"}),
    ("orders", {"offset": "1.5"}),
    ("signals", {"limit": 0}),
    ("signals", {"limit": 501}),
    ("signals", {"offset": -1}),
    ("log", {"level": "debug"}),
    ("log", {"level": "Warning"}),
    ("log", {"limit": 501}),
    ("log", {"offset": -1}),
]


@pytest.mark.parametrize(("table", "params"), BAD_PARAMS)
def test_ac7_bad_paging_or_level_is_422_and_reads_no_run_file(
    root: Path, table: str, params: dict
) -> None:
    spy = SpyReader(RunReader(root))
    r = TestClient(app_for(spy)).get(f"/api/v1/runs/{NEW}/{table}", params=params)
    assert r.status_code == 422
    assert spy.calls == []


def test_ac7_the_bounds_themselves_are_accepted(api: TestClient) -> None:
    for table in ("trades", "orders", "signals", "log"):
        assert api.get(f"/api/v1/runs/{NEW}/{table}?limit=500&offset=0").status_code == 200
        assert api.get(f"/api/v1/runs/{NEW}/{table}?limit=1").status_code == 200


# AC-8


@pytest.mark.parametrize("table", ["signals", "log"])
@pytest.mark.parametrize("run_id", [MISSING, NEW.lower(), ".partial", "01JFZ0000000000000000001AI"])
def test_ac8_a_bad_or_unknown_id_is_404(root: Path, table: str, run_id: str) -> None:
    spy = SpyReader(RunReader(root))
    r = TestClient(app_for(spy)).get(f"/api/v1/runs/{run_id}/{table}")
    assert r.status_code == 404
    assert r.json() == {"detail": f"run not found: {run_id}"}
    assert spy.calls == ([] if run_id != MISSING else ["exists"])


# B6-table-navigation AC-3–AC-6, 6.10: newest first. `test_b6_ac<n>` names its criteria.


def test_b6_ac3_trades_newest_first_keep_their_number_and_total(api: TestClient) -> None:
    for run in (NEW, SPLIT):
        body = get(api, f"/api/v1/runs/{run}/trades", sort="desc", offset=1, limit=3)
        assert [t["number"] for t in body["trades"]] == [4, 3, 2], run
        assert [t["r"] for t in body["trades"]] == [None, None, -0.5], run
        assert body["total"] == 5
        first = get(api, f"/api/v1/runs/{run}/trades", sort="desc", limit=1)["trades"]
        assert [(t["number"], t["r"]) for t in first] == [(5, -0.33)]


def test_b6_ac3_orders_newest_first_with_the_total(api: TestClient) -> None:
    page = get(api, f"/api/v1/runs/{NEW}/orders", sort="desc", offset=1, limit=2)
    assert (page["orders"]["order_id"], page["total"]) == ([4, 3], 5)
    assert page["orders"]["type"] == ["stop", "market"]
    assert page["orders"]["time"] == [int((T + 3 * M).timestamp()), int((T + 2 * M).timestamp())]


def test_b6_ac3_signals_newest_first_keep_their_number(api: TestClient) -> None:
    body = get(api, f"/api/v1/runs/{NEW}/signals", sort="desc", offset=1, limit=2)
    assert body == {
        "signals": [
            {"number": 2, "time": "2025-03-03T09:01:00Z", "name": "cross down", "price": None,
             "text": None},
            {"number": 1, "time": "2025-03-03T09:00:00Z", "name": "cross up", "price": 1.08,
             "text": "SMA 2 above SMA 3"},
        ],
        "total": 3,
    }  # fmt: skip
    assert get(api, f"/api/v1/runs/{NEW}/signals", sort="desc", offset=3) == {
        "signals": [], "total": 3
    }  # fmt: skip


def rows_of(table: str, body: dict) -> list:
    """A page's rows, each order as a tuple of its columns."""
    if table == "orders":
        return list(zip(*body["orders"].values(), strict=True))
    return body[table]


TABLE_CASES = [
    ("trades", NEW, []),
    ("trades", SPLIT, []),
    ("orders", NEW, []),
    ("orders", NEW, [("type", "market")]),
    ("orders", NEW, [("type", "limit"), ("type", "stop")]),
    ("signals", NEW, []),
]


@pytest.mark.parametrize("limit", [1, 7, None])
@pytest.mark.parametrize(("table", "run", "types"), TABLE_CASES)
def test_b6_ac3_ac5_a_newest_first_page_is_the_reversed_slice_of_the_oldest_first_rows(
    api: TestClient, table: str, run: str, types: list[tuple[str, str]], limit: int | None
) -> None:
    url = f"/api/v1/runs/{run}/{table}"
    every = api.get(url, params=[*types, ("limit", "500")]).json()
    rows, total = rows_of(table, every), every["total"]
    size = limit or (50 if table == "signals" else len(rows))  # signals page 50 by default
    paging = [] if limit is None else [("limit", str(limit))]
    for offset in range(total + 2):
        r = api.get(url, params=[*types, *paging, ("offset", str(offset)), ("sort", "desc")])
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["total"] == total
        assert rows_of(table, body) == rows[::-1][offset : offset + size], offset


def test_b6_ac5_orders_of_a_type_newest_first_count_only_that_type(api: TestClient) -> None:
    url = f"/api/v1/runs/{NEW}/orders"
    market = api.get(url, params=[("type", "market"), ("sort", "desc")]).json()
    assert (market["orders"]["order_id"], market["total"]) == ([5, 3, 1], 3)
    params = [("type", "market"), ("sort", "desc"), ("offset", "1"), ("limit", "1")]
    page = api.get(url, params=params).json()
    assert (page["orders"]["order_id"], page["total"]) == ([3], 3)
    params = [("type", "limit"), ("type", "stop"), ("sort", "desc")]
    pending = api.get(url, params=params).json()
    assert (pending["orders"]["order_id"], pending["total"]) == ([4, 2], 2)


@pytest.mark.parametrize(
    ("table", "params"),
    [
        ("trades", {"offset": 1, "limit": 2}),
        ("trades", {}),
        ("orders", {"offset": 1, "limit": 2}),
        ("orders", {"type": "market"}),
        ("signals", {"offset": 1, "limit": 2}),
        ("signals", {}),
    ],
)
def test_b6_ac4_sort_asc_or_no_sort_answers_oldest_first(
    api: TestClient, table: str, params: dict
) -> None:
    url = f"/api/v1/runs/{NEW}/{table}"
    plain = api.get(url, params=params)
    asc = api.get(url, params=params | {"sort": "asc"})
    assert plain.status_code == asc.status_code == 200
    assert asc.content == plain.content
    body = plain.json()
    offset = params.get("offset", 0)
    if table == "orders":
        ids = [1, 3, 5] if "type" in params else [2, 3]
        assert body["orders"]["order_id"] == ids
    else:
        numbers = [t["number"] for t in body[table]]
        assert numbers == list(range(offset + 1, offset + 1 + len(numbers)))
        assert len(numbers) == params.get("limit", 5 if table == "trades" else 3)


@pytest.mark.parametrize("sort", ["DESC", "x", ""])
@pytest.mark.parametrize("table", ["trades", "orders", "signals"])
def test_b6_ac6_a_bad_sort_is_422_and_reads_no_run_file(root: Path, table: str, sort: str) -> None:
    spy = SpyReader(RunReader(root))
    r = TestClient(app_for(spy)).get(f"/api/v1/runs/{NEW}/{table}", params={"sort": sort})
    assert r.status_code == 422
    assert spy.calls == []


def test_b6_ac3_a_run_without_orders_or_signals_answers_empty_newest_first(
    api: TestClient,
) -> None:
    orders = get(api, f"/api/v1/runs/{OLD}/orders", sort="desc", limit=5)  # 6.10
    assert (orders["orders"]["order_id"], orders["total"]) == ([], 0)
    assert get(api, f"/api/v1/runs/{OLD}/signals", sort="desc") == {"signals": [], "total": 0}


# 7.1: the last page of each table of a 5-year run within 1 s and 300 MiB


@pytest.mark.slow
@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="needs Linux /proc")
def test_last_pages_of_a_5_year_run_within_1_s_and_300_mib(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_big_run(
        runs, BIG, orders=ORDER_ROWS, trades=TRADE_ROWS, signals=SIGNAL_ROWS, log=LOG_ROWS
    )
    warnings = LOG_ROWS // len(LOG_LEVELS) * 3  # warning and error rows
    pages = [
        ("trades", {"offset": TRADE_ROWS - 50, "limit": 50}, TRADE_ROWS),
        ("orders", {"offset": ORDER_ROWS - 50, "limit": 50}, ORDER_ROWS),
        ("signals", {"offset": SIGNAL_ROWS - 50, "limit": 50}, SIGNAL_ROWS),
        ("log", {"offset": LOG_ROWS - 50, "limit": 50}, LOG_ROWS),
        ("log", {"level": "warning", "offset": warnings - 50, "limit": 50}, warnings),
        # The first newest-first pages (B6-table-navigation 7.1).
        ("trades", {"sort": "desc", "limit": 50}, TRADE_ROWS),
        ("orders", {"sort": "desc", "limit": 50}, ORDER_ROWS),
        ("orders", {"sort": "desc", "limit": 50, "type": "market"}, len(range(0, ORDER_ROWS, 3))),
        ("signals", {"sort": "desc", "limit": 50}, SIGNAL_ROWS),
    ]
    port = free_port()
    env = os.environ | {
        "BT_RUNS_DIR": str(runs),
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
            for table, params, total in pages:
                started = time.monotonic()
                r = c.get(f"/api/v1/runs/{BIG}/{table}", params=params)
                took = time.monotonic() - started
                assert r.status_code == 200, (table, r.text)
                body = r.json()
                assert body["total"] == total, table
                rows = body["orders"]["order_id"] if table == "orders" else body[table]
                assert len(rows) == 50, table
                if params.get("sort") == "desc" and table != "orders":
                    assert rows[0]["number"] == total, table
                assert took < 1.0, (table, took)
        assert vm_hwm_kib(proc.pid) < 300 * 1024
    finally:
        proc.terminate()
        proc.wait(15)
        log.close()
