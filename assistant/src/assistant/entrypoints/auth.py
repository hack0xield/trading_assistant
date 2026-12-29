"""Login over HTTP: the session cookie, the dependency every chat route uses and the origin
check (`A0-runtime` AC-4–AC-8, spec 7.1)."""

# No `from __future__ import annotations`: FastAPI could not resolve the local dependency.

import asyncio
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.responses import Response

from assistant.app.ports import Store
from assistant.app.traders import SESSION_LIFE, login, logout, session_trader
from assistant.domain.passwords import Scrypt

COOKIE = "session"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
DEFAULT_PORTS = {"http": 80, "https": 443}


class ApiError(Exception):
    """Answered as `status` with `{"code": code}`."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code


async def api_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, ApiError)
    return JSONResponse({"code": error.code}, status_code=error.status)


def origin_of(url: str) -> str | None:
    """The `Origin` a browser sends from `url`; None when it is not an HTTP address."""
    parts = urlsplit(url)
    if parts.scheme not in DEFAULT_PORTS or not parts.hostname:
        return None
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    if parts.port not in (None, DEFAULT_PORTS[parts.scheme]):
        host = f"{host}:{parts.port}"
    return f"{parts.scheme}://{host}"


class OriginCheck:
    """ASGI middleware: a request that can change state is taken only from the chat app's own
    origin. With no origin set, none is. The `exempt` paths are not the chat app's: `backtester`'s
    webhook, which changes nothing itself (`A1-backtests-in-chat` D-7)."""

    def __init__(self, app: Any, origin: str | None, exempt: tuple[str, ...] = ()) -> None:
        self.app = app
        self.origin = origin.encode("latin-1") if origin else None
        self.exempt = exempt

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in SAFE_METHODS
            and scope["path"] not in self.exempt
        ):
            if self.origin is None or dict(scope["headers"]).get(b"origin") != self.origin:
                refusal = JSONResponse({"code": "bad_origin"}, status_code=403)
                await refusal(scope, receive, send)
                return
        await self.app(scope, receive, send)


def trader_dependency(store: Store, now: Callable[[], datetime]) -> Callable[[Request], str]:
    """The dependency of every chat route: the session's trader, or 401 (AC-4)."""

    def current_trader(request: Request) -> str:
        token = request.cookies.get(COOKIE)
        trader_id = session_trader(store, token, now()) if token else None
        if trader_id is None:
            raise ApiError(401, "unauthorized")
        return trader_id

    return current_trader


class LoginBody(BaseModel):
    trader_id: str
    password: str


class LogoutBody(BaseModel):
    endpoint: str | None = None  # of this browser's push subscription, when it has one


def auth_router(
    store: Store,
    passwords: Scrypt,
    current_trader: Callable[[Request], str],
    now: Callable[[], datetime],
    new_token: Callable[[], str],
    secure: bool,
) -> APIRouter:
    router = APIRouter()
    # One login at a time, so that parallel guesses cannot get past the failure count (AC-7).
    one_login = asyncio.Lock()

    @router.post("/api/login", status_code=204)
    async def log_in(body: LoginBody) -> Response:
        token = new_token()
        async with one_login:
            result = await asyncio.to_thread(
                login, store, passwords, body.trader_id, body.password, token, now()
            )
        if result != "ok":
            raise ApiError(429 if result == "locked" else 401, result)
        response = Response(status_code=204)
        response.set_cookie(
            COOKIE,
            token,
            max_age=int(SESSION_LIFE.total_seconds()),
            httponly=True,
            samesite="lax",
            secure=secure,
        )
        return response

    @router.post("/api/logout", status_code=204)
    def log_out(request: Request, body: LogoutBody | None = None) -> Response:
        if token := request.cookies.get(COOKIE):
            # Before the session ends: the device gets no push for this trader after it
            # (`A3-push` AC-8)
            trader_id = session_trader(store, token, now())
            if trader_id is not None and body is not None and body.endpoint is not None:
                store.delete_push_subscription(body.endpoint, trader_id)
            logout(store, token)
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, httponly=True, samesite="lax", secure=secure)
        return response

    @router.get("/api/me")
    def me(trader_id: Annotated[str, Depends(current_trader)]) -> dict[str, str]:
        return {"trader_id": trader_id}

    return router
