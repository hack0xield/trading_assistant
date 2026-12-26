"""The `backtester` tools the service offers are the ones of its MCP contract
(`A1-backtests-in-chat` AC-7). The service reads a copy of the contract in `config/`; only
tests read `../backtester/contract` (plan 1.3)."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeBacktester

from assistant.app.tools import Tool, backtester_tools

PROJECT = Path(__file__).resolve().parents[1]
COPY = PROJECT / "config" / "backtester-mcp-v1.json"
CONTRACT = PROJECT.parent / "backtester" / "contract" / "mcp-v1.json"
FROZEN = {t["name"]: t for t in json.loads(CONTRACT.read_text(encoding="utf-8"))["tools"]}
OFFERED = backtester_tools(json.loads(COPY.read_text(encoding="utf-8"))["tools"], FakeBacktester())


def differences(name: str, offered: Sequence[Tool], frozen: dict[str, Any]) -> list[str]:
    """How the offered tool `name` differs from the contract's, each line naming the tool."""
    tool = next((t for t in offered if t.name == name), None)
    contract = frozen.get(name)
    if tool is None:
        return [f"{name}: not offered"]
    if contract is None:
        return [f"{name}: not in mcp-v1.json"]
    found = []
    if tool.description != contract["description"]:
        found.append(f"{name}: description differs")
    if tool.input_schema != contract["inputSchema"]:
        found.append(f"{name}: input schema differs")
    return found


@pytest.mark.parametrize("name", sorted(FROZEN.keys() | {t.name for t in OFFERED}))
def test_bc_ac7_the_offered_tool_is_the_contracts(name: str) -> None:
    found = differences(name, OFFERED, FROZEN)
    assert not found, f"{found}: copy backtester/contract/mcp-v1.json to {COPY.name}"


def test_bc_ac7_the_file_is_a_byte_copy() -> None:
    assert COPY.read_bytes() == CONTRACT.read_bytes(), f"copy {CONTRACT} to {COPY}"


@pytest.mark.parametrize(
    ("change", "line"),
    [
        ({"description": "other"}, "get_job: description differs"),
        ({"inputSchema": {"type": "object"}}, "get_job: input schema differs"),
        ({"name": "read_job"}, "get_job: not in mcp-v1.json"),
    ],
)
def test_bc_ac7_a_difference_names_the_tool(change: dict[str, Any], line: str) -> None:
    changed = {**FROZEN["get_job"], **change}
    frozen = {**FROZEN, changed["name"]: changed}
    if changed["name"] != "get_job":
        del frozen["get_job"]
    assert differences("get_job", OFFERED, frozen) == [line]


def test_bc_ac7_a_tool_that_is_not_offered_is_named() -> None:
    offered = [t for t in OFFERED if t.name != "get_job"]
    assert differences("get_job", offered, FROZEN) == ["get_job: not offered"]
