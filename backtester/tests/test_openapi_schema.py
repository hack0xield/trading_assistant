"""`web/openapi.json` is the API's schema as it is now, so `web/src/api/schema.ts`, generated from
it, can't go stale (skill `react-spa` rule 3, B1-minimal-chart plan 2.5)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from backtester.entrypoints.openapi import schema_text

PROJECT = Path(__file__).resolve().parent.parent
FILE = PROJECT / "web" / "openapi.json"


@pytest.mark.slow  # FastAPI builds the whole schema: about 0.2 s, on inputs it cannot shrink
def test_web_openapi_json_matches_the_app() -> None:
    assert FILE.read_text(encoding="utf-8") == schema_text(), (
        "web/openapi.json is stale: run `uv run python -m backtester.entrypoints.openapi"
        " > web/openapi.json`, then `npm run gen:api` in web/"
    )


@pytest.mark.slow
def test_module_prints_the_schema() -> None:
    out = subprocess.run(
        [sys.executable, "-m", "backtester.entrypoints.openapi"],
        cwd=PROJECT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert out == schema_text()


# The tests below read the file; `test_web_openapi_json_matches_the_app` keeps it equal to the app.


def test_schema_has_the_run_endpoints_and_no_spa_route() -> None:
    paths = json.loads(FILE.read_text(encoding="utf-8"))["paths"]
    assert set(paths["/api/v1/runs/{run_id}"]) == {"get", "delete"}  # B2-run-panels AC-39
    for path in (
        "/api/v1/runs/{run_id}/trades",
        "/api/v1/runs/{run_id}/chart",
        "/api/v1/strategy-types",  # B1-strategy-sdk AC-29
        # B2-data-view AC-1–AC-10, D-2: read only
        "/api/v1/data/prices",
        "/api/v1/data/prices/{profile}/{symbol}",
        "/api/v1/data/prices/{profile}/{symbol}/gaps",
        "/api/v1/data/prices/{profile}/{symbol}/outliers",
        "/api/v1/data/datasets",
        "/api/v1/data/datasets/{name}/{scope}",
    ):
        assert set(paths[path]) == {"get"}
    assert all(p.startswith("/api/") for p in paths)


def test_chart_schema_is_declared_although_it_skips_validation() -> None:
    schema = json.loads(FILE.read_text(encoding="utf-8"))
    chart = schema["paths"]["/api/v1/runs/{run_id}/chart"]["get"]["responses"]["200"]
    ref = chart["content"]["application/json"]["schema"]["$ref"]
    assert ref.endswith("/ChartOut")
    assert set(schema["components"]["schemas"]["ChartOut"]["properties"]) == {
        "timeframe",
        "from",
        "to",
        "bars",
        "elements",
    }
