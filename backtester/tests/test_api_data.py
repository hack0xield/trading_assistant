"""`GET /api/v1/data/...`: price coverage, gaps, outliers and reference datasets through the app
over real cache and dataset files (B2-data-view AC-1–AC-14, spec 7.1)."""

import json
import math
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from api_server import api_client
from conftest import RunningBridge
from fakes import calendar_rows, store_calendar
from fastapi.testclient import TestClient
from test_api_runs import free_port, vm_hwm_kib

from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.adapters.storage.price_cache import SCHEMA, ParquetPriceCache
from backtester.app.datasets import import_rows
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.entrypoints.api import create_app
from backtester.entrypoints.cli_data import load_definitions

P = "metaquotes-demo"
OTHER = "other-broker"  # a cache folder with no broker profile file (spec 6.6)
RULE = ServerTimeRule(zone="UTC", shift_hours=0)
NOW = datetime(2025, 6, 15, 12, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
PROJECT = Path(__file__).resolve().parent.parent
DEFINITIONS = load_definitions(PROJECT / "datasets")
BASE = f"/api/v1/data/prices/{P}/EURUSD"


def day(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def broker_file(folder: Path, profile_id: str, symbols: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    body = {
        "id": profile_id,
        "mt5_server": "MetaQuotes-Demo",
        "server_time": {"zone": "UTC", "shift_hours": 0},
        "symbols": {s: s for s in symbols},
        "demo_expiry": {"rule": "r", "source": "s"},
    }
    (folder / f"{profile_id}.json").write_text(json.dumps(body))


def series(start: datetime, end: datetime, holes=(), spiky=()) -> list[Bar]:
    bars = []
    t = start
    while t < end:
        if not any(a <= t < b for a, b in holes):
            bars.append(Bar(t, 1.1, 2.0 if t in spiky else 1.1001, 1.1, 1.1, 1, 0))
        t += MINUTE
    return bars


def cache_months(cache: ParquetPriceCache, profile_id: str, symbol: str, bars: list[Bar]) -> None:
    by_month: dict[str, list[Bar]] = {}
    for b in bars:
        by_month.setdefault(b.time_utc.strftime("%Y-%m"), []).append(b)
    for month, found in by_month.items():
        cache.add(profile_id, symbol, month, found)


@pytest.fixture(scope="module")
def roots(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """EURUSD cached in 2025-02 and 2025-03 with a 120-min gap across the month end, a 45-min gap
    and one range outlier; XAUUSD mapped but not cached; `other-broker` only in the cache; two
    `trading_calendar` versions for the profile, one for `other-broker`, and a global dataset."""
    tmp = tmp_path_factory.mktemp("data")
    out = {"brokers": tmp / "brokers", "cache": tmp / "cache", "datasets": tmp / "datasets"}
    broker_file(out["brokers"], P, ["EURUSD", "XAUUSD"])
    cache = ParquetPriceCache(out["cache"])
    holes = [
        (day(2025, 2, 28, 23), day(2025, 3, 1, 1)),
        (day(2025, 3, 1, 10), day(2025, 3, 1, 10, 45)),
    ]
    bars = series(day(2025, 2, 27), day(2025, 3, 3), holes, [day(2025, 3, 2, 12)])
    cache_months(cache, P, "EURUSD", bars)
    cache_months(cache, OTHER, "EURUSD", series(day(2025, 3, 3), day(2025, 3, 3, 2)))
    store = FileDatasetStore(out["datasets"])
    symbols = ["EURUSD", "XAUUSD"]
    store_calendar(store, P, calendar_rows(symbols, RULE, date(2025, 2, 27), date(2025, 3, 1)), NOW)
    rows = calendar_rows(symbols, RULE, date(2025, 2, 27), date(2025, 3, 2))
    store_calendar(store, P, rows, NOW + timedelta(hours=1))
    store_calendar(store, OTHER, rows[:3], NOW)
    margins = [{"product": "EC", "valid_from": day(2025, 1, 2, 23), "margin": 2100.0}]
    import_rows(DEFINITIONS["cme_margins"], margins, "cme.csv", "1" * 64, "global", NOW, store)
    return out


def test_ac18_a_missing_dataset_is_named_with_control_characters_escaped(api: TestClient) -> None:
    r = api.get("/api/v1/data/datasets/nothing/global")
    assert (r.status_code, r.json()["detail"]) == (404, "dataset nothing/global not found")
    r = api.get("/api/v1/data/datasets/no%07pe/global")
    assert r.json()["detail"] == "dataset no\\x07pe/global not found"


def app_kwargs(roots: dict[str, Path], bridge_url: str = "http://127.0.0.1:9") -> dict:
    """A bridge URL nobody listens on: a data endpoint that reached it would fail."""
    return {
        "bridge_url": bridge_url,
        "brokers_dir": roots["brokers"],
        "cache_dir": roots["cache"],
        "datasets_dir": roots["datasets"],
        "now": lambda: NOW,
    }


@pytest.fixture(scope="module")
def api(roots: dict[str, Path]) -> TestClient:
    return api_client(**app_kwargs(roots))


# AC-1, AC-2, AC-3


def test_prices_profiles_default_to_the_first_with_its_calendar(api: TestClient) -> None:
    r = api.get("/api/v1/data/prices")
    assert r.status_code == 200
    body = r.json()
    assert body["profiles"] == [P, OTHER]
    assert (body["profile"], body["profile_file"]) == (P, True)
    assert body["calendar"] == {"version": 2, "last_day": "2025-03-02"}
    assert body["server_time"] == {"zone": "UTC", "shift_hours": 0}  # B4-launcher 1.6


def test_prices_summary_rows_per_symbol(api: TestClient) -> None:
    eur, xau = api.get("/api/v1/data/prices", params={"profile": P}).json()["symbols"]
    assert eur == {
        "symbol": "EURUSD",
        "cached_from": "2025-02",
        "cached_to": "2025-03",
        "months": 2,
        "history_from": "2025-02-27",
        "gaps": 2,
        "longest_gap": {
            "start": "2025-02-28T23:00:00Z",
            "end": "2025-03-01T01:00:00Z",
            "minutes": 120,
        },
        "closed_weekdays": 0,
        "outliers": 1,
    }
    assert xau == {
        "symbol": "XAUUSD",
        "cached_from": None,
        "cached_to": None,
        "months": 0,
        "history_from": "2025-02-27",
        "gaps": None,
        "longest_gap": None,
        "closed_weekdays": None,
        "outliers": None,
    }


def test_prices_summary_of_a_cache_only_profile_has_nulls(api: TestClient) -> None:
    body = api.get("/api/v1/data/prices", params={"profile": OTHER}).json()
    assert (body["profile"], body["profile_file"], body["calendar"]) == (OTHER, False, None)
    assert body["server_time"] is None
    [eur] = body["symbols"]
    assert (eur["symbol"], eur["months"], eur["cached_from"]) == ("EURUSD", 1, "2025-03")
    assert [eur[k] for k in ("history_from", "gaps", "longest_gap", "closed_weekdays")] == [
        None
    ] * 4
    assert eur["outliers"] is None


def test_prices_profiles_empty_when_nothing_is_stored(tmp_path: Path) -> None:
    (tmp_path / "brokers").mkdir()
    api = api_client(
        bridge_url="http://127.0.0.1:9",
        brokers_dir=tmp_path / "brokers",
        cache_dir=tmp_path / "cache",
        datasets_dir=tmp_path / "datasets",
    )
    body = api.get("/api/v1/data/prices").json()
    assert body == {
        "profiles": [],
        "profile": None,
        "profile_file": False,
        "calendar": None,
        "symbols": [],
        "server_time": None,
    }
    assert api.get("/api/v1/data/datasets").json() == {"datasets": []}


# AC-4, AC-5


def test_months_from_january_to_the_current_month(api: TestClient) -> None:
    r = api.get(BASE)
    assert r.status_code == 200
    body = r.json()
    assert body["months"] == [
        {"month": "2025-01", "status": "before_history", "version": None, "gaps": 0},
        {"month": "2025-02", "status": "cached", "version": 1, "gaps": 1},
        {"month": "2025-03", "status": "cached", "version": 1, "gaps": 1},
        {"month": "2025-04", "status": "not_cached", "version": None, "gaps": 0},
        {"month": "2025-05", "status": "not_cached", "version": None, "gaps": 0},
        {"month": "2025-06", "status": "current", "version": None, "gaps": 0},
    ]
    assert body["closed_weekdays"] == []


def test_months_of_an_unchecked_symbol_have_null_gaps(api: TestClient) -> None:
    body = api.get(f"/api/v1/data/prices/{OTHER}/EURUSD").json()
    assert body["closed_weekdays"] is None
    assert {m["status"] for m in body["months"]} == {"not_cached", "cached", "current"}
    assert {m["gaps"] for m in body["months"]} == {None}


# AC-6, AC-7


def test_gaps_longest_first_and_paged(api: TestClient) -> None:
    first = api.get(BASE + "/gaps", params={"limit": 1}).json()
    assert first == {
        "gaps": [{"start": "2025-02-28T23:00:00Z", "end": "2025-03-01T01:00:00Z", "minutes": 120}],
        "total": 2,
    }
    rest = api.get(BASE + "/gaps", params={"limit": 1, "offset": 1}).json()
    assert rest["gaps"] == [
        {"start": "2025-03-01T10:00:00Z", "end": "2025-03-01T10:45:00Z", "minutes": 45}
    ]
    assert len(api.get(BASE + "/gaps").json()["gaps"]) == 2  # default limit 10
    assert api.get(BASE + "/gaps", params={"offset": 5}).json() == {"gaps": [], "total": 2}


def test_gaps_and_outliers_empty_for_an_unchecked_symbol(api: TestClient) -> None:
    for kind in ("gaps", "outliers"):
        body = api.get(f"/api/v1/data/prices/{P}/XAUUSD/{kind}").json()
        assert body == {kind: [], "total": 0}


def test_outliers_in_time_order_with_their_reason(api: TestClient) -> None:
    body = api.get(BASE + "/outliers").json()
    assert body == {"outliers": [{"time": "2025-03-02T12:00:00Z", "reason": "range"}], "total": 1}


# AC-9, AC-10, 6.9


def test_datasets_one_row_per_name_and_scope_with_the_latest_version(api: TestClient) -> None:
    rows = api.get("/api/v1/data/datasets").json()["datasets"]
    assert [(d["name"], d["scope"], d["latest"]) for d in rows] == [
        ("cme_margins", "global", 1),
        ("trading_calendar", P, 2),
        ("trading_calendar", OTHER, 1),
    ]
    cal = rows[1]
    assert cal["kind"] == "effective_dated"
    assert cal["description"].startswith("Per symbol and broker day")
    assert (cal["rows"], cal["source"]) == (8, "test")
    assert (cal["first_utc"], cal["last_utc"]) == ("2025-02-27T00:00:00Z", "2025-03-02T00:00:00Z")
    assert cal["imported_utc"] == "2025-06-15T13:00:00Z"


def test_versions_newest_first_with_their_sha256(api: TestClient) -> None:
    r = api.get(f"/api/v1/data/datasets/trading_calendar/{P}")
    assert r.status_code == 200
    versions = r.json()["versions"]
    assert [v["version"] for v in versions] == [2, 1]
    assert [v["rows"] for v in versions] == [8, 6]
    assert set(versions[0]) == {
        "version", "rows", "first_utc", "last_utc", "imported_utc", "source", "rows_sha256",
    }  # fmt: skip
    assert all(len(v["rows_sha256"]) == 64 for v in versions)
    assert versions[0]["rows_sha256"] != versions[1]["rows_sha256"]


# AC-12


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/data/prices?profile=nope",
        "/api/v1/data/prices?profile=..",
        "/api/v1/data/prices/nope/EURUSD",
        "/api/v1/data/prices/%2E%2E/EURUSD",
        f"/api/v1/data/prices/{P}/NOPE",
        f"/api/v1/data/prices/{P}/NOPE/gaps",
        f"/api/v1/data/prices/{P}/NOPE/outliers",
        f"/api/v1/data/prices/{P}/%2E%2E",
        f"/api/v1/data/prices/{P}/%2E%2E/gaps",
        "/api/v1/data/prices/nope/EURUSD/outliers",
        "/api/v1/data/datasets/trading_calendar/nothing",
        "/api/v1/data/datasets/nothing/global",
        "/api/v1/data/datasets/bad%20name/global",
        "/api/v1/data/datasets/%2E%2E/global",
        "/api/v1/data/datasets/trading_calendar/%2E%2E",
    ],
)
def test_unknown_or_ill_formed_names_are_404(api: TestClient, path: str) -> None:
    r = api.get(path)
    assert r.status_code == 404, (path, r.text)
    assert r.json()["detail"].endswith(" not found"), path  # the handler's, not a missing route


# AC-13


@pytest.mark.parametrize("kind", ["gaps", "outliers"])
@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 501}, {"limit": "x"}, {"offset": -1}, {"offset": "x"}],
)
def test_bad_limit_or_offset_is_422(api: TestClient, kind: str, params: dict) -> None:
    assert api.get(f"{BASE}/{kind}", params=params).status_code == 422


def test_limit_bounds_are_accepted(api: TestClient) -> None:
    for limit in (1, 500):
        assert api.get(BASE + "/gaps", params={"limit": limit}).status_code == 200


# AC-11, AC-14


def every_data_path() -> list[str]:
    return [
        "/api/v1/data/prices",
        f"/api/v1/data/prices?profile={OTHER}",
        BASE,
        BASE + "/gaps",
        BASE + "/outliers",
        f"/api/v1/data/prices/{P}/XAUUSD",
        f"/api/v1/data/prices/{OTHER}/EURUSD/gaps",
        "/api/v1/data/datasets",
        f"/api/v1/data/datasets/trading_calendar/{P}",
    ]


def files_of(*folders: Path) -> dict[str, float]:
    return {str(p): p.stat().st_mtime for f in folders for p in sorted(f.rglob("*")) if p.exists()}


def test_every_data_endpoint_writes_no_file(roots: dict[str, Path]) -> None:
    before = files_of(roots["cache"], roots["datasets"])
    api = api_client(**app_kwargs(roots))
    for path in every_data_path():
        assert api.get(path).status_code == 200, path
    assert files_of(roots["cache"], roots["datasets"]) == before


@pytest.mark.slow
def test_bridge_gets_no_request_from_any_data_endpoint(
    roots: dict[str, Path], bridge: RunningBridge
) -> None:
    """With the lifespan, so the background warm-up runs too (opens a socket: `slow`)."""
    app = create_app(**app_kwargs(roots, bridge.url))
    with TestClient(app) as api:
        for path in every_data_path():
            assert api.get(path).status_code == 200, path
    assert bridge.out.getvalue() == ""


# Spec 7.1: a synthetic cache of 4 symbols x 24 months, about 3 M bars


SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD"]
FIRST_MONTH = (2023, 1)
MONTHS = 24


def month_table(year: int, month: int) -> pa.Table:
    """Every weekday minute of the month, with a 2-hour hole on its first weekday."""
    start = int(datetime(year, month, 1, tzinfo=UTC).timestamp()) // 60
    nxt = int(datetime(year + month // 12, month % 12 + 1, 1, tzinfo=UTC).timestamp()) // 60
    weekdays = [m for m in range(start, nxt) if (m // 1440 + 3) % 7 < 5]  # day 0 is a Thursday
    hole = weekdays[0] + 600
    minutes = [m for m in weekdays if not hole <= m < hole + 120]
    close = [1.1 + 0.01 * math.sin(m / 997) for m in minutes]
    n = len(minutes)
    return pa.table(
        [
            pa.array([m * 60_000 for m in minutes], SCHEMA.field("time").type),
            pa.array(close),
            pa.array([c + 2e-4 for c in close]),
            pa.array([c - 2e-4 for c in close]),
            pa.array(close),
            pa.array([1] * n, pa.int64()),
            pa.array([0] * n, pa.int64()),
        ],
        schema=SCHEMA,
    )


def write_big_cache(root: Path) -> int:
    cache = ParquetPriceCache(root)
    total = 0
    for i in range(MONTHS):
        y, m = FIRST_MONTH[0] + i // 12, i % 12 + 1
        table = month_table(y, m)
        total += table.num_rows * len(SYMBOLS)
        for symbol in SYMBOLS:
            path = cache.month_path(P, symbol, f"{y:04d}-{m:02d}", 1)
            path.parent.mkdir(parents=True, exist_ok=True)
            pq.write_table(table, path)
    return total


@pytest.fixture
def big(tmp_path: Path) -> Iterator[tuple[Path, int]]:
    roots = {"brokers": tmp_path / "brokers", "cache": tmp_path / "cache"}
    broker_file(roots["brokers"], P, SYMBOLS)
    bars = write_big_cache(roots["cache"])
    weekend = {
        date(2023, 1, 1) + timedelta(days=d): "closed"
        for d in range(731)
        if (date(2023, 1, 1) + timedelta(days=d)).weekday() >= 5
    }
    rows = calendar_rows(SYMBOLS, RULE, date(2023, 1, 1), date(2024, 12, 31), weekend)
    store_calendar(FileDatasetStore(tmp_path / "datasets"), P, rows, NOW)
    yield tmp_path, bars


@pytest.mark.slow
@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="needs Linux /proc")
def test_api_checks_4_symbols_of_24_months_within_10_s_and_300_mib(
    big: tuple[Path, int],
) -> None:
    root, bars = big
    assert bars > 2_800_000
    port = free_port()
    env = os.environ | {
        "BT_BROKERS_DIR": str(root / "brokers"),
        "BT_CACHE_DIR": str(root / "cache"),
        "BT_DATASETS_DIR": str(root / "datasets"),
        "BT_RUNS_DIR": str(root / "runs"),
        "BT_DB_PATH": str(root / "none.sqlite3"),
        "MT5_BRIDGE_URL": f"http://127.0.0.1:{free_port()}",
    }
    cmd = [sys.executable, "-m", "uvicorn", "--factory", "backtester.entrypoints.api:create_app"]
    cmd += ["--host", "127.0.0.1", "--port", str(port), "--no-access-log"]
    log = (root / "uvicorn.log").open("w")
    launched = time.monotonic()
    proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        end = launched + 30
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=60) as c:
            while True:
                try:
                    c.get("/api/v1/data/datasets")
                    break
                except httpx.TransportError:
                    if time.monotonic() > end or proc.poll() is not None:
                        raise
                    time.sleep(0.1)
            up_s = time.monotonic() - launched
            first = c.get("/api/v1/data/prices")
            # From the process start: the warm-up began with it (spec 7.1 "after an api start")
            first_s = time.monotonic() - launched
            t0 = time.monotonic()
            again = c.get("/api/v1/data/prices")
            again_s = time.monotonic() - t0
        hwm = vm_hwm_kib(proc.pid)
        print(f"up {up_s:.2f} s, first {first_s:.2f} s, repeat {again_s:.3f} s, {hwm >> 10} MiB")
        assert first.status_code == 200, first.text
        symbols = first.json()["symbols"]
        assert [s["symbol"] for s in symbols] == SYMBOLS and again.json() == first.json()
        assert all(s["months"] == MONTHS and s["gaps"] == MONTHS for s in symbols)
        assert first_s < 10.0
        assert again_s < 0.5
        assert hwm < 300 * 1024
    finally:
        proc.terminate()
        proc.wait(15)
        log.close()
