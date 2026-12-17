"""The MCP read tool `list_live_runs` (B3-live-launcher AC-39, AC-40, AC-42, D-4)."""

from __future__ import annotations

import json

import anyio
import httpx
from mcp import Client
from test_mcp import body_of, inproc, text

from backtester.entrypoints.contract import FILE, MCP_FILE
from backtester.entrypoints.mcp_server import build_mcp

RUN = {"run_id": "01JFZ0000000000000000000A1", "stop_requested": None}


def serve(seen: list[httpx.Request]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"runs": [RUN], "total": 1})

    return httpx.MockTransport(handle)


def test_ac_39_it_asks_for_the_running_runs_with_mode_and_limit_100() -> None:
    seen: list[httpx.Request] = []
    for args in ({}, {"mode": "live"}, {"mode": "signal"}):
        body = body_of(inproc(serve(seen), "list_live_runs", args))
        assert body == {"runs": [RUN], "total": 1}
    assert [(r.method, r.url.path) for r in seen] == [("GET", "/api/v1/runs")] * 3
    assert [dict(r.url.params) for r in seen] == [
        {"running": "true", "limit": "100"},
        {"running": "true", "limit": "100", "mode": "live"},
        {"running": "true", "limit": "100", "mode": "signal"},
    ]  # fmt: skip
    refused = inproc(serve(seen), "list_live_runs", {"mode": "backtest"})
    assert refused.is_error and len(seen) == 3
    extra = inproc(serve(seen), "list_live_runs", {"limit": 5})
    assert extra.is_error and len(seen) == 3
    assert text(refused)


def test_ac_40_ip_ac56_it_is_read_only_not_destructive_and_described() -> None:
    async def main() -> list:
        async with Client(build_mcp("http://api", transport=serve([]))) as client:
            return (await client.list_tools()).tools

    [tool] = [t for t in anyio.run(main) if t.name == "list_live_runs"]
    assert tool.annotations is not None
    assert tool.annotations.read_only_hint is True
    assert tool.annotations.destructive_hint is False
    assert tool.description and "running" in tool.description
    assert "open positions" in tool.description  # B1-independent-positions AC-56
    mode = tool.input_schema["properties"]["mode"]
    assert mode["description"]


def test_ac_42_the_contract_files_hold_the_additions() -> None:
    mcp = {t["name"]: t for t in json.loads(MCP_FILE.read_text(encoding="utf-8"))["tools"]}
    assert "list_live_runs" in mcp
    assert mcp["list_live_runs"]["annotations"]["readOnlyHint"] is True
    v1 = FILE.read_text(encoding="utf-8")
    assert '"stop_requested"' in v1 and '"SinceOut"' in v1
