"""The monthly budget in the agent loop (`A1-runtime-limits` AC-9–AC-13, AC-22), on the scripted
fake model and the real store; each call reports its own cost."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import Gate, ScriptedModel
from test_chat_turn import INSTRUCTIONS, MODELS, NOW, assistant, ledger, new_id, user

from assistant.adapters.store import Store
from assistant.app.chat import ChatError, ChatService, Sent
from assistant.app.ports import ModelFailed, StoreError, TextDelta, ToolUse, TurnEnd, Usage
from assistant.domain.chats import Message
from assistant.domain.usage import Purpose

BUDGET = Decimal(10)
FIGURES = {"budget_usd": "10.00", "resets_at": "2027-01-01T00:00:00.000Z"}


def part(spend: str) -> dict:
    return {"type": "budget", "spend_usd": spend, **FIGURES}


def spent(cost: str) -> Usage:
    return Usage(1, 1, 0, 0, Decimal(cost), True)


def answer(cost: str, stop: str = "end_turn") -> list:
    return [TextDelta("Hi"), spent(cost), TurnEnd(stop, "req", [{"type": "text", "text": "Hi"}])]


def tool_round(cost: str) -> list:
    use = {"type": "tool_use", "id": "tu", "name": "current_time", "input": {}}
    return [ToolUse("tu", "current_time", {}), spent(cost), TurnEnd("tool_use", "req", [use])]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    return store


def service(store: Store, model: ScriptedModel, now: datetime = NOW) -> ChatService:
    return ChatService(
        store, model, INSTRUCTIONS, MODELS, lambda: now, new_id, budget_default=BUDGET
    )


def say(
    chats: ChatService, text: str, chat_id: str | None = None, purpose: str = Purpose.CHAT
) -> Sent:
    async def run() -> Sent:
        sent = chats.send("ann", chat_id, text, NOW, purpose=purpose)
        chats.start(sent.reply.id, purpose)
        await chats.wait(sent.reply.id)
        return sent

    return asyncio.run(run())


def messages(store: Store, sent: Sent) -> list[Message]:
    return store.messages("ann", sent.chat.id)


def notices(store: Store, sent: Sent) -> list[list]:
    return [m.parts for m in messages(store, sent) if m.role == "notice"]


def test_rl_ac9_a_send_and_a_retry_over_the_budget_store_nothing_and_call_nothing(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    model = ScriptedModel(answer("10", stop="refusal"), answer("0"))
    chats = service(store, model)
    first = say(chats, "secret words")
    before = messages(store, first)

    with caplog.at_level(logging.INFO, "assistant.chat"):
        with pytest.raises(ChatError) as new_chat:
            chats.send("ann", None, "more", NOW)
        with pytest.raises(ChatError):
            chats.send("ann", first.chat.id, "more", NOW)

    assert new_chat.value.code == "budget_used_up"
    assert new_chat.value.budget is not None
    assert (new_chat.value.budget.spend, new_chat.value.budget.budget) == (BUDGET, BUDGET)
    assert [c.id for c in store.chats("ann")] == [first.chat.id]
    assert messages(store, first) == before
    assert len(model.requests) == 1
    assert f"trader=ann chat={first.chat.id}" in caplog.text
    assert "more" not in caplog.text


def test_rl_ac9_a_retry_over_the_budget_keeps_the_old_reply(store: Store) -> None:
    model = ScriptedModel(answer("1", stop="refusal"))
    chats = service(store, model)
    first = say(chats, "q")
    failed = messages(store, first)[-1]
    store.update_message("ann", Message(**{**vars(failed), "status": "failed"}))
    store.set_budget("ann", Decimal(1), NOW)

    with pytest.raises(ChatError) as refused:
        chats.retry("ann", first.chat.id, failed.id, NOW)

    assert refused.value.code == "budget_used_up"
    assert [m.id for m in messages(store, first)] == [first.message.id, failed.id]


def test_rl_ac10_the_call_that_uses_up_the_budget_ends_the_reply_and_runs_no_tool(
    store: Store,
) -> None:
    model = ScriptedModel(tool_round("10"), answer("0"))
    chats = service(store, model)

    sent = say(chats, "q1")

    reply = store.message("ann", sent.chat.id, sent.reply.id)
    assert reply.status == "budget"
    tool, budget = reply.parts
    assert tool["status"] == "failed"
    assert tool["result"] == {"error": "the reply ended before the tool ran"}
    assert budget == part("10.00")
    assert len(model.requests) == len(ledger(store)) == 1
    assert notices(store, sent) == []


def test_rl_ac10_a_final_answer_past_the_budget_ends_as_budget_with_no_80_percent_notice(
    store: Store,
) -> None:
    chats = service(store, ScriptedModel(answer("12.5")))

    sent = say(chats, "q")

    reply = store.message("ann", sent.chat.id, sent.reply.id)
    assert (reply.status, reply.parts[-1]) == ("budget", part("12.50"))
    assert notices(store, sent) == []


def test_rl_ac11_no_80_percent_notice_that_month_after_one_call_jumped_past_the_budget(
    store: Store,
) -> None:
    chats = service(store, ScriptedModel(answer("10"), answer("0.5")))
    first = say(chats, "q1")
    store.set_budget("ann", Decimal(12), NOW)

    say(chats, "q2", first.chat.id)

    assert notices(store, first) == []


def test_rl_ac10_a_refused_call_past_the_budget_stays_refused(store: Store) -> None:
    chats = service(store, ScriptedModel(answer("10", stop="refusal")))

    sent = say(chats, "q")

    reply = store.message("ann", sent.chat.id, sent.reply.id)
    assert (reply.status, reply.parts[-1]) == ("refused", part("10.00"))


def test_rl_ac11_the_80_percent_notice_comes_once_a_month_and_the_model_never_sees_it(
    store: Store,
) -> None:
    model = ScriptedModel(answer("8"), answer("0.5"))
    chats = service(store, model)
    events = chats.trader_events("ann")

    first = say(chats, "q1")
    say(chats, "q2", first.chat.id)

    assert notices(store, first) == [[part("8.00")]]
    assert model.requests[1].messages == [user("q1"), assistant("Hi"), user("q2")]
    notice = next(m for m in messages(store, first) if m.role == "notice")

    async def announced() -> None:
        while (event := await anext(events)) != {
            "type": "message",
            "chat_id": first.chat.id,
            "message": notice,
        }:
            assert event["type"] in ("chat", "message")

    asyncio.run(asyncio.wait_for(announced(), 0.1))


def test_rl_ac11_a_mark_crossed_by_another_purpose_is_told_at_the_next_chat_call(
    store: Store,
) -> None:
    model = ScriptedModel(answer("9"), answer("0.5"))
    chats = service(store, model)

    evaluated = say(chats, "eval", purpose=Purpose.EVAL)
    assert notices(store, evaluated) == []
    sent = say(chats, "q")

    assert notices(store, sent) == [[part("9.50")]]


def test_rl_ac12_another_purpose_is_called_whatever_the_spend_and_counts_in_it(
    store: Store,
) -> None:
    model = ScriptedModel(tool_round("11"), answer("1"))
    chats = service(store, model)

    sent = say(chats, "eval", purpose=Purpose.EVAL)

    reply = store.message("ann", sent.chat.id, sent.reply.id)
    assert reply.status == "complete"
    assert [p["type"] for p in reply.parts] == ["tool", "text"]
    with pytest.raises(ChatError) as refused:
        chats.send("ann", None, "q", NOW)
    assert refused.value.budget is not None and refused.value.budget.spend == 12


def test_rl_ac13_rl_ac22_a_raised_budget_answers_at_once_with_no_retry_of_the_ended_reply(
    store: Store,
) -> None:
    model = ScriptedModel(tool_round("10"), answer("1"))
    chats = service(store, model)
    ended = say(chats, "q1")

    store.set_budget("ann", Decimal(20), NOW)
    with pytest.raises(ChatError) as retry:
        chats.retry("ann", ended.chat.id, ended.reply.id, NOW)
    sent = say(chats, "q2", ended.chat.id)

    assert retry.value.code == "not_retryable"
    assert store.message("ann", sent.chat.id, sent.reply.id).status == "complete"
    assert model.requests[1].messages[-1]["content"][0]["is_error"] is True


def cut_off(
    chats: ChatService,
    chat_id: str,
    how: str,
    purpose: str = Purpose.CHAT,
    in_call: Callable[[], object] = lambda: None,
) -> tuple[Sent, BaseException | None]:
    """A reply whose only call reports a cost of 1, then is stopped (`stop`) or cut off by a
    restart (`shutdown`) after `in_call` ran; returns the reply and how its task ended."""
    gate = Gate()
    chats.model.scripts.append([spent("1"), gate])

    async def run() -> tuple[Sent, BaseException | None]:
        sent = chats.send("ann", chat_id, "q", NOW, purpose=purpose)
        task = asyncio.create_task(chats.run_reply(sent.reply.id, purpose))
        await gate.reached.wait()
        in_call()
        if how == "stop":
            chats.stop("ann", sent.chat.id, sent.reply.id)
        else:
            await chats.shutdown()
        [ended] = await asyncio.gather(task, return_exceptions=True)
        return sent, ended

    return asyncio.run(run())


@pytest.mark.parametrize(("how", "status"), [("stop", "stopped"), ("shutdown", "interrupted")])
def test_rl_ac11_a_chat_call_cut_off_by_stop_or_a_restart_counts_toward_the_80_percent_notice(
    store: Store, how: str, status: str
) -> None:
    chats = service(store, ScriptedModel(answer("7.5")))
    first = say(chats, "q1")

    sent, _ = cut_off(chats, first.chat.id, how)

    assert store.message("ann", sent.chat.id, sent.reply.id).status == status
    assert notices(store, first) == [[part("8.50")]]


def test_rl_ac11_a_cut_off_call_of_another_purpose_adds_no_80_percent_notice(
    store: Store,
) -> None:
    chats = service(store, ScriptedModel(answer("7.5")))
    first = say(chats, "q1")

    cut_off(chats, first.chat.id, "stop", Purpose.EVAL)

    assert notices(store, first) == []


@pytest.mark.parametrize(("how", "ended"), [("stop", None), ("shutdown", asyncio.CancelledError)])
def test_rl_ac11_a_budget_read_failing_after_a_cut_off_call_leaves_the_reply_ended_as_before(
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    how: str,
    ended: type[BaseException] | None,
) -> None:
    chats = service(store, ScriptedModel(answer("7.5")))
    first = say(chats, "q1")

    def broken(*_: object) -> Decimal:
        raise StoreError("disk I/O error")

    with caplog.at_level(logging.INFO, "assistant.chat"):
        sent, result = cut_off(
            chats, first.chat.id, how, in_call=lambda: monkeypatch.setattr(store, "spend", broken)
        )

    assert result is None if ended is None else isinstance(result, ended)
    expected = "stopped" if how == "stop" else "interrupted"
    assert store.message("ann", sent.chat.id, sent.reply.id).status == expected
    assert f"budget not read trader=ann chat={first.chat.id}" in caplog.text
    assert notices(store, first) == []


def test_rl_ac10_a_budget_read_failing_after_a_call_ends_the_reply_failed_and_runs_nothing(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = ScriptedModel(tool_round("10"), answer("0"))
    chats = service(store, model)
    spend = store.spend
    reads = 0

    def broken_once(trader_id: str, since: datetime, until: datetime) -> Decimal:
        nonlocal reads
        reads += 1
        if reads == 1:
            raise StoreError("disk I/O error")
        return spend(trader_id, since, until)

    async def run() -> Sent:
        sent = chats.send("ann", None, "q", NOW)
        monkeypatch.setattr(store, "spend", broken_once)  # the read after the first call fails
        chats.start(sent.reply.id)
        await chats.wait(sent.reply.id)
        return sent

    sent = asyncio.run(run())

    reply = store.message("ann", sent.chat.id, sent.reply.id)
    assert reply.status == "failed"
    [tool] = [p for p in reply.parts if p["type"] == "tool"]
    assert (tool["status"], tool["result"]) == (
        "failed",
        {"error": "the reply ended before the tool ran"},
    )
    assert len(model.requests) == 1


@pytest.mark.parametrize("kind", ["unavailable", "too_long"])
def test_rl_ac10_rl_ac22_a_failed_call_whose_cost_used_up_the_budget_ends_the_reply_budget(
    store: Store, kind: str
) -> None:
    model = ScriptedModel([TextDelta("Hi"), spent("10"), ModelFailed(kind, "req")], answer("0"))
    chats = service(store, model)

    sent = say(chats, "q")

    reply = store.message("ann", sent.chat.id, sent.reply.id)
    assert (reply.status, reply.parts[-1]) == ("budget", part("10.00"))
    assert store.turns("ann", sent.chat.id) == []
    assert len(model.requests) == 1
    store.set_budget("ann", Decimal(20), NOW)
    with pytest.raises(ChatError) as retry:
        chats.retry("ann", sent.chat.id, sent.reply.id, NOW)
    assert retry.value.code == "not_retryable"


def test_rl_ac9_a_new_month_starts_with_no_spend(store: Store) -> None:
    say(service(store, ScriptedModel(answer("10"))), "q")

    later = datetime(2027, 1, 1, tzinfo=UTC)
    sent = service(store, ScriptedModel(), later).send("ann", None, "q", later)

    assert sent.reply.status == "writing"
