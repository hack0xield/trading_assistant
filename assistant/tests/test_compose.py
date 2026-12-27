"""The compose services as `docker compose config` resolves them, which needs no daemon, and the
target-file examples (A0-skeleton AC-11, AC-21, AC-22, AC-29, AC-33;
A0-account-source AC-1, AC-2)."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from assistant.entrypoints.settings import Settings

PROJECT = Path(__file__).resolve().parent.parent
TARGETS = PROJECT / "deploy" / "targets"
VARIABLES = {
    "DOCKER_CONTEXT",
    "SSH_TARGET",
    "WAIT_TIMEOUT",
    "ASSISTANT_PORT",
    "BACKUP_DIR",
    "RESTIC_PASSWORD",
    "CHAT_BASE_URL",
    "MODEL_PROVIDER",
    "MODEL",
    "ANTHROPIC_API_KEY",
    "OPENROUTER_API_KEY",
    "MYFXBOOK_EMAIL",
    "MYFXBOOK_PASSWORD",
    "TRADER_MONTHLY_BUDGET_USD",
    "EVAL_JUDGE_PROVIDER",
    "EVAL_JUDGE_MODEL",
}

needs_compose = pytest.mark.skipif(shutil.which("docker") is None, reason="needs docker compose")


def config(tmp_path: Path, *options: str, **values: str) -> dict:
    env_file = tmp_path / "target.env"
    env_file.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
    env = {k: v for k, v in os.environ.items() if k not in VARIABLES}
    env = {k: v for k, v in env.items() if k != "APP_TAG" and not k.startswith("COMPOSE_")}
    env["DOCKER_HOST"] = "unix:///nonexistent-docker.sock"
    cmd = ["docker", "compose", "--env-file", str(env_file), *options, "config", "--format", "json"]
    done = subprocess.run(cmd, cwd=PROJECT, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.slow
@needs_compose
def test_assistant_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    resolved = config(tmp_path, CHAT_BASE_URL="https://chat.example", RESTIC_PASSWORD="pw")
    service = resolved["services"]["assistant"]
    monkeypatch.delenv("ASSISTANT_DB", raising=False)

    assert resolved["name"] == "assistant"
    assert set(resolved["services"]) == {"assistant"}  # `backup` is off without its profile
    assert service["image"] == "assistant-app:current"
    assert service["build"]["tags"] == ["assistant-app:dev"]
    assert service["build"]["labels"] == {"assistant.image": "app"}
    assert service["restart"] == "unless-stopped" and service["init"] is True
    assert int(service["mem_limit"]) == 512 * 1024 * 1024
    assert service["environment"] == {
        "TZ": "UTC",
        "CHAT_BASE_URL": "https://chat.example",
        "MODEL_PROVIDER": "",
        "MODEL": "",
        "ANTHROPIC_API_KEY": "",
        "OPENROUTER_API_KEY": "",
        "MYFXBOOK_EMAIL": "",
        "MYFXBOOK_PASSWORD": "",
        "TRADER_MONTHLY_BUDGET_USD": "",
        "EVAL_JUDGE_PROVIDER": "",
        "EVAL_JUDGE_MODEL": "",
    }
    assert service["networks"]["trading"]["aliases"] == ["assistant"]
    assert "default" in service["networks"]
    trading = resolved["networks"]["trading"]
    assert (trading["name"], trading["external"]) == ("trading", True)
    (port,) = service["ports"]
    assert (port["host_ip"], port["published"], port["target"]) == ("127.0.0.1", "8100", 8000)
    (volume,) = service["volumes"]
    assert (volume["type"], volume["source"]) == ("volume", "db")
    assert Settings.from_env().db_path.parent == Path(volume["target"])
    check = service["healthcheck"]
    assert "/api/health" in check["test"][-1]
    assert int(check["timeout"].removesuffix("s")) > 2
    assert "--no-access-log" in service["command"]


@pytest.mark.slow
@needs_compose
def test_assistant_port_comes_from_the_target_file(tmp_path: Path) -> None:
    (port,) = config(tmp_path, ASSISTANT_PORT="9000")["services"]["assistant"]["ports"]

    assert (port["host_ip"], port["published"]) == ("127.0.0.1", "9000")


@pytest.mark.slow
@needs_compose
def test_backup_service(tmp_path: Path) -> None:
    service = config(tmp_path, "--profile", "backup", BACKUP_DIR="/srv/bk", RESTIC_PASSWORD="pw")[
        "services"
    ]["backup"]

    assert service["image"] == "assistant-app:current"
    assert service["restart"] == "unless-stopped"
    assert service["init"] is True
    assert service["user"] == "10001:10001"
    assert "depends_on" not in service
    assert service["environment"] == {
        "TZ": "UTC",
        "RESTIC_REPOSITORY": "/backup",
        "RESTIC_PASSWORD": "pw",
    }
    assert service["healthcheck"]["test"][-1] == "--health"
    mounts = {v["target"]: v for v in service["volumes"]}
    assert set(mounts) == {"/app/data/db", "/backup"}
    assert mounts["/app/data/db"]["source"] == "db"
    assert (mounts["/backup"]["type"], mounts["/backup"]["source"]) == ("bind", "/srv/bk")


def example(name: str) -> dict[str, str]:
    lines = (TARGETS / f"{name}.env.example").read_text().splitlines()
    return dict(x.split("=", 1) for x in lines if x and not x.startswith("#"))


@pytest.mark.parametrize("name", ["local", "server"])
def test_example_names_every_variable_and_no_secret(name: str) -> None:
    compose = (PROJECT / "compose.yaml").read_text()
    interpolated = set(re.findall(r"(?<!\$)\$\{(\w+)", compose)) - {"APP_TAG"}

    assert set(example(name)) == VARIABLES >= interpolated
    secrets = (
        "RESTIC_PASSWORD",
        "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY",
        "MYFXBOOK_EMAIL",
        "MYFXBOOK_PASSWORD",
    )
    for secret in secrets:
        assert example(name)[secret] == "", secret


def test_server_example_holds_the_chat_address_placeholder() -> None:
    assert example("server")["CHAT_BASE_URL"] == "https://chat.<server-ip>.sslip.io"


@pytest.mark.slow
@needs_compose
def test_rl_ac5_the_default_budget_comes_from_the_target_file(tmp_path: Path) -> None:
    service = config(tmp_path, TRADER_MONTHLY_BUDGET_USD="12.50")["services"]["assistant"]

    assert service["environment"]["TRADER_MONTHLY_BUDGET_USD"] == "12.50"


def test_rl_ac5_server_example_gives_200_usd() -> None:
    assert example("server")["TRADER_MONTHLY_BUDGET_USD"] == "200"
