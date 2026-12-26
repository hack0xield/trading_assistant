"""The Claude API provider on recorded streams (`A0-runtime` AC-37, AC-38, plan 1.3, 1.4)."""

import asyncio
import itertools
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

import httpx2
import pytest

from assistant.adapters.model_anthropic import AnthropicModel
from assistant.adapters.store import Store
from assistant.app.chat import ChatService
from assistant.app.ports import (
    CallStarted,
    ModelEvent,
    ModelFailed,
    ModelRequest,
    TextDelta,
    ThinkingDone,
    ToolUse,
    TurnEnd,
    Usage,
)
from assistant.domain.usage import Purpose, parse_models

PROJECT = Path(__file__).resolve().parent.parent
DATA = Path(__file__).resolve().parent / "data" / "anthropic"
TOOL = {"name": "current_time", "description": "The time.", "input_schema": {"type": "object"}}
THINKING = {
    "type": "thinking",
    "thinking": "The trader asks for the time.",
    "signature": "c2lnbmF0dXJl",
}


def request(
    profile: str | None = None, model: str = "claude-sonnet-5-6", effort: str = "medium"
) -> ModelRequest:
    return ModelRequest(
        system="Be brief.",
        tools=[TOOL],
        messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        purpose=Purpose.CHAT,
        trader_user_profile_id=profile,
        model=model,
        effort=effort,
        trader_context="Language: ru",
    )


def recorded(name: str) -> httpx2.Response:
    return httpx2.Response(
        200,
        headers={"content-type": "text/event-stream", "request-id": "req_011"},
        content=(DATA / f"{name}.sse").read_bytes(),
    )


def error(status: int, kind: str, message: str) -> httpx2.Response:
    return httpx2.Response(
        status,
        headers={"request-id": "req_err", "retry-after-ms": "1"},
        json={"type": "error", "error": {"type": kind, "message": message}},
    )


def run(
    *answers: httpx2.Response, profile: str | None = None
) -> tuple[list[ModelEvent], list[httpx2.Request]]:
    """One `stream` call against the given answers, the last one repeated."""
    sent: list[httpx2.Request] = []

    def handler(req: httpx2.Request) -> httpx2.Response:
        sent.append(req)
        return answers[min(len(sent), len(answers)) - 1]

    async def call() -> list[ModelEvent]:
        model = AnthropicModel(
            "test-key",
            "claude-sonnet-5-6",
            httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        )
        return [event async for event in model.stream(request(profile))]

    return asyncio.run(call()), sent


def test_the_request_streams_with_adaptive_thinking_and_the_cache_marker() -> None:
    _, [sent] = run(recorded("text"))

    assert str(sent.url) == "https://api.anthropic.com/v1/messages"
    assert sent.headers["authorization"] == "Bearer test-key"  # as SDK 2.x sends a key
    assert "anthropic-beta" not in sent.headers
    assert json.loads(sent.content) == {
        "model": "claude-sonnet-5-6",
        "max_tokens": 64000,
        "stream": True,
        "system": [
            {"type": "text", "text": "Be brief.", "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": "Language: ru"},
        ],
        "tools": [TOOL],
        "messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        "thinking": {"type": "adaptive", "display": "summarized"},
        "output_config": {"effort": "medium"},
        "cache_control": {"type": "ephemeral"},
    }


def test_st_ac22_the_request_names_its_own_model_and_effort() -> None:
    sent: list[httpx2.Request] = []

    def handler(req: httpx2.Request) -> httpx2.Response:
        sent.append(req)
        return recorded("text")

    async def call() -> None:
        model = AnthropicModel(
            "test-key",
            "claude-sonnet-5-6",  # the target's `MODEL`
            httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        )
        async for _ in model.stream(request(model="claude-opus-5-6", effort="xhigh")):
            pass

    asyncio.run(call())

    body = json.loads(sent[0].content)
    assert (body["model"], body["output_config"]) == ("claude-opus-5-6", {"effort": "xhigh"})


def test_rt_ac37_a_traders_user_profile_goes_in_the_header_and_nowhere_else() -> None:
    _, [sent] = run(recorded("text"), profile="uprof_ann")

    assert sent.headers["anthropic-user-profile-id"] == "uprof_ann"
    assert b"uprof_ann" not in sent.content


def test_rt_ac38_without_a_user_profile_no_header_is_sent() -> None:
    _, [sent] = run(recorded("text"))

    assert "anthropic-user-profile-id" not in sent.headers


def test_a_reply_maps_to_events_usage_and_the_raw_blocks() -> None:
    events, _ = run(recorded("text"))

    assert events == [
        CallStarted("req_011"),
        Usage(12, 1, 2048, 300, None, False),
        ThinkingDone("The trader asks for the time."),
        TextDelta("Hello, "),
        TextDelta("trader."),
        Usage(12, 57, 2048, 300, None, True),
        TurnEnd("end_turn", "req_011", [THINKING, {"type": "text", "text": "Hello, trader."}]),
    ]


def test_a_tool_call_maps_to_a_tool_use() -> None:
    events, _ = run(recorded("tool_use"))

    assert ToolUse("toolu_01", "current_time", {}) in events
    assert events[-1] == TurnEnd(
        "tool_use",
        "req_011",
        [THINKING, {"type": "tool_use", "id": "toolu_01", "name": "current_time", "input": {}}],
    )


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_refusal_and_max_tokens_stops_are_kept(stop: str) -> None:
    events, _ = run(recorded(stop))

    assert isinstance(events[-1], TurnEnd)
    assert events[-1].stop == stop


@pytest.mark.parametrize(
    "answer",
    [
        error(400, "invalid_request_error", "prompt is too long: 1000001 tokens > 1000000"),
        error(413, "request_too_large", "Request exceeds the maximum size"),
    ],
)
def test_a_too_long_chat_fails_as_too_long_without_a_retry(answer: httpx2.Response) -> None:
    events, sent = run(answer)

    assert events == [ModelFailed("too_long", "req_err")]
    assert len(sent) == 1


def test_an_overloaded_api_fails_as_unavailable_after_two_retries(
    caplog: pytest.LogCaptureFixture,
) -> None:
    events, sent = run(error(529, "overloaded_error", "Overloaded"))

    assert events == [ModelFailed("unavailable", "req_err")]
    assert len(sent) == 3
    assert "request=req_err" in caplog.text


@pytest.mark.parametrize("status", [400, 401])
def test_any_other_api_error_is_unavailable(status: int) -> None:
    events, sent = run(error(status, "invalid_request_error", "no"))

    assert events == [ModelFailed("unavailable", "req_err")]
    assert len(sent) == 1


def test_an_error_inside_the_stream_keeps_the_usage_reported_before_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)

    events, _ = run(recorded("overloaded"))

    assert events == [
        CallStarted("req_011"),
        Usage(12, 1, 2048, 300, None, False),
        TextDelta("Hel"),
        ModelFailed("unavailable", "req_011"),
    ]


def test_rt_ac43_a_call_stopped_after_its_first_event_already_gave_its_request_id() -> None:
    async def first_event() -> ModelEvent:
        model = AnthropicModel(
            "test-key",
            "claude-sonnet-5-6",
            httpx2.AsyncClient(transport=httpx2.MockTransport(lambda _: recorded("text"))),
        )
        stream = model.stream(request())
        try:
            return await anext(stream)
        finally:
            await stream.aclose()  # the trader stops the reply (AC-19)

    assert asyncio.run(first_event()) == CallStarted("req_011")


def test_an_unreachable_api_is_unavailable() -> None:
    def handler(req: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=req)

    async def call() -> list[ModelEvent]:
        model = AnthropicModel(
            "test-key",
            "claude-sonnet-5-6",
            httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        )
        model.client.max_retries = 0  # the retries back off for over a second
        return [event async for event in model.stream(request())]

    assert asyncio.run(call()) == [ModelFailed("unavailable", None)]


@pytest.mark.paid
def test_a_chats_second_message_reads_the_prompt_cache(tmp_path: Path) -> None:
    """Spec 7.3, against the real API: `uv run pytest -m paid` with `ANTHROPIC_API_KEY` set."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        pytest.skip("ANTHROPIC_API_KEY is not set")
    store = Store.open(tmp_path / "assistant.sqlite3")
    now = datetime.now(UTC)
    store.add_trader("smoke", "hash", now)
    # Above the 512 tokens a prompt must have to be cached
    instructions = "Answer in one short sentence.\n" + "".join(
        f"Rule {n}: never give a number that no tool returned.\n" for n in range(80)
    )
    models = parse_models(json.loads((PROJECT / "config" / "prices.json").read_text()))
    ids = itertools.count(1)

    async def two_messages() -> None:
        chats = ChatService(
            store,
            AnthropicModel(key, "claude-sonnet-5-6"),
            instructions,
            models,
            lambda: datetime.now(UTC),
            lambda: f"id{next(ids)}",
        )
        chat_id = None
        for text in ["Say hello.", "Say goodbye."]:
            sent = chats.send("smoke", chat_id, text, datetime.now(UTC))
            chat_id = sent.chat.id
            chats.start(sent.reply.id)
            await chats.wait(sent.reply.id)

    asyncio.run(two_messages())

    entries = store.usage(now, datetime.now(UTC))
    assert len(entries) == 2
    assert (entries[1].tokens.cache_read or 0) > 0


def test_st_ac10_the_traders_part_is_a_second_system_block_after_the_shared_one() -> None:
    """Spec 7.3: the shared block has its own cache breakpoint, so traders share it."""
    _, [sent] = run(recorded("text"))

    shared, own = json.loads(sent.content)["system"]
    assert (shared["text"], shared["cache_control"]) == ("Be brief.", {"type": "ephemeral"})
    assert own == {"type": "text", "text": "Language: ru"}
