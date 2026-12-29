"""The service: `uvicorn --factory assistant.entrypoints.api:create_app`."""

from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import secrets
import sys
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from assistant.adapters.backtester import BacktesterClient, reachable
from assistant.adapters.model_anthropic import AnthropicModel
from assistant.adapters.model_openrouter import OpenRouterModel
from assistant.adapters.store import Store, StoreError
from assistant.adapters.webpush import WebPushSender, new_push_keys
from assistant.app.briefs import run_briefs
from assistant.app.chat import ChatError, ChatService
from assistant.app.events import EventFeed
from assistant.app.news import run_news
from assistant.app.ports import Backtester, Model, PushSender
from assistant.app.profiles import ProfileError
from assistant.app.push import Notifier
from assistant.app.report_backs import ReportBacks
from assistant.app.tools import TOOLS, backtester_tools
from assistant.domain.accounts import AccountPoll
from assistant.domain.passwords import Scrypt
from assistant.domain.usage import ModelInfo, NotOffered, parse_models
from assistant.entrypoints.account_poll import MakeSource as MakeAccountSource
from assistant.entrypoints.account_poll import build_source as build_account_source
from assistant.entrypoints.account_poll import poll_forever
from assistant.entrypoints.auth import (
    ApiError,
    OriginCheck,
    api_error,
    auth_router,
    origin_of,
    trader_dependency,
)
from assistant.entrypoints.calendar import MakeSource, build_source, fetch_daily
from assistant.entrypoints.chat_api import (
    chat_error,
    chat_router,
    relay_notices,
    uvicorn_exiting,
)
from assistant.entrypoints.profile_api import not_offered, profile_error, profile_router
from assistant.entrypoints.push_api import push_router
from assistant.entrypoints.settings import Settings, SettingsError

Now = Callable[[], datetime]

log = logging.getLogger("assistant")

# `StaticFiles` names a file's type by its extension, and Python does not know this one
mimetypes.add_type("application/manifest+json", ".webmanifest")

# `backtester`'s webhook: a wake-up only, on the `trading` network (`A1-backtests-in-chat` D-7, D-8)
WEBHOOK = "/api/webhooks/backtester"

# The folder of `instructions/` and `config/`: /app in the image, the project in a checkout.
FILES = Path("/app")
if not (FILES / "instructions").is_dir():
    FILES = Path(__file__).resolve().parents[3]


def build_model(
    settings: Settings, models: dict[str, ModelInfo], summary_prompt: str = ""
) -> Model:
    """The provider the settings name (AC-32); `SettingsError` for settings it cannot use.
    Anthropic summarises long chats with `summary_prompt` (`A1-runtime-limits` AC-14)."""
    settings.check_model(models)
    if settings.model_provider == "anthropic":
        return AnthropicModel(settings.api_key, settings.model, summary_prompt=summary_prompt)
    return OpenRouterModel(settings.api_key, settings.model)


def read_facts(folder: Path) -> list[str]:
    """The model facts files, `*.md` of `folder` in name order (`A1-backtests-in-chat` AC-8)."""
    return [f.read_text(encoding="utf-8") for f in sorted(folder.glob("*.md"))]


async def bad_request(request: Request, error: Exception) -> JSONResponse:
    """A body or query the route cannot take. FastAPI's own answer echoes the input, a login's
    password included (spec 9.3), so none of it is sent back."""
    return JSONResponse({"code": "bad_request"}, status_code=422)


def _utc_iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _calendar_fetched(store: Store) -> str | None:
    """The last successful calendar fetch (AC-19). `None` when there is none, or the store cannot
    be read: the health status says that itself (AC-21)."""
    try:
        fetched = store.calendar_state().fetched
    except StoreError:
        return None
    return None if fetched is None else _utc_iso(fetched)


def _event_cursor(store: Store) -> int | None:
    """The stored event cursor; `None` before the first catch-up or when the store cannot be
    read, which the health status says itself."""
    try:
        return store.event_cursor()
    except StoreError:
        return None


def _account_poll(store: Store) -> AccountPoll:
    """The last account poll (`A2-accounts` AC-26). Nothing when the store cannot be read,
    which the health status says itself."""
    try:
        return store.account_poll()
    except StoreError:
        return AccountPoll(None, None)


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
    """The built chat app. Revalidated on every load, so a redeploy shows at once.

    A path that is no file, no `/api` path and has no extension is one of the app's own routes
    (`/login`, `/chats/<id>`), so a reload or a shared link gets `index.html` (spec 6.1).
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            last = path.rsplit("/", 1)[-1]
            if error.status_code != 404 or path.split("/", 1)[0] == "api" or "." in last:
                raise
            response = await super().get_response("index.html", scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


async def send_briefs(
    store: Store, backtester: Backtester, chats: ChatService, now: Now, every: float
) -> None:
    """Adds the due morning briefs, then the due news warnings, and sends them, at once and
    then every `every` seconds (`A3-morning-brief` AC-5, AC-7, `A3-reminders` AC-14). A brief
    is added first, so it goes first (`A3-reminders` AC-22); both read one time, or a warning
    could come due in the round before its brief."""
    while True:
        try:
            at = now()
            await run_briefs(store, backtester, at)
            run_news(store, at)
            chats.review_due()
        except Exception:  # the next round tries again
            log.exception("briefs not sent")
        await asyncio.sleep(every)


def create_app(
    *,
    db_path: Path | str | None = None,
    version: str | None = None,
    backtester_url: str | None = None,
    web_dist: Path | str | None = None,
    backtester_transport: httpx.AsyncBaseTransport | None = None,
    now: Now | None = None,
    chat_base_url: str | None = None,
    passwords: Scrypt | None = None,
    new_token: Callable[[], str] | None = None,
    model: Model | None = None,
    instructions: str | None = None,
    models: dict[str, ModelInfo] | None = None,
    new_id: Callable[[], str] | None = None,
    ping_every: float = 15.0,
    notice_every: float = 1.0,
    exiting: Callable[[], bool] = uvicorn_exiting,
    make_calendar: MakeSource | None = None,
    calendar_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    backtester: Backtester | None = None,
    feed_every: float = 30.0,
    budget_default: Decimal | None = None,
    make_accounts: MakeAccountSource | None = None,
    accounts_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    brief_every: float = 30.0,
    push_sender: PushSender | None = None,
) -> FastAPI:
    """The app; each setting left out comes from its env var or its file. Exits 1 when the store
    cannot be opened, so the restart policy starts the service again (A0-skeleton AC-8), and,
    with no `model`, when the model settings are refused (AC-33), or with no default budget
    (`A1-runtime-limits` AC-7)."""
    env = Settings.from_env()
    version = version or env.version
    backtester_url = backtester_url or env.backtester_url
    dist = Path(web_dist) if web_dist else env.web_dist
    now = now or (lambda: datetime.now(UTC))
    origin = origin_of(chat_base_url or env.chat_base_url)
    json_logs()
    try:
        if budget_default is None:
            budget_default = env.budget_default()
        store = Store.open(Path(db_path) if db_path else env.db_path)
        # The push keys are made once and kept with the data (`A3-push` D-2)
        push_keys = store.push_keys() or store.add_push_keys(new_push_keys())
        # The contact a push service sees: the chat's https origin, never an email (D-1)
        subject = origin if origin is not None and origin.startswith("https://") else None
        notifier = Notifier(store, push_sender or WebPushSender(push_keys, subject, now))
        if models is None:
            models = parse_models(json.loads((FILES / "config" / "prices.json").read_text()))
        mcp = json.loads((FILES / "config" / "backtester-mcp-v1.json").read_text(encoding="utf-8"))
        client = backtester or BacktesterClient(backtester_url)
        new_id = new_id or (lambda: uuid.uuid4().hex)
        offered = backtester_tools(mcp["tools"], client)
        chats = ChatService(
            store,
            model
            or build_model(
                env,
                models,
                (FILES / "instructions" / "compaction.md").read_text(encoding="utf-8"),
            ),
            instructions
            if instructions is not None
            else (FILES / "instructions" / "assistant.md").read_text(encoding="utf-8"),
            models,
            now,
            new_id,
            tools=(*TOOLS, *offered),
            facts=read_facts(FILES / "instructions" / "facts"),
            backtester=client,
            budget_default=budget_default,
            notifier=notifier,
        )
        chats.recover()  # before any request, so before any new reply (spec 6.2)
        report_backs = ReportBacks(
            chats.store, client, chats.relay_notices, now, new_id, chats.job_ended
        )
        feed = EventFeed(store, client, report_backs.job_finished, now, every=feed_every)
    except (StoreError, SettingsError) as e:
        log.error("%s", e)
        raise SystemExit(1) from e

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with store.held_open():
            try:
                chats.wake_due()  # marks that were due when it stopped; replies need the loop
            except (StoreError, ChatError):
                log.exception("wake-ups not started")
            try:
                chats.review_due()  # batches stored and not sent when it stopped
            except (StoreError, ChatError):
                log.exception("reviews not sent")
            tasks = [
                asyncio.create_task(relay_notices(chats, notice_every)),
                asyncio.create_task(feed.run()),
                asyncio.create_task(send_briefs(store, client, chats, now, brief_every)),
                asyncio.create_task(
                    fetch_daily(store, make_calendar or build_source, env, now, calendar_sleep)
                ),
                asyncio.create_task(
                    poll_forever(
                        store, make_accounts or build_account_source, env, now, accounts_sleep
                    )
                ),
            ]
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await chats.shutdown()

    app = FastAPI(title="assistant", version=version, docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=lifespan)  # fmt: skip
    app.state.chats = chats
    app.state.feed = feed
    app.add_middleware(OriginCheck, origin=origin, exempt=(WEBHOOK,))
    app.add_middleware(RequestLog, now=now)  # added last, so it also logs what is refused
    app.add_exception_handler(ApiError, api_error)
    app.add_exception_handler(RequestValidationError, bad_request)
    app.add_exception_handler(ChatError, chat_error)
    app.add_exception_handler(ProfileError, profile_error)
    app.add_exception_handler(NotOffered, not_offered)
    app.state.current_trader = trader_dependency(store, now)
    app.include_router(
        auth_router(
            store,
            passwords or Scrypt(),
            app.state.current_trader,
            now,
            new_token or (lambda: secrets.token_urlsafe(32)),
            secure=origin is not None and origin.startswith("https://"),
        )
    )

    app.include_router(chat_router(chats, app.state.current_trader, ping_every, exiting))
    app.include_router(profile_router(chats, app.state.current_trader))
    app.include_router(push_router(store, push_keys.public_key, app.state.current_trader, now))

    @app.get("/api/health")
    async def health() -> JSONResponse:
        writable, answers, fetched, cursor, poll = await asyncio.gather(
            asyncio.to_thread(store.writable),
            reachable(backtester_url, backtester_transport),
            asyncio.to_thread(_calendar_fetched, store),
            asyncio.to_thread(_event_cursor, store),
            asyncio.to_thread(_account_poll, store),
        )
        return JSONResponse(
            {
                "status": "ok" if writable else "degraded",
                "version": version,
                "db": "ok" if writable else "error",
                "backtester": "ok" if answers else "unreachable",
                "calendar_fetched": fetched,
                "event_cursor": cursor,
                "events_read": None if feed.events_read is None else _utc_iso(feed.events_read),
                "event_feed": "ok" if feed.reachable else "unreachable",
                "accounts_polled": None if poll.polled is None else _utc_iso(poll.polled),
                "accounts_poll_error": poll.error,
            },
            status_code=200 if writable else 503,
        )

    @app.post(WEBHOOK, status_code=204)
    async def webhook() -> Response:
        """Wakes the event reader; the body is never read (AC-22, AC-29)."""
        feed.wake()
        return Response(status_code=204)

    @app.get("/api/version")
    async def api_version() -> dict[str, str]:
        return {"version": version}

    if dist.is_dir():
        app.mount("/", ChatApp(directory=dist, html=True), name="chat-app")
    return app
