"""The backup round trip on the real local stack: deploy with `BACKUP_DIR`, back up, restore, and
compare (B1-run-store AC-44, AC-45). Runs in a copy of the project whose local target adds
`BACKUP_DIR` and `RESTIC_PASSWORD` under a temp folder; the copy shares the local Docker volumes.
"""

import subprocess
from pathlib import Path

import pytest
from scripts import project_copy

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
