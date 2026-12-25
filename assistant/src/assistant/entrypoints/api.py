"""The service: `uvicorn --factory assistant.entrypoints.api:create_app`."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from assistant.adapters.backtester import reachable
from assistant.adapters.store import Store, StoreError
from assistant.entrypoints.settings import Settings

Now = Callable[[], datetime]

log = logging.getLogger("assistant")


def _utc_iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class RequestLog:
    """ASGI middleware: one JSON line per HTTP request on stdout, with nothing the client sent
    but the method and the path (A0-skeleton AC-9).

    Plain ASGI, not `BaseHTTPMiddleware`, so streamed answers pass through unchanged.
    """

    def __init__(self, app: Any, now: Now) -> None:
        self.app = app
        self.now = now

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        status = 500

        async def send_status(message: dict) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_status)
        finally:
            line = {
                "time": _utc_iso(self.now()),
                "method": scope["method"],
                "path": scope["path"],
                "status": status,
                "ms": round((time.perf_counter() - started) * 1000),
            }
            sys.stdout.write(json.dumps(line) + "\n")
            sys.stdout.flush()


class JsonLogFormatter(logging.Formatter):
    """Log records as JSON lines, tracebacks included (deploy-ops 2.8)."""

    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": _utc_iso(datetime.fromtimestamp(record.created, UTC)),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            line["exc"] = self.formatException(record.exc_info)
        return json.dumps(line)


def json_logs() -> None:
    """Sends uvicorn's and every library's records to stderr as JSON lines, and turns uvicorn's
    access log off: `RequestLog` replaces it.

    uvicorn sets up its plain-text logging before it calls the factory, so this replaces it.
    """
    root = logging.getLogger()
    for handler in [h for h in root.handlers if isinstance(h.formatter, JsonLogFormatter)]:
        root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonLogFormatter())
    root.addHandler(handler)
    uvicorn = logging.getLogger("uvicorn")
    uvicorn.handlers.clear()
    uvicorn.propagate = True
    uvicorn.setLevel(logging.INFO)
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False
    log.setLevel(logging.INFO)


class ChatApp(StaticFiles):
    """The built chat app. Revalidated on every load, so a redeploy shows at once."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(
    *,
    db_path: Path | str | None = None,
    version: str | None = None,
    backtester_url: str | None = None,
    web_dist: Path | str | None = None,
    backtester_transport: httpx.AsyncBaseTransport | None = None,
    now: Now | None = None,
) -> FastAPI:
    """The app; each setting left out comes from its env var. Exits 1 when the store cannot be
    opened, so the restart policy starts the service again (A0-skeleton AC-8)."""
    env = Settings.from_env()
    version = version or env.version
    backtester_url = backtester_url or env.backtester_url
    dist = Path(web_dist) if web_dist else env.web_dist
    json_logs()
    try:
        store = Store.open(Path(db_path) if db_path else env.db_path)
    except StoreError as e:
        log.error("%s", e)
        raise SystemExit(1) from e

    app = FastAPI(title="assistant", version=version, docs_url=None, redoc_url=None,
                  openapi_url=None)  # fmt: skip
    app.add_middleware(RequestLog, now=now or (lambda: datetime.now(UTC)))

    @app.get("/api/health")
    async def health() -> JSONResponse:
        writable, answers = await asyncio.gather(
            asyncio.to_thread(store.writable),
            reachable(backtester_url, backtester_transport),
        )
        return JSONResponse(
            {
                "status": "ok" if writable else "degraded",
                "version": version,
                "db": "ok" if writable else "error",
                "backtester": "ok" if answers else "unreachable",
            },
            status_code=200 if writable else 503,
        )

    @app.get("/api/version")
    async def api_version() -> dict[str, str]:
        return {"version": version}

    if dist.is_dir():
        app.mount("/", ChatApp(directory=dist, html=True), name="chat-app")
    return app
