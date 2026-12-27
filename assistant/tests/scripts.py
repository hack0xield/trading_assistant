"""Runs the deploy and ops scripts in a git copy of the project with a fake `docker` and `ssh`.

Nothing here touches a real Docker daemon or the server (A0-skeleton plan 1.4). Copied from
`backtester/tests/scripts.py`; the two projects share no file (plan 1.1).
"""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
FAKE_BIN = PROJECT / "tests" / "bin"
PASSWORD = "dummy-pw-7731"
API_KEY = "dummy-key-5502"

SKIP = shutil.ignore_patterns(
    ".venv",
    "data",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".import_linter_cache",
    "*.env",
    "node_modules",
    "dist",
)
COMMON = (
    "WAIT_TIMEOUT=300\nASSISTANT_PORT=8100\nCHAT_BASE_URL=http://localhost:8100\n"
    f"MODEL_PROVIDER=anthropic\nMODEL=claude-sonnet-5-6\nANTHROPIC_API_KEY={API_KEY}\n"
    f"OPENROUTER_API_KEY=\nBACKUP_DIR=\nRESTIC_PASSWORD={PASSWORD}\n"
    "TRADER_MONTHLY_BUDGET_USD=200\n"
    "EVAL_JUDGE_PROVIDER=openrouter\nEVAL_JUDGE_MODEL=anthropic/claude-haiku-5.5\n"
)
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


def project_copy(tmp_path: Path, stubs: dict[str, str] | None = None) -> Path:
    """Copy `assistant/` into `<tmp>/repo/assistant`, commit it, and add the target files.
    `stubs` replaces scripts of the copy, by name, before the commit."""
    repo = tmp_path / "repo"
    project = repo / "assistant"
    shutil.copytree(PROJECT, project, ignore=SKIP)
    shutil.copy(PROJECT.parent / ".gitignore", repo / ".gitignore")
    for name, text in (stubs or {}).items():
        (project / name).write_text(text)
        (project / name).chmod(0o755)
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
    env: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """Run `project/<name>` with the fakes first on PATH.

    Returns the finished process and every `docker` and `ssh` call it made, each as its argv with
    the program name first. `scenario` is the fake docker's answers (`tests/bin/docker`); `env` is
    added to the caller's environment.
    """
    fake_dir = Path(tempfile.mkdtemp(prefix="fake-", dir=project.parent.parent))
    (fake_dir / "scenario.json").write_text(json.dumps(scenario or []))
    home = fake_dir / "home"
    home.mkdir()
    ours = (
        "DOCKER_",
        "APP_TAG",
        "COMPOSE_",
        "ASSISTANT_",
        "BACKUP_",
        "RESTIC_",
        "WAIT_",
        "MODEL",
        "CHAT_",
        "TRADER_",
        "EVAL_",
    )
    child = {k: v for k, v in os.environ.items() if not k.startswith(ours)}
    child |= {
        "PATH": f"{FAKE_BIN}{os.pathsep}{os.environ['PATH']}",
        "FAKE_DOCKER_DIR": str(fake_dir),
        "FAKE_SSH_HOME": str(home),
        **(env or {}),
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


def docker_calls(calls: list[list[str]]) -> list[list[str]]:
    return [c for c in calls if c[0] == "docker"]


def compose_calls(calls: list[list[str]], word: str | None = None) -> list[list[str]]:
    """The arguments after `compose --env-file <file>` of each compose call, or of those whose
    subcommand is `word`."""
    found = []
    for c in docker_calls(calls):
        if "compose" in c and "--env-file" in c:
            rest = c[c.index("--env-file") + 2 :]
            if word is None or rest[:1] == [word]:
                found.append(rest)
    return found
