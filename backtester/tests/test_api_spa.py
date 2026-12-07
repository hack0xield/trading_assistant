"""The `api` service serves the built web UI (B1-minimal-chart AC-20, AC-21, 7.6)."""

import json
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from api_server import running_api
from test_api_runs import BROKERS, FULL, free_port, write_runs

INDEX = '<!doctype html><html><body><div id="root"></div></body></html>\n'
ASSET = "console.log('app');\n"


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text(INDEX)
    (d / "assets" / "index-abc123.js").write_text(ASSET)
    (tmp_path / "secret.txt").write_text("outside dist")
    return d


@pytest.fixture
def ui(dist: Path, tmp_path: Path) -> Iterator[httpx.Client]:
    runs = tmp_path / "runs"
    write_runs(runs)
    kwargs = {
        "bridge_url": f"http://127.0.0.1:{free_port()}",
        "brokers_dir": BROKERS,
        "version": "abc1234",
    }
    with running_api(**kwargs, runs_dir=runs, web_dist=dist) as url:
        with httpx.Client(base_url=url, trust_env=False, timeout=30) as client:
            yield client


# AC-20


@pytest.mark.parametrize(
    "path",
    [
        "/",
        f"/runs/{FULL}",
        "/runs/whatever",
        "/no/such/page",
        "/apix",
        "/mcpx",
        "/assets/x",
        "/%00",  # a NUL byte makes Path.resolve() raise (review R1.1)
        "/a%00b",
        "/assets/%00/x",
    ],
)
def test_ac20_client_routes_get_index_html(ui: httpx.Client, path: str) -> None:
    r = ui.get(path)
    assert r.status_code == 200
    assert r.text == INDEX
    assert r.headers["content-type"].startswith("text/html")


def test_ac20_built_files_are_served_as_they_are(ui: httpx.Client) -> None:
    r = ui.get("/assets/index-abc123.js")
    assert r.status_code == 200
    assert r.text == ASSET
    assert "javascript" in r.headers["content-type"]


@pytest.mark.parametrize(
    "path", ["/..%2Fsecret.txt", "/assets/..%2F..%2Fsecret.txt", "/%2E%2E/secret.txt"]
)
def test_ac20_no_file_outside_dist(ui: httpx.Client, path: str) -> None:
    r = ui.get(path)
    assert "outside dist" not in r.text


# AC-21


@pytest.mark.parametrize(
    "path", ["/api", "/api/", "/api/v1", "/api/v1/nope", "/api/v2/runs/x", "/api/v1/runs/x/nope"]
)
def test_ac21_unknown_api_path_is_a_json_404(ui: httpx.Client, path: str) -> None:
    r = ui.get(path)
    assert r.status_code == 404
    assert r.headers["content-type"] == "application/json"
    assert r.json() == {"detail": "Not Found"}


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_ac21_other_methods_on_an_unknown_api_path_are_json_404(
    ui: httpx.Client, method: str
) -> None:
    r = ui.request(method, "/api/v1/nope")
    assert r.status_code == 404
    assert r.json() == {"detail": "Not Found"}


@pytest.mark.parametrize(
    "path", ["/api/v1/health", f"/api/v1/runs/{FULL}", f"/api/v1/runs/{FULL}/chart"]
)
@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_known_api_path_with_another_method_is_405(
    ui: httpx.Client, method: str, path: str
) -> None:
    r = ui.request(method, path)
    assert r.status_code == 405
    assert r.json() == {"detail": "Method Not Allowed"}
    assert r.headers["allow"] == "GET"


def test_known_api_path_with_a_trailing_slash_still_redirects(ui: httpx.Client) -> None:
    r = ui.get("/api/v1/health/", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"].endswith("/api/v1/health")


def test_known_api_paths_still_answer(ui: httpx.Client) -> None:
    assert ui.get(f"/api/v1/runs/{FULL}").status_code == 200
    assert ui.get("/api/v1/health").status_code == 503  # nobody at the bridge URL


def test_mcp_is_not_the_spa(ui: httpx.Client) -> None:
    # A POST, since GET /mcp opens an event stream that never ends.
    r = ui.post("/mcp", json={}, headers={"Accept": "application/json, text/event-stream"})
    assert not r.headers["content-type"].startswith("text/html")
    assert INDEX not in r.text
    assert ui.get("/mcp/x").status_code == 404


def test_without_a_build_ui_paths_say_so(tmp_path: Path) -> None:
    kwargs = {"bridge_url": f"http://127.0.0.1:{free_port()}", "brokers_dir": BROKERS}
    with running_api(**kwargs, runs_dir=tmp_path, web_dist=tmp_path / "none") as url:
        r = httpx.get(url + "/runs/x", trust_env=False)
    assert r.status_code == 404
    assert r.json() == {"detail": "web UI not built"}


# 7.6


def test_ui_paths_get_a_request_log_line(
    ui: httpx.Client, capfd: pytest.CaptureFixture[str]
) -> None:
    capfd.readouterr()
    ui.get(f"/runs/{FULL}")
    lines: list[dict] = []
    end = time.monotonic() + 5
    while not lines and time.monotonic() < end:
        out = capfd.readouterr().out.splitlines()
        lines = [json.loads(x) for x in out if x.startswith("{") and '"/runs/' in x]
        time.sleep(0.02)
    assert [(e["method"], e["path"], e["status"]) for e in lines] == [("GET", f"/runs/{FULL}", 200)]
