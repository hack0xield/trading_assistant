"""Long chats on their summary (`A1-runtime-limits` AC-14–AC-21), on the scripted fake model and
the real store (spec 7.3)."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import Gate, ScriptedModel

from assistant.adapters.store import Store
from assistant.app.chat import ChatService, Sent
from assistant.app.ports import ModelFailed, TextDelta, ToolUse, TurnEnd, Usage
from assistant.domain.chats import Message
from assistant.domain.usage import Tokens, parse_models

PROJECT = Path(__file__).resolve().parent.parent
INSTRUCTIONS = (PROJECT / "instructions" / "assistant.md").read_text()
MODELS = parse_models(json.loads((PROJECT / "config" / "prices.json").read_text()))
NOW = datetime(2026, 12, 25, 12, 34, 56, tzinfo=UTC)
AT = "2026-12-25T12:34:56.000Z"
SINCE = datetime(2026, 1, 1, tzinfo=UTC)
UNTIL = datetime(2027, 1, 1, tzinfo=UTC)
USAGE = Usage(1000, 200, 3000, 400, None, True)
# A call that wrote a summary: the counts hold the summary's own (AC-17)
SUMMARY_USAGE = Usage(181000, 3700, 2048, 300, None, True, 180000, 3500)
SUMMARY_TEXT = "<summary>The trader asked about run r_1.</summary>"
SUMMARY = {"type": "compaction", "content": SUMMARY_TEXT}
THINK = {"type": "thinking", "thinking": "Check the time.", "signature": "c2ln"}
_ids = itertools.count(1)


def new_id() -> str:
    return f"id{next(_ids)}"


def text(value: str) -> dict:
    return {"type": "text", "text": value}


def user(*values: str) -> dict:
    return {"role": "user", "content": [text(v) for v in values]}


def assistant(*blocks: dict) -> dict:
    return {"role": "assistant", "content": list(blocks)}


def answer(value: str) -> list:
    return [TextDelta(value), USAGE, TurnEnd("end_turn", "req_a", [text(value)])]


def summarised(value: str, block: dict = SUMMARY) -> list:
    """A call that wrote a summary, then its answer."""
    return [TextDelta(value), SUMMARY_USAGE, TurnEnd("end_turn", "req_s", [block, text(value)])]


def use(tool_id: str) -> dict:
    return {"type": "tool_use", "id": tool_id, "name": "current_time", "input": {}}


def time_round(tool_id: str, *before: dict, usage: Usage = USAGE) -> list:
    return [
        ToolUse(tool_id, "current_time", {}),
        usage,
        TurnEnd("tool_use", "req_t", [*before, use(tool_id)]),
    ]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    return store


def service(store: Store, model: ScriptedModel, instructions: str = INSTRUCTIONS) -> ChatService:
    return ChatService(
        store, model, instructions, MODELS, lambda: NOW, new_id, budget_default=Decimal(200)
    )


async def reply(chats: ChatService, value: str, chat_id: str | None = None) -> Sent:
    sent = chats.send("ann", chat_id, value, NOW)
    chats.start(sent.reply.id)
    await chats.wait(sent.reply.id)
    return sent


def conversation(
    store: Store, *replies: list[list], chat_id: str | None = None, **model: str
) -> tuple[ScriptedModel, list[Sent]]:
    """Messages `Q1`, `Q2`, … in one chat, each replied to by its calls' scripts."""
    fake = ScriptedModel(*(script for calls in replies for script in calls), **model)
    chats = service(store, fake)

    async def run() -> list[Sent]:
        sent: list[Sent] = []
        chat = chat_id
        for n in range(len(replies)):
            sent.append(await reply(chats, f"Q{n + 1}", chat))
            chat = sent[0].chat.id
        return sent

    return fake, asyncio.run(run())


def notice(store: Store, chat_id: str, value: str) -> None:
    store.add_message("ann", Message(new_id(), chat_id, "notice", [text(value)], "complete", NOW))


def blocks_of(store: Store, sent: Sent) -> list[dict]:
    return [
        b
        for t in store.turns("ann", sent.chat.id)
        if t.message_id == sent.reply.id
        for b in t.raw_content
    ]


def test_rl_ac14_a_reply_goes_on_from_its_summary(store: Store) -> None:
    model, [sent] = conversation(
        store, [time_round("tu_1", SUMMARY, usage=SUMMARY_USAGE), answer("Done")]
    )

    assert store.message("ann", sent.chat.id, sent.reply.id).status == "complete"
    # The next round starts at the summary, not at the trader's message (AC-16)
    first, results = model.requests[1].messages
    assert first == assistant(SUMMARY, use("tu_1"))
    assert (results["role"], results["content"][0]["tool_use_id"]) == ("user", "tu_1")


def test_rl_ac15_the_reply_marks_where_the_summary_came_also_after_a_reload(
    store: Store,
) -> None:
    gate = Gate()
    model = ScriptedModel(time_round("tu_1"), [gate, *summarised("Done")])
    chats = service(store, model)

    async def run() -> tuple[Sent, list]:
        sent = chats.send("ann", None, "Q1", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        with chats.follow("ann", sent.chat.id, sent.reply.id) as live:
            gate.opened.set()
            events = [event async for event in live]
        return sent, events

    sent, events = asyncio.run(run())

    assert {"type": "compaction", "index": 1, "at": AT} in events
    parts = store.message("ann", sent.chat.id, sent.reply.id).parts
    assert [p["type"] for p in parts] == ["tool", "compaction", "text"]
    assert parts[1] == {"type": "compaction", "at": AT}


def test_rl_ac15_a_reply_that_ends_refused_keeps_no_summary_marker(store: Store) -> None:
    """A later round refused: the reply is left out of later requests, its summary with it
    (`A0-runtime` AC-45), so no marker may say the turns above reach the model as a summary."""
    refused = [
        time_round("tu_1", SUMMARY, usage=SUMMARY_USAGE),
        [USAGE, TurnEnd("refusal", "req_r", [])],
    ]
    model = ScriptedModel(*refused)
    chats = service(store, model)
    events = chats.trader_events("ann")

    sent = asyncio.run(reply(chats, "Q1"))

    stored = store.message("ann", sent.chat.id, sent.reply.id)
    assert stored.status == "refused"
    assert [p["type"] for p in stored.parts] == ["tool"]

    async def told() -> Message:
        while True:
            event = await anext(events)
            if event["type"] == "message" and event["message"].id == sent.reply.id:
                if event["message"].status == "refused":
                    return event["message"]

    assert asyncio.run(asyncio.wait_for(told(), 0.1)) == stored


def test_rl_ac16_a_later_message_sends_the_summary_and_what_follows_it_after_a_restart(
    store: Store,
) -> None:
    _, [first, *_] = conversation(store, [answer("A1")], [summarised("A2")], [answer("A3")])
    notice(store, first.chat.id, "Run r_2 finished.")
    model = ScriptedModel(answer("A4"))

    asyncio.run(reply(service(store, model), "Q4", first.chat.id))  # a new service: a restart

    assert model.requests[0].messages == [
        assistant(SUMMARY, text("A2")),
        user("Q3"),
        assistant(text("A3")),
        user("<notice>Run r_2 finished.</notice>", "Q4"),
    ]


def test_rl_ac16_notices_before_the_summary_reach_the_model_only_inside_it(store: Store) -> None:
    _, [first] = conversation(store, [answer("A1")])
    notice(store, first.chat.id, "Run r_1 finished.")
    model, _ = conversation(store, [summarised("A2")], [answer("A3")], chat_id=first.chat.id)

    assert model.requests[1].messages == [assistant(SUMMARY, text("A2")), user("Q2")]


def test_rl_ac16_a_summary_in_a_left_out_reply_does_not_count(store: Store) -> None:
    refused = [
        time_round("tu_1", SUMMARY, usage=SUMMARY_USAGE),
        [USAGE, TurnEnd("refusal", "req_r", [])],
    ]
    model, sent = conversation(store, [answer("A1")], refused, [answer("A3")])

    assert store.message("ann", sent[1].chat.id, sent[1].reply.id).status == "refused"
    assert model.requests[-1].messages == [user("Q1"), assistant(text("A1")), user("Q3")]


def test_rl_ac16_the_turns_after_the_summary_go_unchanged_with_their_thinking(
    store: Store,
) -> None:
    model, _ = conversation(
        store,
        [time_round("tu_1", SUMMARY, THINK, usage=SUMMARY_USAGE), answer("A1")],
        [answer("A2")],
    )

    first, results, last, question = model.requests[-1].messages
    assert first == assistant(SUMMARY, THINK, use("tu_1"))
    assert results["content"][0]["tool_use_id"] == "tu_1"
    assert (last, question) == (assistant(text("A1")), user("Q2"))


def test_rl_ac16_a_text_only_replay_keeps_the_summary(store: Store) -> None:
    """Once the instructions change, a reply that ended after its tool results goes as text
    only (plan 1.8); the summary still stands in for the turns before it."""
    _, [first] = conversation(
        store,
        [
            time_round("tu_1", SUMMARY, THINK, usage=SUMMARY_USAGE),
            [ModelFailed("unavailable", None)],
        ],
    )
    model = ScriptedModel(answer("A2"))

    asyncio.run(reply(service(store, model, INSTRUCTIONS + "\nBe brief."), "Q2", first.chat.id))

    assert model.requests[0].messages == [assistant(SUMMARY), user("Q2")]


def test_rl_ac17_the_ledger_entry_holds_the_summarys_tokens_and_cost(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    _, [sent] = conversation(store, [summarised("A1")])

    [entry] = store.usage(SINCE, UNTIL)
    assert entry.tokens == Tokens(181000, 3700, 2048, 300)
    assert entry.cost_usd is not None and entry.complete
    [line] = [r.getMessage() for r in caplog.records if "summarised" in r.getMessage()]
    assert f"chat={sent.chat.id}" in line
    assert "summary_input=180000 summary_output=3500" in line
    assert "r_1" not in caplog.text  # never the summary (spec 7.2)


@pytest.mark.parametrize(
    ("turn", "reason"),
    [
        ([{"type": "compaction", "content": None}, text("A1")], "empty"),
        ([{"type": "compaction", "content": ""}, text("A1")], "empty"),
        ([{"type": "compaction", "content": "<summary>The trader"}], "cut_off"),
    ],
)
def test_rl_ac21_a_summary_with_no_use_is_left_out_and_tried_again_next_time(
    store: Store, caplog: pytest.LogCaptureFixture, turn: list, reason: str
) -> None:
    stop = "max_tokens" if reason == "cut_off" else "end_turn"
    model, [sent, _] = conversation(
        store, [[TextDelta("A1"), SUMMARY_USAGE, TurnEnd(stop, "req_s", turn)]], [answer("A2")]
    )

    assert all(b["type"] != "compaction" for b in blocks_of(store, sent))
    parts = store.message("ann", sent.chat.id, sent.reply.id).parts
    assert all(p["type"] != "compaction" for p in parts)
    assert f"chat={sent.chat.id} reason={reason}" in caplog.text
    # The chat whole, as it was: the API is asked again (AC-21)
    assert model.requests[1].messages[0]["content"][0] == text("Q1")
    assert "compaction" not in json.dumps(model.requests[1].messages)


def test_rl_ac21_a_refusal_in_place_of_the_summary_fails_the_reply_for_retry(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    refusal = [
        SUMMARY_USAGE,
        TurnEnd("refusal", "req_s", [{"type": "compaction", "content": None}]),
    ]
    model = ScriptedModel(answer("A1"), refusal, answer("A2"))
    chats = service(store, model)

    async def run() -> tuple[Sent, str]:
        first = await reply(chats, "Q1")
        sent = await reply(chats, "Q2", first.chat.id)
        status = store.message("ann", sent.chat.id, sent.reply.id).status
        retried = chats.retry("ann", sent.chat.id, sent.reply.id, NOW)
        chats.start(retried.id)
        await chats.wait(retried.id)
        return sent, status

    sent, status = asyncio.run(run())

    assert status == "failed"
    assert blocks_of(store, sent) == []
    assert f"chat={sent.chat.id} reason=refused" in caplog.text
    assert model.requests[2].messages == [user("Q1"), assistant(text("A1")), user("Q2")]


def test_rl_ac18_a_chat_too_long_after_its_summary_ends_too_long_from_the_summary(
    store: Store,
) -> None:
    model, sent = conversation(store, [summarised("A1")], [[ModelFailed("too_long", "req_2")]])

    assert store.message("ann", sent[1].chat.id, sent[1].reply.id).status == "too_long"
    assert model.requests[1].messages == [assistant(SUMMARY, text("A1")), user("Q2")]


def test_rl_ac19_on_openrouter_the_chat_goes_whole_and_too_long_ends_it(store: Store) -> None:
    """A chat summarised on Anthropic, then the service on OpenRouter, as `local` can be."""
    _, [first] = conversation(store, [summarised("A1")])
    model = ScriptedModel(
        [ModelFailed("too_long", "req_2")], provider="openrouter", model="deepseek/deepseek-chat"
    )

    sent = asyncio.run(reply(service(store, model), "Q2", first.chat.id))

    assert store.message("ann", sent.chat.id, sent.reply.id).status == "too_long"
    assert model.requests[0].messages == [user("Q1"), assistant(text("A1")), user("Q2")]
