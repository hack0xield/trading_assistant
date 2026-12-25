"""The backup job and the `backup` compose service (B1-run-store AC-41, AC-42, AC-43, AC-47,
D-10, plan 1.10, 1.12)."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from backtester.entrypoints import backup
from backtester.entrypoints.backup import BackupError, Job

PROJECT = Path(__file__).resolve().parent.parent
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
        code, out, err = self.answers.get(argv[1] if argv[1] != "cat" else "cat", (0, "", ""))
        if argv[1] == "backup" and "backup" not in self.answers:
            out = SUMMARY
        return subprocess.CompletedProcess(argv, code, out, err)

    def words(self) -> list[str]:
        return [c[1] for c in self.calls]


@pytest.fixture
def job(tmp_path: Path) -> Job:
    db = tmp_path / "db" / "backtester.sqlite3"
    db.parent.mkdir()
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE t (x)")
    conn.execute("INSERT INTO t VALUES (1)")
    conn.commit()
    conn.close()
    return Job(
        restic="restic",
        runs_dir=tmp_path / "runs",
        datasets_dir=tmp_path / "datasets",
        cache_dir=tmp_path / "cache",
        saved_dir=tmp_path / "saved",
        db_path=db,
        work_dir=tmp_path / "work",
    )


def test_backup_copies_the_database_backs_up_and_prunes(job: Job) -> None:
    job.run = restic = Restic()
    assert job.backup() == "ab12cd34"
    assert restic.words() == ["cat", "backup", "forget"]
    argv = restic.calls[1]
    assert argv[2] == "--json"
    # A fixed host, not the container ID restic would record (A0-skeleton D-6).
    assert argv[3:5] == ["--host", "backtester"]
    assert argv.count("--exclude") == 2
    assert ".partial" in argv and "*.tmp" in argv
    assert argv[-5:] == [
        str(job.runs_dir),
        str(job.datasets_dir),
        str(job.cache_dir),
        str(job.saved_dir),
        str(job.work_dir / "db"),
    ]
    # One group for all snapshots, an empty argument, so those older containers took and those
    # of an older set of paths are pruned too (AC-60, D-6).
    assert restic.calls[2][2:] == [
        "--group-by",
        "",
        "--keep-daily",
        "7",
        "--keep-weekly",
        "4",
        "--keep-monthly",
        "6",
        "--prune",
    ]
    copy = sqlite3.connect(job.work_dir / "db" / "backtester.sqlite3")
    assert copy.execute("SELECT x FROM t").fetchall() == [(1,)]


def test_a_missing_repository_is_created(job: Job) -> None:
    job.run = restic = Restic(cat=(10, "", "no repository"))
    job.backup()
    assert restic.words() == ["cat", "init", "backup", "forget"]


def test_another_open_error_fails_the_backup(job: Job) -> None:
    job.run = restic = Restic(cat=(1, "", "wrong password\nfatal"))
    with pytest.raises(BackupError, match="fatal"):
        job.backup()
    assert restic.words() == ["cat"]


def test_failed_backup_logs_one_json_line_and_is_not_pruned(
    job: Job, capsys: pytest.CaptureFixture[str]
) -> None:
    job.run = restic = Restic(backup=(1, "", "disk full"))
    assert job.scheduled(lambda: NOW) is False
    line = json.loads(capsys.readouterr().out)
    assert line["event"] == "backup" and line["result"] == "failed"
    assert line["error"] == "restic backup exited 1: disk full"
    assert set(line) == {"time", "event", "result", "snapshot", "duration_s", "error"}
    assert "forget" not in restic.words()


def test_success_logs_the_snapshot(job: Job, capsys: pytest.CaptureFixture[str]) -> None:
    job.run = Restic()
    assert job.scheduled(lambda: NOW)
    line = json.loads(capsys.readouterr().out)
    assert (line["result"], line["snapshot"], line["error"]) == ("ok", "ab12cd34", None)
    assert line["time"] == "2026-01-10T12:00:00Z"


def test_a_failed_backup_keeps_the_loop(job: Job) -> None:
    job.run = restic = Restic(backup=(1, "", "boom"))
    clock = [datetime(2026, 1, 10, 0, tzinfo=UTC)]

    def wait(seconds: float) -> bool:
        clock[0] += timedelta(seconds=seconds)
        return False

    backup.serve(job, lambda: clock[0], threading.Event(), wait, max_backups=2)
    assert restic.words().count("backup") == 2


def test_an_unexpected_error_is_logged_and_keeps_the_loop(
    job: Job, capsys: pytest.CaptureFixture[str]
) -> None:
    job.run = restic = Restic()
    job.work_dir.mkdir()
    job.copy_dir.write_text("not a folder")  # copy_dir.mkdir raises OSError
    clock = [datetime(2026, 1, 10, 0, tzinfo=UTC)]

    def wait(seconds: float) -> bool:
        clock[0] += timedelta(seconds=seconds)
        return False

    backup.serve(job, lambda: clock[0], threading.Event(), wait, max_backups=2)
    lines = [json.loads(ln) for ln in capsys.readouterr().out.splitlines()]
    assert [ln["result"] for ln in lines] == ["failed", "failed"]
    assert "FileExistsError" in lines[0]["error"]
    assert set(lines[0]) == {"time", "event", "result", "snapshot", "duration_s", "error"}
    assert restic.words().count("backup") == 0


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
    assert len(beats) >= 5


def test_the_heartbeat_is_touched_at_most_60_s_apart(job: Job) -> None:
    job.run = Restic()
    clock = [datetime(2026, 1, 10, 0, tzinfo=UTC)]
    waits: list[float] = []
    beats: list[datetime] = []
    real_touch = job.touch

    def touch() -> None:
        real_touch()
        beats.append(clock[0])

    job.touch = touch

    def wait(seconds: float) -> bool:
        waits.append(seconds)
        clock[0] += timedelta(seconds=seconds)
        return False

    backup.serve(job, lambda: clock[0], threading.Event(), wait, max_backups=1)
    assert max(waits) <= 60
    assert sum(waits) == 3600  # 00:00 UTC -> 01:00 UTC, 03:00 Kyiv
    assert all(b - a <= timedelta(seconds=60) for a, b in zip(beats, beats[1:], strict=False))
    assert job.heartbeat.exists()


def test_stop_ends_the_wait(job: Job) -> None:
    job.run = restic = Restic()
    backup.serve(job, lambda: NOW, threading.Event(), lambda s: True)
    assert restic.words() == ["cat"]  # the repository is opened at start; no backup runs


def test_the_repository_is_created_at_start(job: Job) -> None:
    """AC-48: right after a deploy `--status` reads an empty repository (`backup: none`), not
    a missing one, so the repository is created before the first backup is due."""
    job.run = restic = Restic(cat=(10, "", "no repository"))
    backup.serve(job, lambda: NOW, threading.Event(), lambda s: True)
    assert restic.words() == ["cat", "init"]


def test_a_failed_open_at_start_is_logged_and_the_loop_goes_on(
    job: Job, capsys: pytest.CaptureFixture[str]
) -> None:
    job.run = restic = Restic(cat=(1, "", "wrong password\nfatal"))
    clock = [datetime(2026, 1, 10, 0, tzinfo=UTC)]

    def wait(seconds: float) -> bool:
        clock[0] += timedelta(seconds=seconds)
        return False

    backup.serve(job, lambda: clock[0], threading.Event(), wait, max_backups=1)
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert lines[0]["event"] == "open"
    assert lines[0]["result"] == "failed"
    assert "fatal" in lines[0]["error"]
    assert lines[1]["event"] == "backup"  # the scheduled backup still runs and tries again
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
    snaps = [{"time": "2026-01-10T03:00:01.5+02:00", "short_id": "ab12cd34", "id": "ab12cd34ff"}]
    job.run = Restic(snapshots=(0, json.dumps(snaps), ""), stats=(0, '{"total_size": 4096}', ""))
    assert backup.status(job) == 0
    assert capsys.readouterr().out == "last 2026-01-10T01:00:01.500Z ab12cd34 4096\n"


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
        "BT_RESTIC": str(BIN / "restic"),
        "FAKE_RESTIC_DIR": str(fake),
        "BT_DB_PATH": str(job.db_path),
        "BT_RUNS_DIR": str(job.runs_dir),
        "BT_DATASETS_DIR": str(job.datasets_dir),
        "BT_CACHE_DIR": str(job.cache_dir),
        "BT_SAVED_STRATEGIES_DIR": str(job.saved_dir),
        "BT_BACKUP_DIR": str(job.work_dir),
    }
    done = subprocess.run(
        [sys.executable, "-m", "backtester.entrypoints.backup", "--once"],
        env=env,
        capture_output=True,
        text=True,
        cwd=PROJECT,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout == "snapshot ab12cd34, repository 5\n"
    calls = [json.loads(x) for x in (fake / "calls.jsonl").read_text().splitlines()]
    assert [c[1] for c in calls] == ["cat", "backup", "forget", "stats"]


# The compose service


def compose(tmp_path: Path, *, profile: bool, **values: str) -> dict:
    env_file = tmp_path / "target.env"
    base = {"MT5_LOGIN": "1", "MT5_PASSWORD": "x", "MT5_SERVER": "s", "WEB_BASE_URL": "http://x"}
    env_file.write_text("".join(f"{k}={v}\n" for k, v in (base | values).items()))
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in (*base, "BACKUP_DIR", "RESTIC_PASSWORD", "COMPOSE_PROFILES")
    }
    cmd = ["docker", "compose", "--env-file", str(env_file)]
    if profile:
        cmd += ["--profile", "backup"]
    cmd += ["config", "--format", "json"]
    done = subprocess.run(cmd, cwd=PROJECT, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)["services"]


needs_docker = pytest.mark.skipif(shutil.which("docker") is None, reason="needs docker compose")


@pytest.mark.slow
@needs_docker
def test_backup_service_is_off_without_its_profile(tmp_path: Path) -> None:
    assert "backup" not in compose(tmp_path, profile=False)


@pytest.mark.slow
@needs_docker
def test_backup_service_settings(tmp_path: Path) -> None:
    service = compose(tmp_path, profile=True, BACKUP_DIR="/srv/bk", RESTIC_PASSWORD="pw")["backup"]
    assert service["restart"] == "unless-stopped"
    assert service["init"] is True
    assert service["user"] == "10001:10001"
    assert "depends_on" not in service
    assert service["environment"]["RESTIC_REPOSITORY"] == "/backup"
    assert service["healthcheck"]["test"][-1] == "--health"
    mounts = {v["target"]: v for v in service["volumes"]}
    assert set(mounts) == {
        "/app/data/db",
        "/app/runs",
        "/app/data/datasets",
        "/app/data/price-cache",
        "/app/data/saved-strategies",
        "/backup",
    }
    for target in (
        "/app/runs",
        "/app/data/datasets",
        "/app/data/price-cache",
        "/app/data/saved-strategies",
    ):
        assert mounts[target]["read_only"] is True
    assert not mounts["/app/data/db"].get("read_only")
    assert not mounts["/backup"].get("read_only")
    assert (mounts["/backup"]["type"], mounts["/backup"]["source"]) == ("bind", "/srv/bk")
