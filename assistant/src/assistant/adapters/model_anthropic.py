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
    CodeResult,
    CodeRun,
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
# A request this long first has the API summarise the chat's older turns into a `compaction`
# block that stands in for them (`A1-runtime-limits` AC-14, D-3).
COMPACT_AT = 150_000  # input tokens
COMPACTION_BETA = "compact-2026-01-12"
# Any other stop reason ends the turn as `end_turn`.
STOPS: dict[str, Stop] = {
    "tool_use": "tool_use",
    "max_tokens": "max_tokens",
    "model_context_window_exceeded": "max_tokens",
    "refusal": "refusal",
    "pause_turn": "pause_turn",
}
# The server tools code execution brings; each one's result block is `<name>_tool_result`
CODE_RUNS = frozenset({"code_execution", "bash_code_execution", "text_editor_code_execution"})
CODE_RESULTS = frozenset(f"{name}_tool_result" for name in CODE_RUNS)
TOO_LONG = ("prompt is too long", "exceed context limit")  # in the API's error text


class AnthropicModel:
    provider = "anthropic"

    def __init__(
        self,
        api_key: str,
        model: str,
        http_client: httpx2.AsyncClient | None = None,
        summary_prompt: str = "",
    ) -> None:
        self.model = model
        self.client = anthropic.AsyncAnthropic(api_key=api_key, http_client=http_client)
        # Ours replaces the API's default, which can make the model call a tool in place of the
        # summary (spec 6.10); with none, the API's default applies.
        self.summary_prompt = summary_prompt
        compact: dict[str, Any] = {
            "type": "compact_20260112",
            "trigger": {"type": "input_tokens", "value": COMPACT_AT},
        }
        if summary_prompt:
            compact["instructions"] = summary_prompt
        self.context_management = {"edits": [compact]}

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        profile = request.trader_user_profile_id
        request_id = None
        try:
            async with self.client.beta.messages.stream(
                betas=[COMPACTION_BETA],
                context_management=self.context_management,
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
                container=request.container if request.container else anthropic.omit,
                user_profile_id=profile if profile else anthropic.omit,
            ) as stream:
                request_id = stream.request_id
                if request_id:
                    yield CallStarted(request_id)
                streamed: set[int] = set()  # the blocks the stream started
                delta_seen = False
                async for event in stream:
                    match event.type:
                        case "message_start":
                            yield _usage(stream.current_message_snapshot.usage, False)
                        case "content_block_start":
                            streamed.add(event.index)
                        case "content_block_delta" if event.delta.type == "text_delta":
                            yield TextDelta(event.delta.text)
                        case "content_block_stop":
                            for done in _block_events(event.content_block):
                                yield done
                        case "message_delta":
                            delta_seen = True
                            yield _usage(stream.current_message_snapshot.usage, True)
                message = await stream.get_final_message()
                # A turn that only carries code's next call to our tools comes whole in
                # `message_start`, with no block events and no `message_delta` (seen live,
                # 2026-12-27: 0 tokens), so its blocks and usage are read from the message
                for i, block in enumerate(message.content):
                    if i not in streamed:
                        if block.type == "text" and block.text:
                            yield TextDelta(block.text)
                        for done in _block_events(block):
                            yield done
                if not delta_seen:
                    yield _usage(message.usage, True)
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
        elif message.stop_reason == "model_context_window_exceeded" and not [
            b for b in content if b["type"] != "compaction"
        ]:  # a summary alone did not make the chat fit (`A1-runtime-limits` AC-18)
            yield ModelFailed("too_long", request_id)
        else:
            yield TurnEnd(
                STOPS.get(message.stop_reason, "end_turn"),
                request_id,
                content,
                message.container.id if message.container else None,
            )


def _block_events(block: Any) -> list[ModelEvent]:
    """The events a finished block gives: thinking, a call to our tools, or a code run or
    its result."""
    if block.type == "thinking" and block.thinking:
        return [ThinkingDone(block.thinking)]
    if block.type == "tool_use":
        caller = getattr(block.caller, "tool_id", None)
        return [ToolUse(block.id, block.name, block.input, caller)]
    if block.type == "server_tool_use" and block.name in CODE_RUNS:
        return [CodeRun(block.id, block.name, block.input)]
    if block.type in CODE_RESULTS:
        return [_code_result(block.tool_use_id, block.content)]
    return []


def _usage(usage: Any, complete: bool) -> Usage:
    """The top-level counts leave out the summary's iteration, so the counts sum every
    iteration when the API reports them (`A1-runtime-limits` AC-17; Anthropic docs "Compaction
    at a token threshold", Understanding usage)."""
    iterations = usage.iterations or []
    if not iterations:
        return Usage(
            usage.input_tokens,
            usage.output_tokens,
            usage.cache_read_input_tokens,
            usage.cache_creation_input_tokens,
            None,
            complete,
        )
    summaries = [i for i in iterations if i.type == "compaction"]
    return Usage(
        sum(i.input_tokens or 0 for i in iterations),
        sum(i.output_tokens or 0 for i in iterations),
        sum(i.cache_read_input_tokens or 0 for i in iterations),
        sum(i.cache_creation_input_tokens or 0 for i in iterations),
        None,
        complete,
        sum(i.input_tokens or 0 for i in summaries) if summaries else None,
        sum(i.output_tokens or 0 for i in summaries) if summaries else None,
    )


def _code_result(run_id: str, content: Any) -> CodeResult:
    """A run's output, or its error: the result block's error code, or the `stderr` of a
    non-zero exit."""
    result = content.to_dict(mode="json")
    if result["type"].endswith("_tool_result_error"):
        return CodeResult(run_id, "", result["error_code"])
    if "return_code" in result:  # code or a shell command
        out, err, status = result.get("stdout", ""), result["stderr"], result["return_code"]
        if status:
            return CodeResult(run_id, out, err or f"exit code {status}")
        return CodeResult(run_id, out + err, None)
    # A file operation: the text viewed, or the changed lines
    text = result.get("content") or "\n".join(result.get("lines") or [])
    return CodeResult(run_id, text, None)


def _too_long(e: Exception) -> bool:
    if not isinstance(e, anthropic.APIStatusError):
        return False
    text = str(e).lower()
    return e.status_code == 413 or any(phrase in text for phrase in TOO_LONG)


def _raw_content(blocks: list[Any]) -> list[dict[str, Any]]:
    """The turn's blocks as the API sent them, to replay unchanged (plan 1.3). A block the API
    would refuse back is left out: thinking cut off before its signature, and empty text. A
    `compaction` block stays as sent, also with no summary; the loop judges it."""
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
