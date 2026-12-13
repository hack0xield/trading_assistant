"""The real app and its MCP endpoint in one process, no socket (B4-mcp plan 2.1).

`McpApp` serves `create_app(...)` over `httpx2.ASGITransport` for the MCP client; the tools' own
REST requests go to the same app over `httpx.ASGITransport`. A blocking portal holds the app's
lifespan (the MCP session manager runs once per app), so tests stay plain functions.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest import mock

import anyio.from_thread
import httpx
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_types import CallToolResult, ListToolsResult

from backtester.entrypoints import api
from backtester.entrypoints.api import create_app
from backtester.entrypoints.mcp_server import build_mcp

ORIGIN = "http://127.0.0.1:8000"


class _Lazy(httpx.AsyncBaseTransport):
    """The tools' REST transport, pointed at the app once `create_app` has returned it."""

    def __init__(self) -> None:
        self.target: httpx.AsyncBaseTransport | None = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        assert self.target is not None
        return await self.target.handle_async_request(request)


class McpApp:
    def __init__(self, app: Any, portal: Any) -> None:
        self.app = app
        self.portal = portal

    def call(
        self,
        tool: str,
        arguments: dict | None = None,
        headers: dict[str, str] | None = None,
    ) -> CallToolResult:
        """One tool call in its own MCP client session, sending `headers` on every request."""
        return self.portal.call(self._with_client, headers, lambda c: c.call_tool(tool, arguments))

    def get(self, path: str, params: dict | None = None) -> httpx.Response:
        """A REST GET straight to the app, for what a tool must answer."""
        return self.rest("GET", path, params=params)

    def rest(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        json: dict | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        async def one() -> httpx.Response:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app), base_url=ORIGIN
            ) as client:
                return await client.request(method, path, params=params, json=json, headers=headers)

        return self.portal.call(one)

    def list_tools(self, headers: dict[str, str] | None = None) -> ListToolsResult:
        return self.portal.call(self._with_client, headers, lambda c: c.list_tools())

    async def _with_client(self, headers: dict[str, str] | None, work: Any) -> Any:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app), headers=headers, base_url=ORIGIN
        ) as http:
            transport = streamable_http_client(f"{ORIGIN}/mcp", http_client=http)
            async with Client(transport) as client:
                return await work(client)


@contextmanager
def mcp_app(*, poll_s: float = 1.0, **app_kwargs: Any) -> Iterator[McpApp]:
    """`create_app(**app_kwargs)` with its lifespan running; its tools poll every `poll_s`."""
    lazy = _Lazy()

    def build(self_url: str) -> Any:
        return build_mcp(self_url, transport=lazy, poll_s=poll_s)

    with mock.patch.object(api, "build_mcp", build):
        app = create_app(**app_kwargs)
    lazy.target = httpx.ASGITransport(app=app)
    with anyio.from_thread.start_blocking_portal() as portal:
        with portal.wrap_async_context_manager(app.router.lifespan_context(app)):
            yield McpApp(app, portal)
