"""MCP at `/mcp` over Streamable HTTP: `get_price` and `account_info` (B0-deploy-skeleton D-5, D-6).

Each tool makes one HTTP request to the REST API at `self_url` and returns its JSON body, so the
assistant and the UI share one path (AC-30, ARCH-4.7). A non-2xx answer becomes a tool error whose
text is the REST `detail`. B4 may replace both tools (D-5).
"""

import json
from typing import Annotated, Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.tools import Tool
from mcp_types import CallToolResult, TextContent, ToolAnnotations
from pydantic import ConfigDict, Field

REST_TIMEOUT = 90.0  # above the bridge client's own read timeouts
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)


def build_mcp(self_url: str) -> MCPServer:
    """The MCP server; `create_app` serves it statelessly at `/mcp`."""

    async def rest(path: str, params: dict[str, str] | None = None) -> CallToolResult:
        try:
            async with httpx.AsyncClient(
                base_url=self_url, timeout=REST_TIMEOUT, trust_env=False
            ) as client:
                r = await client.get(path, params=params)
        except httpx.HTTPError:
            return _error("backtester API unavailable")
        try:
            body = r.json()
        except ValueError:
            body = None
        if r.is_success:
            return CallToolResult(
                content=[TextContent(text=json.dumps(body))], structured_content=body
            )
        detail = body.get("detail") if isinstance(body, dict) else None
        return _error(detail if isinstance(detail, str) else f"HTTP {r.status_code}")

    async def get_price(
        symbol: Annotated[
            str, Field(description="A plain symbol of the broker profile, such as EURUSD.")
        ],
    ) -> CallToolResult:
        return await rest("/api/v1/mt5/price", {"symbol": symbol})

    async def account_info() -> CallToolResult:
        return await rest("/api/v1/mt5/account")

    tools = [
        _strict(
            Tool.from_function(
                get_price,
                description="The close and UTC open time of the newest M1 bar of the last 7 days.",
                annotations=READ_ONLY,
            )
        ),
        _strict(
            Tool.from_function(
                account_info,
                description="The demo account's login, server, trade and margin mode, leverage "
                "and currency.",
                annotations=READ_ONLY,
            )
        ),
    ]
    return MCPServer(name="backtester", tools=tools)


def _error(text: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(text=text)], is_error=True)


def _strict(tool: Tool) -> Tool:
    """The tool with an input schema and argument model that refuse extra arguments (9.1)."""
    base: Any = tool.fn_metadata.arg_model
    strict = type(
        base.__name__,
        (base,),
        {
            "model_config": ConfigDict(arbitrary_types_allowed=True, extra="forbid"),
            "__module__": base.__module__,
        },
    )
    tool.fn_metadata.arg_model = strict
    tool.parameters = strict.model_json_schema(by_alias=True)
    return tool
