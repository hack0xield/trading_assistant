"""The backup job (A0-skeleton AC-33–AC-35, AC-41)."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from assistant.entrypoints import backup
from assistant.entrypoints.backup import BackupError, Job

BIN = Path(__file__).resolve().parent / "bin"
NOW = datetime(2026, 1, 10, 12, tzinfo=UTC)
SUMMARY = json.dumps({"message_type": "summary", "snapshot_id": "ab12cd34"})


class Restic:
    """A runner that records each call and answers by the first word of its arguments."""

    def __init__(self, **answers: tuple[int, str, str]) -> None:
        self.calls: list[list[str]] = []
        self.answers = answers

    def __call__(self, argv):
        self.calls.append(list(argv))
        default = (0, SUMMARY, "") if argv[1] == "backup" else (0, "", "")
        code, out, err = self.answers.get(argv[1], default)
        return subprocess.CompletedProcess(argv, code, out, err)

    def words(self) -> list[str]:
        return [c[1] for c in self.calls]


class Clock:
    def __init__(self) -> None:
        self.at = datetime(2026, 1, 10, 0, tzinfo=UTC)
        self.waits: list[float] = []

    def now(self) -> datetime:
        return self.at

    def wait(self, seconds: float) -> bool:
        self.waits.append(seconds)
        self.at += timedelta(seconds=seconds)
        return False


@pytest.fixture
def job(tmp_path: Path) -> Job:
    db = tmp_path / "db" / "assistant.sqlite3"
    db.parent.mkdir()
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("CREATE TABLE t (x)")
        conn.execute("INSERT INTO t VALUES (1)")
    return Job(restic="restic", db_path=db, work_dir=tmp_path / "work")


def lines(capsys: pytest.CaptureFixture[str]) -> list[dict]:
    return [json.loads(x) for x in capsys.readouterr().out.splitlines()]


def test_backup_snapshots_a_copy_of_the_store_and_forgets_old_ones(job: Job) -> None:
    job.run = restic = Restic()

    assert job.backup() == "ab12cd34"

    assert restic.words() == ["cat", "backup", "forget"]
    # A fixed host, so the retention spans every container that backs up: the `backup` service
    # after a redeploy and each `./backup.sh` run get a new container ID as their hostname.
    assert restic.calls[1][2:] == ["--json", "--host", "assistant", str(job.work_dir / "db")]
    # One group for all snapshots, an empty argument, so the retention also spans a change of
    # the backed-up paths (D-6).
    assert restic.calls[2][2:] == [
        "--group-by", "",
        "--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "6", "--prune",
    ]  # fmt: skip
    with closing(sqlite3.connect(job.work_dir / "db" / "assistant.sqlite3")) as copy:
        assert copy.execute("SELECT x FROM t").fetchall() == [(1,)]
        assert copy.execute("PRAGMA integrity_check").fetchall() == [("ok",)]


def test_a_missing_repository_is_created(job: Job) -> None:
    job.run = restic = Restic(cat=(10, "", "no repository"))

    job.backup()

    assert restic.words() == ["cat", "init", "backup", "forget"]


def test_another_open_error_fails_the_backup(job: Job) -> None:
    job.run = restic = Restic(cat=(1, "", "wrong password\nfatal"))

    with pytest.raises(BackupError, match="fatal"):
        job.backup()

    assert restic.words() == ["cat"]


def test_a_failed_backup_logs_one_json_line_and_forgets_nothing(
    job: Job, capsys: pytest.CaptureFixture[str]
) -> None:
    job.run = restic = Restic(backup=(1, "", "disk full"))

    assert job.scheduled(lambda: NOW) is False

    (line,) = lines(capsys)
    assert line["time"] == "2026-01-10T12:00:00Z"
    assert (line["event"], line["result"], line["snapshot"]) == ("backup", "failed", None)
    assert line["error"] == "restic backup exited 1: disk full"
    assert "forget" not in restic.words()


@pytest.mark.parametrize("fault", ["restic", "unexpected"])
def test_after_a_failed_backup_the_next_day_still_runs(
    job: Job, capsys: pytest.CaptureFixture[str], fault: str
) -> None:
    job.run = Restic(backup=(1, "", "boom"))
    if fault == "unexpected":
        job.work_dir.mkdir()
        job.copy_dir.write_text("not a folder")  # copy_dir.mkdir raises OSError
    clock = Clock()

    backup.serve(job, clock.now, threading.Event(), clock.wait, max_backups=2)

    logged = lines(capsys)
    assert [x["result"] for x in logged] == ["failed", "failed"]
    assert [x["time"][:10] for x in logged] == ["2026-01-10", "2026-01-11"]


def test_the_loop_waits_until_03_30_kyiv_and_beats_at_most_60_s_apart(job: Job) -> None:
    job.run = Restic()
    clock = Clock()

    backup.serve(job, clock.now, threading.Event(), clock.wait, max_backups=1)

    assert max(clock.waits) <= 60
    assert sum(clock.waits) == 5400  # 00:00 UTC -> 01:30 UTC
    assert job.heartbeat.exists()


def test_the_heartbeat_is_touched_while_a_backup_runs(
    job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backup, "HEARTBEAT_EVERY", 0.001)
    inner = Restic()
    beats: list[int] = []
    five = threading.Event()

    def touch() -> None:
        beats.append(1)
        if len(beats) >= 5:
            five.set()

    def slow(argv):
        if argv[1] == "backup":
            assert five.wait(5), "no 5 heartbeats while the backup ran"
        return inner(argv)

    job.run = slow
    job.touch = touch

    assert job.scheduled(lambda: NOW)


def test_the_repository_is_created_at_start(job: Job) -> None:
    job.run = restic = Restic(cat=(10, "", "no repository"))

    backup.serve(job, lambda: NOW, threading.Event(), lambda s: True)

    assert restic.words() == ["cat", "init"]


def test_a_failed_open_at_start_is_logged_and_the_loop_goes_on(
    job: Job, capsys: pytest.CaptureFixture[str]
) -> None:
    job.run = restic = Restic(cat=(1, "", "wrong password\nfatal"))
    clock = Clock()

    backup.serve(job, clock.now, threading.Event(), clock.wait, max_backups=1)

    assert [(x["event"], x["result"]) for x in lines(capsys)] == [
        ("open", "failed"),
        ("backup", "failed"),
    ]
    assert restic.words() == ["cat", "cat"]


def test_health_follows_the_heartbeat_age(job: Job) -> None:
    assert backup.health(job) == 1
    job.touch()
    mtime = job.heartbeat.stat().st_mtime
    assert backup.health(job, now=mtime + 179) == 0
    assert backup.health(job, now=mtime + 180) == 1


def test_status_prints_the_last_snapshot_or_none(
    job: Job, capsys: pytest.CaptureFixture[str]
) -> None:
    job.run = Restic(snapshots=(0, "[]", ""))
    assert backup.status(job) == 0
    assert capsys.readouterr().out == "none\n"

    snaps = [{"time": "2026-01-10T03:30:01.5+02:00", "short_id": "ab12cd34", "id": "ab12cd34ff"}]
    job.run = Restic(snapshots=(0, json.dumps(snaps), ""), stats=(0, '{"total_size": 4096}', ""))
    assert backup.status(job) == 0
    assert capsys.readouterr().out == "last 2026-01-10T01:30:01.500Z ab12cd34 4096\n"


def test_once_prints_the_snapshot_and_size(job: Job, capsys: pytest.CaptureFixture[str]) -> None:
    job.run = Restic(stats=(0, '{"total_size": 77}', ""))

    assert backup.once(job, lambda: NOW) == 0

    assert capsys.readouterr().out == "snapshot ab12cd34, repository 77\n"


def test_once_failure_exits_1_with_the_error(job: Job, capsys: pytest.CaptureFixture[str]) -> None:
    job.run = Restic(backup=(1, "", "disk full"))

    assert backup.once(job, lambda: NOW) == 1

    assert "disk full" in capsys.readouterr().err


def test_restore_verifies_and_checks_integrity(
    job: Job, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "restored"

    def run(argv):
        assert argv[1:] == ["restore", "latest", "--target", str(target), "--verify"]
        out = target / "tmp" / "backup" / "db"
        out.mkdir(parents=True)
        shutil.copy(job.db_path, out / job.db_path.name)
        return subprocess.CompletedProcess(argv, 0, "", "")

    job.run = run

    assert backup.restore(job, "latest", target) == 0

    out = capsys.readouterr().out
    assert "restore ok" in out and "integrity_check ok" in out


def test_restore_fails_on_a_corrupt_database(job: Job, tmp_path: Path) -> None:
    target = tmp_path / "restored"

    def run(argv):
        out = target / "db"
        out.mkdir(parents=True)
        (out / job.db_path.name).write_bytes(b"not a database" * 100)
        return subprocess.CompletedProcess(argv, 0, "", "")

    job.run = run

    assert backup.restore(job, "latest", target) == 1


@pytest.mark.slow
def test_entrypoint_with_the_fake_restic(tmp_path: Path, job: Job) -> None:
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "scenario.json").write_text(
        json.dumps(
            [
                {"match": ["backup"], "stdout": SUMMARY + "\n"},
                {"match": ["stats"], "stdout": '{"total_size": 5}'},
            ]
        )
    )
    env = {
        **os.environ,
        "ASSISTANT_RESTIC": str(BIN / "restic"),
        "FAKE_RESTIC_DIR": str(fake),
        "ASSISTANT_DB": str(job.db_path),
        "ASSISTANT_BACKUP_WORK": str(job.work_dir),
    }

    done = subprocess.run(
        [sys.executable, "-m", "assistant.entrypoints.backup", "--once"],
        env=env,
        capture_output=True,
        text=True,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout == "snapshot ab12cd34, repository 5\n"
    calls = [json.loads(x) for x in (fake / "calls.jsonl").read_text().splitlines()]
    assert [c[1] for c in calls] == ["cat", "backup", "forget", "stats"]
