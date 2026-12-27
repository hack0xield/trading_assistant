"""Result cards in replies, on the scripted model, the fake `backtester` and the real store
(`A1-backtests-in-chat` AC-12, AC-13, AC-15, AC-16, AC-19)."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeBacktester, Gate, ScriptedModel
from test_backtester_tools import DEFINITIONS, MODELS, NOW, answer, new_id, tool_round

from assistant.adapters.store import Store
from assistant.app.chat import ChatService, Sent
from assistant.app.ports import BacktesterError, ToolAnswer
from assistant.app.tools import TOOLS, backtester_tools

JOB = "01JF0000000000000000000000"
RUN = "01JR0000000000000000000000"
READ_AT = "2026-12-26T10:00:00.000Z"  # NOW, where the clock stays


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    return store


def job(status: str, **more: Any) -> dict[str, Any]:
    run_id = RUN if status == "done" else None
    return {"job_id": JOB, "status": status, "run_id": run_id, **more}


def summary(run_id: str = RUN, mode: str = "backtest") -> dict[str, Any]:
    return {"run_id": run_id, "mode": mode, "metrics": {"net_usd": 125.5, "trades": 42}}


def service(store: Store, model: ScriptedModel, fake: FakeBacktester) -> ChatService:
    tools = (*TOOLS, *backtester_tools(DEFINITIONS, fake))
    return ChatService(
        store,
        model,
        "Instructions",
        MODELS,
        lambda: NOW,
        new_id,
        tools,
        backtester=fake,
        budget_default=Decimal(200),
    )


def run(chats: ChatService, chat_id: str | None = None) -> tuple[Sent, list[dict[str, Any]]]:
    """Writes one reply; the events its subscriber got."""

    async def scenario() -> tuple[Sent, list[dict[str, Any]]]:
        sent = chats.send("ann", chat_id, "Backtest it", NOW)
        with chats.follow("ann", sent.chat.id, sent.reply.id) as events:
            chats.start(sent.reply.id)
            return sent, [event async for event in events]

    return asyncio.run(scenario())


def cards_of(store: Store, sent: Sent) -> list[dict[str, Any]]:
    message = store.message("ann", sent.chat.id, sent.reply.id)
    return [p for p in message.parts if p["type"] == "card"]


def backtest(*more: tuple[str, str, dict[str, Any]]) -> list:
    return tool_round(("tu_1", "run_backtest", {"strategy": "sample_ma_cross/a"}), *more)


def test_bc_ac12_one_card_per_job_with_the_state_of_its_last_answer(store: Store) -> None:
    fake = FakeBacktester(
        answers={
            "run_backtest": [ToolAnswer(False, job("queued"))],
            "get_job": [ToolAnswer(False, job("running", progress="processed 2025-03"))],
        }
    )
    model = ScriptedModel(
        backtest(), tool_round(("tu_2", "get_job", {"job_id": JOB})), answer("Running.")
    )

    sent, events = run(service(store, model, fake))

    card = {
        "type": "card",
        "key": JOB,
        "job": job("running", progress="processed 2025-03"),
        "summary": None,
        "summary_error": None,
        "read_at": READ_AT,
    }
    assert cards_of(store, sent) == [card]
    sent_cards = [e["cards"] for e in events if e["type"] == "cards"]
    assert [c[0]["job"]["status"] for c in sent_cards] == ["queued", "running"]
    assert sent_cards[-1] == [card]


def test_bc_ac12_a_failed_call_brings_no_card(store: Store) -> None:
    fake = FakeBacktester(answers={"run_backtest": [ToolAnswer(True, "no such strategy")]})
    model = ScriptedModel(backtest(), answer("No."))

    sent, events = run(service(store, model, fake))

    assert cards_of(store, sent) == []
    assert [e for e in events if e["type"] == "cards"] == []


def test_bc_ac13_a_backtest_summary_brings_a_card_unless_a_job_card_shows_the_run(
    store: Store,
) -> None:
    other, live = "01JR000000000000000000000B", "01JR000000000000000000000C"
    fake = FakeBacktester(
        answers={
            "get_run_summary": [
                ToolAnswer(False, summary()),
                ToolAnswer(False, summary(other)),
                ToolAnswer(False, summary(live, "live")),
            ],
            "run_backtest": [ToolAnswer(False, job("done"))],
        },
        summaries={RUN: summary()},
    )
    reads = [
        (f"tu_{i}", "get_run_summary", {"run_id": r}) for i, r in enumerate((RUN, other, live), 2)
    ]
    model = ScriptedModel(tool_round(*reads), backtest(), answer("Here."))

    sent, _ = run(service(store, model, fake))

    assert [(c["key"], c["job"] is None) for c in cards_of(store, sent)] == [
        (other, True),
        (JOB, False),
    ]
    assert cards_of(store, sent)[0]["summary"] == summary(other)


def test_bc_ac15_a_done_jobs_figures_are_read_once_with_no_model_call(store: Store) -> None:
    fake = FakeBacktester(
        answers={
            "run_backtest": [ToolAnswer(False, job("done"))],
            "get_job": [ToolAnswer(False, job("done"))],
        },
        summaries={RUN: summary()},
    )
    model = ScriptedModel(
        backtest(), tool_round(("tu_2", "get_job", {"job_id": JOB})), answer("Done.")
    )

    sent, _ = run(service(store, model, fake))

    assert [c for c in fake.calls if c[0] == "run_summary"] == [
        ("run_summary", {"run_id": RUN}, None)
    ]
    assert len(model.requests) == 3  # the model's own rounds
    assert cards_of(store, sent)[0]["summary"] == summary()


def test_bc_ac16_an_unreadable_summary_leaves_the_done_job_with_the_reason(store: Store) -> None:
    fake = FakeBacktester(
        answers={"run_backtest": [ToolAnswer(False, job("done"))]},
        summaries={RUN: BacktesterError("HTTP 500", 500)},
    )
    model = ScriptedModel(backtest(), answer("Done."))

    sent, _ = run(service(store, model, fake))

    [card] = cards_of(store, sent)
    assert (card["job"], card["summary"]) == (job("done"), None)
    assert card["summary_error"] == {"reason": "HTTP 500", "status": 500}
    assert store.message("ann", sent.chat.id, sent.reply.id).status == "complete"


def test_bc_ac19_a_card_keeps_its_state_and_stays_out_of_the_models_history(
    store: Store,
) -> None:
    fake = FakeBacktester(
        answers={
            "run_backtest": [ToolAnswer(False, job("queued"))],
            "get_job": [ToolAnswer(False, job("done"))],
        },
        summaries={RUN: summary()},
    )
    model = ScriptedModel(
        backtest(),
        answer("Queued."),
        tool_round(("tu_2", "get_job", {"job_id": JOB})),
        answer("Done."),
    )
    chats = service(store, model, fake)

    first, _ = run(chats)
    second, _ = run(chats, first.chat.id)

    reloaded = Store.open(store.path)
    assert cards_of(reloaded, first)[0]["job"] == job("queued")
    assert cards_of(reloaded, second)[0]["summary"] == summary()
    assert '"card"' not in json.dumps([r.messages for r in model.requests])


def test_bc_ac19_a_reply_stopped_in_a_round_keeps_the_card_of_an_answered_job(
    store: Store,
) -> None:
    fake = FakeBacktester(answers={"run_backtest": [ToolAnswer(False, job("queued"))]})
    gate = Gate()
    model = ScriptedModel(backtest(), [gate])
    chats = service(store, model, fake)

    async def scenario() -> Sent:
        sent = chats.send("ann", None, "Backtest it", datetime(2026, 12, 26, tzinfo=UTC))
        chats.start(sent.reply.id)
        await gate.reached.wait()
        chats.stop("ann", sent.chat.id, sent.reply.id)
        await chats.wait(sent.reply.id)
        return sent

    sent = asyncio.run(scenario())

    assert [c["job"]["status"] for c in cards_of(store, sent)] == ["queued"]
