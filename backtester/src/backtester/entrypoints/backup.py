"""The `backup` service: one `restic` snapshot a day at 03:00 Kyiv time (B1-run-store AC-41,
AC-42, AC-43, AC-47, D-10).

`python -m backtester.entrypoints.backup` runs the loop. It copies the SQLite database with
SQLite's backup API (a file copy of a live database can be torn), backs up the run folders, the
dataset versions, the price cache, the saved strategy configs and that copy, and prunes old
snapshots. One JSON line per backup goes to stdout; a failed backup is logged and the next
day's still runs.

Flags: `--once` (one backup now), `--status`, `--health` (the loop touched its heartbeat within
180 s), `--restore <snapshot|latest> <dir>`.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from backtester.adapters.mt5.client import clean
from backtester.app.backup_schedule import next_backup
from backtester.domain.market.broker import iso_utc
from backtester.entrypoints import cli, cli_data

HEARTBEAT_EVERY = 60.0  # seconds, at most, while it sleeps
HEALTHY_WITHIN = 180.0  # seconds
NO_REPOSITORY = 10  # `restic cat config` exit code: the repository does not exist
KEEP = ("--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "6")  # AC-43
EXCLUDES = ("--exclude", ".partial", "--exclude", "*.tmp")  # AC-42
# restic records the hostname, a new container ID for the `backup` service after each redeploy
# and for each `./backup.sh` run, and `forget` groups by host and paths by default, so AC-43's
# retention never spanned containers (A0-skeleton D-6). Snapshots now carry a fixed host, and
# `forget` puts all of the repository's snapshots in one group (an empty `--group-by`), so those
# older containers took, or of an older set of paths, are pruned too (AC-60).
HOST = ("--host", "backtester")
GROUP = ("--group-by", "")
USAGE = (
    "usage: python -m backtester.entrypoints.backup "
    "[--once | --status | --health | --restore <snapshot|latest> <dir>]"
)

Run = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


class BackupError(Exception):
    """A backup step failed. One line of text."""


def run_command(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(argv), capture_output=True, text=True, check=False)


def log(event: str, now: datetime, **fields: object) -> None:
    line = {"time": iso_utc(now), "event": event} | fields
    print(json.dumps(line, ensure_ascii=False), flush=True)


def _tail(text: str) -> str:
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    return clean(lines[-1] if lines else "no output")


@dataclass
class Job:
    restic: str
    runs_dir: Path
    datasets_dir: Path
    cache_dir: Path
    saved_dir: Path  # saved strategy configs (B4-launcher AC-36)
    db_path: Path
    work_dir: Path  # `<work_dir>/db` holds the database copy; `<work_dir>/heartbeat`
    run: Run = run_command

    @property
    def heartbeat(self) -> Path:
        return self.work_dir / "heartbeat"

    @property
    def copy_dir(self) -> Path:
        return self.work_dir / "db"

    def restic_run(self, *args: str) -> subprocess.CompletedProcess[str]:
        try:
            return self.run([self.restic, *args])
        except OSError as e:
            raise BackupError(f"restic: {clean(str(e))}") from e

    def restic_ok(self, *args: str) -> str:
        done = self.restic_run(*args)
        if done.returncode != 0:
            raise BackupError(f"restic {args[0]} exited {done.returncode}: {_tail(done.stderr)}")
        return done.stdout

    def open_repository(self) -> None:
        """Opens the repository, or creates it when it does not exist."""
        done = self.restic_run("cat", "config")
        if done.returncode == 0:
            return
        if done.returncode != NO_REPOSITORY:
            raise BackupError(f"restic cat exited {done.returncode}: {_tail(done.stderr)}")
        self.restic_ok("init")

    def copy_database(self) -> None:
        self.copy_dir.mkdir(parents=True, exist_ok=True)
        target = self.copy_dir / self.db_path.name
        target.unlink(missing_ok=True)
        try:
            source = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
            try:
                dest = sqlite3.connect(target)
                try:
                    source.backup(dest)
                finally:
                    dest.close()
            finally:
                source.close()
        except sqlite3.Error as e:
            raise BackupError(f"database copy: {clean(str(e))}") from e

    def backup(self) -> str:
        """One snapshot, then the prune; returns the snapshot ID."""
        self.open_repository()
        self.copy_database()
        out = self.restic_ok(
            "backup",
            "--json",
            *HOST,
            *EXCLUDES,
            str(self.runs_dir),
            str(self.datasets_dir),
            str(self.cache_dir),
            str(self.saved_dir),
            str(self.copy_dir),
        )
        snapshot = None
        for text in out.splitlines():
            try:
                message = json.loads(text)
            except ValueError:
                continue
            if isinstance(message, dict) and message.get("message_type") == "summary":
                snapshot = str(message.get("snapshot_id", ""))
        if not snapshot:
            raise BackupError("restic backup printed no snapshot")
        self.restic_ok("forget", *GROUP, *KEEP, "--prune")
        return snapshot

    def repository_bytes(self) -> int:
        out = self.restic_ok("stats", "--json", "--mode", "raw-data")
        try:
            return int(json.loads(out)["total_size"])
        except (ValueError, KeyError, TypeError) as e:
            raise BackupError("restic stats printed no size") from e

    def scheduled(self, now: Callable[[], datetime]) -> bool:
        """One backup and its log line (AC-47); True when it succeeded."""
        start = now()
        began = time.monotonic()
        try:
            with self.beating():
                snapshot = self.backup()
        except Exception as e:  # noqa: BLE001 - any failure is logged and the loop goes on
            error = str(e) if isinstance(e, BackupError) else f"{type(e).__name__}: {clean(str(e))}"
            log(
                "backup",
                start,
                result="failed",
                snapshot=None,
                duration_s=round(time.monotonic() - began, 1),
                error=error,
            )
            return False
        log(
            "backup",
            start,
            result="ok",
            snapshot=snapshot,
            duration_s=round(time.monotonic() - began, 1),
            error=None,
        )
        return True

    @contextmanager
    def beating(self) -> Iterator[None]:
        """Touches the heartbeat every `HEARTBEAT_EVERY` seconds from a thread while a backup runs
        (D-10: healthy while the loop runs)."""
        done = threading.Event()

        def beat() -> None:
            while not done.wait(HEARTBEAT_EVERY):
                self.touch()

        thread = threading.Thread(target=beat, daemon=True)
        thread.start()
        try:
            yield
        finally:
            done.set()
            thread.join()

    def touch(self) -> None:
        try:
            self.work_dir.mkdir(parents=True, exist_ok=True)
            self.heartbeat.touch()
        except OSError:
            pass  # the health check reports it

    def last_snapshot(self) -> tuple[datetime, str] | None:
        out = self.restic_ok("snapshots", "--json", "--latest", "1")
        try:
            found = json.loads(out)
            last = max(found, key=lambda s: s["time"])
            return datetime.fromisoformat(last["time"]), str(last.get("short_id") or last["id"][:8])
        except (ValueError, KeyError, TypeError) as e:
            if out.strip() in ("", "null", "[]"):
                return None
            raise BackupError("restic snapshots printed an unreadable list") from e


def serve(
    job: Job,
    now: Callable[[], datetime],
    stop: threading.Event,
    wait: Callable[[float], bool] | None = None,
    max_backups: int | None = None,
) -> None:
    """Backs up at each due time until `stop` is set (or `max_backups`, for tests). It touches the
    heartbeat at most `HEARTBEAT_EVERY` seconds apart while it waits. `wait(seconds)` returns True
    when the loop should stop."""
    wait = wait or stop.wait
    done = 0
    job.touch()
    # Created now, not at the first backup, so `--status` reads `none` right after a deploy (AC-48).
    try:
        job.open_repository()
    except Exception as e:  # noqa: BLE001 - logged; each scheduled backup opens it again
        error = str(e) if isinstance(e, BackupError) else f"{type(e).__name__}: {clean(str(e))}"
        log("open", now(), result="failed", error=error)
    while not stop.is_set() and (max_backups is None or done < max_backups):
        due = next_backup(now())
        while True:
            job.touch()
            seconds = (due - now()).total_seconds()
            if seconds <= 0:
                break
            if wait(min(seconds, HEARTBEAT_EVERY)):
                return
        job.scheduled(now)
        done += 1


def health(job: Job, now: float | None = None) -> int:
    try:
        age = (time.time() if now is None else now) - job.heartbeat.stat().st_mtime
    except OSError:
        return 1
    return 0 if age < HEALTHY_WITHIN else 1


def status(job: Job) -> int:
    try:
        last = job.last_snapshot()
        if last is None:
            print("none")
            return 0
        size = job.repository_bytes()
    except BackupError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(f"last {iso_utc(last[0])} {last[1]} {size}")
    return 0


def once(job: Job, now: Callable[[], datetime]) -> int:
    try:
        snapshot = job.backup()
        size = job.repository_bytes()
    except BackupError as e:
        log("backup", now(), result="failed", snapshot=None, duration_s=0, error=str(e))
        print(str(e), file=sys.stderr)
        return 1
    print(f"snapshot {snapshot}, repository {size}")
    return 0


def restore(job: Job, snapshot: str, target: Path) -> int:
    """A tried restore: `restic restore --verify`, then SQLite's integrity check on the copy."""
    try:
        job.restic_ok("restore", snapshot, "--target", str(target), "--verify")
    except BackupError as e:
        print(f"restore failed: {e}", file=sys.stderr)
        return 1
    print(f"restore ok: snapshot {clean(snapshot)} verified in {clean(str(target))}")
    found = sorted(target.rglob(job.db_path.name))
    if not found:
        print(f"integrity_check failed: no {job.db_path.name} in the snapshot", file=sys.stderr)
        return 1
    try:
        conn = sqlite3.connect(f"file:{found[0]}?mode=ro", uri=True)
        try:
            rows = [r[0] for r in conn.execute("PRAGMA integrity_check")]
        finally:
            conn.close()
    except sqlite3.Error as e:
        print(f"integrity_check failed: {clean(str(e))}", file=sys.stderr)
        return 1
    print(f"integrity_check {', '.join(rows)}")
    return 0 if rows == ["ok"] else 1


def make_job() -> Job:
    return Job(
        restic=os.environ.get("BT_RESTIC") or "restic",
        runs_dir=cli._env_path("BT_RUNS_DIR", "runs").resolve(),
        datasets_dir=cli_data.datasets_dir().resolve(),
        cache_dir=cli._env_path("BT_CACHE_DIR", "data/price-cache").resolve(),
        saved_dir=cli._env_path("BT_SAVED_STRATEGIES_DIR", "data/saved-strategies").resolve(),
        db_path=cli._db_path().resolve(),
        work_dir=Path(os.environ.get("BT_BACKUP_DIR") or "/tmp/backup"),
    )


def main(argv: list[str] | None = None, now: Callable[[], datetime] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    clock = now or (lambda: datetime.now(UTC))
    job = make_job()
    if args == ["--health"]:
        return health(job)
    if args == ["--status"]:
        return status(job)
    if args == ["--once"]:
        return once(job, clock)
    if len(args) == 3 and args[0] == "--restore":
        return restore(job, args[1], Path(args[2]))
    if args:
        print(USAGE, file=sys.stderr)
        return 2
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda signum, frame: stop.set())
    log("start", clock(), repository=os.environ.get("RESTIC_REPOSITORY"))
    try:
        serve(job, clock, stop)
    finally:
        shutil.rmtree(job.copy_dir, ignore_errors=True)
    log("stop", clock())
    return 0


if __name__ == "__main__":
    sys.exit(main())
