"""Deleting a stored run: its row in the run index and its folder, for good (B2-run-panels
AC-39–AC-41, AC-52, D-5).

One SQLite transaction removes the index row and renames the folder into `<root>/.partial/`,
which nothing reads, and commits only after the rename; then the folder is removed. A failure
before the commit leaves the run as it was; a failure after it leaves a folder in `.partial/`
that the next delete of that ID removes (6.13).
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import threading
from pathlib import Path

from backtester.adapters.storage.run_files import STAGING

# One delete at a time in the process, of a run or of a config with its runs (B2-run-panels
# 6.10, B6-open-access 1.3).
DELETES = threading.Lock()


class RunRunning(Exception):
    """The run is still running, so it is not deleted (B3-live-runner AC-47)."""

    def __init__(self, run_id: str) -> None:
        super().__init__(run_id)
        self.run_id = run_id


class DeleteFailed(Exception):
    """Removing a run failed; `reason` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def delete_run(runs_root: Path, index_path: Path, run_id: str) -> bool:
    """Delete the run `run_id`, an ID that passed `is_run_id`; False when no run is stored under
    it, after removing what an earlier failed delete left in `.partial/` (AC-52). Raises
    `DeleteFailed` when the index or a file can't be changed (AC-41), and `RunRunning` for a run
    the index says is running (B3-live-runner AC-47)."""
    folder = runs_root / run_id
    leftover = runs_root / STAGING / run_id
    if not folder.is_dir():
        if leftover.is_dir():
            _remove(leftover)
        return False
    try:
        # mode=rw: a missing index is an error, not a new empty file.
        db = sqlite3.connect(
            f"{index_path.resolve().as_uri()}?mode=rw", uri=True, timeout=5.0, isolation_level=None
        )
    except sqlite3.Error as e:
        raise DeleteFailed(f"run index: {e}") from e
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            row = db.execute("SELECT run_status FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if row is not None and row[0] == "running":
                raise RunRunning(run_id)
            db.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
            leftover.parent.mkdir(exist_ok=True)
            os.rename(folder, leftover)
        except BaseException:
            db.execute("ROLLBACK")
            raise
        try:
            db.execute("COMMIT")
        except BaseException:
            os.rename(leftover, folder)
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
    except (OSError, sqlite3.Error) as e:
        raise DeleteFailed(str(e)) from e
    finally:
        db.close()
    _remove(leftover)
    return True


def _remove(folder: Path) -> None:
    try:
        shutil.rmtree(folder)
    except OSError as e:
        raise DeleteFailed(str(e)) from e
