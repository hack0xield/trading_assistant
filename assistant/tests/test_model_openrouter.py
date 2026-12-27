"""The OpenRouter provider on recorded streams (`A0-runtime` AC-29, AC-35, spec 6.9)."""

import asyncio
import itertools
import json
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from assistant.adapters.model_openrouter import OpenRouterModel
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
from assistant.domain.usage import Purpose, Tokens

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
TOOL = {"name": "current_time", "description": "The time.", "input_schema": {"type": "object"}}
USAGE = {
    "prompt_tokens": 1000,
    "completion_tokens": 50,
    "prompt_tokens_details": {"cached_tokens": 600},
    "cost": 0.000123,
}


def chunk(delta: dict | None = None, finish: str | None = None, **more) -> dict:
    choices = [] if delta is None else [{"delta": delta, "finish_reason": finish}]
    return {"id": "gen-1", "choices": choices, **more}


def stream(*chunks: dict, done: bool = True) -> httpx.Response:
    lines = [": OPENROUTER PROCESSING", *(f"data: {json.dumps(c)}" for c in chunks)]
    if done:
        lines.append("data: [DONE]")
    return httpx.Response(200, content="".join(f"{x}\n\n" for x in lines).encode())


REPLY = [
    chunk({"reasoning": "The trader "}),
    chunk({"reasoning": "greets."}),
    chunk({"content": "Hello, "}),
    chunk({"content": "trader."}, "stop"),
    chunk(usage=USAGE),
]


class Server:
    """Answers with the given responses, the last one repeated."""

    def __init__(self, *answers: httpx.Response) -> None:
        self.answers = answers
        self.sent: list[httpx.Request] = []
        self.waits: list[float] = []

    def model(self) -> OpenRouterModel:
        def handler(req: httpx.Request) -> httpx.Response:
            self.sent.append(req)
            return self.answers[min(len(self.sent), len(self.answers)) - 1]

        async def sleep(seconds: float) -> None:
            self.waits.append(seconds)

        return OpenRouterModel(
            "test-key", "deepseek/deepseek-chat", httpx.MockTransport(handler), sleep
        )


def request(messages: list | None = None) -> ModelRequest:
    return ModelRequest(
        system="Be brief.",
        tools=[TOOL],
        messages=messages or [{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
        purpose=Purpose.CHAT,
        trader_user_profile_id="uprof_ann",
        model="deepseek/deepseek-chat",
        effort=None,
        trader_context="Language: ru",
    )


def run(server: Server, req: ModelRequest | None = None) -> list[ModelEvent]:
    async def call() -> list[ModelEvent]:
        return [event async for event in server.model().stream(req or request())]

    return asyncio.run(call())


def reply(tmp_path: Path, server: Server) -> tuple[Store, str]:
    """One message of a chat answered by OpenRouter through the agent loop."""
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    ids = itertools.count(1)

    async def send() -> str:
        chats = ChatService(
            store,
            server.model(),
            "Be brief.",
            {},
            lambda: NOW,
            lambda: f"id{next(ids)}",
            budget_default=Decimal(200),
        )
        sent = chats.send("ann", None, "hi", NOW)
        chats.start(sent.reply.id)
        await chats.wait(sent.reply.id)
        return sent.chat.id

    return store, asyncio.run(send())


def test_rt_ac35_text_and_reasoning_stream_as_the_other_provider_does() -> None:
    events = run(Server(stream(*REPLY)))

    assert events == [
        CallStarted("gen-1"),
        ThinkingDone("The trader greets."),
        TextDelta("Hello, "),
        TextDelta("trader."),
        Usage(400, 50, 600, None, Decimal("0.000123"), True),
        TurnEnd(
            "end_turn",
            "gen-1",
            [
                {"type": "thinking", "thinking": "The trader greets."},
                {"type": "text", "text": "Hello, trader."},
            ],
        ),
    ]


def test_rt_ac35_a_tool_call_split_over_chunks_is_one_tool_use() -> None:
    def call(**function) -> dict:
        return {"tool_calls": [{"index": 0, **function}]}

    events = run(
        Server(
            stream(
                chunk(call(id="call_1", function={"name": "current_time", "arguments": "{"})),
                chunk(call(function={"arguments": "}"}), "tool_calls"),
                chunk(usage=USAGE),
            )
        )
    )

    assert events[-2] == ToolUse("call_1", "current_time", {})
    assert events[-1] == TurnEnd(
        "tool_use",
        "gen-1",
        [{"type": "tool_use", "id": "call_1", "name": "current_time", "input": {}}],
    )


def test_arguments_that_are_not_json_are_passed_on_for_the_loop_to_refuse() -> None:
    bad = {"tool_calls": [{"index": 0, "id": "c", "function": {"name": "x", "arguments": "{no"}}]}

    events = run(Server(stream(chunk(bad, "tool_calls"), chunk(usage=USAGE))))

    assert ToolUse("c", "x", "{no") in events


def test_rt_ac35_the_request_carries_the_chat_and_tool_results_in_openrouters_shape() -> None:
    server = Server(stream(*REPLY))
    tool_use = {"type": "tool_use", "id": "c1", "name": "current_time", "input": {}}
    messages = [
        {"role": "user", "content": [{"type": "text", "text": "time?"}]},
        {"role": "assistant", "content": [{"type": "thinking", "thinking": "hm"}, tool_use]},
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "c1", "content": '{"t": 1}'}],
        },
    ]

    run(server, request(messages))

    [sent] = server.sent
    assert str(sent.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert sent.headers["authorization"] == "Bearer test-key"
    assert "anthropic-user-profile-id" not in sent.headers
    assert json.loads(sent.content) == {
        "model": "deepseek/deepseek-chat",
        "stream": True,
        "usage": {"include": True},
        "messages": [
            {"role": "system", "content": "Be brief.\nLanguage: ru"},
            {"role": "user", "content": "time?"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {"name": "current_time", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "c1", "content": '{"t": 1}'},
        ],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": "current_time",
                    "description": "The time.",
                    "parameters": {"type": "object"},
                },
            }
        ],
    }


@pytest.mark.parametrize(
    ("finish", "stop"), [("length", "max_tokens"), ("content_filter", "refusal")]
)
def test_rt_ac35_cut_off_and_refused_replies_are_marked(finish: str, stop: str) -> None:
    events = run(Server(stream(chunk({"content": "No"}, finish), chunk(usage=USAGE))))

    assert events[-1].stop == stop


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(400, json={"error": {"message": "maximum context length is 64000 tokens"}}),
        stream(chunk(error={"code": 400, "message": "context_length_exceeded"})),
    ],
)
def test_rt_ac35_a_too_long_chat_fails_as_too_long(answer: httpx.Response) -> None:
    assert run(Server(answer))[-1].kind == "too_long"


def test_rt_ac35_a_failing_provider_is_unavailable_after_two_retries() -> None:
    server = Server(httpx.Response(429, headers={"retry-after": "3"}, text="slow down"))

    events = run(server)

    assert events == [ModelFailed("unavailable", None)]
    assert len(server.sent) == 3
    assert server.waits == [3.0, 3.0]


def test_rt_ac43_a_call_stopped_after_its_first_event_already_gave_its_request_id() -> None:
    async def first_event() -> ModelEvent:
        events = Server(stream(*REPLY)).model().stream(request())
        try:
            return await anext(events)
        finally:
            await events.aclose()  # the trader stops the reply (AC-19)

    assert asyncio.run(first_event()) == CallStarted("gen-1")


def test_a_retry_that_succeeds_gives_the_reply() -> None:
    server = Server(httpx.Response(503), stream(*REPLY))

    assert isinstance(run(server)[-1], TurnEnd)
    assert server.waits == [0.5]


@pytest.mark.parametrize(
    "answer",
    [
        stream(chunk({"content": "Hel"}), chunk(error={"code": 502, "message": "boom"})),
        stream(chunk({"content": "Hel"}), done=False),
    ],
)
def test_rt_ac35_a_stream_that_breaks_keeps_the_partial_text(answer: httpx.Response) -> None:
    assert run(Server(answer)) == [
        CallStarted("gen-1"),
        TextDelta("Hel"),
        ModelFailed("unavailable", "gen-1"),
    ]


def test_st_ac27_the_request_names_model_and_no_effort() -> None:
    server = Server(stream(*REPLY))

    run(server, replace(request(), model="claude-opus-5-6", effort="high"))

    body = json.loads(server.sent[0].content)
    assert body["model"] == "deepseek/deepseek-chat"
    assert "effort" not in json.dumps(body)


def test_rt_ac29_the_ledger_cost_is_the_cost_openrouter_reports(tmp_path: Path) -> None:
    store, _ = reply(tmp_path, Server(stream(*REPLY)))

    [entry] = store.usage(NOW, datetime(2027, 1, 1, tzinfo=UTC))
    assert (entry.provider, entry.model) == ("openrouter", "deepseek/deepseek-chat")
    assert entry.tokens == Tokens(400, 50, 600, None)
    assert (entry.cost_usd, entry.complete) == (Decimal("0.000123"), True)


@pytest.mark.parametrize("cost", [None, "0.01", -1])
def test_rt_ac29_no_usable_cost_leaves_it_empty_incomplete_and_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, cost: object
) -> None:
    usage = {k: v for k, v in USAGE.items() if k != "cost"}
    if cost is not None:
        usage["cost"] = cost

    store, _ = reply(tmp_path, Server(stream(chunk({"content": "Hi"}, "stop"), chunk(usage=usage))))

    [entry] = store.usage(NOW, datetime(2027, 1, 1, tzinfo=UTC))
    assert (entry.cost_usd, entry.complete) == (None, False)
    assert entry.tokens.output == 50
    assert "openrouter reported no cost request=gen-1" in caplog.text
