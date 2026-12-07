"""`./deploy.sh local` end to end, on the real local `mt5` container (B0-deploy-skeleton 2.7).

Uses `deploy/targets/local.env` only and never deletes a volume. The tests run in file order: the
last one stops the `mt5` container and deploys again.
"""

import json
import re
import subprocess
import time
from pathlib import Path

import httpx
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
