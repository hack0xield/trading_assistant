"""Renaming a stored run to a saved config: its `record.json` and its row in the run index
(run-origin-2026-12-13 AC-14, AC-26, D-3, 7.1).

One SQLite transaction replaces the index row (and the name of a live or signal run's
`live_runs` row), then `record.json` is replaced whole from a temp file in the run folder, and the
transaction commits only after that. A running run writes its record and index row under the same
write lock (`BEGIN IMMEDIATE`), so it keeps the new name (B3-live-events 6.8). A failure before
the commit rolls back and leaves the old `record.json`. The worker calls this too, so the module
imports no `pyarrow`.
"""

from __future__ import annotations

import dataclasses
import json
import os
import sqlite3
from pathlib import Path

from backtester.adapters.storage.run_index import COLUMNS
from backtester.domain.runs.index import NotIndexable, index_row
from backtester.domain.runs.origin import renamed_record

TEMP = ".record.json.tmp"


class RenameFailed(Exception):
    """Renaming a run failed; `reason` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _json_text(obj: object) -> str:
    # The form of `run_files.json_text`, which this module can't import (it loads pyarrow).
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    found = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?"
    return db.execute(found, (name,)).fetchone() is not None


def rename_run(runs_root: Path, index_path: Path, run_id: str, name: str) -> bool:
    """Rename the run `run_id`, an ID that passed `is_run_id`, to the config `name`; False when
    no run is stored under it. Raises `RenameFailed` when the record, the index or a file can't
    be read or changed; the run then keeps its record and index row."""
    folder = runs_root / run_id
    record_path, temp = folder / "record.json", folder / TEMP
    if not folder.is_dir():
        return False
    try:
        # mode=rw: a missing index is an error, not a new empty file.
        db = sqlite3.connect(
            f"{index_path.resolve().as_uri()}?mode=rw", uri=True, timeout=5.0, isolation_level=None
        )
    except sqlite3.Error as e:
        raise RenameFailed(f"run index: {e}") from e
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            try:
                old = record_path.read_text(encoding="utf-8")
            except FileNotFoundError:  # deleted since the check above
                db.execute("ROLLBACK")
                return False
            renamed = renamed_record(json.loads(old), name)
            metrics = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))
            row = dataclasses.astuple(index_row(run_id, renamed, metrics))
            marks = ",".join("?" * len(row))
            db.execute(f"INSERT OR REPLACE INTO runs ({COLUMNS}) VALUES ({marks})", row)
            if _has_table(db, "live_runs"):  # a live or signal run resumes under the name
                db.execute("UPDATE live_runs SET name = ? WHERE run_id = ?", (name, run_id))
            temp.write_text(_json_text(renamed), encoding="utf-8")
            os.replace(temp, record_path)
        except BaseException:
            db.execute("ROLLBACK")
            temp.unlink(missing_ok=True)
            raise
        try:
            db.execute("COMMIT")
        except BaseException:
            temp.write_text(old, encoding="utf-8")
            os.replace(temp, record_path)
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, NotIndexable) as e:
        raise RenameFailed(str(e)) from e
    finally:
        db.close()
    return True
