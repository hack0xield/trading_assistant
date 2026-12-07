import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent

CHECKS = ["ruff-check", "ruff-format", "lint-imports", "pytest", "web"]

PLANTED = {
    "ruff-check": ("src/backtester/domain/planted.py", "import os\n"),
    "ruff-format": ("src/backtester/domain/planted.py", "NAME = 'single quotes'\n"),
    "lint-imports": (
        "src/backtester/domain/planted.py",
        "import backtester.app\n\nLAYER = backtester.app\n",
    ),
    "pytest": ("tests/test_planted.py", "def test_planted() -> None:\n    assert 1 == 2\n"),
    "web": ("web/src/planted.ts", 'export const planted: number = "not a number";\n'),
}
PASSING_TEST = ("tests/test_ok.py", "def test_ok() -> None:\n    assert True\n")


@pytest.fixture
def project(tmp_path: Path) -> Path:
    for name in ["pyproject.toml", "uv.lock", "check.sh"]:
        shutil.copy(PROJECT / name, tmp_path)
    shutil.copytree(PROJECT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    skip = shutil.ignore_patterns("node_modules", "dist", "test-results", "playwright-report")
    shutil.copytree(PROJECT / "web", tmp_path / "web", ignore=skip)
    (tmp_path / "web" / "node_modules").symlink_to(PROJECT / "web" / "node_modules")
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
    if CHECKS.index(failing) > CHECKS.index("pytest"):
        ok_path, ok_content = PASSING_TEST
        (project / ok_path).parent.mkdir(exist_ok=True)
        (project / ok_path).write_text(ok_content)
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


def test_web_check_needs_node_modules(project: Path) -> None:
    """B1-minimal-chart plan 1.17: check-only, so it never installs anything itself."""
    (project / "web" / "node_modules").unlink()
    ok_path, ok_content = PASSING_TEST
    (project / ok_path).parent.mkdir(exist_ok=True)
    (project / ok_path).write_text(ok_content)

    result = run_check_script(project, cwd=project)

    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines()[-2:] == ["run npm ci in web/", "FAIL web"]
    assert not (project / "web" / "node_modules").exists()


def test_all_checks_pass_on_a_clean_copy(project: Path) -> None:
    ok_path, ok_content = PASSING_TEST
    (project / ok_path).parent.mkdir(exist_ok=True)
    (project / ok_path).write_text(ok_content)

    result = run_check_script(project, cwd=project)

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == [f"ok   {name}" for name in CHECKS]
