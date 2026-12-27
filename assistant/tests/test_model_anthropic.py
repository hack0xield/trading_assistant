"""The Claude API provider on recorded streams (`A0-runtime` AC-37, AC-38, plan 1.3, 1.4)."""

import asyncio
import itertools
import json
import logging
import os
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx2
import pytest

from assistant.adapters.model_anthropic import AnthropicModel
from assistant.adapters.store import Store
from assistant.app.chat import ChatService
from assistant.app.ports import (
    CallStarted,
    CodeResult,
    CodeRun,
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
from assistant.entrypoints.api import create_app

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


def test_rl_ac14_the_request_streams_with_compaction_adaptive_thinking_and_the_cache_marker() -> (
    None
):
    _, [sent] = run(recorded("text"))

    assert str(sent.url) == "https://api.anthropic.com/v1/messages"
    assert sent.headers["authorization"] == "Bearer test-key"  # as SDK 2.x sends a key
    assert sent.headers["anthropic-beta"] == "compact-2026-01-12"
    assert json.loads(sent.content) == {
        "context_management": {
            "edits": [
                {"type": "compact_20260112", "trigger": {"type": "input_tokens", "value": 150000}}
            ]
        },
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
            budget_default=Decimal(200),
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


# Long chats (`A1-runtime-limits` AC-14, AC-17, AC-18, AC-21)

SUMMARY = "<summary>The trader backtests run r_1 at 1.25 profit factor.</summary>"


def sse(*events: dict) -> httpx2.Response:
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return httpx2.Response(
        200,
        headers={"content-type": "text/event-stream", "request-id": "req_011"},
        content=body.encode(),
    )


def summarised(content: str | None, stop: str = "end_turn", text: str | None = "Go on.") -> list:
    """A streamed turn that opens with a `compaction` block, as the API streams one: a start,
    one delta with the whole summary, a stop (Anthropic docs, "Streaming")."""
    events: list[dict] = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_02",
                "type": "message",
                "role": "assistant",
                "model": "claude-sonnet-5-6",
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {
                    "input_tokens": 900,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 0,
                    "output_tokens": 1,
                },
            },
        },
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "compaction", "content": None},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "compaction_delta", "content": content},
        },
        {"type": "content_block_stop", "index": 0},
    ]
    if text is not None:
        events += [
            {
                "type": "content_block_start",
                "index": 1,
                "content_block": {"type": "text", "text": ""},
            },
            {
                "type": "content_block_delta",
                "index": 1,
                "delta": {"type": "text_delta", "text": text},
            },
            {"type": "content_block_stop", "index": 1},
        ]
    iterations = [
        {
            "type": "compaction",
            "input_tokens": 180000,
            "output_tokens": 3500,
            "cache_read_input_tokens": 100,
            "cache_creation_input_tokens": 0,
        },
        {
            "type": "message",
            "input_tokens": 900,
            "output_tokens": 20,
            "cache_read_input_tokens": 2048,
            "cache_creation_input_tokens": 300,
        },
    ]
    events += [
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop, "stop_sequence": None},
            "usage": {
                "input_tokens": 900,
                "output_tokens": 20,
                "cache_read_input_tokens": 2048,
                "cache_creation_input_tokens": 300,
                "iterations": iterations,
            },
        },
        {"type": "message_stop"},
    ]
    return events


def test_rl_ac14_the_summary_goes_with_our_own_prompt() -> None:
    sent: list[httpx2.Request] = []

    def handler(req: httpx2.Request) -> httpx2.Response:
        sent.append(req)
        return recorded("text")

    async def call() -> None:
        model = AnthropicModel(
            "test-key",
            "claude-sonnet-5-6",
            httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
            summary_prompt="Summarise; call no tools.",
        )
        async for _ in model.stream(request()):
            pass

    asyncio.run(call())

    assert json.loads(sent[0].content)["context_management"] == {
        "edits": [
            {
                "type": "compact_20260112",
                "trigger": {"type": "input_tokens", "value": 150000},
                "instructions": "Summarise; call no tools.",
            }
        ]
    }


def test_rl_ac14_the_service_summarises_with_the_prompt_of_its_instructions_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in {
        "MODEL_PROVIDER": "anthropic",
        "MODEL": "claude-sonnet-5-6",
        "ANTHROPIC_API_KEY": "dummy-key",
    }.items():
        monkeypatch.setenv(name, value)

    app = create_app(db_path=tmp_path / "db.sqlite3")

    prompt = (PROJECT / "instructions" / "compaction.md").read_text(encoding="utf-8")
    assert app.state.chats.model.summary_prompt == prompt
    assert "Do not call any tools" in prompt  # spec 6.10


def test_rl_ac17_a_summarys_tokens_are_counted_and_its_block_stays_in_the_turn() -> None:
    events, _ = run(sse(*summarised(SUMMARY)))

    usage = [e for e in events if isinstance(e, Usage)]
    assert usage[-1] == Usage(180900, 3520, 2148, 300, None, True, 180000, 3500)
    assert events[-1] == TurnEnd(
        "end_turn",
        "req_011",
        [
            {"type": "compaction", "content": SUMMARY, "encrypted_content": None},
            {"type": "text", "text": "Go on."},
        ],
    )


def test_rl_ac17_a_call_with_no_summary_reports_no_summary_tokens() -> None:
    events, _ = run(recorded("text"))

    assert [e for e in events if isinstance(e, Usage)][-1].summary_input is None


def test_rl_ac21_a_compaction_block_with_no_summary_stays_in_the_turn_as_sent() -> None:
    events, _ = run(sse(*summarised(None)))

    assert isinstance(events[-1], TurnEnd)
    assert events[-1].raw_content[0] == {
        "type": "compaction",
        "content": None,
        "encrypted_content": None,
    }


def test_rl_ac18_a_chat_that_still_does_not_fit_after_its_summary_fails_as_too_long() -> None:
    events, _ = run(sse(*summarised(None, stop="model_context_window_exceeded", text=None)))

    assert events[-1] == ModelFailed("too_long", "req_011")


# Code execution (`A1-autonomous-analysis` D-1, plan 1.6)

CALLER = {"type": "code_execution_20260120", "tool_id": "srvtoolu_01"}


def code_stream(blocks: list[dict], stop: str) -> httpx2.Response:
    """A stream of whole blocks, as the API sends them at each block's start."""
    message = {
        "id": "msg_01",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-6",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 1},
    }
    events: list[dict] = [{"type": "message_start", "message": message}]
    for i, block in enumerate(blocks):
        start = {**block, "input": {}} if "input" in block else block
        events.append({"type": "content_block_start", "index": i, "content_block": start})
        if "input" in block:
            delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
            events.append({"type": "content_block_delta", "index": i, "delta": delta})
        events.append({"type": "content_block_stop", "index": i})
    container = {"id": "container_01", "expires_at": "2026-12-27T12:00:00Z"}
    delta = {"stop_reason": stop, "stop_sequence": None, "container": container}
    events.append({"type": "message_delta", "delta": delta, "usage": {"output_tokens": 40}})
    events.append({"type": "message_stop"})
    text = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return httpx2.Response(
        200,
        headers={"content-type": "text/event-stream", "request-id": "req_011"},
        content=text.encode(),
    )


def test_aa_ac1_code_and_its_calls_map_to_events_and_are_kept_as_sent() -> None:
    run_block = {
        "type": "server_tool_use",
        "id": "srvtoolu_01",
        "name": "code_execution",
        "input": {"code": "print(1)"},
    }
    use = {"type": "tool_use", "id": "toolu_01", "name": "list_jobs", "input": {}, "caller": CALLER}

    events, _ = run(code_stream([run_block, use], "tool_use"))

    assert CodeRun("srvtoolu_01", "code_execution", {"code": "print(1)"}) in events
    assert ToolUse("toolu_01", "list_jobs", {}, "srvtoolu_01") in events
    end = events[-1]
    assert isinstance(end, TurnEnd)
    assert (end.stop, end.container) == ("tool_use", "container_01")
    assert end.raw_content == [run_block, use]


def test_aa_ac3_codes_next_call_sent_whole_in_message_start_maps_to_a_tool_use() -> None:
    # Seen live: the turn that only carries code's next call has 0 tokens, its block already
    # in `message_start`, and neither block events nor `message_delta`
    use = {"type": "tool_use", "id": "toolu_02", "name": "list_jobs", "input": {}, "caller": CALLER}
    message = {
        "id": "msg_02",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-6",
        "content": [use],
        "stop_reason": "tool_use",
        "stop_sequence": None,
        "usage": {"input_tokens": 0, "output_tokens": 0},
    }

    events, _ = run(sse({"type": "message_start", "message": message}, {"type": "message_stop"}))

    assert ToolUse("toolu_02", "list_jobs", {}, "srvtoolu_01") in events
    usage = [e for e in events if isinstance(e, Usage)]
    assert usage[-1].complete
    end = events[-1]
    assert isinstance(end, TurnEnd)
    assert (end.stop, end.raw_content) == ("tool_use", [use])


def test_aa_ac3_a_streamed_call_is_not_given_twice() -> None:
    use = {"type": "tool_use", "id": "toolu_01", "name": "list_jobs", "input": {}, "caller": CALLER}

    events, _ = run(code_stream([use], "tool_use"))

    assert [e for e in events if isinstance(e, ToolUse)] == [
        ToolUse("toolu_01", "list_jobs", {}, "srvtoolu_01")
    ]
    assert [e.complete for e in events if isinstance(e, Usage)] == [False, True]


def ran(kind: str, **fields: object) -> dict:
    return {"type": kind, **fields}


@pytest.mark.parametrize(
    ("tool", "content", "output", "error_text"),
    [
        (
            "code_execution",
            ran("code_execution_result", stdout="2\n", stderr="", return_code=0, content=[]),
            "2\n",
            None,
        ),
        (
            "bash_code_execution",
            ran("bash_code_execution_result", stdout="a", stderr="boom", return_code=1, content=[]),
            "a",
            "boom",
        ),
        (
            "code_execution",
            ran("code_execution_tool_result_error", error_code="execution_time_exceeded"),
            "",
            "execution_time_exceeded",
        ),
        (
            "text_editor_code_execution",
            ran("text_editor_code_execution_view_result", content="x = 1", file_type="text"),
            "x = 1",
            None,
        ),
    ],
)
def test_aa_ac5_a_runs_result_block_gives_its_output_or_error(
    tool: str, content: dict, output: str, error_text: str | None
) -> None:
    block = {"type": f"{tool}_tool_result", "tool_use_id": "srvtoolu_01", "content": content}

    events, _ = run(code_stream([block], "pause_turn"))

    assert CodeResult("srvtoolu_01", output, error_text) in events
    end = events[-1]
    assert isinstance(end, TurnEnd)
    assert end.stop == "pause_turn"
    assert end.raw_content[0]["type"] == block["type"]
    assert end.raw_content[0]["content"]["type"] == content["type"]


def test_aa_ac3_the_request_names_the_sandbox_of_the_replys_earlier_calls() -> None:
    sent: list[httpx2.Request] = []

    def handler(req: httpx2.Request) -> httpx2.Response:
        sent.append(req)
        return recorded("text")

    async def call() -> None:
        model = AnthropicModel(
            "test-key",
            "claude-sonnet-5-6",
            httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        )
        async for _ in model.stream(replace(request(), container="container_01")):
            pass

    asyncio.run(call())

    assert json.loads(sent[0].content)["container"] == "container_01"
