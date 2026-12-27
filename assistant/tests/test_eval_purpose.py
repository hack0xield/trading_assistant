"""The eval trader's calls in the agent loop (`A1-evals` AC-10), on the scripted fake model and
the real store."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import FakeBacktester, ScriptedModel
from test_wake_ups import JOB, MODELS, NOW, end_job, job, marking, new_id

from assistant.adapters.store import Store
from assistant.app.chat import ChatService
from assistant.app.ports import TextDelta, TurnEnd, Usage
from assistant.domain.traders import EVAL_TRADER, ModelChoice
from assistant.domain.usage import Purpose

COSTLY = ModelChoice("claude-opus-5-6", "high")
DEFAULT = ModelChoice("claude-sonnet-5-6", "medium")


def answer(text: str) -> list:
    usage = Usage(1000, 200, 0, 0, Decimal(10), True)
    return [TextDelta(text), usage, TurnEnd("end_turn", "req", [{"type": "text", "text": text}])]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader(EVAL_TRADER, "hash", NOW)
    store.set_budget(EVAL_TRADER, Decimal(1), NOW)
    return store


def test_ev_ac10_every_call_is_eval_on_the_default_model_past_a_used_up_budget(
    store: Store,
) -> None:
    model = ScriptedModel(marking(JOB), answer("Waiting"), answer("Done"), answer("Again"))
    fake = FakeBacktester(jobs={JOB: {**job(), "requester": EVAL_TRADER}})
    chats = ChatService(
        store,
        model,
        "Instructions",
        MODELS,
        lambda: NOW,
        new_id,
        backtester=fake,
        budget_default=Decimal(200),
    )

    async def run() -> str:
        # As the chat route sends: no purpose, the composer's choice
        first = chats.send(EVAL_TRADER, None, "Run it", NOW, COSTLY)
        chats.start(first.reply.id)
        await chats.wait(first.reply.id)
        await end_job(chats)  # the wake-up
        second = chats.send(EVAL_TRADER, first.chat.id, "And?", NOW, COSTLY)
        chats.start(second.reply.id)
        await chats.wait(second.reply.id)
        return first.chat.id

    chat_id = asyncio.run(run())

    assert [(r.purpose, r.model, r.effort) for r in model.requests] == [
        (Purpose.EVAL, DEFAULT.model, DEFAULT.effort)
    ] * 4
    assert [e.purpose for e in store.usage(NOW, NOW.replace(year=2028))] == [Purpose.EVAL] * 4
    [mark] = store.marks(EVAL_TRADER, chat_id)
    assert (mark.choice, mark.state) == (DEFAULT, "woke")
    messages = store.messages(EVAL_TRADER, chat_id)
    assert [m for m in messages if m.role == "notice"] == []
    assert [m.status for m in messages if m.role == "assistant"] == ["complete"] * 3


def test_ev_ac10_a_retry_is_eval_on_the_default_model_past_a_used_up_budget(
    store: Store,
) -> None:
    model = ScriptedModel(answer("Broken"), answer("Again"))
    chats = ChatService(
        store, model, "Instructions", MODELS, lambda: NOW, new_id, budget_default=Decimal(200)
    )

    async def run() -> tuple[str, str]:
        first = chats.send(EVAL_TRADER, None, "Run it", NOW, COSTLY)
        chats.start(first.reply.id)
        await chats.wait(first.reply.id)
        # Its cost used up the budget; the reply failed, so the chat app offers a retry
        failed = store.message(EVAL_TRADER, first.chat.id, first.reply.id)
        assert failed is not None
        store.update_message(EVAL_TRADER, replace(failed, status="failed"))
        # As the retry route sends: no purpose, the composer's choice
        again = chats.retry(EVAL_TRADER, first.chat.id, first.reply.id, NOW, COSTLY)
        chats.start(again.id)
        await chats.wait(again.id)
        return first.chat.id, again.id

    chat_id, reply_id = asyncio.run(run())

    assert [(r.purpose, r.model, r.effort) for r in model.requests] == [
        (Purpose.EVAL, DEFAULT.model, DEFAULT.effort)
    ] * 2
    assert [e.purpose for e in store.usage(NOW, NOW.replace(year=2028))] == [Purpose.EVAL] * 2
    messages = store.messages(EVAL_TRADER, chat_id)
    assert [m for m in messages if m.role == "notice"] == []
    assert [(m.id, m.status) for m in messages if m.role == "assistant"] == [(reply_id, "complete")]
