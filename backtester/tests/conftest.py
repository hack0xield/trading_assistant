import io
import threading
from collections.abc import Iterator
from dataclasses import dataclass

import bridge as bridge_server
import pytest
from fake_mt5 import FakeMt5


@dataclass
class RunningBridge:
    """The real bridge server around a `FakeMt5`, on `127.0.0.1` (plan 1.8)."""

    url: str
    fake: FakeMt5
    bridge: bridge_server.Bridge
    out: io.StringIO


@pytest.fixture
def bridge() -> Iterator[RunningBridge]:
    fake, out = FakeMt5(), io.StringIO()
    b = bridge_server.Bridge(fake, out=out)
    assert b.watch() is False  # initialize() succeeds
    httpd = bridge_server.make_server(b, "127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True)
    thread.start()
    yield RunningBridge(f"http://127.0.0.1:{httpd.server_address[1]}", fake, b, out)
    httpd.shutdown()
    httpd.server_close()
