"""The `Model` port on the Claude API (`A0-runtime` AC-37, AC-38; plan 1.3, 1.4).

One `stream` is one Messages request, retried by the SDK. The loop prices the reported counts
(AC-28), so `cost_usd` stays empty here.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

import anthropic
import httpx2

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

MAX_TOKENS = 64_000
# Any other stop reason ends the turn as `end_turn`.
STOPS: dict[str, Stop] = {
    "tool_use": "tool_use",
    "max_tokens": "max_tokens",
    "model_context_window_exceeded": "max_tokens",
    "refusal": "refusal",
}
TOO_LONG = ("prompt is too long", "exceed context limit")  # in the API's error text


class AnthropicModel:
    provider = "anthropic"

    def __init__(
        self, api_key: str, model: str, http_client: httpx2.AsyncClient | None = None
    ) -> None:
        self.model = model
        self.client = anthropic.AsyncAnthropic(api_key=api_key, http_client=http_client)

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        profile = request.trader_user_profile_id
        request_id = None
        try:
            async with self.client.messages.stream(
                model=request.model,
                max_tokens=MAX_TOKENS,
                # The shared part ends in its own breakpoint, so traders share its cache
                # (`A1-settings` spec 7.3); the trader's part follows it.
                system=[
                    {
                        "type": "text",
                        "text": request.system,
                        "cache_control": {"type": "ephemeral"},
                    },
                    {"type": "text", "text": request.trader_context},
                ],
                tools=request.tools,
                messages=request.messages,
                thinking={"type": "adaptive", "display": "summarized"},
                output_config={"effort": request.effort} if request.effort else anthropic.omit,
                cache_control={"type": "ephemeral"},
                user_profile_id=profile if profile else anthropic.omit,
            ) as stream:
                request_id = stream.request_id
                if request_id:
                    yield CallStarted(request_id)
                async for event in stream:
                    match event.type:
                        case "message_start":
                            yield _usage(stream.current_message_snapshot.usage, False)
                        case "content_block_delta" if event.delta.type == "text_delta":
                            yield TextDelta(event.delta.text)
                        case "content_block_stop":
                            block = event.content_block
                            if block.type == "thinking" and block.thinking:
                                yield ThinkingDone(block.thinking)
                            elif block.type == "tool_use":
                                yield ToolUse(block.id, block.name, block.input)
                        case "message_delta":
                            yield _usage(stream.current_message_snapshot.usage, True)
                message = await stream.get_final_message()
        except (anthropic.AnthropicError, httpx2.HTTPError, ValueError) as e:
            request_id = getattr(e, "request_id", None) or request_id
            kind = "too_long" if _too_long(e) else "unavailable"
            log.error(
                "anthropic call failed kind=%s request=%s: %s: %s",
                kind,
                request_id,
                type(e).__name__,
                str(e)[:500],
            )
            yield ModelFailed(kind, request_id)
            return

        content = _raw_content(message.content)
        if message.stop_reason is None:
            log.error("anthropic stream ended early request=%s", request_id)
            yield ModelFailed("unavailable", request_id)
        elif message.stop_reason == "model_context_window_exceeded" and not content:
            yield ModelFailed("too_long", request_id)
        else:
            yield TurnEnd(STOPS.get(message.stop_reason, "end_turn"), request_id, content)


def _usage(usage: Any, complete: bool) -> Usage:
    return Usage(
        usage.input_tokens,
        usage.output_tokens,
        usage.cache_read_input_tokens,
        usage.cache_creation_input_tokens,
        None,
        complete,
    )


def _too_long(e: Exception) -> bool:
    if not isinstance(e, anthropic.APIStatusError):
        return False
    text = str(e).lower()
    return e.status_code == 413 or any(phrase in text for phrase in TOO_LONG)


def _raw_content(blocks: list[Any]) -> list[dict[str, Any]]:
    """The turn's blocks as the API sent them, to replay unchanged (plan 1.3). A block the API
    would refuse back is left out: thinking cut off before its signature, and empty text."""
    content = []
    for block in blocks:
        raw = block.to_dict(mode="json")
        raw.pop("parsed_output", None)  # the SDK's own field
        if raw["type"] == "thinking" and not raw.get("signature"):
            continue
        if raw["type"] == "text" and not raw.get("text"):
            continue
        content.append(raw)
    return content
