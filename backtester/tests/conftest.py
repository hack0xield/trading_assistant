import gc
import io
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Iterator

import bridge as bridge_server
import pytest
from fake_mt5 import FakeMt5


class RunningBridge:
    """The real bridge around a `FakeMt5`. Its HTTP server, on `127.0.0.1`, starts when a test
    first reads `url`, so a test that drives `fakes.MemoryClient` opens no socket (plan 1.8)."""

    def __init__(self, fake: FakeMt5, bridge: bridge_server.Bridge, out: io.StringIO) -> None:
        self.fake = fake
        self.bridge = bridge
        self.out = out
        self._httpd: bridge_server.ThreadingHTTPServer | None = None

    @property
    def url(self) -> str:
        if self._httpd is None:
            self._httpd = bridge_server.make_server(self.bridge, "127.0.0.1", 0)
            thread = threading.Thread(target=self._httpd.serve_forever, args=(0.02,), daemon=True)
            thread.start()
        return f"http://127.0.0.1:{self._httpd.server_address[1]}"

    def close(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()


@pytest.fixture
def bridge() -> Iterator[RunningBridge]:
    fake, out = FakeMt5(), io.StringIO()
    b = bridge_server.Bridge(fake, out=out)
    assert b.watch() is False  # initialize() succeeds
    running = RunningBridge(fake, b, out)
    yield running
    running.close()


_RAM_TEMP: list[str] = []


def _shm_usable() -> bool:
    """`/dev/shm` holds scripts that tests run, so it must not be `noexec`; a container's is often
    64 MB and `noexec`. It also needs 1 GiB free."""
    try:
        stat = os.statvfs("/dev/shm")
    except OSError:
        return False
    return not stat.f_flag & os.ST_NOEXEC and stat.f_bavail * stat.f_frsize >= 1 << 30


def _sweep_stale(root: str) -> None:
    """Remove the RAM folders of pytest processes that ended without `pytest_unconfigure` (killed
    or timed out): they hold RAM until a reboot. The folder name carries its process ID, since
    pytest clears `basetemp` at start; a name without one is from before that, removed after 1 h.
    """
    for entry in os.scandir(root):
        if not entry.name.startswith("pytest-bt-") or not entry.is_dir(follow_symlinks=False):
            continue
        pid = entry.name.removeprefix("pytest-bt-").split("-", 1)[0]
        if pid.isdigit():
            try:
                os.kill(int(pid), 0)
                continue  # still running
            except ProcessLookupError:
                pass
            except PermissionError:
                continue  # another user's live process
        elif time.time() - entry.stat(follow_symlinks=False).st_mtime < 3600:
            continue
        shutil.rmtree(entry.path, ignore_errors=True)


def pytest_configure(config: pytest.Config) -> None:
    """Test files go to RAM when `/dev/shm` exists: SQLite syncs to disk on every commit, and a
    slow disk then stalls a phase for a second. One directory per pytest process."""
    if config.option.basetemp is None and _shm_usable():
        _sweep_stale("/dev/shm")
        path = tempfile.mkdtemp(prefix=f"pytest-bt-{os.getpid()}-", dir="/dev/shm")
        _RAM_TEMP.append(path)
        config.option.basetemp = path


# Gen-1 collections between two full ones; the default collector ran about one per 45 here.
_FULL_GC_EVERY = 45


def pytest_collection_finish(session: pytest.Session) -> None:
    """A full collection walks the whole heap, 0.1-0.4 s, inside whichever test phase it falls in
    (B6-test-speed AC-4). So the collector never starts one: full collections run only between
    test files, and each freezes what survives it (modules, caches) out of the next ones."""
    gc.collect()
    gc.freeze()
    young, middle, _ = gc.get_threshold()
    gc.set_threshold(young, middle, 1 << 30)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None) -> Iterator[None]:
    result = yield
    next_file = nextitem is not None and nextitem.path != item.path
    if next_file and gc.get_count()[2] >= _FULL_GC_EVERY:
        gc.collect()  # after the file's module fixtures are torn down
        gc.freeze()
    return result


def pytest_unconfigure(config: pytest.Config) -> None:
    for path in _RAM_TEMP:
        shutil.rmtree(path, ignore_errors=True)
