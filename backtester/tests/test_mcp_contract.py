"""The frozen MCP tool set (B4-mcp AC-1, AC-20–AC-22, D-4): `contract/mcp-v1.json` holds name,
description, input schema and annotations of each tool `/mcp` lists. A break fails naming tool and
argument; additions and description text only ask for the file to be rewritten."""

import copy
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from backtester.entrypoints import contract
from backtester.entrypoints.contract import (
    MCP_FILE,
    MCP_STALE,
    mcp_breaks,
    mcp_problem,
    mcp_tools,
    text,
)


@pytest.fixture(scope="module")
def listed() -> dict:
    return mcp_tools()  # built once


def test_ac1_the_listed_tools_are_the_frozen_ones(listed: dict) -> None:
    stored = json.loads(MCP_FILE.read_text(encoding="utf-8"))
    assert [t["name"] for t in stored["tools"]] == sorted(t["name"] for t in listed["tools"])
    assert len(stored["tools"]) == 16


def test_ac20_the_file_holds_name_description_schema_and_annotations_sorted(listed: dict) -> None:
    raw = MCP_FILE.read_text(encoding="utf-8")
    stored = json.loads(raw)
    assert raw == text(stored)  # written by the command only
    names = [t["name"] for t in stored["tools"]]
    assert names == sorted(names)
    assert set(stored) == {"tools"}
    for tool in stored["tools"]:
        assert set(tool) == {"name", "description", "inputSchema", "annotations"}
    assert stored == listed


def test_ac21_the_stored_file_matches_the_listed_tools(listed: dict) -> None:
    stored = json.loads(MCP_FILE.read_text(encoding="utf-8"))
    message = mcp_problem(stored, listed)
    if message is not None:
        pytest.fail(message)


def _tool(name: str = "find_runs") -> dict:
    return {
        "name": name,
        "inputSchema": {
            "type": "object",
            "title": f"{name}Arguments",
            "additionalProperties": False,
            "required": ["run_id"],
            "properties": {
                "run_id": {"type": "string", "description": "the run", "title": "Run Id"},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "default": 20,
                    "description": "rows",
                },
                "mode": {
                    "anyOf": [{"type": "string", "enum": ["backtest", "live"]}, {"type": "null"}],
                    "default": None,
                },
                "names": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 10,
                },
                "text": {"type": "string", "pattern": "^a", "maxLength": 20},
            },
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    }


def _base() -> dict:
    return {"tools": [_tool(), _tool("get_job")]}


def _props(s: dict, tool: int = 0) -> dict:
    return s["tools"][tool]["inputSchema"]["properties"]


def _schema(s: dict) -> dict:
    return s["tools"][0]["inputSchema"]


def _rename(s: dict) -> None:
    _props(s)["max"] = _props(s).pop("limit")


BREAKS: dict[str, tuple[Callable[[dict], object], str]] = {
    "tool removed": (lambda s: s["tools"].pop(0), "find_runs: tool removed"),
    "tool renamed": (lambda s: s["tools"][0].update(name="find"), "find_runs: tool removed"),
    "argument removed": (lambda s: _props(s).pop("limit"), "find_runs limit: removed"),
    "argument renamed": (_rename, "find_runs limit: removed"),
    "argument now required": (
        lambda s: _schema(s)["required"].append("limit"),
        "find_runs limit: now required",
    ),
    "new required argument": (
        lambda s: (
            _props(s).update(page={"type": "integer"}),
            _schema(s)["required"].append("page"),
        ),
        "find_runs page: now required",
    ),
    "type changed": (
        lambda s: _props(s)["limit"].update(type="string"),
        "find_runs limit: type integer -> string",
    ),
    "nullable type changed": (
        lambda s: _props(s)["mode"]["anyOf"][1].update(type="integer"),
        "find_runs mode: type null|string -> integer|string",
    ),
    "array item type changed": (
        lambda s: _props(s)["names"]["items"].update(type="integer"),
        "find_runs names[]: type string -> integer",
    ),
    "enum value dropped": (
        lambda s: _props(s)["mode"]["anyOf"][0].update(enum=["backtest"]),
        'find_runs mode: enum value "live" dropped',
    ),
    "minimum raised": (
        lambda s: _props(s)["limit"].update(minimum=5),
        "find_runs limit: minimum narrowed 1 -> 5",
    ),
    "maximum lowered": (
        lambda s: _props(s)["limit"].update(maximum=50),
        "find_runs limit: maximum narrowed 100 -> 50",
    ),
    "limit added": (
        lambda s: _props(s)["run_id"].update(maxLength=5),
        "find_runs run_id: maxLength narrowed None -> 5",
    ),
    "item limit lowered": (
        lambda s: _props(s)["names"].update(maxItems=3),
        "find_runs names: maxItems narrowed 10 -> 3",
    ),
    "default changed": (
        lambda s: _props(s)["limit"].update(default=50),
        "find_runs limit: default changed",
    ),
    "pattern changed": (
        lambda s: _props(s)["text"].update(pattern="^b"),
        "find_runs text: pattern changed",
    ),
    "additionalProperties changed": (
        lambda s: _schema(s).update(additionalProperties=True),
        "find_runs additionalProperties: changed",
    ),
    "annotations changed": (
        lambda s: s["tools"][0]["annotations"].update(readOnlyHint=False),
        "find_runs annotations: changed",
    ),
}


@pytest.mark.parametrize("kind", BREAKS)
def test_ac21_each_kind_of_break_names_tool_and_argument(kind: str) -> None:
    change, line = BREAKS[kind]
    new = _base()
    change(new)
    old = _base()
    found = mcp_breaks(old, new)
    assert found == [line]
    message = mcp_problem(old, new)
    assert message is not None and message.endswith(found[0])
    assert message != MCP_STALE


def test_ac21_a_description_or_title_is_not_a_break() -> None:
    new = _base()
    _props(new)["limit"]["description"] = "other words"
    _props(new)["run_id"]["title"] = "Other"
    assert mcp_breaks(_base(), new) == []


def _add_tool(s: dict) -> None:
    s["tools"].append(_tool("zzz"))


def _add_optional(s: dict) -> None:
    _props(s)["page"] = {"type": "integer"}


def _add_enum(s: dict) -> None:
    _props(s)["mode"]["anyOf"][0]["enum"].append("signal")


def _widen_minimum(s: dict) -> None:
    _props(s)["limit"]["minimum"] = 0


def _widen_maximum(s: dict) -> None:
    _props(s)["limit"]["maximum"] = 500


def _drop_limit(s: dict) -> None:
    del _props(s)["text"]["maxLength"]


def _describe(s: dict) -> None:
    _props(s)["limit"]["description"] = "new words"


STALE: dict[str, Callable[[dict], object]] = {
    "tool added": _add_tool,
    "optional argument added": _add_optional,
    "enum value added": _add_enum,
    "minimum widened": _widen_minimum,
    "maximum widened": _widen_maximum,
    "limit dropped": _drop_limit,
    "description changed": _describe,
}


@pytest.mark.parametrize("kind", STALE)
def test_ac22_additions_and_descriptions_are_stale_not_a_break(kind: str) -> None:
    new = _base()
    STALE[kind](new)
    assert mcp_breaks(_base(), new) == []
    assert mcp_problem(_base(), new) == MCP_STALE
    assert MCP_STALE.startswith("contract/mcp-v1.json is stale: run uv run python -m ")
    assert MCP_STALE.endswith("backtester.entrypoints.contract --write")


def test_ac22_the_command_reports_stale_and_refuses_a_break_writing_neither(
    listed: dict,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    schema = {"openapi": "3.1.0", "paths": {}}  # v1.json is not under test; a built app is 0.4 s
    monkeypatch.setattr(contract, "app_schema", lambda: schema)
    file, mcp_file = tmp_path / "v1.json", tmp_path / "mcp-v1.json"
    assert contract.main(["--write"], file) == 0
    assert mcp_file.read_text(encoding="utf-8") == text(listed)
    assert contract.main([], file) == 0

    older = copy.deepcopy(listed)
    older["tools"].pop()  # the listed set has one tool more
    mcp_file.write_text(text(older), encoding="utf-8")
    capsys.readouterr()
    assert contract.main([], file) == 1
    assert capsys.readouterr().out.splitlines()[-1] == MCP_STALE

    broken = copy.deepcopy(listed)
    broken["tools"][0]["inputSchema"].setdefault("properties", {})["gone"] = {"type": "string"}
    mcp_file.write_text(text(broken), encoding="utf-8")
    v1_before = file.read_text(encoding="utf-8")
    file.write_text(v1_before + "\n", encoding="utf-8")
    assert contract.main(["--write"], file) == 1
    err = capsys.readouterr().err
    assert f"{broken['tools'][0]['name']} gone: removed" in err
    assert mcp_file.read_text(encoding="utf-8") == text(broken)
    assert file.read_text(encoding="utf-8") == v1_before + "\n"
