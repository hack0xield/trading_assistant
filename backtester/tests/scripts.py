"""Runs the deploy and ops scripts in a git copy of the project with a fake `docker` and `ssh`.

Nothing here touches the real Docker daemon or the server (B0-deploy-skeleton plan 1.7).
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
    "test-results",
    "playwright-report",
)
COMMON = f"API_PORT=8000\nWAIT_TIMEOUT=300\nMT5_LOGIN=5012345\nMT5_PASSWORD={PASSWORD}\n"
TARGETS = {
    "local": "DOCKER_CONTEXT=default\n" + COMMON + "MT5_SERVER=MetaQuotes-Demo\n",
    "server": "DOCKER_CONTEXT=server\nSSH_TARGET=vultr-trading-app\n"
    + COMMON
    + "MT5_SERVER=MetaQuotes-Demo\n",
}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def project_copy(tmp_path: Path) -> Path:
    """Copy `backtester/` into `<tmp>/repo/backtester`, commit it, and add the target files."""
    repo = tmp_path / "repo"
    project = repo / "backtester"
    shutil.copytree(PROJECT, project, ignore=SKIP)
    shutil.copy(PROJECT.parent / ".gitignore", repo / ".gitignore")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "copy")
    for target, text in TARGETS.items():
        path = project / "deploy" / "targets" / f"{target}.env"
        path.write_text(text)
        path.chmod(0o600)
    return project


def run_script(
    project: Path,
    name: str,
    *args: str,
    scenario: list[dict] | None = None,
    home: Path | None = None,
    path_first: Path | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """Run `project/<name>` with the fakes first on PATH.

    Returns the finished process and every `docker` and `ssh` call it made, each as its argv with
    the program name first. `scenario` is the fake docker's answers (`tests/bin/docker`); `home` is
    the fake server's home folder for `ssh` (a fresh empty one by default). `path_first` is a
    folder put on PATH before the fakes, for a wrapper around one of them.
    """
    fake_dir = Path(tempfile.mkdtemp(prefix="fake-", dir=project.parent.parent))
    (fake_dir / "scenario.json").write_text(json.dumps(scenario or []))
    if home is None:
        home = fake_dir / "home"
        home.mkdir()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("MT5_", "DOCKER_", "APP_TAG", "MT5_TAG", "API_", "COMPOSE_"))
    }
    path = f"{FAKE_BIN}{os.pathsep}{os.environ['PATH']}"
    if path_first is not None:
        path = f"{path_first}{os.pathsep}{path}"
    env |= {
        "PATH": path,
        "FAKE_DOCKER_DIR": str(fake_dir),
        "FAKE_SSH_HOME": str(home),
    }
    result = subprocess.run(
        [str(project / name), *args],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    calls_file = fake_dir / "calls.jsonl"
    lines = calls_file.read_text().splitlines() if calls_file.exists() else []
    return result, [json.loads(line) for line in lines]
