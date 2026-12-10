import io
import os
import shutil
import tempfile
import threading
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


def pytest_configure(config: pytest.Config) -> None:
    """Test files go to RAM when `/dev/shm` exists: SQLite syncs to disk on every commit, and a
    slow disk then stalls a phase for a second. One directory per pytest process."""
    if config.option.basetemp is None and _shm_usable():
        path = tempfile.mkdtemp(prefix="pytest-bt-", dir="/dev/shm")
        _RAM_TEMP.append(path)
        config.option.basetemp = path


def pytest_unconfigure(config: pytest.Config) -> None:
    for path in _RAM_TEMP:
        shutil.rmtree(path, ignore_errors=True)
