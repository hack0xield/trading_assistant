"""`domain` and `app` may not read the clock or global randomness (B1-walking-skeleton AC-33).

Each case plants a module in a copy of the project and runs ruff there, as `./check.sh` does.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.slow

PROJECT = Path(__file__).resolve().parent.parent

BANNED = {
    "import_time": "import time\n\nX = time.time()\n",
    "from_time": "from time import monotonic\n\nX = monotonic()\n",
    "import_random": "import random\n\nX = random.random()\n",
    "from_random": "from random import Random\n\nX = Random(0)\n",
    "import_secrets": "import secrets\n\nX = secrets.token_hex()\n",
    "import_uuid": "import uuid\n\nX = uuid.uuid4()\n",
    "datetime_now": "from datetime import datetime\n\nX = datetime.now()\n",
    "datetime_now_utc": "from datetime import UTC, datetime\n\nX = datetime.now(UTC)\n",
    "module_now": "import datetime\n\nX = datetime.datetime.now()\n",
    "datetime_utcnow": "from datetime import datetime\n\nX = datetime.utcnow()\n",
    "datetime_today": "from datetime import datetime\n\nX = datetime.today()\n",
    "date_today": "from datetime import date\n\nX = date.today()\n",
}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    shutil.copy(PROJECT / "pyproject.toml", tmp_path)
    shutil.copytree(PROJECT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


def ruff(project: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["ruff", "check", "--no-cache", "."],
        cwd=project,
        env={**os.environ, "PYTHONPATH": str(project / "src")},
        capture_output=True,
        text=True,
    )


def plant(project: Path, layer: str, code: str) -> None:
    (project / "src" / "backtester" / layer / "planted.py").write_text(code)


def test_unchanged_copy_passes(project: Path) -> None:
    result = ruff(project)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("layer", ["domain", "app"])
@pytest.mark.parametrize("case", sorted(BANNED))
def test_banned_in_the_core_fails(project: Path, layer: str, case: str) -> None:
    plant(project, layer, BANNED[case])
    result = ruff(project)
    assert result.returncode != 0
    assert "TID251" in result.stdout
    assert f"src/backtester/{layer}/planted.py" in result.stdout


@pytest.mark.parametrize("layer", ["adapters", "entrypoints"])
@pytest.mark.parametrize("case", sorted(BANNED))
def test_allowed_outside_the_core(project: Path, layer: str, case: str) -> None:
    plant(project, layer, BANNED[case])
    result = ruff(project)
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_fixed_time_is_fine_in_the_core(project: Path) -> None:
    code = "from datetime import UTC, datetime\n\nX = datetime(2025, 1, 1, tzinfo=UTC)\n"
    plant(project, "domain", code)
    result = ruff(project)
    assert result.returncode == 0, result.stdout + result.stderr
