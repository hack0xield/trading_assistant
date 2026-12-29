"""The `backtester` client: its tools over MCP, its reads over REST. Its code is never imported
(ARCH-1.6)."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any
from urllib.parse import quote

import httpx
import httpx2
import mcp_types as types
from mcp import ClientSession, MCPError
from mcp.client.streamable_http import streamable_http_client

from assistant.app.ports import BacktesterError, ToolAnswer
from assistant.domain.calendar import utc_time

PROBE_PATH = "/api/v1/strategy-types"  # a read that needs no MT5; never `/api/v1/health`
PROBE_TIMEOUT = 2.0  # seconds for the whole request (A0-skeleton AC-7)
REST_TIMEOUT = 30.0  # seconds for one REST read


async def reachable(base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> bool:
    """True on a 2xx answer within `PROBE_TIMEOUT`; only the status code is read."""
    try:
        async with asyncio.timeout(PROBE_TIMEOUT):
            async with httpx.AsyncClient(transport=transport, trust_env=False) as client:
                async with client.stream("GET", base_url.rstrip("/") + PROBE_PATH) as response:
                    return response.is_success
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, OSError):
        return False


class BacktesterClient:
    """The `Backtester` port over `<base_url>/mcp`, one session per tool call, and
    `<base_url>/api/v1`. The transports exist for tests."""

    def __init__(
        self,
        base_url: str,
        *,
        mcp_transport: httpx2.AsyncBaseTransport | None = None,
        rest_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.mcp_transport = mcp_transport
        self.rest_transport = rest_transport

    async def call_tool(
        self, name: str, args: dict[str, Any], requester: str, timeout_s: float
    ) -> ToolAnswer:
        statuses: list[int] = []  # the client reports an HTTP error without its status

        async def keep_status(response: httpx2.Response) -> None:
            if response.is_error:
                statuses.append(response.status_code)

        try:
            async with asyncio.timeout(timeout_s):
                result = await self._call(name, args, requester, timeout_s, keep_status)
        except TimeoutError as e:
            raise BacktesterError("timed out") from e
        except Exception as e:  # the transport's task group wraps errors in groups
            if statuses:
                raise BacktesterError(f"HTTP {statuses[0]}", statuses[0]) from e
            if isinstance(e, MCPError) and e.code == types.REQUEST_TIMEOUT:
                raise BacktesterError("timed out") from e
            raise BacktesterError("unreachable") from e
        text = "\n".join(c.text for c in result.content if isinstance(c, types.TextContent))
        if result.is_error:
            return ToolAnswer(True, text)
        structured = result.structured_content
        return ToolAnswer(False, text if structured is None else structured)

    async def _call(
        self, name: str, args: dict[str, Any], requester: str, timeout_s: float, on_response: Any
    ) -> types.CallToolResult:
        async with httpx2.AsyncClient(
            transport=self.mcp_transport,
            headers={"X-Requester": requester},
            timeout=timeout_s,
            trust_env=False,
            event_hooks={"response": [on_response]},
        ) as client:
            async with streamable_http_client(
                f"{self.base_url}/mcp", http_client=client
            ) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    # not `session.call_tool`: it lists the tools again to check the result
                    request = types.CallToolRequest(
                        params=types.CallToolRequestParams(name=name, arguments=args)
                    )
                    return await session.send_request(request, types.CallToolResult)

    async def job(self, job_id: str) -> dict[str, Any]:
        return await self._get(f"/api/v1/jobs/{_segment(job_id)}")

    async def list_runs(self, params: dict[str, str]) -> dict[str, Any]:
        return await self._get("/api/v1/runs", params)

    async def run_summary(self, run_id: str, since: datetime | None = None) -> dict[str, Any]:
        params = None if since is None else {"since": utc_time(since)}
        return await self._get(f"/api/v1/runs/{_segment(run_id)}/summary", params)

    async def events(self, after: int, limit: int) -> dict[str, Any]:
        return await self._get("/api/v1/events", {"after": after, "limit": limit})

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            async with asyncio.timeout(REST_TIMEOUT):
                async with httpx.AsyncClient(
                    transport=self.rest_transport, timeout=REST_TIMEOUT, trust_env=False
                ) as client:
                    response = await client.get(self.base_url + path, params=params)
            if not response.is_success:
                raise BacktesterError(f"HTTP {response.status_code}", response.status_code)
            return response.json()
        except (TimeoutError, httpx.TimeoutException) as e:
            raise BacktesterError("timed out") from e
        except (httpx.HTTPError, httpx.InvalidURL, OSError) as e:
            raise BacktesterError("unreachable") from e
        except ValueError as e:
            raise BacktesterError("answer is not JSON") from e


def _segment(value: str) -> str:
    """`value` as one URL path segment: an ID may be the model's, and `.` or `..` would reach
    another path."""
    if value in ("", ".", ".."):
        raise BacktesterError("HTTP 404", 404)
    return quote(value, safe="")
