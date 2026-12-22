"""The v1 contract (B4-api AC-31–AC-35, D-6): `contract/v1.json` is the agent-facing subset of the
API's schema; a break fails naming path and field, additions only ask for the file to be
rewritten, and operations outside the subset never matter."""

import copy
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from backtester.entrypoints import contract
from backtester.entrypoints.contract import (
    FILE,
    OPERATIONS,
    STALE,
    breaks,
    main,
    problem,
    subset,
    text,
)

OPENAPI = Path(__file__).resolve().parent.parent / "web" / "openapi.json"


@pytest.fixture(scope="module")
def schema() -> dict:
    """The API's schema as `web/openapi.json` holds it: `test_openapi_schema.py` keeps the file
    equal to `contract.app_schema()`, which FastAPI takes about 0.2 s to build."""
    return json.loads(OPENAPI.read_text(encoding="utf-8"))


def test_contract_file_matches_the_api(schema: dict) -> None:
    stored = json.loads(FILE.read_text(encoding="utf-8"))
    message = problem(stored, subset(schema))
    if message is not None:
        pytest.fail(message)
    assert FILE.read_text(encoding="utf-8") == text(stored)  # written by the command only


def test_file_holds_exactly_the_agent_operations_and_the_event() -> None:
    raw = FILE.read_text(encoding="utf-8")
    stored = json.loads(raw)
    ops = {(m, p) for p, methods in stored["paths"].items() for m in methods}
    assert ops == set(OPERATIONS)
    assert len(OPERATIONS) == 16  # AC-31: 11 GET, 2 POST; B4-mcp AC-19: 2 more GET; B5 AC-23: 1
    assert set(stored["webhooks"]) == {  # B3-live-runner AC-48, B3-live-events AC-24
        "job.finished", "live_run.status", "trade_signal", "strategy_signal", "live_run.problem",
    }  # fmt: skip
    body = stored["webhooks"]["job.finished"]["post"]["requestBody"]["content"]
    event = body["application/json"]["schema"]
    assert set(event["required"]) >= {"event_id", "type", "time_utc", "data"}
    assert event["properties"]["data"]["properties"]["status"]["enum"] == [
        "done",
        "failed",
        "cancelled",
    ]
    assert "$ref" not in raw


def test_ac_48_the_live_run_status_event_is_in_the_contract(schema: dict) -> None:
    stored = json.loads(FILE.read_text(encoding="utf-8"))
    body = stored["webhooks"]["live_run.status"]["post"]["requestBody"]["content"]
    event = body["application/json"]["schema"]
    assert set(event["required"]) >= {"event_id", "type", "time_utc", "job_id", "data"}
    assert event["properties"]["type"]["const"] == "live_run.status"
    data = event["properties"]["data"]
    assert data["properties"]["status"]["enum"] == ["started", "restarted", "stopped", "failed"]
    assert data["properties"]["mode"]["enum"] == ["live", "signal"]
    assert set(data["required"]) == {"status", "mode", "strategy", "link", "error"}
    assert set(data["properties"]["strategy"]["required"]) == {"type", "name"}
    types = subset(schema)["paths"]["/api/v1/events"]["get"]
    assert "live_run.status" in json.dumps(types)


def test_ac20_no_config_delete_in_the_contract_or_among_the_mcp_tools(schema: dict) -> None:
    path = "/api/v1/strategies/{type}/{name}"
    stored = json.loads(FILE.read_text(encoding="utf-8"))
    assert "delete" not in stored["paths"].get(path, {})
    assert "delete" in schema["paths"][path]  # the route exists, outside the file
    assert not any("delete" in t["name"] for t in contract.mcp_tools()["tools"])
    mcp_stored = json.loads(contract.MCP_FILE.read_text(encoding="utf-8"))
    assert not any("delete" in t["name"] for t in mcp_stored["tools"])


def test_the_subset_describes_modes_statuses_since_and_event_types(schema: dict) -> None:
    paths = subset(schema)["paths"]

    def body(method: str, path: str) -> dict:
        return paths[path][method]["responses"]["200"]["content"]["application/json"]["schema"]

    row = body("get", "/api/v1/runs")["properties"]["runs"]["items"]["properties"]
    summary = body("get", "/api/v1/runs/{run_id}/summary")["properties"]
    for fields in (row, summary):
        assert fields["mode"]["enum"] == ["backtest", "live", "signal"]
        assert fields["status"]["enum"] == ["done", "running", "stopped", "failed"]
        assert fields["mode"]["description"] and fields["status"]["description"]
    params = paths["/api/v1/runs/{run_id}/summary"]["get"]["parameters"]
    since = next(p for p in params if p["name"] == "since")
    assert "UTC" in since["description"] and "YYYY-MM-DDTHH:MM:SSZ" in since["description"]
    event = body("get", "/api/v1/events")["properties"]["events"]["items"]["properties"]["type"]
    assert event["type"] == "string" and "enum" not in event
    assert "ignores unknown" in event["description"]


def test_a_changed_operation_outside_the_contract_is_ignored(schema: dict) -> None:
    changed = copy.deepcopy(schema)
    chart = changed["paths"]["/api/v1/runs/{run_id}/chart"]["get"]
    chart["parameters"] = []
    changed["components"]["schemas"]["ChartOut"] = {"type": "string"}
    outside = ("/api/v1/runs/{run_id}/log", "/api/v1/runs/{run_id}/orders", "/api/v1/data/prices")
    for path in outside:
        del changed["paths"][path]
    del changed["paths"]["/api/v1/runs/{run_id}"]["delete"]
    assert subset(changed) == subset(schema)
    assert problem(subset(schema), subset(changed)) is None


def test_main_writes_checks_and_refuses_a_break(
    schema: dict, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setattr(contract, "app_schema", lambda: schema)
    file = tmp_path / "contract" / "v1.json"
    assert main([], file) == 1
    assert "contract/v1.json is missing" in capsys.readouterr().out
    assert main(["--write"], file) == 0
    assert file.read_text(encoding="utf-8") == text(subset(schema))
    assert main([], file) == 0

    wider = subset(schema)
    del wider["paths"]["/api/v1/events"]["get"]["parameters"][0]  # the API now has one more
    file.write_text(text(wider), encoding="utf-8")
    capsys.readouterr()
    assert main([], file) == 1
    assert capsys.readouterr().out.splitlines()[-1] == STALE

    broken = subset(schema)
    params = broken["paths"]["/api/v1/events"]["get"]["parameters"]
    params.append({"in": "query", "name": "gone", "schema": {"type": "string"}})
    file.write_text(text(broken), encoding="utf-8")
    assert main(["--write"], file) == 1
    assert "GET /api/v1/events query.gone: removed" in capsys.readouterr().err
    assert file.read_text(encoding="utf-8") == text(broken)
    assert main(["--bad"], file) == 2


# Golden cases on a small hand-written schema, one per AC-32 kind.


def _ref(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


def _json(name: str) -> dict:
    return {"content": {"application/json": {"schema": _ref(name)}}}


def _base() -> dict:
    return {
        "openapi": "3.1.0",
        "paths": {
            "/api/v1/runs": {
                "get": {
                    "parameters": [
                        {"in": "query", "name": "limit", "schema": {"type": "integer"}},
                        {
                            "in": "query",
                            "name": "mode",
                            "schema": {
                                "anyOf": [
                                    {"type": "string", "enum": ["backtest", "live"]},
                                    {"type": "null"},
                                ]
                            },
                        },
                    ],
                    "responses": {"200": _json("RunsOut"), "422": _json("Detail")},
                }
            },
            "/api/v1/jobs": {
                "get": {"responses": {"200": _json("Detail")}},
                "post": {
                    "requestBody": {"required": True, **_json("JobIn")},
                    "responses": {"201": _json("Detail")},
                },
            },
        },
        "webhooks": {"job.finished": {"post": {"requestBody": _json("Event"), "responses": {}}}},
        "components": {
            "schemas": {
                "RunsOut": {
                    "type": "object",
                    "properties": {"runs": {"type": "array", "items": _ref("Row")}},
                    "required": ["runs"],
                },
                "Row": {
                    "type": "object",
                    "properties": {
                        "run_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["done", "running"]},
                        "net": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                    },
                    "required": ["run_id", "status", "net"],
                },
                "JobIn": {
                    "type": "object",
                    "properties": {"type": {"type": "string"}, "overrides": {"type": "object"}},
                    "required": ["type"],
                },
                "Event": {
                    "type": "object",
                    "properties": {"event_id": {"type": "integer"}, "type": {"type": "string"}},
                    "required": ["event_id", "type"],
                },
                "Detail": {"type": "object", "properties": {"detail": {"type": "string"}}},
            }
        },
    }


def _row(s: dict) -> dict:
    return s["components"]["schemas"]["Row"]["properties"]


def _params(s: dict) -> list[dict]:
    return s["paths"]["/api/v1/runs"]["get"]["parameters"]


def _rename_param(s: dict) -> None:
    _params(s)[0]["name"] = "max"


def _rename_field(s: dict) -> None:
    _row(s)["result"] = _row(s).pop("net")
    s["components"]["schemas"]["Row"]["required"][2] = "result"


BREAKS: dict[str, tuple[Callable[[dict], object], str]] = {
    "path removed": (
        lambda s: s["paths"].pop("/api/v1/runs"),
        "GET /api/v1/runs: operation removed",
    ),
    "operation removed": (
        lambda s: s["paths"]["/api/v1/jobs"].pop("post"),
        "POST /api/v1/jobs: operation removed",
    ),
    "parameter removed": (lambda s: _params(s).pop(0), "GET /api/v1/runs query.limit: removed"),
    "parameter renamed": (_rename_param, "GET /api/v1/runs query.limit: removed"),
    "response field removed": (
        lambda s: _row(s).pop("net"),
        "GET /api/v1/runs response.200.runs[].net: removed",
    ),
    "response field renamed": (_rename_field, "GET /api/v1/runs response.200.runs[].net: removed"),
    "response removed": (
        lambda s: s["paths"]["/api/v1/runs"]["get"]["responses"].pop("422"),
        "GET /api/v1/runs response.422: removed",
    ),
    "parameter now required": (
        lambda s: _params(s)[0].update(required=True),
        "GET /api/v1/runs query.limit: now required",
    ),
    "new required parameter": (
        lambda s: _params(s).append({"in": "query", "name": "page", "required": True}),
        "GET /api/v1/runs query.page: now required",
    ),
    "request field now required": (
        lambda s: s["components"]["schemas"]["JobIn"]["required"].append("overrides"),
        "POST /api/v1/jobs body.overrides: now required",
    ),
    "field type changed": (
        lambda s: _row(s)["run_id"].update(type="integer"),
        "GET /api/v1/runs response.200.runs[].run_id: type string -> integer",
    ),
    "nullable field type changed": (
        lambda s: _row(s)["net"]["anyOf"][0].update(type="string"),
        "GET /api/v1/runs response.200.runs[].net: type null|number -> null|string",
    ),
    "parameter type changed": (
        lambda s: _params(s)[0]["schema"].update(type="string"),
        "GET /api/v1/runs query.limit: type integer -> string",
    ),
    "response enum value dropped": (
        lambda s: _row(s)["status"].update(enum=["done"]),
        'GET /api/v1/runs response.200.runs[].status: enum value "running" dropped',
    ),
    "parameter enum value dropped": (
        lambda s: _params(s)[1]["schema"]["anyOf"][0].update(enum=["backtest"]),
        'GET /api/v1/runs query.mode: enum value "live" dropped',
    ),
    "event field removed": (
        lambda s: s["components"]["schemas"]["Event"]["properties"].pop("type"),
        "POST job.finished body.type: removed",
    ),
}


@pytest.mark.parametrize("kind", BREAKS)
def test_each_kind_of_break_names_path_and_field(kind: str) -> None:
    change, line = BREAKS[kind]
    new = _base()
    change(new)
    old_subset, new_subset = subset(_base()), subset(new)
    assert breaks(old_subset, new_subset) == [line]
    message = problem(old_subset, new_subset)
    assert message is not None and message.endswith(line)


def test_additions_alone_are_stale_not_a_break() -> None:
    new = _base()
    _params(new).append({"in": "query", "name": "page", "schema": {"type": "integer"}})
    _row(new)["link"] = {"type": "string"}
    _row(new)["status"]["enum"].append("stopped")
    _params(new)[1]["schema"]["anyOf"][0]["enum"].append("signal")
    new["components"]["schemas"]["JobIn"]["properties"]["requester"] = {"type": "string"}
    new["paths"]["/api/v1/runs/compare"] = {"get": {"responses": {"200": _json("Detail")}}}
    new["paths"]["/api/v1/runs/{run_id}/chart"] = {"get": {"responses": {}}}  # not in AC-31
    assert breaks(subset(_base()), subset(new)) == []
    assert problem(subset(_base()), subset(new)) == STALE
    assert STALE == (
        "contract/v1.json is stale: run uv run python -m backtester.entrypoints.contract --write"
    )


def test_a_renamed_model_is_not_a_break() -> None:
    new = _base()
    schemas = new["components"]["schemas"]
    schemas["RunRowOut"] = schemas.pop("Row")
    schemas["RunsOut"]["properties"]["runs"]["items"]["$ref"] = "#/components/schemas/RunRowOut"
    assert breaks(subset(_base()), subset(new)) == []
    assert problem(subset(_base()), subset(new)) is None


def test_a_ref_keeps_its_sibling_keys() -> None:
    new = _base()
    _row(new)["run_id"] = {"$ref": "#/components/schemas/Detail", "description": "here"}
    row = subset(new)["paths"]["/api/v1/runs"]["get"]["responses"]["200"]
    resolved = row["content"]["application/json"]["schema"]["properties"]["runs"]["items"]
    assert resolved["properties"]["run_id"] == {
        "type": "object",
        "properties": {"detail": {"type": "string"}},
        "description": "here",
    }


def test_events_ac_24_the_signal_and_problem_events_are_in_the_contract() -> None:
    stored = json.loads(FILE.read_text(encoding="utf-8"))
    for name in ("trade_signal", "strategy_signal", "live_run.problem"):
        body = stored["webhooks"][name]["post"]["requestBody"]["content"]
        event = body["application/json"]["schema"]
        assert event["properties"]["type"]["const"] == name
        assert set(event["required"]) >= {"event_id", "type", "time_utc", "job_id", "data"}
    data = stored["webhooks"]["trade_signal"]["post"]["requestBody"]["content"]["application/json"][
        "schema"
    ]["properties"]["data"]
    assert {
        "mode",
        "strategy",
        "instrument",
        "timeframes",
        "link",
        "tier",
        "backtest",
        "order",
    } <= set(data["required"])


PRE_HEDGING = Path(__file__).parent / "data" / "pre_hedging" / "contract-v1.json"


def test_ip_ac57_open_positions_are_additions_to_the_v1_contract() -> None:
    # B1-independent-positions AC-57, D-10: `pre_hedging/contract-v1.json` is the file as it
    # was before the spec
    before = json.loads(PRE_HEDGING.read_text(encoding="utf-8"))
    stored = json.loads(FILE.read_text(encoding="utf-8"))

    def body(contract: dict, path: str) -> dict:
        get = contract["paths"][path]["get"]
        return get["responses"]["200"]["content"]["application/json"]["schema"]

    def open_positions(contract: dict) -> list[dict | None]:
        row = body(contract, "/api/v1/runs")["properties"]["runs"]["items"]["properties"]
        since_field = body(contract, "/api/v1/runs/{run_id}/summary")["properties"]["since"]
        [since] = [s for s in since_field["anyOf"] if s.get("type") != "null"]
        return [row.get("open_positions"), since["properties"].get("open_positions")]

    assert open_positions(before) == [None, None]
    for field in open_positions(stored):
        assert field is not None
        [shape] = [s for s in field["anyOf"] if s.get("type") != "null"]
        assert set(shape["properties"]) == {"count", "floating_usd", "as_of"}
        assert {"type": "null"} in field["anyOf"]
    assert breaks(before, stored) == []
    assert problem(before, stored) == STALE  # additions only
