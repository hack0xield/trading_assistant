"""Runs the deploy and ops scripts in a git copy of the project with a fake `docker`.

Nothing here touches a real Docker daemon or the server (A0-skeleton plan 1.4). Copied from
`assistant/tests/scripts.py`; the projects share no file (plan 1.1).
"""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
FAKE_BIN = PROJECT / "tests" / "bin"

SKIP = shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "*.env")
COMMON = "WAIT_TIMEOUT=300\nPUBLIC_HOST=example.test\nCHAT_HOST=chat.example.test\nPUBLIC_ACCESS=\n"
TARGETS = {
    "local": "DOCKER_CONTEXT=default\n" + COMMON,
    "server": "DOCKER_CONTEXT=server\nSSH_TARGET=vultr-trading-app\n" + COMMON,
}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def write_target(project: Path, target: str, text: str, mode: int = 0o600) -> Path:
    path = project / "deploy" / "targets" / f"{target}.env"
    path.write_text(text)
    path.chmod(mode)
    return path


def set_target(project: Path, target: str = "local", **values: str) -> None:
    """The target file of `TARGETS` with `values` replacing its lines of the same keys."""
    kept = [x for x in TARGETS[target].splitlines() if x.split("=")[0] not in values]
    lines = [*kept, *(f"{key}={value}" for key, value in values.items())]
    write_target(project, target, "\n".join(lines) + "\n")


def project_copy(tmp_path: Path) -> Path:
    """Copy `proxy/` into `<tmp>/repo/proxy`, commit it, and add the target files."""
    repo = tmp_path / "repo"
    project = repo / "proxy"
    shutil.copytree(PROJECT, project, ignore=SKIP)
    shutil.copy(PROJECT.parent / ".gitignore", repo / ".gitignore")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "copy")
    for target, text in TARGETS.items():
        write_target(project, target, text)
    return project


def run_script(
    project: Path,
    name: str,
    *args: str,
    scenario: list[dict] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """Run `project/<name>` with the fake docker first on PATH.

    Returns the finished process and every `docker` call it made, each as its argv with the
    program name first. `scenario` is the fake's answers (`tests/bin/docker`).
    """
    fake_dir = Path(tempfile.mkdtemp(prefix="fake-", dir=project.parent.parent))
    (fake_dir / "scenario.json").write_text(json.dumps(scenario or []))
    ours = ("DOCKER_", "APP_TAG", "COMPOSE_", "PUBLIC_", "CHAT_", "WAIT_")
    child = {k: v for k, v in os.environ.items() if not k.startswith(ours)}
    child |= {
        "PATH": f"{FAKE_BIN}{os.pathsep}{os.environ['PATH']}",
        "FAKE_DOCKER_DIR": str(fake_dir),
    }
    result = subprocess.run(
        [str(project / name), *args],
        cwd=project,
        env=child,
        capture_output=True,
        text=True,
        timeout=60,
    )
    calls_file = fake_dir / "calls.jsonl"
    lines = calls_file.read_text().splitlines() if calls_file.exists() else []
    return result, [json.loads(line) for line in lines]


def compose_calls(calls: list[list[str]], word: str | None = None) -> list[list[str]]:
    """The arguments after `compose --env-file <file>` of each compose call, or of those whose
    subcommand is `word`."""
    found = []
    for c in calls:
        if "compose" in c and "--env-file" in c:
            rest = c[c.index("--env-file") + 2 :]
            if word is None or rest[:1] == [word]:
                found.append(rest)
    return found
