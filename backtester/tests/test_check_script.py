import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent

CHECKS = ["ruff-check", "ruff-format", "lint-imports", "pytest"]

PLANTED = {
    "ruff-check": ("src/backtester/domain/planted.py", "import os\n"),
    "ruff-format": ("src/backtester/domain/planted.py", "NAME = 'single quotes'\n"),
    "lint-imports": (
        "src/backtester/domain/planted.py",
        "import backtester.app\n\nLAYER = backtester.app\n",
    ),
    "pytest": ("tests/test_planted.py", "def test_planted() -> None:\n    assert 1 == 2\n"),
}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    for name in ["pyproject.toml", "uv.lock", "check.sh"]:
        shutil.copy(PROJECT / name, tmp_path)
    shutil.copytree(PROJECT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def run_check_script(project: Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [project / "check.sh"],
        cwd=cwd,
        env={
            **os.environ,
            "PYTHONPATH": str(project / "src"),
            "UV_PROJECT_ENVIRONMENT": sys.prefix,
            "UV_NO_SYNC": "1",
        },
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("failing", CHECKS)
def test_stops_at_the_first_failed_check(project: Path, failing: str) -> None:
    path, content = PLANTED[failing]
    planted = project / path
    planted.parent.mkdir(exist_ok=True)
    planted.write_text(content)

    result = run_check_script(project, cwd=project.parent)

    lines = result.stdout.splitlines()
    position = CHECKS.index(failing)
    assert result.returncode == 1, result.stdout + result.stderr
    assert lines[:position] == [f"ok   {name}" for name in CHECKS[:position]]
    assert lines[-1] == f"FAIL {failing}"
    assert len(lines) > position + 1, "the failed check's output is missing"
    for later in CHECKS[position + 1 :]:
        assert f"ok   {later}" not in lines
        assert f"FAIL {later}" not in lines
