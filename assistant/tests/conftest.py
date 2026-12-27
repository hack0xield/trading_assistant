import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True, scope="session")
def budget_default_env() -> Iterator[None]:
    """The service does not start without a default budget (`A1-runtime-limits` AC-7). Session
    scope, so it is set before a module's fixtures build the app."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TRADER_MONTHLY_BUDGET_USD", "200")
        yield


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A copy of the package and its check script, for a test that plants a fault in it."""
    for name in ["pyproject.toml", "uv.lock", "check.sh"]:
        shutil.copy(PROJECT / name, tmp_path)
    shutil.copytree(PROJECT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


@pytest.fixture
def run_in() -> Callable[..., subprocess.CompletedProcess[str]]:
    """Runs a command in a project copy, on this environment's tools and the copy's sources."""

    def run(project: Path, *command: str | Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            command,
            cwd=project,
            env={
                **os.environ,
                "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
                "PYTHONPATH": str(project / "src"),
                "UV_PROJECT_ENVIRONMENT": sys.prefix,
                "UV_NO_SYNC": "1",
            },
            capture_output=True,
            text=True,
        )

    return run
