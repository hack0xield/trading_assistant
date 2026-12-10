"""The MCP endpoint at `/mcp`: `get_price` and `account_info` (B0-deploy-skeleton plan 2.3).

The SDK's Streamable HTTP client talks to the real app under uvicorn (`running_api`), whose tools
call its own REST API, which calls the real bridge around a `FakeMt5` (these tests are `slow`).
What the tools declare and refuse is also checked in process, on the `MCPServer` itself, with no
socket.
"""

import json
import socket
import threading
import time
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anyio
import httpx
import pytest
import uvicorn
from conftest import RunningBridge
from mcp import Client

from backtester.entrypoints.mcp_server import build_mcp

BROKERS = Path(__file__).resolve().parent.parent / "brokers"
NOW = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)  # a Monday, EET (UTC+2) on the server


def server_seconds(year: int, month: int, day: int, hour: int, minute: int = 0) -> int:
    """A server wall time as the package gives it: seconds counted as if UTC."""
    return int(datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp())


def rate(t: int, close: float) -> dict:
    return {
        "time": t,
        "open": 1.1,
        "high": 1.2,
        "low": 1.0,
        "close": close,
        "tick_volume": 7,
        "spread": 3,
        "real_volume": 0,
    }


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
def api_url(bridge: RunningBridge) -> Iterator[str]:
    yield from serve(bridge.url)


@pytest.fixture
def api_url_no_bridge() -> Iterator[str]:
    yield from serve(f"http://127.0.0.1:{free_port()}")  # nobody listens there


def with_client(url: str | Any, work: Callable[[Client], Awaitable[Any]]) -> Any:
    async def main() -> Any:
        async with Client(url if not isinstance(url, str) else f"{url}/mcp") as client:
            return await work(client)

    return anyio.run(main)


def call(url: str, name: str, arguments: dict | None = None) -> Any:
    return with_client(url, lambda c: c.call_tool(name, arguments or {}))


def text(result: Any) -> str:
    [block] = result.content
    return block.text


def test_ac25_lists_exactly_the_two_tools() -> None:
    result = with_client(build_mcp("http://127.0.0.1:9"), lambda c: c.list_tools())
    tools = {t.name: t for t in result.tools}
    assert sorted(tools) == ["account_info", "get_price"]
    for tool in tools.values():
        assert tool.description and "\n" not in tool.description.strip()
        assert tool.input_schema["type"] == "object"
        assert tool.input_schema.get("additionalProperties") is False
    assert tools["get_price"].input_schema["required"] == ["symbol"]
    assert set(tools["get_price"].input_schema["properties"]) == {"symbol"}
    assert tools["account_info"].input_schema.get("properties", {}) == {}


def test_ac25_extra_arguments_are_refused_before_any_request() -> None:
    # Its REST URL has nobody behind it: a tool that ran would say "backtester API unavailable".
    mcp = build_mcp("http://127.0.0.1:9")
    for name, arguments in [
        ("get_price", {"symbol": "EURUSD", "timeframe": "H1"}),
        ("account_info", {"login": 1}),
    ]:
        result = with_client(mcp, lambda c, n=name, a=arguments: c.call_tool(n, a))
        assert result.is_error
        assert "unavailable" not in text(result)


@pytest.mark.slow
def test_ac25_extra_arguments_are_refused(bridge: RunningBridge, api_url: str) -> None:
    result = call(api_url, "get_price", {"symbol": "EURUSD", "timeframe": "H1"})
    assert result.is_error
    result = call(api_url, "account_info", {"login": 1})
    assert result.is_error
    assert not [c for c in bridge.fake.calls if c.name in ("copy_rates_range", "account_info")]


@pytest.mark.slow
def test_ac26_get_price_returns_the_newest_m1_bar(bridge: RunningBridge, api_url: str) -> None:
    bridge.fake.rates["EURUSD"] = [
        rate(server_seconds(2026, 12, 4, 23, 58), close=1.16001),
        rate(server_seconds(2026, 12, 4, 23, 59), close=1.16543),  # 21:59 UTC
    ]
    result = call(api_url, "get_price", {"symbol": "EURUSD"})
    assert not result.is_error, text(result)
    expected = {"symbol": "EURUSD", "close": 1.16543, "time": "2026-12-04T21:59:00Z"}
    assert json.loads(text(result)) == expected
    assert result.structured_content == expected


@pytest.mark.slow
def test_ac27_unknown_symbol_is_a_tool_error_with_no_bridge_call(
    bridge: RunningBridge, api_url: str
) -> None:
    before = len(bridge.fake.calls)
    result = call(api_url, "get_price", {"symbol": "XXXUSD"})
    assert result.is_error
    assert text(result) == "unknown symbol: XXXUSD"
    assert len(bridge.fake.calls) == before


@pytest.mark.slow
def test_ac28_account_info_fields_and_mode_names(api_url: str) -> None:
    result = call(api_url, "account_info")
    assert not result.is_error, text(result)
    assert json.loads(text(result)) == {
        "login": 5012345,
        "server": "MetaQuotes-Demo",
        "trade_mode": "demo",
        "margin_mode": "hedging",
        "leverage": 100,
        "currency": "USD",
    }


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
@pytest.mark.parametrize(
    ("tool", "arguments", "path"),
    [
        ("get_price", {"symbol": "EURUSD"}, "/api/v1/mt5/price"),
        ("account_info", {}, "/api/v1/mt5/account"),
    ],
)
def test_ac30_each_tool_call_is_one_rest_request(
    bridge: RunningBridge,
    api_url: str,
    capfd: pytest.CaptureFixture[str],
    tool: str,
    arguments: dict,
    path: str,
) -> None:
    bridge.fake.rates["EURUSD"] = [rate(server_seconds(2026, 12, 4, 23, 59), close=1.2)]
    capfd.readouterr()
    call(api_url, tool, arguments)
    lines = price_log_lines(capfd, path)
    assert [(e["method"], e["status"]) for e in lines] == [("GET", 200)]


def test_ac30_tools_never_call_the_bridge_client() -> None:
    source = (
        Path(__file__).resolve().parent.parent / "src/backtester/entrypoints/mcp_server.py"
    ).read_text()
    assert "adapters" not in source
    assert "BridgeClient" not in source


@pytest.mark.slow
@pytest.mark.parametrize(
    ("tool", "arguments"), [("get_price", {"symbol": "EURUSD"}), ("account_info", {})]
)
def test_ac31_bridge_unavailable_is_a_tool_error(
    api_url_no_bridge: str, tool: str, arguments: dict
) -> None:
    result = call(api_url_no_bridge, tool, arguments)
    assert result.is_error
    assert text(result) == "MT5 bridge unavailable"


@pytest.mark.slow
def test_mcp_url_is_exactly_slash_mcp(api_url: str) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    headers = {"Accept": "application/json, text/event-stream"}
    with httpx.Client(base_url=api_url, trust_env=False, follow_redirects=False) as client:
        r = client.post("/mcp", json=body, headers=headers)
    assert r.status_code not in (301, 302, 307, 308)
