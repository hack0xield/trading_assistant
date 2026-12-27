"""`deploy/lib.sh`: the target file, `run`, `dc` and `local_time` (A0-skeleton AC-13, AC-28)."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from scripts import API_KEY, PASSWORD, PROJECT, SKIP, TARGETS, run_script, write_target

pytestmark = pytest.mark.slow

SHOW = (
    'load_target "$1"; '
    'echo "$TARGET|$DOCKER_CONTEXT|$SSH_TARGET|$WAIT_TIMEOUT|$ASSISTANT_PORT|'
    '$BACKUP_DIR|$BACKUP_PASSWORD_SET|${COMPOSE_PROFILES:-}"'
)


def lib(
    project: Path, script: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Source the copy's `deploy/lib.sh` in `bash -c` and run `script` after it."""
    base = {k: v for k, v in os.environ.items() if k != "COMPOSE_PROFILES"}
    return subprocess.run(
        ["bash", "-c", f"set -euo pipefail; source deploy/lib.sh; {script}"],
        cwd=project,
        capture_output=True,
        text=True,
        env=base | (env or {}),
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """`deploy/`, all of the project that `lib.sh` reads, with the target files of `TARGETS`."""
    project = tmp_path / "repo" / "assistant"
    shutil.copytree(PROJECT / "deploy", project / "deploy", ignore=SKIP)  # no real `*.env`
    for target, text in TARGETS.items():
        write_target(project, target, text)
    return project


def test_missing_target_file(project: Path) -> None:
    result = lib(project, "load_target staging")
    assert result.returncode == 1
    assert result.stderr.strip() == (
        "missing deploy/targets/staging.env (copy deploy/targets/staging.env.example)"
    )


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o644])
def test_target_file_readable_by_others(project: Path, mode: int) -> None:
    write_target(project, "local", TARGETS["local"], mode)
    result = lib(project, "load_target local")
    assert result.returncode == 1
    assert "deploy/targets/local.env must be chmod 600" in result.stderr


@pytest.mark.parametrize("name", ["", "../x", "a b"])
def test_bad_target_name(project: Path, name: str) -> None:
    result = lib(project, f"load_target '{name}'")
    assert result.returncode == 1
    assert "usage:" in result.stderr


def test_settings_from_the_target_file(project: Path) -> None:
    result = lib(project, f"set -- server; {SHOW}")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "server|server|vultr-trading-app|300|8100||1|"


def test_local_defaults(project: Path) -> None:
    write_target(project, "local", "CHAT_BASE_URL=http://localhost:8100\n")
    result = lib(project, f"set -- local; {SHOW}")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "local|default||300|8100||0|"


def test_backup_dir_turns_on_the_backup_profile(project: Path) -> None:
    write_target(project, "local", "BACKUP_DIR=/srv/bk\nRESTIC_PASSWORD=\n")
    result = lib(project, f"set -- local; {SHOW}; bash -c 'echo $COMPOSE_PROFILES'")
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["local|default||300|8100|/srv/bk|0|backup", "backup"]


@pytest.mark.parametrize("value", ["relative", "/a b", "/a:b", "/a,b"])
def test_bad_backup_dir(project: Path, value: str) -> None:
    write_target(project, "local", f"BACKUP_DIR={value}\n")
    result = lib(project, "load_target local")
    assert result.returncode == 1
    assert "BACKUP_DIR must be an absolute path" in result.stderr


@pytest.mark.parametrize("missing", ["DOCKER_CONTEXT", "SSH_TARGET"])
def test_remote_target_needs_context_and_ssh_target(project: Path, missing: str) -> None:
    lines = ["DOCKER_CONTEXT=server", "SSH_TARGET=vultr-trading-app"]
    write_target(project, "server", "\n".join(x for x in lines if not x.startswith(missing)))
    result = lib(project, "load_target server")
    assert result.returncode == 1
    assert missing in result.stderr


@pytest.mark.parametrize("key", ["WAIT_TIMEOUT", "ASSISTANT_PORT"])
def test_integer_settings_refused_otherwise(project: Path, key: str) -> None:
    write_target(project, "local", f"{key}=5m\n")
    result = lib(project, "load_target local")
    assert result.returncode == 1
    assert f"{key} must be an integer" in result.stderr


def test_control_character_refused_naming_only_the_key(project: Path) -> None:
    write_target(project, "local", f"RESTIC_PASSWORD={PASSWORD}\x1b[2J\n")
    result = lib(project, "load_target local")
    assert result.returncode == 1
    assert "RESTIC_PASSWORD" in result.stderr
    assert PASSWORD not in result.stdout + result.stderr


def test_line_that_is_not_key_value_refused(project: Path) -> None:
    write_target(project, "local", "export WAIT_TIMEOUT=1\n")
    result = lib(project, "load_target local")
    assert result.returncode == 1
    assert "line 1 is not KEY=VALUE" in result.stderr


def test_values_are_never_run(project: Path) -> None:
    pwned = project / "pwned"
    text = (
        f"RESTIC_PASSWORD=$(touch {pwned})\n"
        f"CHAT_BASE_URL=`touch {pwned}`\n"
        f"SSH_TARGET=x; touch {pwned}\n"
    )
    write_target(project, "local", text)
    result = lib(project, f"set -- local; {SHOW}")
    assert result.returncode == 0, result.stderr
    assert not pwned.exists()


def test_secret_is_not_set_in_the_shell(project: Path) -> None:
    result = lib(project, 'load_target local; echo "[${RESTIC_PASSWORD:-}]"; env; set')
    assert result.returncode == 0, result.stderr
    assert PASSWORD not in result.stdout + result.stderr
    assert API_KEY not in result.stdout + result.stderr


@pytest.mark.skipif(shutil.which("docker") is None, reason="needs docker compose")
def test_compose_takes_the_model_settings_from_the_file_over_the_callers_shell(
    project: Path,
) -> None:
    shutil.copy(PROJECT / "compose.yaml", project / "compose.yaml")
    account = {
        "MYFXBOOK_EMAIL": "trader@example.invalid",
        "MYFXBOOK_PASSWORD": "dummy-mfx-1188",
    }
    lines = "".join(f"{k}={v}\n" for k, v in account.items())
    write_target(project, "local", TARGETS["local"] + lines)
    exported = {
        "MODEL_PROVIDER": "openrouter",
        "MODEL": "shell-model",
        "CHAT_BASE_URL": "https://shell.example",
        "ANTHROPIC_API_KEY": "shell-anthropic-key",
        "OPENROUTER_API_KEY": "shell-openrouter-key",
        "MYFXBOOK_EMAIL": "shell@example.invalid",
        "MYFXBOOK_PASSWORD": "shell-myfxbook-password",
        "DOCKER_HOST": "unix:///nonexistent-docker.sock",
        "TRADER_MONTHLY_BUDGET_USD": "999",
        "EVAL_JUDGE_PROVIDER": "anthropic",
        "EVAL_JUDGE_MODEL": "shell-judge-model",
    }
    script = 'load_target local; docker compose --env-file "$ENV_FILE" config --format json'

    result = lib(project, script, env=exported)

    assert result.returncode == 0, result.stderr
    environment = json.loads(result.stdout)["services"]["assistant"]["environment"]
    assert {k: v for k, v in environment.items() if k != "TZ"} == {
        "MODEL_PROVIDER": "anthropic",
        "MODEL": "claude-sonnet-5-6",
        "CHAT_BASE_URL": "http://localhost:8100",
        "ANTHROPIC_API_KEY": API_KEY,
        "OPENROUTER_API_KEY": "",
        "TRADER_MONTHLY_BUDGET_USD": "200",
        "EVAL_JUDGE_PROVIDER": "openrouter",
        "EVAL_JUDGE_MODEL": "anthropic/claude-haiku-5.5",
        **account,
    }


def test_dc_runs_compose_on_the_context_with_the_target_file(project: Path) -> None:
    probe = project / "probe.sh"
    probe.write_text("#!/usr/bin/env bash\nsource deploy/lib.sh\nload_target server\ndc ps -a\n")
    probe.chmod(0o755)
    result, calls = run_script(project, "probe.sh")
    assert result.returncode == 0, result.stderr
    env_file = str(project / "deploy/targets/server.env")
    argv = ["docker", "--context", "server", "compose", "--env-file", env_file, "ps", "-a"]
    assert calls == [argv]
    assert result.stderr == "+ " + " ".join(argv) + "\n"


@pytest.mark.parametrize(
    ("zone", "utc", "local"),
    [
        ("America/New_York", "2026-12-07T10:02:11.123456789Z", "2026-12-07 05:02:11 -05:00"),
        ("Europe/Kyiv", "2026-07-07T10:02:11Z", "2026-07-07 13:02:11 +03:00"),
    ],
)
def test_local_time_in_the_callers_zone(project: Path, zone: str, utc: str, local: str) -> None:
    result = lib(project, f"local_time {utc}", env={"TZ": zone})
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == local


@pytest.mark.parametrize("name", ["local", "server"])
def test_rt_ac32_the_target_examples_list_the_model_settings_with_placeholders(name: str) -> None:
    text = (PROJECT / "deploy" / "targets" / f"{name}.env.example").read_text()
    values = dict(x.split("=", 1) for x in text.splitlines() if x and not x.startswith("#"))

    assert values["MODEL_PROVIDER"] == "anthropic"
    assert values["MODEL"] == "claude-sonnet-5-6"
    # Secrets are left empty (A0-skeleton AC-29): a copied placeholder would pass as a key
    assert values["ANTHROPIC_API_KEY"] == ""
    assert values["OPENROUTER_API_KEY"] == ""


@pytest.mark.parametrize("name", ["local", "server"])
def test_ac20_the_target_examples_name_the_judge(name: str) -> None:
    text = (PROJECT / "deploy" / "targets" / f"{name}.env.example").read_text()
    values = dict(x.split("=", 1) for x in text.splitlines() if x and not x.startswith("#"))

    assert values["EVAL_JUDGE_PROVIDER"] == "openrouter"
    assert values["EVAL_JUDGE_MODEL"] == "anthropic/claude-haiku-5.5"
