import itertools
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.slow

PROJECT = Path(__file__).resolve().parent.parent

LAYERS = ["entrypoints", "adapters", "app", "domain"]
INWARD = list(itertools.combinations(LAYERS, 2))
OUTWARD = [(inner, outer) for outer, inner in INWARD]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    shutil.copy(PROJECT / "pyproject.toml", tmp_path)
    shutil.copytree(PROJECT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def lint_imports(project: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["lint-imports", "--no-cache"],
        cwd=project,
        env={**os.environ, "PYTHONPATH": str(project / "src")},
        capture_output=True,
        text=True,
    )


def plant_import(project: Path, importer: str, imported: str) -> None:
    module = project / "src" / "backtester" / importer / "planted.py"
    module.write_text(f"import backtester.{imported}\n")


def test_unchanged_copy_passes(project: Path) -> None:
    result = lint_imports(project)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(("importer", "imported"), OUTWARD)
def test_outward_import_fails(project: Path, importer: str, imported: str) -> None:
    plant_import(project, importer, imported)

    result = lint_imports(project)

    assert result.returncode != 0
    assert f"backtester.{importer}.planted -> backtester.{imported}" in result.stdout


@pytest.mark.parametrize(("importer", "imported"), INWARD)
def test_inward_import_passes(project: Path, importer: str, imported: str) -> None:
    plant_import(project, importer, imported)

    result = lint_imports(project)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("path", ["utils/__init__.py", "utils.py"])
def test_module_beside_the_layers_fails(project: Path, path: str) -> None:
    planted = project / "src" / "backtester" / path
    planted.parent.mkdir(exist_ok=True)
    planted.touch()

    result = lint_imports(project)

    assert result.returncode != 0
    assert "backtester.utils" in result.stdout
