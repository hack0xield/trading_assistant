"""`./deploy.sh local` end to end, on the real local `mt5` container (B0-deploy-skeleton 2.7).

Uses `deploy/targets/local.env` only and never deletes a volume. The tests run in file order: the
last one stops the `mt5` container and deploys again.
"""

import io
import json
import re
import subprocess
import time
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

pytestmark = pytest.mark.mt5

PROJECT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT / "deploy" / "targets" / "local.env"
COMPOSE = ("docker", "compose", "--env-file", str(ENV_FILE))
MT5 = "backtester-mt5"
SUPERVISORCTL = ("docker", "exec", MT5, "supervisorctl", "-c", "/opt/mt5/supervisord.conf")


def run(*args: str, timeout: float = 1200) -> subprocess.CompletedProcess[str]:
    assert ENV_FILE.name == "local.env", "container tests run only against the local target"
    return subprocess.run(args, cwd=PROJECT, capture_output=True, text=True, timeout=timeout)


def bt(*args: str, stdin: bytes = b"") -> subprocess.CompletedProcess[bytes]:
    """`./bt.sh local <args>` with `stdin` piped in (B1-reference-data AC-6, D-10)."""
    assert ENV_FILE.name == "local.env", "container tests run only against the local target"
    return subprocess.run(
        ("./bt.sh", "local", *args), cwd=PROJECT, input=stdin, capture_output=True, timeout=600
    )


def dataset_files() -> dict[str, str]:
    """The SHA-256 of every `meta.json` and `rows.parquet` in the `datasets` volume."""
    listing = run(
        "docker",
        "run",
        "--rm",
        "--pull",
        "never",
        "--network",
        "none",
        "-v",
        "backtester_datasets:/d:ro",
        "--entrypoint",
        "sh",
        "backtester-app:current",
        "-c",
        "find /d -type f \\( -name meta.json -o -name rows.parquet \\) -exec sha256sum {} +",
    )
    assert listing.returncode == 0, listing.stderr
    return {path: digest for digest, path in (line.split() for line in listing.stdout.splitlines())}


def deploy() -> subprocess.CompletedProcess[str]:
    return run("./deploy.sh", "local")


def api_port() -> int:
    """`API_PORT` from the target file, 8000 when it isn't set (plan 1.6)."""
    for line in ENV_FILE.read_text().splitlines():
        if m := re.fullmatch(r"API_PORT=(\d+)", line.strip()):
            return int(m.group(1))
    return 8000


def get_health() -> httpx.Response:
    url = f"http://127.0.0.1:{api_port()}/api/v1/health"
    return httpx.get(url, timeout=15, trust_env=False)


def inspect(name: str, template: str) -> str:
    return run("docker", "inspect", "--format", template, name).stdout.strip()


def image_id(ref: str) -> str:
    return run("docker", "image", "inspect", "--format", "{{.Id}}", ref).stdout.strip()


@pytest.fixture(scope="module")
def first_deploy() -> subprocess.CompletedProcess[str]:
    return deploy()


def test_ac1_deploy_local_starts_healthy_services(
    first_deploy: subprocess.CompletedProcess[str],
) -> None:
    result = first_deploy
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.search(r"^mt5 running healthy started ", result.stdout, re.M), result.stdout
    assert re.search(r"^api running healthy started ", result.stdout, re.M), result.stdout
    r = get_health()
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok"
    assert body["mt5"]["connected"] is True
    assert body["mt5"]["mode"] == "demo"


def test_ac10_unchanged_deploy_keeps_the_mt5_container(
    first_deploy: subprocess.CompletedProcess[str],
) -> None:
    assert first_deploy.returncode == 0
    before = (inspect(MT5, "{{.Id}}"), inspect(MT5, "{{.State.StartedAt}}"))
    started = time.monotonic()
    result = deploy()
    took = time.monotonic() - started
    assert result.returncode == 0, result.stdout + result.stderr
    assert (inspect(MT5, "{{.Id}}"), inspect(MT5, "{{.State.StartedAt}}")) == before
    print(f"unchanged deploy on local took {took:.1f} s")


def test_ac21_health_is_503_while_the_bridge_is_down(
    first_deploy: subprocess.CompletedProcess[str],
) -> None:
    assert first_deploy.returncode == 0
    assert run(*SUPERVISORCTL, "stop", "bridge").returncode == 0
    try:
        r = get_health()
        assert r.status_code == 503, r.text
        assert r.json()["status"] == "degraded"
        assert r.json()["reason"] == "bridge unavailable"
    finally:
        assert run(*SUPERVISORCTL, "start", "bridge").returncode == 0
    end = time.monotonic() + 120
    while get_health().status_code != 200:
        assert time.monotonic() < end, "health did not recover after the bridge started"
        time.sleep(2)


def test_ac32_smoke_on_local_uses_the_deployed_images(
    first_deploy: subprocess.CompletedProcess[str],
) -> None:
    assert first_deploy.returncode == 0
    app_image, mt5_id = image_id("backtester-app:current"), inspect(MT5, "{{.Id}}")
    result = run(*COMPOSE, "run", "--rm", "-T", "app", "bt", "mt5", "smoke", timeout=300)
    assert image_id("backtester-app:current") == app_image
    assert inspect(MT5, "{{.Id}}") == mt5_id
    assert "Building" not in result.stderr
    if "market closed for EURUSD, no order placed" in result.stdout:
        pytest.skip("EURUSD market closed: smoke placed no order")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "opened: ticket=" in result.stdout
    assert "closed: ticket=" in result.stdout


# B1-reference-data


def test_ac44_deploy_leaves_an_instrument_specs_version(
    first_deploy: subprocess.CompletedProcess[str],
) -> None:
    assert first_deploy.returncode == 0
    assert re.search(r"^refdata running healthy started ", first_deploy.stdout, re.M), (
        first_deploy.stdout
    )
    listed = bt("data", "list")
    assert listed.returncode == 0, listed.stderr.decode()
    out = listed.stdout.decode()
    assert re.search(
        r"^instrument_specs effective_dated metaquotes-demo v\d+: \d+ rows, ", out, re.M
    ), out


def test_ac45_a_second_deploy_changes_no_stored_version(
    first_deploy: subprocess.CompletedProcess[str],
) -> None:
    assert first_deploy.returncode == 0
    before = dataset_files()
    assert any(p.endswith("/rows.parquet") for p in before), before
    result = deploy()
    assert result.returncode == 0, result.stdout + result.stderr
    after = dataset_files()
    assert {p: after.get(p) for p in before} == before


def test_ac6_import_from_stdin_through_bt_sh_refuses_too_large(
    first_deploy: subprocess.CompletedProcess[str],
) -> None:
    assert first_deploy.returncode == 0
    result = bt("data", "import", "instrument_specs", "-", stdin=b"x" * 200_000_001)
    assert result.returncode == 1
    assert "file too large: 200.1 MB > 200 MB" in result.stderr.decode()


def test_ac6_import_from_stdin_through_bt_sh_reads_parquet(
    first_deploy: subprocess.CompletedProcess[str],
) -> None:
    assert first_deploy.returncode == 0
    buffer = io.BytesIO()
    pq.write_table(pa.table({"zzz": ["a"]}), buffer)
    result = bt("data", "import", "instrument_specs", "-", stdin=buffer.getvalue())
    assert result.returncode == 1
    assert "stdin:1: zzz: " in result.stderr.decode()


def test_ac33_docker_stop_closes_the_terminal_cleanly(
    first_deploy: subprocess.CompletedProcess[str],
) -> None:
    assert first_deploy.returncode == 0
    since = inspect(MT5, "{{.State.StartedAt}}")
    try:
        started = time.monotonic()
        stopped = run("docker", "stop", MT5, timeout=120)
        took = time.monotonic() - started
        assert stopped.returncode == 0, stopped.stderr
        state = json.loads(inspect(MT5, "{{json .State}}"))
        logs = run("docker", "logs", "--since", since, MT5)
        print(f"docker stop took {took:.1f} s, exit code {state['ExitCode']}")
        assert took < 60
        assert state["ExitCode"] != 137
        assert "mt5ctl: closing terminal" in logs.stdout + logs.stderr
        assert "mt5ctl: terminal exited after" in logs.stdout + logs.stderr
        # D-8: the terminal closed on WM_CLOSE, not through the SIGTERM fallback.
        assert "terminal did not close, terminating" not in logs.stdout + logs.stderr
    finally:
        again = deploy()
    assert again.returncode == 0, again.stdout + again.stderr


MCP_PROBE = """
import anyio, sys, urllib.request
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

async def main():
    async with Client(streamable_http_client("http://backtester:8000/mcp")) as client:
        names = [t.name for t in (await client.list_tools()).tools]
    health = urllib.request.urlopen("http://backtester:8000/api/v1/health", timeout=15).status
    print(len(names), health)

anyio.run(main)
"""
PROBE_SERVER = "probe-trading-server"


def network_id() -> str:
    return run("docker", "network", "inspect", "trading", "--format", "{{.ID}}").stdout.strip()


def attached(network: str, name: str) -> bool:
    template = "{{range .Containers}}{{.Name}} {{end}}"
    return name in run("docker", "network", "inspect", network, "--format", template).stdout.split()


def test_trading_network_serves_mcp_and_worker_reaches_a_receiver_by_name(
    first_deploy: subprocess.CompletedProcess[str],
) -> None:
    """B4-mcp AC-24–AC-28: a container on `trading` reaches the MCP endpoint and health, the worker
    reaches a receiver there by name, and a second deploy keeps the network and the receiver."""
    assert first_deploy.returncode == 0, first_deploy.stdout + first_deploy.stderr
    app_image = "backtester-app:current"
    on_trading = ("--network", "trading", "--pull", "never", "--entrypoint", "python")
    run("docker", "rm", "-f", PROBE_SERVER)
    try:
        before = network_id()
        assert before
        probe = run("docker", "run", "--rm", *on_trading, app_image, "-c", MCP_PROBE)
        assert probe.returncode == 0, probe.stdout + probe.stderr
        tools, health = probe.stdout.split()
        assert int(tools) > 0
        assert health == "200"

        server = run(
            "docker", "run", "-d", "--name", PROBE_SERVER, *on_trading,
            app_image, "-m", "http.server", "8099",
        )  # fmt: skip
        assert server.returncode == 0, server.stderr
        fetch = (
            f"import urllib.request as u; print(u.urlopen('http://{PROBE_SERVER}:8099/').status)"
        )
        end = time.monotonic() + 30
        while True:
            got = run("docker", "exec", "backtester-worker-1", "python", "-c", fetch)
            if got.returncode == 0 or time.monotonic() > end:
                break
            time.sleep(1)
        assert got.stdout.strip() == "200", got.stderr

        again = deploy()
        assert again.returncode == 0, again.stdout + again.stderr
        assert network_id() == before
        assert attached("trading", PROBE_SERVER)
    finally:
        run("docker", "rm", "-f", PROBE_SERVER)
