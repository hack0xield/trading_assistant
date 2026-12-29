"""The `backtester` client against a faked MCP endpoint and REST API
(`A1-backtests-in-chat` AC-3, AC-5)."""

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import httpx
import httpx2
import pytest

from assistant.adapters.backtester import BacktesterClient
from assistant.app.ports import BacktesterError, ToolAnswer

URL = "http://backtester.invalid:8000"


class McpEndpoint:
    """`/mcp` as `backtester` serves it: stateless, JSON answers."""

    def __init__(self, result: dict[str, Any] | None = None) -> None:
        self.result = result or {
            "content": [{"type": "text", "text": '{"job_id": "J1"}'}],
            "structuredContent": {"job_id": "J1"},
        }
        self.requests: list[httpx2.Request] = []
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        message = json.loads(request.content)
        if "id" not in message:
            return httpx2.Response(202)
        if message["method"] == "initialize":
            result = {
                "protocolVersion": message["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "backtester", "version": "1"},
            }
        else:
            self.calls.append(message)
            result = self.result
        return httpx2.Response(200, json={"jsonrpc": "2.0", "id": message["id"], "result": result})


def client(handler: Any) -> BacktesterClient:
    return BacktesterClient(URL, mcp_transport=httpx2.MockTransport(handler))


def call(backtester: BacktesterClient, timeout_s: float = 5) -> ToolAnswer:
    return asyncio.run(
        backtester.call_tool("run_backtest", {"strategy": "s/n"}, "trader-a", timeout_s)
    )


def test_bc_ac3_a_tool_call_carries_the_trader_as_requester() -> None:
    endpoint = McpEndpoint()
    assert call(client(endpoint)) == ToolAnswer(False, {"job_id": "J1"})
    assert {str(r.url) for r in endpoint.requests} == {f"{URL}/mcp"}
    assert {r.headers["x-requester"] for r in endpoint.requests} == {"trader-a"}
    [sent] = endpoint.calls
    assert sent["method"] == "tools/call"
    assert sent["params"]["name"] == "run_backtest"
    assert sent["params"]["arguments"] == {"strategy": "s/n"}


def test_a_tool_error_is_answered_with_its_text() -> None:
    error = {"content": [{"type": "text", "text": "queue full (20 jobs)"}], "isError": True}
    assert call(client(McpEndpoint(error))) == ToolAnswer(True, "queue full (20 jobs)")


def test_bc_ac5_an_unreachable_backtester_is_an_error() -> None:
    async def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    with pytest.raises(BacktesterError) as error:
        call(client(refuse))
    assert (error.value.reason, error.value.status) == ("unreachable", None)


def test_bc_ac5_an_http_error_keeps_its_status() -> None:
    async def broken(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(503)

    with pytest.raises(BacktesterError) as error:
        call(client(broken))
    assert error.value.status == 503


def test_bc_ac5_no_answer_within_the_timeout_is_an_error() -> None:
    async def silent(request: httpx2.Request) -> httpx2.Response:
        await asyncio.Event().wait()
        raise AssertionError("never")

    with pytest.raises(BacktesterError) as error:
        call(client(silent), timeout_s=0.05)
    assert error.value.reason == "timed out"


def rest(handler: Any) -> BacktesterClient:
    return BacktesterClient(URL, rest_transport=httpx.MockTransport(handler))


def test_the_rest_reads_ask_the_v1_paths() -> None:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.raw_path.decode())
        return httpx.Response(200, json={"ok": True})

    async def read() -> None:
        backtester = rest(answer)
        assert await backtester.job("J/1") == {"ok": True}
        await backtester.run_summary("R1")
        await backtester.run_summary("R1", datetime(2026, 3, 9, 8, 0, 5, 600, tzinfo=UTC))
        await backtester.list_runs({"running": "true", "limit": "200"})
        await backtester.events(7, 200)

    asyncio.run(read())
    assert asked == [
        "/api/v1/jobs/J%2F1",
        "/api/v1/runs/R1/summary",
        "/api/v1/runs/R1/summary?since=2026-03-09T08%3A00%3A05Z",
        "/api/v1/runs?running=true&limit=200",
        "/api/v1/events?after=7&limit=200",
    ]


@pytest.mark.parametrize("job_id", ["", ".", ".."])
def test_an_id_that_would_change_the_path_is_not_sent(job_id: str) -> None:
    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    with pytest.raises(BacktesterError) as error:
        asyncio.run(rest(never).job(job_id))
    assert error.value.status == 404


def test_bc_ac5_a_failed_rest_read_names_why() -> None:
    def missing(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "no such job"})

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    for handler, expected in [(missing, ("HTTP 404", 404)), (refuse, ("unreachable", None))]:
        with pytest.raises(BacktesterError) as error:
            asyncio.run(rest(handler).job("J1"))
        assert (error.value.reason, error.value.status) == expected
