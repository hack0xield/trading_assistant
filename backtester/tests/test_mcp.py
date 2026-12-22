"""The MCP endpoint at `/mcp` and its read tools (B4-mcp plan 2.1).

Most tests drive the real app in one process through `mcp_harness` (an ASGI transport, no socket);
a few run it under uvicorn (`slow`). Tools that need no HTTP headers also run in process on the
`MCPServer`, with the REST app behind an ASGI transport.
"""

import json
import re
import shutil
import socket
import threading
import time
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import anyio
import httpx
import pytest
import uvicorn
from api_server import unchanged
from fakes import calendar_rows, store_calendar
from mcp import Client
from mcp_harness import McpApp, mcp_app
from test_api_data import DEFINITIONS, NOW, RULE, P, day
from test_api_summary import A_METRICS, B_METRICS, SHORT, A, B, log, mz_record

from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.adapters.storage.run_files import RunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.app.datasets import import_rows
from backtester.domain.runs.index import index_row
from backtester.entrypoints.api import create_app
from backtester.entrypoints.mcp_server import build_mcp

PROJECT = Path(__file__).resolve().parent.parent
BROKERS = PROJECT / "brokers"
BASE = "https://bt.example"
READ_TOOLS = [
    "list_strategy_types",
    "get_strategy_schema",
    "list_strategies",
    "get_strategy_config",
    "find_runs",
    "list_live_runs",
    "get_run_summary",
    "compare_runs",
    "get_trades",
    "get_run_breakdown",
    "list_datasets",
    "get_dataset_versions",
]
TOOLS = sorted([*READ_TOOLS, "run_backtest", "get_job", "list_jobs", "cancel_job"])
BAD = "Bad Header"
SAMPLE = "sample_ma_cross"


def app_files(root: Path) -> dict[str, Path]:
    """Two stored runs, one saved config and two datasets, as `create_app` takes them."""
    runs, db = root / "runs", root / "db" / "index.sqlite3"
    files, index = RunFiles(runs), SqliteRunIndex(db)
    for run_id, rec, metrics, quality, rows in [
        (A, mz_record(A, "tg-1001", "mz0", 1.0), A_METRICS, {"short_history": SHORT},
         log("info", "warning")),
        (B, mz_record(B, "tg-2002", "e50", 2.0), B_METRICS, {"short_history": None},
         log("warning")),
    ]:  # fmt: skip
        rec["instrument"]["digits"] = 5
        files.write(run_id, rec, metrics, [], {}, [], quality, [], [], (), rows)
        index.add(index_row(run_id, rec, metrics))
    index.close()
    configs = root / "strategies"
    (configs / SAMPLE).mkdir(parents=True)
    shutil.copy(PROJECT / "strategies" / SAMPLE / "eurusd_h1.json", configs / SAMPLE)
    store = FileDatasetStore(root / "datasets")
    rows = calendar_rows(["EURUSD"], RULE, date(2025, 2, 27), date(2025, 3, 1))
    store_calendar(store, P, rows, NOW)
    more = calendar_rows(["EURUSD"], RULE, date(2025, 2, 27), date(2025, 3, 2))
    store_calendar(store, P, more, NOW + timedelta(hours=1))
    margins = [{"product": "EC", "valid_from": day(2025, 1, 2, 23), "margin": 2100.0}]
    import_rows(DEFINITIONS["cme_margins"], margins, "cme.csv", "1" * 64, "global", NOW, store)
    return {
        "runs_dir": runs,
        "db_path": db,
        "strategies_dir": configs,
        "datasets_dir": root / "datasets",
    }


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[McpApp]:
    root = tmp_path_factory.mktemp("mcp")
    kwargs = app_files(root)
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("BT_TIER_N", "1")
        with unchanged(root), mcp_app(web_base_url=BASE, now=lambda: NOW, **kwargs) as app:
            yield app


def inproc(transport: httpx.AsyncBaseTransport, tool: str, arguments: dict | None = None) -> Any:
    """One call on the `MCPServer` itself, its REST requests going to `transport`."""
    [result] = inproc_calls(transport, [(tool, arguments or {})])
    return result


def inproc_calls(transport: httpx.AsyncBaseTransport, calls: list[tuple[str, dict]]) -> list:
    """`inproc` for several calls in one client session."""

    async def main() -> list:
        async with Client(build_mcp("http://api", transport=transport)) as client:
            return [await client.call_tool(tool, arguments) for tool, arguments in calls]

    return anyio.run(main)


def text(result: Any) -> str:
    [block] = result.content
    return block.text


def body_of(result: Any) -> Any:
    assert not result.is_error, text(result)
    assert json.loads(text(result)) == result.structured_content
    return result.structured_content


def minimal_args(tool: str) -> dict:
    return {
        "get_strategy_schema": {"type": SAMPLE},
        "get_strategy_config": {"type": SAMPLE, "name": "eurusd_h1"},
        "get_run_summary": {"run_id": A},
        "compare_runs": {"run_ids": [A, B]},
        "get_trades": {"run_id": A},
        "run_backtest": {"strategy": f"{SAMPLE}/eurusd_h1"},
        "get_job": {"job_id": "0" * 26},
        "cancel_job": {"job_id": "0" * 26},
        "get_dataset_versions": {"name": "trading_calendar", "scope": P},
    }.get(tool, {})


# AC-1, AC-3, AC-11


def test_ac1_lists_exactly_the_tools_of_the_table_each_described(world: McpApp) -> None:
    tools = {t.name: t for t in world.list_tools().tools}
    assert sorted(tools) == TOOLS
    for tool in tools.values():
        assert tool.description and "\n" not in tool.description.strip()
        assert "data" in tool.description  # 9.3
        schema = tool.input_schema
        assert schema["type"] == "object"
        assert schema.get("additionalProperties") is False
        for name, prop in schema.get("properties", {}).items():
            assert prop.get("description"), (tool.name, name)


def test_b4_launcher_ac51_run_backtest_says_a_null_override_deletes_the_key(
    world: McpApp,
) -> None:
    tool = next(t for t in world.list_tools().tools if t.name == "run_backtest")
    text = tool.input_schema["properties"]["overrides"]["description"]
    assert "null deletes the key from the base config" in text


def test_ac3_no_tool_starts_stops_deletes_or_reads_mt5(world: McpApp) -> None:
    for tool in world.list_tools().tools:
        pattern = r"(?<!list_)live|signal_run|delete|stop|start|mt5|price|account"
        assert not re.search(pattern, tool.name)
    assert not any(w in TOOLS for w in ("get_price", "account_info"))


def test_ac11_requester_is_an_argument_of_two_filters_only(world: McpApp) -> None:
    named = [
        t.name
        for t in world.list_tools().tools
        if "requester" in t.input_schema.get("properties", {})
    ]
    assert sorted(named) == ["find_runs", "list_jobs"]


# AC-2


def test_ac2_each_read_tool_answers_what_its_endpoint_answers(world: McpApp) -> None:
    types = world.get("/api/v1/strategy-types").json()["types"]
    get = world.get
    runs = f"/api/v1/runs/{A}"
    ids = {"ids": f"{B},{A}"}
    filters = {"requester": "tg-1001", "from": "2024-06-01", "sort": "net_usd", "limit": 1}
    no_schema = [{k: v for k, v in t.items() if k != "config_schema"} for t in types]
    table: list[tuple[str, dict, Any]] = [
        ("list_strategies", {}, get("/api/v1/strategies").json()),
        ("get_strategy_config", {"type": SAMPLE, "name": "eurusd_h1"},
         get(f"/api/v1/strategies/{SAMPLE}/eurusd_h1").json()),
        ("find_runs", {}, get("/api/v1/runs", {"limit": 20}).json()),
        ("find_runs", filters, get("/api/v1/runs", filters).json()),
        ("get_run_summary", {"run_id": A}, get(f"{runs}/summary").json()),
        ("compare_runs", {"run_ids": [B, A]}, get("/api/v1/runs/compare", ids).json()),
        ("get_trades", {"run_id": A, "newest_first": True, "limit": 5},
         get(f"{runs}/trades", {"sort": "desc", "limit": 5, "offset": 0}).json()),
        ("get_trades", {"run_id": A}, get(f"{runs}/trades", {"sort": "asc", "limit": 20}).json()),
        ("list_datasets", {}, get("/api/v1/data/datasets").json()),
        ("get_dataset_versions", {"name": "trading_calendar", "scope": P},
         get(f"/api/v1/data/datasets/trading_calendar/{P}").json()),
        ("list_strategy_types", {}, {"types": no_schema}),
        ("get_strategy_schema", {"type": SAMPLE}, next(t for t in types if t["type"] == SAMPLE)),
    ]  # fmt: skip
    for tool, args, expected in table:
        assert body_of(world.call(tool, args)) == expected, (tool, args)
    assert body_of(world.call("find_runs", {"requester": "tg-1001"}))["total"] == 1


def test_7_1_the_type_list_is_under_2_kib(world: McpApp) -> None:
    assert len(text(world.call("list_strategy_types")).encode()) < 2048


# AC-5, AC-6


def test_ac5_the_schema_tool_returns_the_whole_entry_with_ranges(world: McpApp) -> None:
    entry = body_of(world.call("get_strategy_schema", {"type": SAMPLE}))
    assert set(entry) == {"type", "version", "description", "config_schema"}
    schema = entry["config_schema"]
    ref = schema["properties"]["params"]["$ref"].removeprefix("#/$defs/")
    fast = schema["$defs"][ref]["properties"]["fast"]
    assert fast["description"]
    assert (fast["minimum"], fast["maximum"]) == (2, 200)


def test_ac6_an_unknown_type_is_named_escaped_with_the_known_ones(world: McpApp) -> None:
    result = world.call("get_strategy_schema", {"type": "no\x07pe"})
    assert result.is_error
    known = [t["type"] for t in world.get("/api/v1/strategy-types").json()["types"]]
    assert text(result) == f"unknown strategy type no\\x07pe; known: {', '.join(known)}"


# AC-10, AC-14, AC-15, AC-16


def test_ac10_a_bad_header_stops_every_tool_before_any_request(world: McpApp) -> None:
    for tool in TOOLS:
        result = world.call(tool, minimal_args(tool), headers={"X-Requester": BAD})
        assert result.is_error, tool
        assert text(result) == "bad X-Requester", tool
    result = world.call("find_runs", {}, headers={"X-Requester": "tg-1001"})
    assert not result.is_error  # 6.11: allowed and unused by a read


def test_ac10_a_bad_header_comes_before_the_arguments(world: McpApp) -> None:
    for tool, arguments in [
        ("list_strategies", {"extra": 1}),
        ("get_job", {}),
        ("find_runs", {"limit": 0}),
    ]:
        result = world.call(tool, arguments, headers={"X-Requester": BAD})
        assert result.is_error and text(result) == "bad X-Requester", tool


@pytest.mark.parametrize(
    ("host", "status"), [("backtester:8000", 200), ("127.0.0.1:8000", 200), ("evil.example", 421)]
)
def test_ac25_mcp_answers_its_trading_network_name_and_refuses_other_hosts(
    world: McpApp, host: str, status: int
) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    headers = {"Host": host, "Accept": "application/json, text/event-stream"}
    assert world.rest("POST", "/mcp", json=body, headers=headers).status_code == status


def test_b6_ac3_mcp_answers_the_public_host_only_when_one_is_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The host comes from `public_host`, else from env `PUBLIC_HOST`, in any letter case."""
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    accept = "application/json, text/event-stream"
    kwargs = app_files(tmp_path)
    with mcp_app(public_host="h.example", **kwargs) as app:
        for host, status in [("h.example", 200), ("h.example:443", 200), ("evil.example", 421)]:
            headers = {"Host": host, "Accept": accept}
            assert app.rest("POST", "/mcp", json=body, headers=headers).status_code == status, host
    monkeypatch.setenv("PUBLIC_HOST", "Box.sslip.io")
    with mcp_app(**kwargs) as app:
        for host, origin, status in [
            ("box.sslip.io", "https://box.sslip.io", 200), ("Box.sslip.io:443", None, 200),
            ("box.sslip.io:443", None, 200), ("evil.example", None, 421),
            ("box.sslip.io", "https://evil.example", 403),
        ]:  # fmt: skip
            headers = {"Host": host, "Accept": accept} | ({"Origin": origin} if origin else {})
            r = app.rest("POST", "/mcp", json=body, headers=headers)
            assert r.status_code == status, (host, origin)


def test_ac14_a_4xx_is_the_detail_or_its_status(world: McpApp) -> None:
    gone = "01JFZ0000000000000000000ZZ"
    result = world.call("get_run_summary", {"run_id": gone})
    assert result.is_error and text(result) == f"no run {gone}"
    result = world.call("compare_runs", {"run_ids": [A]})
    assert result.is_error and text(result).startswith("ids: takes 2 to 10 run IDs")
    for status, body, expected in [
        (502, {"detail": ["not", "a", "string"]}, "HTTP 502"),
        (404, "plain", "HTTP 404"),
        (409, {"detail": "job x is done"}, "job x is done"),
    ]:
        mock = httpx.MockTransport(lambda r, s=status, b=body: httpx.Response(s, json=b))
        result = inproc(mock, "list_strategies")
        assert result.is_error and text(result) == expected


def test_ac14_a_reply_that_is_not_json_is_its_status() -> None:
    mock = httpx.MockTransport(lambda r: httpx.Response(500, text="boom"))
    assert text(inproc(mock, "list_strategies")) == "HTTP 500"


def test_ac15_no_answer_from_the_api_is_a_tool_error() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    result = inproc(httpx.MockTransport(refuse), "list_strategies")
    assert result.is_error and text(result) == "backtester API unavailable"


def test_ac16_unknown_or_out_of_range_arguments_are_refused_before_any_request() -> None:
    seen: list[httpx.Request] = []

    def count(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    mock = httpx.MockTransport(count)
    for tool, arguments, named in [
        ("list_strategies", {"extra": 1}, "extra"),
        ("find_runs", {"limit": 0}, "limit"),
        ("find_runs", {"limit": 101}, "limit"),
        ("get_trades", {"run_id": A, "offset": -1}, "offset"),
        ("compare_runs", {"run_ids": "abc"}, "run_ids"),
        ("run_backtest", {"strategy": "a/b", "overrides": "x"}, "overrides"),
        ("get_job", {"job_id": "x", "wait_seconds": 61}, "wait_seconds"),
    ]:
        result = inproc(mock, tool, arguments)
        assert result.is_error, (tool, arguments)
        assert named in text(result), (tool, text(result))
    assert seen == []


def test_9_1_a_path_argument_cannot_be_a_dot_segment_or_empty() -> None:
    seen: list[httpx.Request] = []

    def count(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    cases = [
        ("get_strategy_config", {"type": "..", "name": "events"}, "type"),
        ("get_strategy_config", {"type": SAMPLE, "name": "."}, "name"),
        ("get_dataset_versions", {"name": "..", "scope": "prices"}, "name"),
        ("get_dataset_versions", {"name": "trading_calendar", "scope": ".."}, "scope"),
        ("get_run_summary", {"run_id": ".."}, "run_id"),
        ("get_trades", {"run_id": "."}, "run_id"),
        ("get_job", {"job_id": ""}, "job_id"),
        ("cancel_job", {"job_id": ".."}, "job_id"),
    ]
    results = inproc_calls(httpx.MockTransport(count), [(t, a) for t, a, _ in cases])
    for (tool, arguments, named), result in zip(cases, results, strict=True):
        assert result.is_error, (tool, arguments)
        assert text(result) == f"{named} cannot be empty, . or ..", (tool, arguments)
    assert seen == []
    inproc(httpx.MockTransport(count), "get_strategy_config", {"type": "...", "name": "a b/c"})
    assert [r.url.raw_path for r in seen] == [b"/api/v1/strategies/.../a%20b%2Fc"]


# AC-17, AC-18


def test_ac17_datasets_carry_their_latest_version(world: McpApp) -> None:
    rows = body_of(world.call("list_datasets"))["datasets"]
    assert [(d["name"], d["scope"], d["latest"]) for d in rows] == [
        ("cme_margins", "global", 1),
        ("trading_calendar", P, 2),
    ]
    assert set(rows[1]) == {
        "name", "kind", "scope", "description", "latest", "rows", "first_utc", "last_utc",
        "imported_utc", "source",
    }  # fmt: skip


def test_ac17_no_stored_dataset_is_an_empty_list(tmp_path: Path) -> None:
    app = create_app(datasets_dir=tmp_path / "none", db_path=tmp_path / "db.sqlite3")
    result = inproc(httpx.ASGITransport(app=app), "list_datasets")
    assert body_of(result) == {"datasets": []}


def test_ac18_versions_come_newest_first_and_a_missing_dataset_is_named(world: McpApp) -> None:
    versions = body_of(world.call("get_dataset_versions", {"name": "trading_calendar", "scope": P}))
    assert [v["version"] for v in versions["versions"]] == [2, 1]
    assert set(versions["versions"][0]) >= {
        "rows",
        "first_utc",
        "last_utc",
        "source",
        "rows_sha256",
    }
    result = world.call("get_dataset_versions", {"name": "nothing", "scope": "global"})
    assert result.is_error and text(result) == "dataset nothing/global not found"
    result = world.call("get_dataset_versions", {"name": "no\x07pe", "scope": "global"})
    assert text(result) == "dataset no\\x07pe/global not found"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def serve(bridge_url: str) -> Iterator[str]:
    """Like `api_server.running_api`, on a port picked first: the tools need their own URL."""
    from backtester.entrypoints.api import create_app

    port = free_port()
    url = f"http://127.0.0.1:{port}"
    app = create_app(
        bridge_url=bridge_url, brokers_dir=BROKERS, version="abc1234", self_url=url, now=lambda: NOW
    )
    config = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_config=None, access_log=False, lifespan="on"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    end = time.monotonic() + 10
    while not server.started:
        if not thread.is_alive() or time.monotonic() > end:
            raise RuntimeError("uvicorn did not start")
        time.sleep(0.01)
    try:
        yield url
    finally:
        server.should_exit = True
        thread.join(15)


@pytest.fixture
def api_url() -> Iterator[str]:
    yield from serve("http://127.0.0.1:9")  # nobody listens: no tool reaches the bridge


def price_log_lines(capfd: pytest.CaptureFixture[str], path: str) -> list[dict]:
    """Request-log lines for `path` written so far, after the server has had time to write."""
    time.sleep(0.3)
    found = []
    for line in capfd.readouterr().out.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("path") == path:
            found.append(entry)
    return found


@pytest.mark.slow
def test_7_3_a_tool_call_is_one_logged_rest_request(
    api_url: str, capfd: pytest.CaptureFixture[str]
) -> None:
    async def main() -> Any:
        async with Client(f"{api_url}/mcp") as client:
            return await client.call_tool("list_strategies", {})

    capfd.readouterr()
    assert not anyio.run(main).is_error
    lines = price_log_lines(capfd, "/api/v1/strategies")
    assert [(e["method"], e["status"]) for e in lines] == [("GET", 200)]


def test_ac30_tools_never_call_the_bridge_client() -> None:
    source = (
        Path(__file__).resolve().parent.parent / "src/backtester/entrypoints/mcp_server.py"
    ).read_text()
    assert "adapters" not in source
    assert "BridgeClient" not in source


@pytest.mark.slow
def test_mcp_url_is_exactly_slash_mcp(api_url: str) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    headers = {"Accept": "application/json, text/event-stream"}
    with httpx.Client(base_url=api_url, trust_env=False, follow_redirects=False) as client:
        r = client.post("/mcp", json=body, headers=headers)
    assert r.status_code not in (301, 302, 307, 308)
