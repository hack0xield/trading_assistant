"""The MCP tool `get_run_breakdown` (B5-trade-breakdown AC-13; B4-mcp AC-2, AC-14)."""

from collections.abc import Iterator

import pytest
from api_server import unchanged
from mcp_harness import McpApp, mcp_app
from test_api_runs import BROKERS, METRICS, QUALITY, TRADES, record
from test_mcp import body_of, text

from backtester.adapters.storage.run_files import RunFiles

RUN = "01JFZ0000000000000000003AB"
MISSING = "01JFZ0000000000000000003ZZ"


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[McpApp]:
    root = tmp_path_factory.mktemp("mcp-breakdown")
    RunFiles(root / "runs").write(RUN, record(RUN), METRICS, TRADES, {}, [], QUALITY, [], [])
    kwargs = {
        "runs_dir": root / "runs", "db_path": root / "db" / "index.sqlite3",
        "datasets_dir": root / "datasets", "cache_dir": root / "cache", "brokers_dir": BROKERS,
    }  # fmt: skip
    with unchanged(root), mcp_app(**kwargs) as app:
        yield app


def test_ac13_listed_read_only_with_one_run_id_argument(world: McpApp) -> None:
    tool = next(t for t in world.list_tools().tools if t.name == "get_run_breakdown")
    assert list(tool.input_schema["properties"]) == ["run_id"]
    assert tool.input_schema["required"] == ["run_id"]
    a = tool.annotations
    assert a is not None
    assert (a.read_only_hint, a.destructive_hint) == (True, False)


def test_ac13_answers_what_the_endpoint_answers(world: McpApp) -> None:
    expected = world.get(f"/api/v1/runs/{RUN}/breakdown").json()
    assert expected["trades"] == 2
    assert body_of(world.call("get_run_breakdown", {"run_id": RUN})) == expected
    result = world.call("get_run_breakdown", {"run_id": MISSING})
    assert result.is_error and text(result) == f"run not found: {MISSING}"
