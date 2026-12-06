"""The mt5 and app services as `docker compose config` resolves them, with dummy credentials."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
VARS = ("MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER")
DUMMY = {"MT5_LOGIN": "5012345", "MT5_PASSWORD": "dummy-pw", "MT5_SERVER": "MetaQuotes-Demo"}

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="needs docker compose")


def compose_config(tmp_path: Path, values: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env_file = tmp_path / "target.env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
    env = {k: v for k, v in os.environ.items() if k not in VARS and k != "IMAGE_TAG"}
    return subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            str(env_file),
            "--profile",
            "cli",
            "config",
            "--format",
            "json",
        ],
        cwd=PROJECT,
        env=env,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def services(tmp_path: Path) -> dict:
    result = compose_config(tmp_path, DUMMY)
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    assert config["name"] == "backtester"
    assert sorted(config["services"]) == ["app", "mt5"]
    return config["services"]


@pytest.fixture
def mt5(services: dict) -> dict:
    return services["mt5"]


@pytest.fixture
def app(services: dict) -> dict:
    return services["app"]


def test_health_check_runs_mt5_check(mt5: dict) -> None:
    health = mt5["healthcheck"]
    assert health["test"] == ["CMD", "mt5-check"]
    assert (health["interval"], health["timeout"], health["retries"]) == ("30s", "20s", 3)
    assert (health["start_period"], health["start_interval"]) == ("3m0s", "5s")


def test_port_only_debug_vnc_on_localhost(mt5: dict) -> None:
    assert [(p["host_ip"], p["published"], p["target"]) for p in mt5["ports"]] == [
        ("127.0.0.1", "5900", 5900)
    ]
    assert "network_mode" not in mt5


def test_bridge_port_on_the_compose_network_only(services: dict) -> None:
    assert services["mt5"]["expose"] == ["8100"]
    for service in services.values():
        assert all(p["target"] != 8100 for p in service.get("ports", []))
        assert all(p.get("published") != "8100" for p in service.get("ports", []))


def test_app_runs_bt_on_demand(app: dict) -> None:
    assert app["profiles"] == ["cli"]
    assert app["image"] == "backtester-app:dev"
    assert app["init"] is True
    assert app["restart"] == "no"
    assert "ports" not in app
    assert app["environment"] == {"TZ": "UTC", "MT5_BRIDGE_URL": "http://mt5:8100"}
    assert "env_file" not in app


def test_app_waits_for_a_healthy_mt5(app: dict) -> None:
    mt5 = app["depends_on"]["mt5"]
    assert mt5["condition"] == "service_healthy"
    assert mt5["restart"] is True


def test_single_container(mt5: dict) -> None:
    assert mt5["container_name"] == "backtester-mt5"
    assert "replicas" not in mt5.get("deploy", {})
    assert "scale" not in mt5


def test_credentials_only_through_environment(mt5: dict) -> None:
    assert "env_file" not in mt5
    assert {k: mt5["environment"][k] for k in VARS} == DUMMY


def test_reliability_and_observability_settings(mt5: dict) -> None:
    assert mt5["restart"] == "unless-stopped"
    assert mt5["init"] is True
    assert mt5["stop_grace_period"] == "1m0s"
    assert mt5["environment"]["TZ"] == "UTC"


def test_volume_holds_terminal_folder_and_config_on_tmpfs(mt5: dict) -> None:
    assert mt5["volumes"] == [
        {
            "type": "volume",
            "source": "mt5-terminal",
            "target": "/home/mt5/.wine/drive_c/Program Files/MetaTrader 5",
        }
    ]
    assert mt5["tmpfs"] == ["/run/mt5:uid=10001,gid=10001,mode=0700"]


@pytest.mark.parametrize("var", VARS)
@pytest.mark.parametrize("how", ["missing", "empty"])
def test_missing_or_empty_credential_refused(tmp_path: Path, var: str, how: str) -> None:
    values = {k: v for k, v in DUMMY.items() if k != var}
    if how == "empty":
        values[var] = ""
    result = compose_config(tmp_path, values)
    assert result.returncode != 0
    assert f"{var} is missing or empty" in result.stderr
    assert DUMMY["MT5_PASSWORD"] not in result.stderr


def test_example_target_file_has_placeholders_only() -> None:
    lines = (PROJECT / "deploy/targets/local.env.example").read_text().splitlines()
    values = dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))
    assert values == {"MT5_LOGIN": "", "MT5_PASSWORD": "", "MT5_SERVER": "MetaQuotes-Demo"}
