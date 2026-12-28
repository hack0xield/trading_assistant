import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent

_RAM_ROOT = "/dev/shm"
_RAM_PREFIX = "pytest-asst-"
_RAM_TEMP: list[str] = []


def _shm_usable() -> bool:
    """`/dev/shm` holds scripts that tests run, so it must not be `noexec`; a container's is often
    64 MB and `noexec`. It also needs 1 GiB free."""
    try:
        stat = os.statvfs(_RAM_ROOT)
    except OSError:
        return False
    return not stat.f_flag & os.ST_NOEXEC and stat.f_bavail * stat.f_frsize >= 1 << 30


def _sweep_stale(root: str) -> None:
    """Remove the RAM folders of pytest processes that ended without `pytest_unconfigure` (killed
    or timed out): they hold RAM until a reboot. The folder name carries its process ID."""
    for entry in os.scandir(root):
        if not entry.name.startswith(_RAM_PREFIX) or not entry.is_dir(follow_symlinks=False):
            continue
        pid = entry.name.removeprefix(_RAM_PREFIX).split("-", 1)[0]
        if not pid.isdigit():
            continue
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            shutil.rmtree(entry.path, ignore_errors=True)
        except PermissionError:
            pass  # another user's live process


def pytest_configure(config: pytest.Config) -> None:
    """Test files go to RAM when `/dev/shm` allows it: each new `Store` syncs to disk, about 20 ms
    in hundreds of tests and over 1 s when the disk is busy. One folder per pytest process."""
    if config.option.basetemp is None and _shm_usable():
        _sweep_stale(_RAM_ROOT)
        path = tempfile.mkdtemp(prefix=f"{_RAM_PREFIX}{os.getpid()}-", dir=_RAM_ROOT)
        _RAM_TEMP.append(path)
        config.option.basetemp = path


def pytest_unconfigure(config: pytest.Config) -> None:
    for path in _RAM_TEMP:
        shutil.rmtree(path, ignore_errors=True)


@pytest.fixture(autouse=True, scope="session")
def budget_default_env() -> Iterator[None]:
    """The service does not start without a default budget (`A1-runtime-limits` AC-7). Session
    scope, so it is set before a module's fixtures build the app."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TRADER_MONTHLY_BUDGET_USD", "200")
        yield


@pytest.fixture(autouse=True, scope="session")
def no_myfxbook_env() -> Iterator[None]:
    """No test reaches Myfxbook: without the login the service's account poller idles."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("MYFXBOOK_EMAIL", raising=False)
        patch.delenv("MYFXBOOK_PASSWORD", raising=False)
        yield


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A copy of the package and its check script, for a test that plants a fault in it."""
    for name in ["pyproject.toml", "uv.lock", "check.sh"]:
        shutil.copy(PROJECT / name, tmp_path)
    shutil.copytree(PROJECT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    return tmp_path


@pytest.fixture
def run_in() -> Callable[..., subprocess.CompletedProcess[str]]:
    """Runs a command in a project copy, on this environment's tools and the copy's sources."""

    def run(project: Path, *command: str | Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            command,
            cwd=project,
            env={
                **os.environ,
                "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
                "PYTHONPATH": str(project / "src"),
                "UV_PROJECT_ENVIRONMENT": sys.prefix,
                "UV_NO_SYNC": "1",
            },
            capture_output=True,
            text=True,
        )

    return run
