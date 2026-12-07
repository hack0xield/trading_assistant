"""The real FastAPI app under uvicorn in a thread, for API and MCP tests (B0-deploy-skeleton)."""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import uvicorn


@contextmanager
def running_api(**create_app_kwargs: Any) -> Iterator[str]:
    """Serve `create_app(**create_app_kwargs)` on `127.0.0.1` at a free port; yield its URL."""
    from backtester.entrypoints.api import create_app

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
