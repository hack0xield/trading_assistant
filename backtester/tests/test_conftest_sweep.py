"""`conftest._sweep_stale` removes the RAM folders of ended pytest processes and keeps live ones."""

import os
import subprocess
import sys
import time
from pathlib import Path

from conftest import _sweep_stale


def test_sweep_removes_only_folders_of_ended_processes(tmp_path: Path) -> None:
    ended = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"],
                           capture_output=True, text=True, check=True)  # fmt: skip
    names = {
        "dead": f"pytest-bt-{ended.stdout.strip()}-a",
        "live": f"pytest-bt-{os.getpid()}-b",
        "old": "pytest-bt-oldname1",
        "new": "pytest-bt-newname1",
        "other": "tmpkeepme",
    }
    for name in names.values():
        (tmp_path / name).mkdir()
        (tmp_path / name / "file").write_text("x")
    hour_ago = time.time() - 3700
    os.utime(tmp_path / names["old"], (hour_ago, hour_ago))

    _sweep_stale(str(tmp_path))

    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [names["live"], names["new"], names["other"]]
    )
