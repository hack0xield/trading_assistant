"""`conftest._sweep_stale` removes the RAM folders of ended pytest processes and keeps the rest."""

import os
from pathlib import Path

from conftest import _sweep_stale

ENDED_PID = 2**22 + 1  # above Linux's highest process ID


def test_only_the_folders_of_ended_pytest_processes_are_removed(tmp_path: Path) -> None:
    ended = tmp_path / f"pytest-asst-{ENDED_PID}-abc"
    kept = [
        tmp_path / f"pytest-asst-{os.getpid()}-abc",
        tmp_path / f"pytest-bt-{ENDED_PID}-abc",
        tmp_path / "pytest-asst-notes",
    ]
    for folder in [ended, *kept]:
        folder.mkdir()
        (folder / "file").write_text("x")

    _sweep_stale(str(tmp_path))

    assert not ended.exists()
    assert all((folder / "file").exists() for folder in kept)
