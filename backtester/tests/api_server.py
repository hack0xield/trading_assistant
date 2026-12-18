"""The real FastAPI app under uvicorn in a thread (`running_api`), or in a `TestClient`
(`api_client`), for API and MCP tests (B0-deploy-skeleton)."""

import hashlib
import threading
import time
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi.testclient import TestClient

from backtester.entrypoints.api import create_app


def api_client(**create_app_kwargs: Any) -> TestClient:
    """`create_app(**create_app_kwargs)` behind FastAPI's `TestClient`: no socket, no lifespan, so
    no MCP session manager. For endpoints that don't call the bridge, or reach one the test runs."""
    return TestClient(create_app(**create_app_kwargs))


@contextmanager
def running_api(**create_app_kwargs: Any) -> Iterator[str]:
    """Serve `create_app(**create_app_kwargs)` on `127.0.0.1` at a free port; yield its URL."""
    app = create_app(**create_app_kwargs)
    config = uvicorn.Config(
        app, host="127.0.0.1", port=0, log_config=None, access_log=False, lifespan="on"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    end = time.monotonic() + 10
    while not server.started:
        if not thread.is_alive() or time.monotonic() > end:
            raise RuntimeError("uvicorn did not start")
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(15)


_SQLITE_SIDE_FILES = ("-wal", "-shm", "-journal")


def _snapshot(root: Path) -> dict[str, tuple[int, str]]:
    files = (p for p in root.rglob("*") if p.is_file() and not p.name.endswith(_SQLITE_SIDE_FILES))
    return {
        str(p.relative_to(root)): (p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest())
        for p in files
    }


@contextmanager
def _unchanged(root: Path) -> Iterator[None]:
    before = _snapshot(root)
    yield
    after = _snapshot(root)
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if changed:
        raise AssertionError(f"files changed under {root}: {', '.join(changed)}")


def unchanged(root: Path) -> AbstractContextManager[None]:
    """On exit, raise `AssertionError` naming each file under `root` that was added, removed or
    changed since entry (size and SHA-256; SQLite `-wal`, `-shm` and `-journal` files left out).
    Wraps a module-scoped fixture of read-only tests (AC-16)."""
    return _unchanged(root)
