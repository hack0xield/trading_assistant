"""The chat API: chats and messages over HTTP, and the SSE streams of a reply and of the
trader's events (`A0-runtime` AC-9–AC-25, AC-47, AC-48). Its shapes are not contract: only the
chat app reads them.

Every route takes the trader from the session and hands it to `ChatService`, which answers
another trader's chat as a missing one (AC-12). The routes are `async`: the service and its
reply tasks live on the event loop.
"""

# No `from __future__ import annotations`: FastAPI could not resolve the local dependency.

import asyncio
import json
import logging
import signal
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel
from starlette.responses import Response

from assistant.app.chat import ChatError, ChatService, budget_fields, mark_info
from assistant.app.ports import StoreError
from assistant.app.replies import Subscription
from assistant.domain.chats import Chat, Message
from assistant.domain.traders import ModelChoice
from assistant.domain.usage import NotOffered
from assistant.entrypoints.auth import ApiError

log = logging.getLogger("assistant.chat")

PING = b"event: ping\ndata: {}\n\n"
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
EXIT_CHECK = 0.5  # seconds an idle stream takes to notice a shutdown
ERROR_STATUS = {
    "not_found": 404,
    "reply_in_progress": 409,
    "not_retryable": 409,
    "empty": 422,
    "too_long": 422,
    "budget_used_up": 402,
}


async def chat_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, ChatError)
    body = {"code": error.code}
    if error.budget is not None:
        body |= budget_fields(error.budget)
    return JSONResponse(body, status_code=ERROR_STATUS[error.code])


def uvicorn_exiting() -> bool:
    """Whether the uvicorn server of this process has been told to stop.

    uvicorn waits for open connections before its lifespan shutdown, so a stream can't learn of
    a shutdown from the app; it reads the flag of the server whose `handle_exit` holds SIGTERM,
    as `backtester`'s run stream does.
    """
    server = getattr(signal.getsignal(signal.SIGTERM), "__self__", None)
    return bool(getattr(server, "should_exit", False))


async def relay_notices(chats: ChatService, every: float) -> None:
    """Runs as long as the service: `asst notify` stores from a process of its own, and the
    poller the batches of new trades to review (`A2-discipline` AC-33)."""
    while True:
        await asyncio.sleep(every)
        try:
            chats.relay_notices()
        except (StoreError, ChatError):
            log.exception("notices not relayed")
        try:
            chats.review_due()
        except (StoreError, ChatError):
            log.exception("reviews not sent")


def _time(t: datetime) -> str:
    return t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def chat_json(chat: Chat) -> dict[str, Any]:
    return {
        "id": chat.id,
        "title": chat.title,
        "updated_at": _time(chat.updated_at),
        "unread": chat.unread,
        "writing": chat.writing,
    }


def message_json(message: Message) -> dict[str, Any]:
    return {
        "id": message.id,
        "chat_id": message.chat_id,
        "role": message.role,
        "parts": message.parts,
        "status": message.status,
        "created_at": _time(message.created_at),
        "rounds": message.rounds,
    }


def _event_json(event: dict[str, Any]) -> dict[str, Any]:
    """A trader event holds domain objects; a reply event is JSON as it is."""
    if event["type"] == "chat":
        return {**event, "chat": chat_json(event["chat"])}
    if event["type"] == "message":
        return {**event, "message": message_json(event["message"])}
    return event


def _frame(data: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(data, separators=(',', ':'))}\n\n".encode()


async def _frames(
    events: Subscription,
    first: bytes,
    allowed: Callable[[], bool],
    ping_every: float,
    exiting: Callable[[], bool],
) -> AsyncIterator[bytes]:
    """`first`, then the subscription's events, with a ping every `ping_every` seconds. It ends
    with the subscription, when the session no longer holds (AC-4, AC-8) or when the service is
    stopping, which an open stream would otherwise hold up."""
    loop = asyncio.get_running_loop()
    with events:
        yield first
        ping_at = loop.time() + ping_every
        while not exiting():
            try:
                async with asyncio.timeout_at(min(ping_at, loop.time() + EXIT_CHECK)):
                    frame = _frame(_event_json(await anext(events)))
            except TimeoutError:
                if loop.time() < ping_at:
                    continue
                frame = PING
                ping_at = loop.time() + ping_every
            except StopAsyncIteration:
                return
            if not allowed():
                return
            yield frame


class ChoiceBody(BaseModel):
    """The composer's model and effort; with neither, the trader's saved choice is used."""

    model: str | None = None
    effort: str | None = None

    def choice(self) -> ModelChoice | None:
        if self.model is not None:
            return ModelChoice(self.model, self.effort)
        if self.effort is not None:
            raise NotOffered(f"no model {self.effort}")  # nothing to check the effort against
        return None


class TextBody(ChoiceBody):
    text: str


def chat_router(
    chats: ChatService,
    current_trader: Callable[[Request], str],
    ping_every: float,
    exiting: Callable[[], bool] = uvicorn_exiting,
) -> APIRouter:
    router = APIRouter()
    Trader = Annotated[str, Depends(current_trader)]

    def stream(
        request: Request, trader_id: str, events: Subscription, first: bytes
    ) -> StreamingResponse:
        def allowed() -> bool:
            try:
                return current_trader(request) == trader_id
            except (ApiError, StoreError):
                return False

        return StreamingResponse(
            _frames(events, first, allowed, ping_every, exiting),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    @router.get("/api/chats")
    async def list_chats(trader_id: Trader) -> list[dict[str, Any]]:
        return [chat_json(chat) for chat in chats.store.chats(trader_id)]

    @router.post("/api/chats", status_code=201)
    async def new_chat(body: TextBody, trader_id: Trader) -> dict[str, Any]:
        sent = chats.send(trader_id, None, body.text, chats.clock(), body.choice())
        chats.start(sent.reply.id)
        return {
            "chat": chat_json(sent.chat),
            "message": message_json(sent.message),
            "reply_id": sent.reply.id,
        }

    @router.get("/api/chats/{chat_id}")
    async def open_chat(chat_id: str, trader_id: Trader) -> dict[str, Any]:
        chat, messages = chats.read(trader_id, chat_id)
        marks = chats.store.marks(trader_id, chat_id)
        return {
            "id": chat.id,
            "title": chat.title,
            "messages": list(map(message_json, messages)),
            "marks": list(map(mark_info, marks)),
        }

    @router.post("/api/chats/{chat_id}/messages", status_code=202)
    async def send_message(chat_id: str, body: TextBody, trader_id: Trader) -> dict[str, Any]:
        sent = chats.send(trader_id, chat_id, body.text, chats.clock(), body.choice())
        chats.start(sent.reply.id)
        return {"message": message_json(sent.message), "reply_id": sent.reply.id}

    @router.post("/api/chats/{chat_id}/replies/{reply_id}/stop", status_code=202)
    async def stop_reply(chat_id: str, reply_id: str, trader_id: Trader) -> Response:
        chats.stop(trader_id, chat_id, reply_id)
        return Response(status_code=202)

    @router.post("/api/chats/{chat_id}/marks/{mark_id}/stop", status_code=202)
    async def stop_waiting(chat_id: str, mark_id: str, trader_id: Trader) -> Response:
        chats.stop_waiting(trader_id, chat_id, mark_id)
        return Response(status_code=202)

    @router.post("/api/chats/{chat_id}/replies/{reply_id}/retry", status_code=202)
    async def retry_reply(
        chat_id: str, reply_id: str, trader_id: Trader, body: ChoiceBody | None = None
    ) -> dict[str, str]:
        choice = body.choice() if body is not None else None
        reply = chats.retry(trader_id, chat_id, reply_id, chats.clock(), choice)
        chats.start(reply.id)
        return {"reply_id": reply.id}

    @router.get("/api/chats/{chat_id}/replies/{reply_id}/stream")
    async def reply_stream(
        chat_id: str, reply_id: str, request: Request, trader_id: Trader
    ) -> StreamingResponse:
        events = chats.follow(trader_id, chat_id, reply_id)
        assert events.snapshot is not None
        snapshot = _frame({"type": "snapshot", "message": message_json(events.snapshot)})
        return stream(request, trader_id, events, snapshot)

    @router.get("/api/events")
    async def trader_events(request: Request, trader_id: Trader) -> StreamingResponse:
        # A ping first: the chat app knows at once that the stream is live.
        return stream(request, trader_id, chats.trader_events(trader_id), PING)

    return router
