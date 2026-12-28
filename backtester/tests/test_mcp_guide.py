"""What an AI with only the MCP connection is told: the server instructions, and a description on
every config field of every strategy type."""

import re
from pathlib import Path
from typing import Any

import pytest
from mcp_harness import McpApp, mcp_app

from backtester.domain.jobs.jobs import MAX_QUEUED
from backtester.domain.strategy.config import config_schema
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.entrypoints.mcp_server import INSTRUCTIONS, build_mcp

PROJECT = Path(__file__).resolve().parent.parent


def test_a_client_gets_the_instructions_when_it_connects(tmp_path: Path) -> None:
    with mcp_app(runs_dir=tmp_path / "runs", db_path=tmp_path / "db.sqlite3") as app:
        assert isinstance(app, McpApp)
        got = app.portal.call(app._with_client, None, _instructions)
    assert got == INSTRUCTIONS


async def _instructions(client: Any) -> str | None:
    return client.instructions


def test_the_instructions_name_only_tools_that_exist() -> None:
    names = {t.name for t in build_mcp("http://backtester.invalid")._tool_manager.list_tools()}
    verbs = r"\b(?:list|get|find|run|compare|cancel)_[a-z_]+\b"
    named = set(re.findall(verbs, INSTRUCTIONS)) - {"run_id"}
    assert named and named <= names


def test_the_limits_are_the_servers() -> None:
    example = (PROJECT / "deploy" / "targets" / "server.env.example").read_text(encoding="utf-8")
    env = dict(re.findall(r"^([A-Z_]+)=(.*)$", example, re.M))
    assert f"{env['JOB_WORKERS']} jobs run at once and {MAX_QUEUED} may wait" in INSTRUCTIONS
    assert f"timeout after {env['JOB_TIMEOUT_S']} s of computing" in INSTRUCTIONS


def _undescribed(node: Any, path: str) -> list[str]:
    """The paths of the `properties` entries under `node` with no description."""
    if isinstance(node, list):
        return [p for i, v in enumerate(node) for p in _undescribed(v, f"{path}[{i}]")]
    if not isinstance(node, dict):
        return []
    props = node.get("properties", {})
    missing = [f"{path}.{k}" for k, v in props.items() if not v.get("description")]
    return missing + [p for k, v in node.items() for p in _undescribed(v, f"{path}.{k}")]


@pytest.mark.parametrize("type_id", sorted(STRATEGY_TYPES))
def test_every_config_field_is_described(type_id: str) -> None:
    assert _undescribed(config_schema(STRATEGY_TYPES[type_id]), type_id) == []
