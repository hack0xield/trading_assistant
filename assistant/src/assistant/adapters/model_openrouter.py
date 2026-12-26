"""The `Model` port on OpenRouter's chat completions (`A0-runtime` AC-29, AC-35), for
development and evals only (D-6). It offers no choice (`A1-settings` AC-27): every call goes to
`MODEL`, with no effort level.

Requests and answers are translated from and to the Messages API's block shape. The cost is the
one OpenRouter reports (AC-29); with none it stays empty and the call incomplete (spec 6.9).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from decimal import Decimal
from typing import Any

import httpx

from assistant.app.ports import (
    CallStarted,
    ModelEvent,
    ModelFailed,
    ModelRequest,
    Stop,
    TextDelta,
    ThinkingDone,
    ToolUse,
    TurnEnd,
    Usage,
)

log = logging.getLogger("assistant.model")

URL = "https://openrouter.ai/api/v1/chat/completions"
RETRIES = 2  # as many as the Anthropic SDK makes
RETRYABLE = frozenset({408, 409, 429})  # and every 5xx
MAX_WAIT = 10.0  # seconds between two tries
TIMEOUT = httpx.Timeout(600.0, connect=10.0)
STOPS: dict[str, Stop] = {
    "stop": "end_turn",
    "tool_calls": "tool_use",
    "length": "max_tokens",
    "content_filter": "refusal",
}
TOO_LONG = ("maximum context length", "context_length_exceeded", "prompt is too long")


class _Failed(Exception):
    def __init__(self, text: str, too_long: bool = False) -> None:
        super().__init__(text)
        self.too_long = too_long


class OpenRouterModel:
    provider = "openrouter"

    def __init__(
        self,
        api_key: str,
        model: str,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.model = model
        self.client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {api_key}"}, transport=transport, timeout=TIMEOUT
        )
        self.sleep = sleep

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        answer = _Answer()
        try:
            response = await self._open(_body(self.model, request))
            try:
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue  # blank lines and keep-alive comments
                    data = line.removeprefix("data:").strip()
                    if data == "[DONE]":
                        break
                    for event in answer.take(data):
                        yield event
            finally:
                await response.aclose()
            if answer.finish not in STOPS:
                raise _Failed(f"the stream ended with finish_reason {answer.finish!r}")
        except (httpx.HTTPError, _Failed, ValueError) as e:
            kind = "too_long" if isinstance(e, _Failed) and e.too_long else "unavailable"
            log.error(
                "openrouter call failed kind=%s request=%s: %s: %s",
                kind,
                answer.id,
                type(e).__name__,
                str(e)[:500],
            )
            yield ModelFailed(kind, answer.id)
            return
        finally:
            if not answer.priced:  # a stopped call included
                log.warning("openrouter reported no cost request=%s", answer.id)
        for event in answer.end():
            yield event

    async def _open(self, body: dict[str, Any]) -> httpx.Response:
        """The answering response, its body unread, after up to `RETRIES` more tries."""
        for tries in range(RETRIES + 1):
            wait = 0.5 * 2**tries
            try:
                response = await self.client.send(
                    self.client.build_request("POST", URL, json=body), stream=True
                )
            except httpx.TransportError:
                if tries == RETRIES:
                    raise
            else:
                if response.status_code == 200:
                    return response
                status = response.status_code
                try:
                    text = (await response.aread()).decode(errors="replace")
                finally:
                    await response.aclose()
                if tries == RETRIES or not (status in RETRYABLE or status >= 500):
                    too_long = status == 413 or any(p in text.lower() for p in TOO_LONG)
                    raise _Failed(f"HTTP {status}: {text}", too_long)
                after = response.headers.get("retry-after", "")
                if after.isdigit():
                    wait = float(after)
            await self.sleep(min(wait, MAX_WAIT))
        raise AssertionError("unreachable")


class _Answer:
    """One streamed answer as it arrives."""

    def __init__(self) -> None:
        self.id: str | None = None
        self.finish: str | None = None
        self.priced = False
        self.text = ""
        self.reasoning = ""
        self.thought: list[str] = []
        self.calls: dict[int, dict[str, str]] = {}

    def take(self, data: str) -> list[ModelEvent]:
        chunk = json.loads(data, parse_float=Decimal)
        if not isinstance(chunk, dict):
            raise _Failed(f"unexpected chunk: {data}")
        events: list[ModelEvent] = []
        if chunk.get("id") and self.id is None:
            events.append(CallStarted(chunk["id"]))
        self.id = chunk.get("id") or self.id
        if chunk.get("error"):
            text = json.dumps(chunk["error"], default=str)
            raise _Failed(text, any(p in text.lower() for p in TOO_LONG))
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            reasoning = delta.get("reasoning")
            if isinstance(reasoning, str):
                self.reasoning += reasoning
            content = delta.get("content")
            if content:
                events.extend(self._thinking_done())
                self.text += content
                events.append(TextDelta(content))
            for call in delta.get("tool_calls") or []:
                events.extend(self._thinking_done())
                held = self.calls.setdefault(call.get("index", 0), {"id": "", "name": "", "a": ""})
                function = call.get("function") or {}
                held["id"] = call.get("id") or held["id"]
                held["name"] = function.get("name") or held["name"]
                held["a"] += function.get("arguments") or ""
            self.finish = choice.get("finish_reason") or self.finish
        if isinstance(chunk.get("usage"), dict):
            events.append(self._usage(chunk["usage"]))
        return events

    def end(self) -> list[ModelEvent]:
        """The tool calls, whole only now, and the end of the turn."""
        events = self._thinking_done()
        content: list[dict[str, Any]] = [{"type": "thinking", "thinking": t} for t in self.thought]
        if self.text:
            content.append({"type": "text", "text": self.text})
        for _, call in sorted(self.calls.items()):
            args = _arguments(call["a"])
            events.append(ToolUse(call["id"], call["name"], args))
            content.append(
                {"type": "tool_use", "id": call["id"], "name": call["name"], "input": args}
            )
        stop = STOPS[self.finish or "stop"]
        if stop == "end_turn" and self.calls:
            stop = "tool_use"
        events.append(TurnEnd(stop, self.id, content))
        return events

    def _thinking_done(self) -> list[ModelEvent]:
        if not self.reasoning:
            return []
        text, self.reasoning = self.reasoning, ""
        self.thought.append(text)
        return [ThinkingDone(text)]

    def _usage(self, usage: dict[str, Any]) -> Usage:
        details = usage.get("prompt_tokens_details") or {}
        cache_read = _count(details.get("cached_tokens"))
        cache_write = _count(details.get("cache_write_tokens"))
        tokens = _count(usage.get("prompt_tokens"))
        if tokens is not None:  # the ledger's input excludes the cached tokens, as Anthropic's does
            tokens = max(tokens - (cache_read or 0) - (cache_write or 0), 0)
        cost = _cost(usage.get("cost"))
        self.priced = cost is not None
        return Usage(
            tokens,
            _count(usage.get("completion_tokens")),
            cache_read,
            cache_write,
            cost,
            self.priced,
        )


def _count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _cost(value: Any) -> Decimal | None:
    """OpenRouter's `cost`, or None for anything but a finite number from 0 up (spec 9.4)."""
    if type(value) is int:
        value = Decimal(value)
    if isinstance(value, Decimal) and value.is_finite() and value >= 0:
        return value
    return None


def _arguments(text: str) -> Any:
    """The parsed arguments; the raw text when it is not JSON, which the loop refuses (6.5)."""
    try:
        return json.loads(text or "{}")
    except ValueError:
        return text


def _body(model: str, request: ModelRequest) -> dict[str, Any]:
    system = f"{request.system}\n{request.trader_context}"
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for message in request.messages:
        messages.extend(_translate(message["role"], message["content"]))
    return {
        "model": model,
        "stream": True,
        "usage": {"include": True},
        "messages": messages,
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["input_schema"],
                },
            }
            for t in request.tools
        ],
    }


def _translate(role: str, blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One Messages API turn as chat completion messages; thinking is not sent back."""
    text = "\n\n".join(b["text"] for b in blocks if b["type"] == "text")
    if role == "assistant":
        calls = [
            {
                "id": b["id"],
                "type": "function",
                "function": {
                    "name": b["name"],
                    "arguments": b["input"]
                    if isinstance(b["input"], str)
                    else json.dumps(b["input"]),
                },
            }
            for b in blocks
            if b["type"] == "tool_use"
        ]
        if not text and not calls:
            return []
        message: dict[str, Any] = {"role": "assistant", "content": text or None}
        if calls:
            message["tool_calls"] = calls
        return [message]
    # Tool results answer the turn before, so they come first.
    out = [
        {"role": "tool", "tool_call_id": b["tool_use_id"], "content": b["content"]}
        for b in blocks
        if b["type"] == "tool_result"
    ]
    if text:
        out.append({"role": "user", "content": text})
    return out
