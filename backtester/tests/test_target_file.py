"""`deploy/lib.sh`: the target file, `run`, `dc` and `local_time` (B0-deploy-skeleton plan 2.1).

`local_time` follows B1-walking-skeleton AC-45.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from scripts import PASSWORD, SKIP, TARGETS, run_script

PROJECT = Path(__file__).resolve().parent.parent


def lib(
    project: Path, script: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Source the copy's `deploy/lib.sh` in `bash -c` and run `script` after it."""
    return subprocess.run(
        ["bash", "-c", f"set -euo pipefail; source deploy/lib.sh; {script}"],
        cwd=project,
        capture_output=True,
        text=True,
        env=None if env is None else os.environ | env,
    )


def write_target(project: Path, target: str, text: str, mode: int = 0o600) -> Path:
    path = project / "deploy" / "targets" / f"{target}.env"
    path.write_text(text)
    path.chmod(mode)
    return path


def write_probe(path: Path, body: str) -> None:
    path.write_text(f"#!/usr/bin/env bash\nset -euo pipefail\nsource deploy/lib.sh\n{body}\n")
    path.chmod(0o755)


SHOW = 'load_target "$1"; echo "$TARGET|$DOCKER_CONTEXT|$SSH_TARGET|$WAIT_TIMEOUT|$API_PORT"'


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """`deploy/`, all of the project that `lib.sh` reads, with the target files of `TARGETS`."""
    project = tmp_path / "repo" / "backtester"
    shutil.copytree(PROJECT / "deploy", project / "deploy", ignore=SKIP)  # no real `*.env`
    for target, text in TARGETS.items():
        write_target(project, target, text)
    return project


@pytest.mark.slow
def test_ac2_missing_target_file(project: Path) -> None:
    result = lib(project, "load_target staging")
    assert result.returncode == 1
    assert result.stderr.strip() == (
        "missing deploy/targets/staging.env (copy deploy/targets/staging.env.example)"
    )


@pytest.mark.parametrize("mode", [0o640, 0o604])  # read by the group, by others
@pytest.mark.slow
def test_ac3_target_file_readable_by_others(project: Path, mode: int) -> None:
    (project / "deploy/targets/local.env").chmod(mode)
    result = lib(project, "load_target local")
    assert result.returncode == 1
    assert result.stderr.strip() == "deploy/targets/local.env must be chmod 600"


@pytest.mark.slow
def test_ac2_ac3_no_docker_call_before_the_target_checks(project: Path) -> None:
    (project / "deploy/targets/local.env").chmod(0o644)
    write_probe(project / "deploy" / "probe.sh", "load_target local\ndc ps")
    result, calls = run_script(project, "deploy/probe.sh")
    assert result.returncode == 1
    assert calls == []


@pytest.mark.slow
def test_settings_from_the_target_file(project: Path) -> None:
    result = lib(project, f"set -- server; {SHOW}")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "server|server|vultr-trading-app|300|8000"


@pytest.mark.slow
def test_local_defaults(project: Path) -> None:
    write_target(project, "local", "MT5_LOGIN=1\nMT5_PASSWORD=x\nMT5_SERVER=MetaQuotes-Demo\n")
    result = lib(project, f"set -- local; {SHOW}")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "local|default||300|8000"


@pytest.mark.slow
def test_env_file_is_exported(project: Path) -> None:
    result = lib(project, "load_target local; bash -c 'echo \"$TARGET $ENV_FILE\"'")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"local {project / 'deploy/targets/local.env'}"


@pytest.mark.parametrize("missing", ["DOCKER_CONTEXT", "SSH_TARGET"])
@pytest.mark.slow
def test_remote_target_needs_context_and_ssh_target(project: Path, missing: str) -> None:
    lines = ["DOCKER_CONTEXT=server", "SSH_TARGET=vultr-trading-app", f"MT5_PASSWORD={PASSWORD}"]
    write_target(project, "server", "\n".join(x for x in lines if not x.startswith(missing)))
    result = lib(project, "load_target server")
    assert result.returncode == 1
    assert missing in result.stderr


@pytest.mark.parametrize("key", ["WAIT_TIMEOUT", "API_PORT"])
@pytest.mark.slow
def test_integer_settings_refused_otherwise(project: Path, key: str) -> None:
    write_target(project, "local", f"{key}=5m\n")
    result = lib(project, "load_target local")
    assert result.returncode == 1
    assert f"{key} must be an integer" in result.stderr


@pytest.mark.slow
def test_control_character_refused_naming_only_the_key(project: Path) -> None:
    write_target(project, "local", f"MT5_LOGIN=1\nMT5_PASSWORD={PASSWORD}\x1b[2J\n")
    result = lib(project, "load_target local")
    assert result.returncode == 1
    assert "MT5_PASSWORD" in result.stderr
    assert PASSWORD not in result.stdout + result.stderr


@pytest.mark.slow
def test_line_that_is_not_key_value_refused(project: Path) -> None:
    write_target(project, "local", "export MT5_LOGIN=1\n")
    result = lib(project, "load_target local")
    assert result.returncode == 1
    assert "line 1 is not KEY=VALUE" in result.stderr


@pytest.mark.slow
def test_values_are_never_run(project: Path) -> None:
    pwned = project / "pwned"
    text = (
        f"MT5_PASSWORD=$(touch {pwned})\n"
        f"MT5_LOGIN=`touch {pwned}`\n"
        f"MT5_SERVER=x; touch {pwned}\n"
        f"WAIT_TIMEOUT=300\n"
    )
    write_target(project, "local", text)
    result = lib(project, f"set -- local; {SHOW}")
    assert result.returncode == 0, result.stderr
    assert not pwned.exists()


@pytest.mark.slow
def test_secrets_are_not_set_in_the_shell(project: Path) -> None:
    result = lib(project, 'load_target local; echo "[${MT5_PASSWORD:-}]"; env')
    assert result.returncode == 0, result.stderr
    assert PASSWORD not in result.stdout + result.stderr


@pytest.mark.slow
def test_run_prints_the_command_to_stderr_first(project: Path) -> None:
    result = lib(project, "run echo hello world")
    assert result.stdout == "hello world\n"
    assert result.stderr == "+ echo hello world\n"


@pytest.mark.slow
def test_dc_runs_compose_on_the_context_with_the_target_file(project: Path) -> None:
    write_probe(project / "probe.sh", "load_target server\ndc ps -a")
    result, calls = run_script(project, "probe.sh")
    assert result.returncode == 0, result.stderr
    env_file = str(project / "deploy/targets/server.env")
    argv = ["docker", "--context", "server", "compose", "--env-file", env_file, "ps", "-a"]
    assert calls == [argv]
    assert result.stderr == "+ " + " ".join(argv[0:]) + "\n"


@pytest.mark.parametrize(
    ("zone", "utc", "local"),
    [
        ("America/New_York", "2026-12-07T10:02:11.123456789Z", "2026-12-07 05:02:11 -05:00"),
        ("America/New_York", "2026-07-07T10:02:11Z", "2026-07-07 06:02:11 -04:00"),
        ("Europe/Kyiv", "2026-12-07T10:02:11Z", "2026-12-07 12:02:11 +02:00"),
        ("UTC", "2026-07-07T10:02:11Z", "2026-07-07 10:02:11 +00:00"),
    ],
)
@pytest.mark.slow
def test_local_time_in_the_callers_zone(project: Path, zone: str, utc: str, local: str) -> None:
    result = lib(project, f"local_time {utc}", env={"TZ": zone})
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == local


@pytest.mark.slow
def test_public_host_turns_on_the_public_profile_beside_backup(project: Path) -> None:
    """B2-run-viewer AC-45, AC-48: `lib.sh` adds `public` for PUBLIC_HOST as it adds `backup`."""
    probe = 'load_target local; echo "[$PUBLIC_HOST|${COMPOSE_PROFILES:-}]"'
    base = "MT5_LOGIN=1\nMT5_PASSWORD=x\nMT5_SERVER=MetaQuotes-Demo\n"
    env = {"COMPOSE_PROFILES": ""}
    cases = {
        "": "[|]",
        "PUBLIC_HOST=\n": "[|]",
        "PUBLIC_HOST=1.2.3.4.sslip.io\n": "[1.2.3.4.sslip.io|public]",
        "PUBLIC_HOST=h.example\nBACKUP_DIR=/srv/bk\n": "[h.example|backup,public]",
        "BACKUP_DIR=/srv/bk\n": "[|backup]",
    }
    for extra, expected in cases.items():
        write_target(project, "local", base + extra)
        result = lib(project, probe, env)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == expected, extra


@pytest.mark.slow
def test_b6_ac5_public_access_takes_open_read_only_or_empty(project: Path) -> None:
    base = "MT5_LOGIN=1\nMT5_PASSWORD=x\nMT5_SERVER=MetaQuotes-Demo\n"
    for host in ("", "PUBLIC_HOST=h.example\n"):
        for good in ("open", "read-only", ""):
            write_target(project, "local", f"{base}{host}PUBLIC_ACCESS={good}\n")
            result = lib(project, 'load_target local; echo "[$PUBLIC_ACCESS]"')
            assert result.returncode == 0, result.stderr
            assert result.stdout.strip() == f"[{good}]"
        for bad in ("Open", "public", "open "):
            write_target(project, "local", f"{base}{host}PUBLIC_ACCESS={bad}\n")
            result = lib(project, "load_target local")
            assert result.returncode != 0, bad
            assert "PUBLIC_ACCESS" in result.stderr
            assert "open, read-only or empty" in result.stderr


@pytest.mark.parametrize("target", ["local", "server"])
def test_b6_ac8_examples_hold_an_empty_public_access_with_its_comment(target: str) -> None:
    lines = (PROJECT / "deploy/targets" / f"{target}.env.example").read_text().splitlines()
    at = lines.index("PUBLIC_ACCESS=")
    comment = lines[at - 2] + lines[at - 1]
    assert "`open`" in comment and "every request" in comment
    assert "`read-only`" in comment and "empty" in comment and "allowlist" in comment
    assert lines[at - 3].startswith(("PUBLIC_HOST=", "# PUBLIC_HOST"))


@pytest.mark.slow
def test_public_host_with_odd_characters_refused(project: Path) -> None:
    write_target(project, "local", "PUBLIC_HOST=a b;c\n")
    result = lib(project, "load_target local")
    assert result.returncode != 0
    assert "PUBLIC_HOST" in result.stderr


@pytest.mark.parametrize(("target", "workers"), [("local", "4"), ("server", "2")])
def test_b4_examples_hold_the_worker_settings(target: str, workers: str) -> None:
    """B4-jobs AC-39: each setting has a one-line comment above it."""
    lines = (PROJECT / "deploy" / "targets" / f"{target}.env.example").read_text().splitlines()
    for line in (f"JOB_WORKERS={workers}", "JOB_TIMEOUT_S=900", "AGENTS_WEBHOOK_URL="):
        assert lines.count(line) == 1
        assert lines[lines.index(line) - 1].startswith("# ")
