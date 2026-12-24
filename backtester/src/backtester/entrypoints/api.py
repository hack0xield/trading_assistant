"""The `api` service: health, spike MT5 endpoints, MCP and the request log (B0-deploy-skeleton),
the read endpoints for runs (B1-minimal-chart), deleting a run with its access probe
(B2-run-panels D-5), and the data view with its background warm-up (B2-data-view D-1).

Composition root for the REST API; `uvicorn --factory` calls `create_app`. Handlers that call
the bridge are plain `def`, so they run in the thread pool and a loopback request from an MCP
tool can't block the event loop (plan 1.2).
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from backtester.adapters.mt5.client import BridgeClient, Mt5, Mt5Error, Mt5Unavailable, clean
from backtester.adapters.mt5.profiles import ProfileError, find_profile, load_profiles
from backtester.adapters.storage.configs import ConfigStore
from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.price_cache import ParquetPriceCache
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.ulid import new_run_id
from backtester.app.data_view import DataView
from backtester.app.ports import OrderTerminal
from backtester.domain.market.broker import BrokerProfile
from backtester.domain.market.terminal import (
    MARGIN_MODES,
    NOT_CONNECTED,
    TRADE_MODES,
    health_reason,
    mode_name,
)
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.entrypoints import cli_data
from backtester.entrypoints.api_configs import configs_router
from backtester.entrypoints.api_data import data_router
from backtester.entrypoints.api_drift import drift_router
from backtester.entrypoints.api_events import declare_webhooks, events_router
from backtester.entrypoints.api_jobs import jobs_router, jobs_validation_handler
from backtester.entrypoints.api_lists import lists_router
from backtester.entrypoints.api_live import live_router
from backtester.entrypoints.api_runs import runs_router
from backtester.entrypoints.api_stream import stream_router
from backtester.entrypoints.api_types import types_router
from backtester.entrypoints.cli import settings
from backtester.entrypoints.cli_data import DataError, account_from_env
from backtester.entrypoints.cli_runs import tier_n
from backtester.entrypoints.live_control import page_status
from backtester.entrypoints.mcp_server import build_mcp
from backtester.entrypoints.worker import _web_base_url

Now = Callable[[], datetime]

HEALTH_TIMEOUT = 5.0  # AC-21, connect and read, per bridge call
PRICE_DAYS = 7  # AC-26
BRIDGE_UNAVAILABLE = "bridge unavailable"
UNAVAILABLE_DETAIL = "MT5 bridge unavailable"  # AC-31
DEFAULT_SELF_URL = "http://127.0.0.1:8000"


class AccessOut(BaseModel):
    writes: bool = Field(description="whether this host may delete runs")


def _utc_iso(t: datetime, ms: bool = False) -> str:
    t = t.astimezone(UTC)
    if ms:
        return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


class RequestLog:
    """ASGI middleware: one JSON line per HTTP request on stdout (AC-24).

    Plain ASGI, not `BaseHTTPMiddleware`, so streamed answers (MCP) pass through unchanged.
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
                "time": _utc_iso(self.now(), ms=True),
                "method": scope["method"],
                "path": scope["path"],
                "status": status,
                "ms": round((time.perf_counter() - started) * 1000),
            }
            sys.stdout.write(json.dumps(line) + "\n")
            sys.stdout.flush()


class JsonLogFormatter(logging.Formatter):
    """Log records as JSON lines, tracebacks included (spec 7.4, deploy-ops 2.8)."""

    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": _utc_iso(datetime.fromtimestamp(record.created, UTC), ms=True),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            line["exc"] = self.formatException(record.exc_info)
        return json.dumps(line)


def json_logs() -> None:
    """Send uvicorn's and every library's log records to stderr as JSON lines, and the
    `backtester.*` loggers' records from INFO up (B6-open-access 7.2: the config delete line).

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
    logging.getLogger("backtester").setLevel(logging.INFO)


def create_app(
    *,
    bridge_url: str | None = None,
    brokers_dir: Path | str | None = None,
    version: str | None = None,
    self_url: str | None = None,
    now: Now | None = None,
    runs_dir: Path | str | None = None,
    db_path: Path | str | None = None,
    strategies_dir: Path | str | None = None,
    saved_strategies_dir: Path | str | None = None,
    web_dist: Path | str | None = None,
    cache_dir: Path | str | None = None,
    datasets_dir: Path | str | None = None,
    web_base_url: str | None = None,
    public_host: str | None = None,
    live_terminal: Callable[[BrokerProfile], OrderTerminal] | None = None,
    live_sleep: Callable[[float], None] | None = None,
    live_monotonic: Callable[[], float] | None = None,
) -> FastAPI:
    """The app; each argument left out comes from its env var (plan 2.2)."""
    env_url, env_brokers = settings()
    bridge_url = bridge_url or env_url
    profiles = load_profiles(Path(brokers_dir) if brokers_dir else env_brokers)
    version = version or os.environ.get("APP_VERSION") or "dev"
    self_url = self_url or os.environ.get("API_SELF_URL") or DEFAULT_SELF_URL
    clock: Now = now or (lambda: datetime.now(UTC))
    runs_root = Path(runs_dir or os.environ.get("BT_RUNS_DIR") or "runs")
    index_path = Path(db_path or os.environ.get("BT_DB_PATH") or "data/db/backtester.sqlite3")
    configs = ConfigStore(
        Path(strategies_dir or "strategies"),
        Path(saved_strategies_dir or "data/saved-strategies"),
    )
    dist = Path(web_dist or os.environ.get("BT_WEB_DIST") or "web/dist")
    prices_root = Path(cache_dir or os.environ.get("BT_CACHE_DIR") or "data/price-cache")
    datasets_root = Path(datasets_dir) if datasets_dir else cli_data.datasets_dir()
    base_url = web_base_url or _web_base_url(os.environ.get("WEB_BASE_URL") or "")
    json_logs()

    health_client = BridgeClient(
        bridge_url,
        connect_timeout=HEALTH_TIMEOUT,
        read_timeouts={"health": HEALTH_TIMEOUT, "account": HEALTH_TIMEOUT},
    )
    client = BridgeClient(bridge_url)
    all_symbols = {s for p in profiles for s in p.symbols}
    cached: dict[str, BrokerProfile] = {}  # "profile": the account's, once read

    def remember_profile(server: Any) -> BrokerProfile | None:
        try:
            cached["profile"] = find_profile(profiles, str(server))
        except ProfileError:
            return None
        return cached["profile"]

    mcp = build_mcp(self_url)
    # The SDK's default host check knows only loopback names; `assistant` calls by the
    # `trading` network alias (B4-mcp D-6), so that name is allowed too.
    local = ["127.0.0.1:*", "localhost:*", "[::1]:*", "backtester:*"]
    public = (public_host if public_host is not None else os.environ.get("PUBLIC_HOST", "")).strip()
    # Under `PUBLIC_ACCESS=open` the proxy passes `Host: <PUBLIC_HOST>` on (B6-open-access AC-3).
    # Clients send the host in lower case, and the SDK compares it exactly: allow both forms.
    names = list(dict.fromkeys([public, public.lower()])) if public else []
    hosts = [*local, *(h for n in names for h in (n, f"{n}:*"))]
    origins = [f"http://{h}" for h in local] + [f"https://{n}" for n in names]
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins),
    )

    view = DataView(
        ParquetPriceCache(prices_root),
        FileDatasetStore(datasets_root),
        {p.id: p for p in profiles},
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # The first Data page load then finds every symbol checked (B2-data-view D-1, 7.1).
        threading.Thread(target=view.warm, args=(clock(),), name="data-warm", daemon=True).start()
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="backtester", version=version, lifespan=lifespan)
    app.state.self_url = self_url
    app.add_middleware(GZipMiddleware, minimum_size=1024)  # B1-minimal-chart 7.1
    app.add_middleware(RequestLog, now=clock)
    app.include_router(
        runs_router(
            RunReader(runs_root), profiles, index_path, base_url, tier_n(), configs, STRATEGY_TYPES
        )
    )
    app.include_router(stream_router(RunReader(runs_root), index_path))  # B3-live-view D-1
    app.include_router(types_router(STRATEGY_TYPES))
    app.include_router(
        lists_router(index_path, configs, STRATEGY_TYPES, tier_n(), base_url, RunReader(runs_root))
    )
    app.include_router(data_router(view, clock))
    thread_jobs = threading.local()

    def jobs_store() -> SqliteJobs:
        # One SQLite connection per request thread; opened on first use, so `create_app` alone
        # creates no database file.
        if not hasattr(thread_jobs, "store"):
            thread_jobs.store = SqliteJobs(index_path)
        return thread_jobs.store

    app.include_router(
        jobs_router(jobs_store, configs, RunReader(runs_root), STRATEGY_TYPES, clock, new_run_id)
    )
    app.include_router(events_router(jobs_store))
    drift = drift_router(
        RunReader(runs_root), index_path, jobs_store, STRATEGY_TYPES, base_url, clock, new_run_id
    )
    app.include_router(drift)  # B3-drift-check D-5: UI only, outside the contract
    brokers_path = Path(brokers_dir) if brokers_dir else env_brokers

    def live_account() -> tuple[int, str]:
        try:
            return account_from_env()
        except DataError as e:
            raise ValueError(str(e)) from e

    app.include_router(
        live_router(
            index_path,
            configs,
            STRATEGY_TYPES,
            brokers_path,
            base_url,
            live_terminal or (lambda profile: Mt5(client, profile)),
            live_account,
            clock,
            live_sleep or time.sleep,
            live_monotonic or time.monotonic,
            page_status(RunReader(runs_root)),
        )
    )  # B3-live-launcher D-1: UI only, outside the contract
    app.include_router(configs_router(configs, STRATEGY_TYPES, runs_root, index_path, jobs_store))
    declare_webhooks(app.webhooks)
    app.add_exception_handler(RequestValidationError, jobs_validation_handler)

    @app.get("/api/v1/health")
    def health() -> Any:
        """200 only while the bridge answers, the terminal is connected and the account is demo."""
        build: Any = None
        account: dict = {}
        try:
            terminal = health_client.call("health")
            connected = bool(terminal.get("connected"))
            build = terminal.get("build")
            if connected:
                account = health_client.call("account")
            reason = health_reason(connected, account.get("trade_mode"))
        except Mt5Unavailable:
            reason = BRIDGE_UNAVAILABLE
        except Mt5Error as e:
            reason = NOT_CONNECTED if str(e) == "MT5 not connected" else BRIDGE_UNAVAILABLE
        if reason is not None:
            body = {"status": "degraded", "version": version, "reason": reason}
            return JSONResponse(body, status_code=503)
        remember_profile(account["server"])
        return {
            "status": "ok",
            "version": version,
            "mt5": {
                "connected": True,
                "server": clean(str(account["server"])),
                "build": build,
                "mode": TRADE_MODES[account["trade_mode"]],
            },
        }

    @app.get("/api/v1/access")
    def access() -> AccessOut:
        """Answers only where writes are allowed: the public proxy answers this path 404, as
        every path off its allowlist, so the UI offers `Delete…` only behind the SSH tunnel
        (B2-run-panels AC-42, AC-43, D-5)."""
        return AccessOut(writes=True)

    @app.get("/api/v1/mt5/account")
    def mt5_account() -> dict:
        a = _bridge(lambda: client.call("account"))
        return {
            "login": a["login"],
            "server": clean(str(a["server"])),
            "trade_mode": mode_name(TRADE_MODES, a["trade_mode"]),
            "margin_mode": mode_name(MARGIN_MODES, a["margin_mode"]),
            "leverage": a["leverage"],
            "currency": clean(str(a["currency"])),
            "balance": a["balance"],
            "equity": a["equity"],
        }

    @app.get("/api/v1/mt5/price")
    def mt5_price(symbol: str) -> dict:
        """The close of the newest M1 bar in the last 7 days (AC-26, D-6)."""
        unknown = HTTPException(422, f"unknown symbol: {clean(symbol)}")
        profile = cached.get("profile")
        if symbol not in (profile.symbols if profile else all_symbols):
            raise unknown
        if profile is None:
            server = _bridge(lambda: client.call("account"))["server"]
            profile = remember_profile(server)
            if profile is None:
                raise HTTPException(503, clean(f"no broker profile for server {server}"))
            if symbol not in profile.symbols:
                raise unknown
        end = clock()
        start = end - timedelta(days=PRICE_DAYS)
        bars = _bridge(lambda: Mt5(client, profile).bars(symbol, "M1", start, end))
        bars = [b for b in bars if start <= b.time_utc <= end]
        if not bars:
            raise HTTPException(404, f"no bars in the last {PRICE_DAYS} days for {symbol}")
        newest = max(bars, key=lambda b: b.time_utc)
        return {"symbol": symbol, "close": newest.close, "time": _utc_iso(newest.time_utc)}

    # The MCP route itself, not a mount, so the URL is exactly /mcp with no redirect (D-5).
    app.router.routes.extend(mcp_app.routes)
    # The router's fallback, not a route: it runs only when no route matched, after Starlette's
    # own 405 for a known path and its trailing-slash redirect (B1-minimal-chart AC-20, AC-21).
    app.router.default = _spa(dist, app.router.not_found)
    return app


def _spa(dist: Path, not_found: ASGIApp) -> ASGIApp:
    """Built files from `dist`, `index.html` for every other UI path; a JSON 404 under `/api`
    and `/mcp`, and for any method but GET and HEAD (B1-minimal-chart AC-20, AC-21)."""
    root = dist.resolve()

    async def spa(scope: Scope, receive: Receive, send: Send) -> None:
        path = scope["path"].lstrip("/")
        first = path.split("/", 1)[0]
        if (
            scope["type"] != "http"
            or first in ("api", "mcp")
            or scope["method"] not in ("GET", "HEAD")
        ):
            await not_found(scope, receive, send)
            return
        index = root / "index.html"
        if not index.is_file():
            raise HTTPException(404, "web UI not built")
        response = FileResponse(index, headers={"Cache-Control": "no-cache"})
        if path:
            try:
                file = (root / path).resolve()
            except (ValueError, OSError):  # a NUL byte or a name the OS refuses: no such file
                file = None
            if file is not None and file.is_relative_to(root) and file.is_file():
                response = FileResponse(file)
        await response(scope, receive, send)

    return spa


def _bridge(call: Callable[[], Any]) -> Any:
    """`call()`, with bridge errors as 503 (AC-31)."""
    try:
        return call()
    except Mt5Unavailable as e:
        raise HTTPException(503, UNAVAILABLE_DETAIL) from e
    except Mt5Error as e:
        raise HTTPException(503, clean(str(e))) from e
