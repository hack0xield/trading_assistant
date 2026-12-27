"""The agent loop on the scripted fake model and the real store (`A0-runtime` AC-17–AC-46,
spec 6.2–6.6, plan 1.3)."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import Gate, ScriptedModel

from assistant.adapters.store import Store
from assistant.app.chat import ChatError, ChatService, Sent
from assistant.app.ports import (
    CallStarted,
    ModelFailed,
    StoreError,
    TextDelta,
    ThinkingDone,
    ToolUse,
    TurnEnd,
    Usage,
)
from assistant.domain.chats import Message
from assistant.domain.traders import Profile
from assistant.domain.usage import Purpose, Tokens, UsageEntry, parse_models

PROJECT = Path(__file__).resolve().parent.parent
INSTRUCTIONS = (PROJECT / "instructions" / "assistant.md").read_text()
MODELS = parse_models(json.loads((PROJECT / "config" / "prices.json").read_text()))
NOW = datetime(2026, 12, 25, 12, 34, 56, tzinfo=UTC)  # a Friday
SINCE = datetime(2026, 1, 1, tzinfo=UTC)
UNTIL = datetime(2027, 1, 1, tzinfo=UTC)
USAGE = Usage(1000, 200, 3000, 400, None, True)
_ids = itertools.count(1)


def new_id() -> str:
    return f"id{next(_ids)}"


def user(text: str) -> dict:
    return {"role": "user", "content": [{"type": "text", "text": text}]}


def assistant(text: str) -> dict:
    return {"role": "assistant", "content": [{"type": "text", "text": text}]}


def answer(text: str, request_id: str = "req_a") -> list:
    return [
        TextDelta(text),
        USAGE,
        TurnEnd("end_turn", request_id, [{"type": "text", "text": text}]),
    ]


def time_round(tool_id: str, request_id: str = "req_t") -> list:
    use = {"type": "tool_use", "id": tool_id, "name": "current_time", "input": {}}
    return [ToolUse(tool_id, "current_time", {}), USAGE, TurnEnd("tool_use", request_id, [use])]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    return store


def service(store: Store, model: ScriptedModel, instructions: str = INSTRUCTIONS) -> ChatService:
    return ChatService(
        store, model, instructions, MODELS, lambda: NOW, new_id, budget_default=Decimal(200)
    )


async def reply(chats: ChatService, text: str, chat_id: str | None = None) -> Sent:
    sent = chats.send("ann", chat_id, text, NOW)
    chats.start(sent.reply.id)
    await chats.wait(sent.reply.id)
    return sent


def ledger(store: Store) -> list[UsageEntry]:
    return store.usage(SINCE, UNTIL)


def test_rt_ac31_every_request_begins_with_the_instructions_then_the_chat(store: Store) -> None:
    store.add_trader("bob", "hash", NOW)
    store.set_user_profile("bob", "uprof_bob")
    model = ScriptedModel(answer("Hi"), answer("Fine"), answer("Hey"))
    chats = service(store, model)

    async def run() -> None:
        first = await reply(chats, "Hello")
        await reply(chats, "How are you?", first.chat.id)
        sent = chats.send("bob", None, "Yo", NOW)
        chats.start(sent.reply.id)
        await chats.wait(sent.reply.id)

    asyncio.run(run())

    ann, bob = model.requests[1], model.requests[2]
    assert ann.system == bob.system == INSTRUCTIONS
    assert ann.messages == [user("Hello"), assistant("Hi"), user("How are you?")]
    assert bob.messages == [user("Yo")]
    assert (ann.trader_user_profile_id, bob.trader_user_profile_id) == (None, "uprof_bob")
    assert ann.purpose == Purpose.CHAT


def test_rt_ac17_current_time_returns_the_utc_date_time_and_weekday(store: Store) -> None:
    model = ScriptedModel(time_round("tu_1"), answer("It is Friday."))
    chats = service(store, model)

    sent = asyncio.run(reply(chats, "What day is it?"))

    use = {"type": "tool_use", "id": "tu_1", "name": "current_time", "input": {}}
    result = model.requests[1].messages[-1]["content"][0]
    assert model.requests[1].messages[-2] == {"role": "assistant", "content": [use]}
    assert result["type"] == "tool_result" and result["tool_use_id"] == "tu_1"
    moment = {"date": "2026-12-25", "time": "12:34:56", "weekday": "Friday"}
    here = {**moment, "timezone": "UTC", "utc_offset": "+00:00"}  # the default zone
    expected = {**moment, "timezone": "UTC", "trader": here}
    assert json.loads(result["content"]) == expected
    assert "is_error" not in result
    tool, text = store.message("ann", sent.chat.id, sent.reply.id).parts
    assert tool == {
        "type": "tool",
        "id": "tu_1",
        "name": "current_time",
        "status": "done",
        "args": {},
        "result": expected,
    }
    assert text == {"type": "text", "text": "It is Friday."}


def test_rl_ac1_a_reply_goes_on_past_20_tool_rounds(store: Store) -> None:
    model = ScriptedModel(*(time_round(f"tu_{i}") for i in range(21)), answer("Done"))
    chats = service(store, model)

    sent = asyncio.run(reply(chats, "Long task"))

    message = store.message("ann", sent.chat.id, sent.reply.id)
    assert message.status == "complete"
    assert len(model.requests) == 22


@pytest.mark.slow
def test_rl_ac2_a_reply_ends_at_500_tool_rounds_with_every_call_recorded(
    store: Store, tmp_path: Path
) -> None:
    model = ScriptedModel(*(time_round(f"tu_{i}") for i in range(501)))
    chats = service(store, model)

    # An open connection: without one, each of the store's reads the whole write-ahead log again
    with closing(sqlite3.connect(tmp_path / "assistant.sqlite3")) as held:
        held.execute("SELECT count(*) FROM ledger").fetchall()
        sent = asyncio.run(reply(chats, "Loop"))

    message = store.message("ann", sent.chat.id, sent.reply.id)
    assert message.status == "limit"
    assert len(model.requests) == 500
    assert len(ledger(store)) == 500
    assert [p["status"] for p in message.parts] == ["done"] * 500


def test_cr_ac19_a_reply_at_the_round_ceiling_is_announced_with_its_rounds(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("assistant.app.chat.MAX_ROUNDS", 2)
    model = ScriptedModel(*(time_round(f"tu_{i}") for i in range(2)), answer("Hi"))
    chats = service(store, model)
    events = chats.trader_events("ann")

    async def run() -> list[Message]:
        first = await reply(chats, "Loop")
        await reply(chats, "Again", first.chat.id)
        ended = []
        while len(ended) < 2:
            event = await anext(events)
            if event["type"] == "message" and event["message"].role == "assistant":
                if event["message"].status != "writing":
                    ended.append(event["message"])
        return ended

    limited, complete = asyncio.run(run())

    assert (limited.status, limited.rounds) == ("limit", 2)
    assert (complete.status, complete.rounds) == ("complete", None)
    assert store.message("ann", limited.chat_id, limited.id) == limited


def test_rt_ac19_rt_ac43_a_stopped_reply_keeps_its_text_and_what_was_reported(
    store: Store,
) -> None:
    gate = Gate()
    model = ScriptedModel(
        [TextDelta("Part"), Usage(500, None, None, None, None, False), gate, TextDelta(" more")]
    )
    chats = service(store, model)

    async def run() -> Sent:
        sent = chats.send("ann", None, "Tell me", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        chats.stop("ann", sent.chat.id, sent.reply.id)
        await chats.wait(sent.reply.id)
        return sent

    sent = asyncio.run(run())

    message = store.message("ann", sent.chat.id, sent.reply.id)
    assert (message.status, message.parts) == ("stopped", [{"type": "text", "text": "Part"}])
    assert model.closed == 1
    [entry] = ledger(store)
    assert entry.tokens == Tokens(500, None, None, None)
    assert entry.cost_usd == Decimal("0.001")  # 500 × $2 / 1M
    assert entry.complete is False
    assert store.open_calls() == []


def test_rt_ac43_a_stopped_call_with_nothing_reported_gets_an_empty_entry(store: Store) -> None:
    gate = Gate()
    model = ScriptedModel([gate])
    chats = service(store, model)

    async def run() -> None:
        sent = chats.send("ann", None, "Tell me", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        chats.stop("ann", sent.chat.id, sent.reply.id)
        await chats.wait(sent.reply.id)

    asyncio.run(run())

    [entry] = ledger(store)
    assert (entry.tokens, entry.cost_usd, entry.complete) == (Tokens(), None, False)


def test_rt_ac43_a_reply_cut_by_a_restart_is_interrupted_and_its_call_recorded(
    store: Store,
) -> None:
    gate = Gate()
    model = ScriptedModel([TextDelta("Half"), Usage(100, None, None, None, None, False), gate])
    chats = service(store, model)

    async def run() -> None:
        sent = chats.send("ann", None, "Tell me", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        # The process dies here: a new service starts on the same store.
        service(store, ScriptedModel()).recover()

        message = store.message("ann", sent.chat.id, sent.reply.id)
        assert (message.status, message.parts) == (
            "interrupted",
            [{"type": "text", "text": "Half"}],
        )
        [entry] = ledger(store)
        assert (entry.tokens, entry.complete) == (Tokens(100, None, None, None), False)
        assert store.open_calls() == []

    asyncio.run(run())


def test_rt_ac24_rt_ac43_a_failed_provider_keeps_the_partial_reply_and_reported_usage(
    store: Store,
) -> None:
    reported = [TextDelta("Let me"), Usage(50, None, None, None, None, False)]
    model = ScriptedModel(
        [*reported, ModelFailed("unavailable", "req_f")],
        [ModelFailed("unavailable", None)],
    )
    chats = service(store, model)

    async def run() -> tuple[Sent, Sent]:
        return await reply(chats, "Hi"), await reply(chats, "Again")

    first, second = asyncio.run(run())

    message = store.message("ann", first.chat.id, first.reply.id)
    assert (message.status, message.parts) == ("failed", [{"type": "text", "text": "Let me"}])
    assert store.message("ann", second.chat.id, second.reply.id).status == "failed"
    [entry] = ledger(store)  # none for the call that reported nothing
    assert (entry.tokens, entry.request_id) == (Tokens(50, None, None, None), "req_f")
    assert (entry.cost_usd, entry.complete) == (Decimal("0.0001"), False)


def test_rt_ac23_a_chat_too_long_for_the_model_is_sent_whole_and_marked(store: Store) -> None:
    model = ScriptedModel(answer("A"), [ModelFailed("too_long", "req_2")])
    chats = service(store, model)

    async def run() -> Sent:
        first = await reply(chats, "Q1")
        return await reply(chats, "Q2", first.chat.id)

    sent = asyncio.run(run())

    assert model.requests[1].messages == [user("Q1"), assistant("A"), user("Q2")]
    assert store.message("ann", sent.chat.id, sent.reply.id).status == "too_long"


def test_rt_ac26_a_complete_call_gets_one_full_ledger_entry(store: Store) -> None:
    model = ScriptedModel(answer("Hi", "req_9"))
    chats = service(store, model)

    asyncio.run(reply(chats, "Hello"))

    assert ledger(store) == [
        UsageEntry(
            trader_id="ann",
            purpose=Purpose.CHAT,
            provider="anthropic",
            model="claude-sonnet-5-6",
            tokens=Tokens(1000, 200, 3000, 400),
            # (1000 × 2 + 200 × 10 + 3000 × 0.10 + 400 × 2.50) / 1M
            cost_usd=Decimal("0.0053"),
            request_id="req_9",
            started_at=NOW,
            ended_at=NOW,
            complete=True,
        )
    ]


def test_a_cost_the_provider_reports_is_kept_as_reported(store: Store) -> None:
    usage = Usage(10, 20, None, None, Decimal("0.0042"), True)
    model = ScriptedModel(
        [usage, TurnEnd("end_turn", "gen_1", [])],
        provider="openrouter",
        model="anthropic/claude-sonnet-5.6",
    )
    chats = service(store, model)

    asyncio.run(reply(chats, "Hello"))

    [entry] = ledger(store)
    assert (entry.provider, entry.model) == ("openrouter", "anthropic/claude-sonnet-5.6")
    assert (entry.cost_usd, entry.complete) == (Decimal("0.0042"), True)


def test_rt_ac27_an_unknown_purpose_makes_no_call_and_logs_the_error(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    model = ScriptedModel(answer("Hi"))
    chats = service(store, model)
    sent = chats.send("ann", None, "Hello", NOW)

    with caplog.at_level(logging.ERROR):
        asyncio.run(chats.run_reply(sent.reply.id, "marketing"))

    assert model.requests == []
    assert "unknown purpose 'marketing'" in caplog.text
    assert store.message("ann", sent.chat.id, sent.reply.id).status == "failed"
    assert ledger(store) == []


def test_rt_ac44_stopped_cut_off_failed_and_interrupted_replies_stay_in_the_history(
    store: Store,
) -> None:
    stop_gate, restart_gate = Gate(), Gate()
    model = ScriptedModel(
        [TextDelta("A"), stop_gate],
        [TextDelta("B"), USAGE, TurnEnd("max_tokens", "r", [{"type": "text", "text": "B"}])],
        [TextDelta("C"), ModelFailed("unavailable", None)],
        [TextDelta("D"), restart_gate],
        answer("E"),
    )
    chats = service(store, model)

    async def run() -> list[str]:
        sent = chats.send("ann", None, "q1", NOW)
        chat_id = sent.chat.id
        chats.start(sent.reply.id)
        await stop_gate.reached.wait()
        chats.stop("ann", chat_id, sent.reply.id)
        await chats.wait(sent.reply.id)
        await reply(chats, "q2", chat_id)
        await reply(chats, "q3", chat_id)
        sent = chats.send("ann", chat_id, "q4", NOW)
        chats.start(sent.reply.id)
        await restart_gate.reached.wait()
        await chats.shutdown()
        await reply(chats, "q5", chat_id)
        return [m.status for m in store.messages("ann", chat_id) if m.role == "assistant"]

    statuses = asyncio.run(run())

    assert statuses == ["stopped", "cut_off", "failed", "interrupted", "complete"]
    assert model.requests[-1].messages == [
        user("q1"),
        assistant("A"),
        user("q2"),
        assistant("B"),
        user("q3"),
        assistant("C"),
        user("q4"),
        assistant("D"),
        user("q5"),
    ]


def test_rt_ac45_a_refused_message_and_its_reply_leave_later_requests(store: Store) -> None:
    refusal = [TextDelta("I"), USAGE, TurnEnd("refusal", "r", [{"type": "text", "text": "I"}])]
    model = ScriptedModel(answer("A0"), refusal, answer("A2"))
    chats = service(store, model)

    async def run() -> str:
        first = await reply(chats, "q0")
        refused = await reply(chats, "q1", first.chat.id)
        assert store.message("ann", first.chat.id, refused.reply.id).status == "refused"
        await reply(chats, "q2", first.chat.id)
        return first.chat.id

    chat_id = asyncio.run(run())

    assert model.requests[-1].messages == [user("q0"), assistant("A0"), user("q2")]
    assert len(store.messages("ann", chat_id)) == 6  # the chat still shows them
    assert len(ledger(store)) == 3


def test_rt_ac46_a_retried_reply_replaces_the_old_one_which_the_model_never_sees(
    store: Store,
) -> None:
    failed = [TextDelta("partial"), Usage(50, None, None, None, None, False)]
    model = ScriptedModel(
        [*failed, ModelFailed("unavailable", None)],
        answer("Full"),
        [ModelFailed("unavailable", None)],
    )
    chats = service(store, model)

    async def run() -> tuple[str, str, str]:
        sent = await reply(chats, "q1")
        new = chats.retry("ann", sent.chat.id, sent.reply.id, NOW)
        chats.start(new.id)
        await chats.wait(new.id)
        return sent.chat.id, sent.reply.id, new.id

    chat_id, old_id, new_id_ = asyncio.run(run())

    messages = store.messages("ann", chat_id)
    assert [(m.role, m.id) for m in messages] == [("user", messages[0].id), ("assistant", new_id_)]
    assert old_id != new_id_
    assert (messages[1].status, messages[1].parts) == (
        "complete",
        [{"type": "text", "text": "Full"}],
    )
    assert model.requests[1].messages == [user("q1")]
    assert len(ledger(store)) == 2
    with pytest.raises(ChatError) as refused:
        chats.retry("ann", chat_id, new_id_, NOW)  # complete
    assert refused.value.code == "not_retryable"


def test_rt_ac46_retry_is_offered_only_on_the_last_reply(store: Store) -> None:
    model = ScriptedModel([ModelFailed("unavailable", None)], answer("A"))
    chats = service(store, model)

    async def run() -> Sent:
        first = await reply(chats, "q1")
        await reply(chats, "q2", first.chat.id)
        return first

    first = asyncio.run(run())

    with pytest.raises(ChatError) as refused:
        chats.retry("ann", first.chat.id, first.reply.id, NOW)
    assert refused.value.code == "not_retryable"


def test_thinking_is_replayed_unchanged_until_the_instructions_change(store: Store) -> None:
    thinking = {"type": "thinking", "thinking": "hmm", "signature": "c2ln"}
    raw = [thinking, {"type": "text", "text": "A"}]
    first_model = ScriptedModel(
        [ThinkingDone("hmm"), TextDelta("A"), USAGE, TurnEnd("end_turn", "r", raw)], answer("B")
    )
    chats = service(store, first_model)

    async def run(chats: ChatService, text: str, chat_id: str | None) -> Sent:
        return await reply(chats, text, chat_id)

    sent = asyncio.run(run(chats, "q1", None))
    asyncio.run(run(chats, "q2", sent.chat.id))
    changed_model = ScriptedModel(answer("C"))
    asyncio.run(run(service(store, changed_model, "Other instructions"), "q3", sent.chat.id))

    assert first_model.requests[1].messages[1] == {"role": "assistant", "content": raw}
    assert changed_model.requests[0].messages == [
        user("q1"),
        assistant("A"),
        user("q2"),
        assistant("B"),
        user("q3"),
    ]


def test_turns_of_another_provider_are_replayed_as_text_only(store: Store) -> None:
    use = {"type": "tool_use", "id": "tu_1", "name": "current_time", "input": {}}
    first = ScriptedModel(
        [ToolUse("tu_1", "current_time", {}), USAGE, TurnEnd("tool_use", "g", [use])],
        answer("Noon"),
        provider="openrouter",
    )
    chats = service(store, first)
    sent = asyncio.run(reply(chats, "Time?"))
    later = ScriptedModel(answer("OK"))

    asyncio.run(reply(service(store, later), "Thanks", sent.chat.id))

    assert later.requests[0].messages == [user("Time?"), assistant("Noon"), user("Thanks")]


def test_a_tool_call_with_an_unknown_name_or_bad_arguments_fails_to_the_model(
    store: Store,
) -> None:
    uses = [
        {"type": "tool_use", "id": "tu_1", "name": "nope", "input": {}},
        {"type": "tool_use", "id": "tu_2", "name": "current_time", "input": {"tz": "CET"}},
    ]
    model = ScriptedModel(
        [
            ToolUse("tu_1", "nope", {}),
            ToolUse("tu_2", "current_time", {"tz": "CET"}),
            USAGE,
            TurnEnd("tool_use", "r", uses),
        ],
        answer("Sorry"),
    )
    chats = service(store, model)

    sent = asyncio.run(reply(chats, "Go"))

    results = model.requests[1].messages[-1]["content"]
    assert [(r["tool_use_id"], r["is_error"]) for r in results] == [("tu_1", True), ("tu_2", True)]
    assert "nope" in json.loads(results[0]["content"])["error"]
    assert "tz" in json.loads(results[1]["content"])["error"]
    tools = store.message("ann", sent.chat.id, sent.reply.id).parts[:2]
    assert [p["status"] for p in tools] == ["failed", "failed"]


class LedgerDown(Store):
    def close_call(self, call_id: str, entry: UsageEntry | None) -> None:
        raise StoreError("disk full")


def test_a_failed_ledger_write_still_shows_the_reply_and_logs_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = LedgerDown.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    chats = service(store, ScriptedModel(answer("Hi", "req_7")))

    with caplog.at_level(logging.ERROR):
        sent = asyncio.run(reply(chats, "Hello"))

    message = store.message("ann", sent.chat.id, sent.reply.id)
    assert (message.status, message.parts) == ("complete", [{"type": "text", "text": "Hi"}])
    assert "ledger write failed trader=ann" in caplog.text and "request=req_7" in caplog.text


def test_a_message_while_a_reply_is_written_or_to_another_traders_chat_is_refused(
    store: Store,
) -> None:
    store.add_trader("bob", "hash", NOW)
    gate = Gate()
    model = ScriptedModel([gate, *answer("A")])
    chats = service(store, model)

    async def run() -> None:
        sent = chats.send("ann", None, "q1", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        with pytest.raises(ChatError) as busy:
            chats.send("ann", sent.chat.id, "q2", NOW)
        assert busy.value.code == "reply_in_progress"
        for call in (
            lambda: chats.send("bob", sent.chat.id, "q", NOW),
            lambda: chats.stop("bob", sent.chat.id, sent.reply.id),
            lambda: chats.follow("bob", sent.chat.id, sent.reply.id),
        ):
            with pytest.raises(ChatError) as missing:
                call()
            assert missing.value.code == "not_found"
        gate.opened.set()
        await chats.wait(sent.reply.id)

    asyncio.run(run())

    assert len(model.requests) == 1


def test_a_reply_being_written_is_followed_from_its_snapshot_to_its_end(store: Store) -> None:
    gate = Gate()
    model = ScriptedModel([TextDelta("Hel"), gate, *answer("lo")])
    chats = service(store, model)

    async def run() -> tuple[list, list, list]:
        sent = chats.send("ann", None, "Hi", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        with chats.follow("ann", sent.chat.id, sent.reply.id) as live:
            assert live.snapshot.parts == [{"type": "text", "text": "Hel"}]
            gate.opened.set()
            events = [event async for event in live]
        after = chats.follow("ann", sent.chat.id, sent.reply.id)
        return events, after.snapshot.parts, [event async for event in after]

    events, parts, ended = asyncio.run(run())

    assert events == [{"type": "text", "delta": "lo"}, {"type": "end", "status": "complete"}]
    assert parts == [{"type": "text", "text": "Hello"}]
    assert ended == [{"type": "end", "status": "complete"}]


def test_a_notice_reaches_the_traders_events_the_chat_and_the_model(store: Store) -> None:
    model = ScriptedModel(answer("A"), answer("B"))
    chats = service(store, model)

    async def run() -> tuple[str, list]:
        sent = await reply(chats, "q1")
        with chats.trader_events("ann") as events:
            chat, notice = chats.notify("ann", "EURUSD alert")
            received = [await anext(events), await anext(events)]
        assert received == [
            {"type": "chat", "chat": chat},
            {"type": "message", "chat_id": sent.chat.id, "message": notice},
        ]
        assert chat.id == sent.chat.id and chat.unread
        await reply(chats, "q2", sent.chat.id)
        return sent.chat.id, received

    asyncio.run(run())

    assert model.requests[1].messages == [
        user("q1"),
        assistant("A"),
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "<notice>EURUSD alert</notice>"},
                {"type": "text", "text": "q2"},
            ],
        },
    ]
    with pytest.raises(ChatError) as unknown:
        chats.notify("nobody", "x")
    assert unknown.value.code == "unknown_trader"


def test_a_reply_ended_before_its_task_ran_is_kept_as_interrupted(store: Store) -> None:
    model = ScriptedModel(answer("A"))
    chats = service(store, model)

    async def run() -> Sent:
        sent = chats.send("ann", None, "q1", NOW)
        chats.start(sent.reply.id)
        await chats.shutdown()
        return sent

    sent = asyncio.run(run())

    assert model.requests == []
    assert store.message("ann", sent.chat.id, sent.reply.id).status == "interrupted"
    assert not chats.replies.writing(sent.reply.id)


TIME_USE = {"type": "tool_use", "id": "tu_1", "name": "current_time", "input": {}}
# What `current_time` returned at NOW, as the request carries it: keys sorted
TIME_RESULT = (
    '{"date": "2026-12-25", "time": "12:34:56", "timezone": "UTC", "trader": '
    '{"date": "2026-12-25", "time": "12:34:56", "timezone": "UTC", "utc_offset": "+00:00", '
    '"weekday": "Friday"}, "weekday": "Friday"}'
)
NOT_RUN = {"error": "the reply ended before the tool ran"}


@pytest.mark.parametrize("ended_by", ["stop", "shutdown"])
def test_rt_ac26_rt_ac43_a_stopped_or_interrupted_call_keeps_its_request_id(
    store: Store, caplog: pytest.LogCaptureFixture, ended_by: str
) -> None:
    gate = Gate()
    model = ScriptedModel([CallStarted("req_s"), TextDelta("Part"), gate])
    chats = service(store, model)

    async def run() -> Sent:
        sent = chats.send("ann", None, "Tell me", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        if ended_by == "stop":
            chats.stop("ann", sent.chat.id, sent.reply.id)
            await chats.wait(sent.reply.id)
        else:
            await chats.shutdown()
        return sent

    with caplog.at_level(logging.INFO, "assistant.chat"):
        sent = asyncio.run(run())

    status = store.message("ann", sent.chat.id, sent.reply.id).status
    assert status == ("stopped" if ended_by == "stop" else "interrupted")
    [entry] = ledger(store)
    assert (entry.request_id, entry.complete) == ("req_s", False)
    assert f"status={status} request=req_s" in caplog.text


def test_rt_ac26_rt_ac43_a_call_cut_by_a_restart_is_recorded_with_its_request_id(
    store: Store,
) -> None:
    gate = Gate()
    model = ScriptedModel([CallStarted("req_r"), TextDelta("Half"), gate])
    chats = service(store, model)

    async def run() -> None:
        sent = chats.send("ann", None, "Tell me", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        # The process dies here: a new service starts on the same store.
        service(store, ScriptedModel()).recover()

        [entry] = ledger(store)  # before `asyncio.run` ends the old service's task
        assert (entry.request_id, entry.tokens, entry.complete) == ("req_r", Tokens(), False)

    asyncio.run(run())


def test_a_finished_reply_that_ran_a_tool_is_replayed_with_its_raw_turn_and_result(
    store: Store,
) -> None:
    thinking = {"type": "thinking", "thinking": "hmm", "signature": "c2ln"}
    model = ScriptedModel(
        [
            ThinkingDone("hmm"),
            ToolUse("tu_1", "current_time", {}),
            USAGE,
            TurnEnd("tool_use", "r1", [thinking, TIME_USE]),
        ],
        answer("It is noon."),
        answer("OK"),
    )
    chats = service(store, model)

    async def run() -> None:
        first = await reply(chats, "Time?")
        await reply(chats, "Thanks", first.chat.id)

    asyncio.run(run())

    assert model.requests[2].messages == [
        user("Time?"),
        {"role": "assistant", "content": [thinking, TIME_USE]},
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": TIME_RESULT}],
        },
        assistant("It is noon."),
        user("Thanks"),
    ]


def test_a_reply_stopped_inside_a_later_round_is_replayed_up_to_its_last_text(
    store: Store,
) -> None:
    gate = Gate()
    checking = {"type": "text", "text": "Let me check."}
    model = ScriptedModel(
        [
            TextDelta("Let me check."),
            ToolUse("tu_1", "current_time", {}),
            USAGE,
            TurnEnd("tool_use", "r1", [checking, TIME_USE]),
        ],
        [TextDelta("It is "), gate],
        answer("OK"),
    )
    chats = service(store, model)

    async def run() -> None:
        sent = chats.send("ann", None, "Time?", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        chats.stop("ann", sent.chat.id, sent.reply.id)
        await chats.wait(sent.reply.id)
        await reply(chats, "Go on", sent.chat.id)

    asyncio.run(run())

    assert model.requests[2].messages == [
        user("Time?"),
        {"role": "assistant", "content": [checking, TIME_USE]},
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "tu_1", "content": TIME_RESULT}],
        },
        assistant("It is "),
        user("Go on"),
    ]


@pytest.mark.parametrize("ended_by", ["stop", "restart"])
def test_a_tool_that_had_not_run_when_the_reply_ended_is_stored_failed(
    store: Store, ended_by: str
) -> None:
    gate = Gate()
    model = ScriptedModel([ToolUse("tu_1", "current_time", {}), gate])
    chats = service(store, model)

    async def run() -> Message:
        sent = chats.send("ann", None, "Time?", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        if ended_by == "stop":
            chats.stop("ann", sent.chat.id, sent.reply.id)
            await chats.wait(sent.reply.id)
        else:
            # The process dies here: a new service starts on the same store.
            service(store, ScriptedModel()).recover()
        # Read before `asyncio.run` ends the old service's task
        return store.message("ann", sent.chat.id, sent.reply.id)

    message = asyncio.run(run())

    assert message.status == ("stopped" if ended_by == "stop" else "interrupted")
    assert message.parts == [
        {
            "type": "tool",
            "id": "tu_1",
            "name": "current_time",
            "status": "failed",
            "args": {},
            "result": NOT_RUN,
        }
    ]


@pytest.mark.parametrize("stale", [False, True])
def test_a_reply_stopped_after_a_tool_round_before_any_text_is_text_only_once_stale(
    store: Store, stale: bool
) -> None:
    """Its tool results would continue a turn whose thinking a stale request leaves out."""
    gate = Gate()
    thinking = {"type": "thinking", "thinking": "hmm", "signature": "c2ln"}
    checking = {"type": "text", "text": "Let me check."}
    model = ScriptedModel(
        [
            ThinkingDone("hmm"),
            TextDelta("Let me check."),
            ToolUse("tu_1", "current_time", {}),
            USAGE,
            TurnEnd("tool_use", "r1", [thinking, checking, TIME_USE]),
        ],
        [gate],
    )
    chats = service(store, model)
    later = ScriptedModel(answer("OK"))

    async def run() -> None:
        sent = chats.send("ann", None, "Time?", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        chats.stop("ann", sent.chat.id, sent.reply.id)
        await chats.wait(sent.reply.id)
        instructions = "Other instructions" if stale else INSTRUCTIONS
        await reply(service(store, later, instructions), "Go on", sent.chat.id)

    asyncio.run(run())

    if stale:
        assert later.requests[0].messages == [
            user("Time?"),
            assistant("Let me check."),
            user("Go on"),
        ]
    else:
        assert later.requests[0].messages == [
            user("Time?"),
            {"role": "assistant", "content": [thinking, checking, TIME_USE]},
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "tu_1", "content": TIME_RESULT},
                    {"type": "text", "text": "Go on"},
                ],
            },
        ]


THINKING = {"type": "thinking", "thinking": "hmm", "signature": "c2ln"}
LATE_THINKING = {"type": "thinking", "thinking": "done", "signature": "ZG9uZQ"}
CHECKING = {"type": "text", "text": "Let me check."}
TIME_TOOL_RESULT = {"type": "tool_result", "tool_use_id": "tu_1", "content": TIME_RESULT}


def checking_round(tool_id: str = "tu_1", text: dict | None = CHECKING) -> list:
    use = {**TIME_USE, "id": tool_id}
    raw = [THINKING, *([text] if text else []), use]
    deltas = [TextDelta(text["text"])] if text else []
    return [
        ThinkingDone("hmm"),
        *deltas,
        ToolUse(tool_id, "current_time", {}),
        USAGE,
        TurnEnd("tool_use", "r1", raw),
    ]


# What a call that ends with nothing but thinking stores: an empty `end_turn` after tool results
# keeps its signed thinking or nothing; `max_tokens` while still thinking keeps the thinking.
LAST_TURNS = {
    "thinking": [ThinkingDone("done"), USAGE, TurnEnd("end_turn", "r2", [LATE_THINKING])],
    "empty": [USAGE, TurnEnd("end_turn", "r2", [])],
    "cut_while_thinking": [
        ThinkingDone("done"),
        USAGE,
        TurnEnd("max_tokens", "r2", [LATE_THINKING]),
    ],
}


@pytest.mark.parametrize("last", list(LAST_TURNS))
@pytest.mark.parametrize("stale", [False, True])
def test_a_reply_ending_with_no_text_after_a_tool_round_is_text_only_once_stale(
    store: Store, stale: bool, last: str
) -> None:
    """Its last turn leaves nothing once thinking is dropped, so its tool results would be
    continued by the next message (R3.2)."""
    model = ScriptedModel(checking_round(), LAST_TURNS[last])
    chats = service(store, model)
    later = ScriptedModel(answer("OK"))

    async def run() -> None:
        sent = await reply(chats, "Time?")
        instructions = "Other instructions" if stale else INSTRUCTIONS
        await reply(service(store, later, instructions), "Go on", sent.chat.id)

    asyncio.run(run())

    if stale:
        assert later.requests[0].messages == [
            user("Time?"),
            assistant("Let me check."),
            user("Go on"),
        ]
    elif last == "empty":
        assert later.requests[0].messages == [
            user("Time?"),
            {"role": "assistant", "content": [THINKING, CHECKING, TIME_USE]},
            {"role": "user", "content": [TIME_TOOL_RESULT, {"type": "text", "text": "Go on"}]},
        ]
    else:
        assert later.requests[0].messages == [
            user("Time?"),
            {"role": "assistant", "content": [THINKING, CHECKING, TIME_USE]},
            {"role": "user", "content": [TIME_TOOL_RESULT]},
            {"role": "assistant", "content": [LATE_THINKING]},
            user("Go on"),
        ]


def test_once_stale_every_reply_ending_after_its_tool_results_is_text_only_wherever_it_is(
    store: Store,
) -> None:
    """A middle reply with several tool rounds and no text, and one with text only before its
    tool round, go as text only; a tool reply that ends with text keeps its blocks, no thinking."""
    model = ScriptedModel(
        checking_round("tu_1", text=None),
        checking_round("tu_2", text=None),
        LAST_TURNS["thinking"],
        checking_round("tu_3"),
        LAST_TURNS["empty"],
        checking_round("tu_4", text=None),
        [
            ThinkingDone("done"),
            TextDelta("Noon."),
            USAGE,
            TurnEnd("end_turn", "r3", [LATE_THINKING, {"type": "text", "text": "Noon."}]),
        ],
    )
    chats = service(store, model)
    later = ScriptedModel(answer("OK"))

    async def run() -> None:
        sent = await reply(chats, "Time?")
        await reply(chats, "Again?", sent.chat.id)
        await reply(chats, "Once more?", sent.chat.id)
        await reply(service(store, later, "Other instructions"), "Thanks", sent.chat.id)

    asyncio.run(run())

    assert model.requests[1].messages[-2:] == [
        {"role": "assistant", "content": [THINKING, TIME_USE]},
        {"role": "user", "content": [TIME_TOOL_RESULT]},
    ]  # the reply being written keeps its own turns whole
    assert later.requests[0].messages == [
        {"role": "user", "content": [*user("Time?")["content"], *user("Again?")["content"]]},
        assistant("Let me check."),
        user("Once more?"),
        {"role": "assistant", "content": [{**TIME_USE, "id": "tu_4"}]},
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "tu_4", "content": TIME_RESULT}],
        },
        assistant("Noon."),
        user("Thanks"),
    ]


def test_st_ac10_each_request_carries_the_traders_profile_then_their_instructions(
    store: Store,
) -> None:
    store.add_trader("bob", "hash", NOW)
    own = "Start every backtest report with the drawdown."
    store.set_profile("ann", Profile("ru", "strict", "detailed", "Europe/Kyiv", own), NOW)
    model = ScriptedModel(answer("Hi"), answer("Hey"))
    chats = service(store, model)

    async def run() -> None:
        await reply(chats, "Hello")
        sent = chats.send("bob", None, "Yo", NOW)
        chats.start(sent.reply.id)
        await chats.wait(sent.reply.id)

    asyncio.run(run())

    ann, bob = model.requests
    # The shared part is the same for every trader; the trader's comes after it, not in the chat
    assert ann.system == bob.system == INSTRUCTIONS
    assert ann.messages == [user("Hello")]
    fields = ["Language: ru", "Tone: strict", "Detail: detailed", "Time zone: Europe/Kyiv"]
    places = [ann.trader_context.index(f) for f in [*fields, "trader's own", own]]
    assert places == sorted(places)
    assert ann.trader_context.endswith(own)
    for field in ["Language: en", "Tone: soft", "Detail: short", "Time zone: UTC"]:
        assert field in bob.trader_context
    assert "trader's own" not in bob.trader_context and own not in bob.trader_context
