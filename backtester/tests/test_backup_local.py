"""The backup round trip on the real local stack: deploy with `BACKUP_DIR`, back up, restore, and
compare (B1-run-store AC-44, AC-45). Runs in a copy of the project whose local target adds
`BACKUP_DIR` and `RESTIC_PASSWORD` under a temp folder; the copy shares the local Docker volumes.
"""

import json
import os
import sqlite3
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from scripts import project_copy

from backtester.entrypoints.backup import Job

pytestmark = pytest.mark.mt5

PROJECT = Path(__file__).resolve().parent.parent
LOCAL_ENV = PROJECT / "deploy" / "targets" / "local.env"


def sh(project: Path, *args: str, timeout: float = 1200) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args, cwd=project, capture_output=True, text=True, timeout=timeout, check=False
    )


def volume_runs() -> subprocess.CompletedProcess[str]:
    """SHA-256 of every file in the `runs` volume, sorted by path."""
    return subprocess.run(
        ["docker", "run", "--rm", "--pull", "never", "--network", "none", "-v",
         "backtester_runs:/r:ro", "--entrypoint", "sh", "backtester-app:current", "-c",
         "cd /r && find . -type f -exec sha256sum {} + | sort -k2"],
        capture_output=True, text=True, timeout=300, check=False,
    )  # fmt: skip


@pytest.fixture
def root_cleanup(tmp_path: Path):
    """`restore.sh` and the backup run write as root and uid 10001, which pytest's clean-up of
    `tmp_path` cannot remove: each run left about 650 MB in `/dev/shm` (`conftest.py`)."""
    yield
    subprocess.run(
        ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--user", "0", "-v",
         f"{tmp_path}:/t", "--entrypoint", "sh", "backtester-app:current", "-c",
         "rm -rf /t/backups /t/restored"],
        capture_output=True, timeout=300, check=False,
    )  # fmt: skip


@pytest.mark.usefixtures("root_cleanup")
def test_backup_then_restore_round_trip(tmp_path: Path) -> None:
    assert LOCAL_ENV.exists(), "needs deploy/targets/local.env"
    project = project_copy(tmp_path)
    backup_dir = tmp_path / "backups"
    restore_dir = tmp_path / "restored"
    real = [ln for ln in LOCAL_ENV.read_text().splitlines() if not ln.startswith("BACKUP_")]
    (project / "deploy/targets/local.env").write_text(
        "\n".join([*real, f"BACKUP_DIR={backup_dir}", "RESTIC_PASSWORD=round-trip-pw"]) + "\n"
    )

    deployed = sh(project, "./deploy.sh", "local")
    assert deployed.returncode == 0, deployed.stdout[-2000:] + deployed.stderr[-2000:]
    run = sh(
        project, "./bt.sh", "local", "run", "strategies/sample_ma_cross/eurusd_h1.json",
        "--from", "2024-01-02", "--to", "2024-01-12",
    )  # fmt: skip
    assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]

    backed = sh(project, "./backup.sh", "local")
    assert backed.returncode == 0, backed.stdout + backed.stderr
    assert "snapshot " in backed.stdout

    restored = sh(project, "./restore.sh", "local", "latest", str(restore_dir))
    assert restored.returncode == 0, restored.stdout + restored.stderr
    assert "integrity_check ok" in restored.stdout

    again = sh(project, "./restore.sh", "local", "latest", str(restore_dir))
    assert again.returncode == 2

    live = {
        ln.split()[1].removeprefix("./"): ln.split()[0] for ln in volume_runs().stdout.splitlines()
    }
    found = {}
    for path in restore_dir.rglob("*"):
        if path.is_file() and "/runs/" in str(path):
            digest = subprocess.run(
                ["sha256sum", str(path)], capture_output=True, text=True, check=True
            ).stdout.split()[0]
            found[str(path).split("/runs/", 1)[1]] = digest
    assert live
    assert found == live


def in_container(tmp_path: Path, hostname: str):
    """A `Job.run` that runs the image's real restic (0.18) in a new container with `hostname`,
    as each recreated `backup` container and each `./backup.sh` run has a hostname of its own.
    It touches no volume and no running container: only `tmp_path`, mounted at the same path."""

    def run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["docker", "run", "--rm", "--pull", "never", "--network", "none",
             "--hostname", hostname, "--user", f"{os.getuid()}:{os.getgid()}",
             "-v", f"{tmp_path}:{tmp_path}", "-e", f"RESTIC_REPOSITORY={tmp_path / 'repo'}",
             "-e", "RESTIC_PASSWORD=hosts-pw", "-e", f"RESTIC_CACHE_DIR={tmp_path / 'cache-r'}",
             "--entrypoint", "restic", "backtester-app:current", *argv[1:]],
            capture_output=True, text=True, timeout=300, check=False,
        )  # fmt: skip

    return run


def job_with_files(tmp_path: Path) -> Job:
    """The job over a database and four folders of one file each in `tmp_path`, its copy made."""
    db = tmp_path / "db" / "backtester.sqlite3"
    db.parent.mkdir()
    sqlite3.connect(db).close()
    job = Job(
        restic="restic",
        runs_dir=tmp_path / "runs",
        datasets_dir=tmp_path / "datasets",
        cache_dir=tmp_path / "price-cache",
        saved_dir=tmp_path / "saved",
        db_path=db,
        work_dir=tmp_path / "work",
    )
    for folder in (job.runs_dir, job.datasets_dir, job.cache_dir, job.saved_dir):
        folder.mkdir()
        (folder / "f").write_text(folder.name)
    job.copy_database()
    return job


def test_forget_prunes_across_hosts(tmp_path: Path) -> None:
    """AC-60, D-6: the job's prune applies AC-43's retention to every snapshot of its repository,
    whichever container took it, those taken before the fix under container IDs included."""
    job = job_with_files(tmp_path)
    folders = (job.runs_dir, job.datasets_dir, job.cache_dir, job.saved_dir, job.copy_dir)
    old = [str(p) for p in folders]

    # Two snapshots taken before the fix: no `--host`, so restic records the container ID.
    job.run = in_container(tmp_path, "0ld0c0ntaine")
    job.open_repository()
    for hostname in ("0ld0c0ntaine", "0ld1c0ntaine"):
        done = in_container(tmp_path, hostname)(["restic", "backup", "--json", *old])
        assert done.returncode == 0, done.stderr
    # Then the job, from a redeployed `backup` container and from a `./backup.sh` one-off.
    for hostname in ("1e1e1e1e1e1e", "2f2f2f2f2f2f"):
        job.run = in_container(tmp_path, hostname)
        job.backup()

    listed = json.loads(job.restic_ok("snapshots", "--json"))
    left = [s["hostname"] for s in sorted(listed, key=lambda s: s["time"])]
    # Four snapshots on one day: AC-43 keeps the latest; restic 0.18 also keeps the oldest while
    # the history is too short to fill `--keep-monthly 6`. The two between are pruned.
    assert left == ["0ld0c0ntaine", "backtester"]


def test_forget_prunes_across_paths(tmp_path: Path) -> None:
    """AC-60, D-6: the job's prune also spans snapshots of an older set of backed-up paths, as
    those taken before `saved_dir` was added (2026-12-13): one retention group per repository."""
    job = job_with_files(tmp_path)
    job.run = in_container(tmp_path, "1e1e1e1e1e1e")
    job.open_repository()
    # Two snapshots of the four paths backed up before `saved_dir`, then two of the job's five.
    older = [str(p) for p in (job.runs_dir, job.datasets_dir, job.cache_dir, job.copy_dir)]
    for _ in range(2):
        job.restic_ok("backup", "--json", "--host", "backtester", *older)
    for _ in range(2):
        job.backup()

    listed = json.loads(job.restic_ok("snapshots", "--json"))
    left = [len(s["paths"]) for s in sorted(listed, key=lambda s: s["time"])]
    # Four snapshots on one day: AC-43 keeps the latest; restic 0.18 also keeps the oldest while
    # the history is too short to fill `--keep-monthly 6`. The two between are pruned.
    assert left == [4, 5]
