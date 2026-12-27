"""The wake-up replies of marked jobs (`A1-autonomous-analysis` AC-10, AC-12–AC-18, AC-25,
AC-29), on the scripted fake model and the real store."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeBacktester, Gate, ScriptedModel

from assistant.adapters.store import Store
from assistant.app.chat import WAKE_LIMIT, ChatService, Sent
from assistant.app.ports import ModelFailed, TextDelta, ToolUse, TurnEnd, Usage
from assistant.app.report_backs import ReportBacks
from assistant.domain.chats import Message
from assistant.domain.marks import Mark, MarkJob
from assistant.domain.traders import ModelChoice
from assistant.domain.usage import parse_models

PROJECT = Path(__file__).resolve().parent.parent
MODELS = parse_models(json.loads((PROJECT / "config" / "prices.json").read_text()))
NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
DEFAULT = "claude-sonnet-5-6"
CHOICE = ModelChoice(DEFAULT, "high")
JOB, OTHER = "20261227T120000-abcd", "20261227T120000-ef01"
RUN = "01JR0000000000000000000000"
LINK = f"https://bt.example/runs/{RUN}"
NOTE = "compare <the> runs, secret-note"
USAGE = Usage(1000, 200, 0, 0, None, True)
_ids = itertools.count(1)


def new_id() -> str:
    return f"id{next(_ids)}"


def answer(text: str, gate: Gate | None = None) -> list:
    end = TurnEnd("end_turn", "req_a", [{"type": "text", "text": text}])
    return [*([gate] if gate else []), TextDelta(text), USAGE, end]


def marking(*job_ids: str) -> list:
    args = {"job_ids": list(job_ids), "note": NOTE}
    block = {"type": "tool_use", "id": "tu_m", "name": "wait_for_jobs", "input": args}
    return [ToolUse("tu_m", "wait_for_jobs", args), USAGE, TurnEnd("tool_use", "req_m", [block])]


def job(job_id: str = JOB, status: str = "queued") -> dict[str, Any]:
    return {"job_id": job_id, "status": status, "requester": "ann", "run_id": None, "link": None}


def finished(job_id: str = JOB, status: str = "done") -> dict[str, Any]:
    done = status == "done"
    return {
        "event_id": 1,
        "type": "job.finished",
        "time_utc": "2026-12-27T12:05:00Z",
        "job_id": job_id,
        "run_id": RUN if done else None,
        "requester": "ann",
        "data": {
            "status": status,
            "link": LINK if done else None,
            "reused": False,
            "error_code": None if done else "timeout",
            "error": None if done else "took too long",
        },
    }


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    return store


def service(store: Store, model: ScriptedModel) -> ChatService:
    fake = FakeBacktester(jobs={JOB: job(), OTHER: job(OTHER)})
    return ChatService(
        store,
        model,
        "Instructions",
        MODELS,
        lambda: NOW,
        new_id,
        backtester=fake,
        budget_default=Decimal(200),
    )


async def settle(chats: ChatService) -> None:
    """Until no reply is being written, wake-ups included."""
    async with asyncio.timeout(20):
        while chats._tasks:
            await asyncio.gather(*list(chats._tasks.values()), return_exceptions=True)


async def send(
    chats: ChatService, text: str, chat_id: str | None = None, choice: ModelChoice = CHOICE
) -> Sent:
    sent = chats.send("ann", chat_id, text, NOW, choice)
    chats.start(sent.reply.id)
    await chats.wait(sent.reply.id)
    return sent


async def end_job(chats: ChatService, event: dict[str, Any] | None = None) -> None:
    chats.job_ended(event or finished())
    await settle(chats)


def marks(store: Store, chat_id: str) -> list[Mark]:
    return store.marks("ann", chat_id)


def messages(store: Store, chat_id: str) -> list[Message]:
    return store.messages("ann", chat_id)


def wakes(store: Store, chat_id: str) -> list[Message]:
    found = messages(store, chat_id)
    return [m for m in found if m.parts and m.parts[0]["type"] == "wake"]


def notices(store: Store, chat_id: str) -> list[dict[str, Any]]:
    return [
        p for m in messages(store, chat_id) for p in m.parts if p["type"] == "mark_notice"
    ]  # fmt: skip


def turn_texts(turn: dict[str, Any]) -> list[str]:
    return [b["text"] for b in turn["content"] if b.get("type") == "text"]


def wake_data(turn: dict[str, Any]) -> dict[str, Any]:
    assert turn["role"] == "user"
    [text] = [t for t in turn_texts(turn) if t.startswith("<wake-up>")]
    assert "<" not in text.removeprefix("<wake-up>").removesuffix("</wake-up>")
    return json.loads(text.removeprefix("<wake-up>").removesuffix("</wake-up>"))


def test_aa_ac10_the_end_of_every_job_starts_one_turn_with_the_note_and_final_states(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    model = ScriptedModel(marking(JOB, OTHER), answer("I wait."), answer("Both ended."))
    chats = service(store, model)

    async def run() -> Sent:
        sent = await send(chats, "Search")
        await end_job(chats)
        assert len(model.requests) == 2  # one job still runs
        caplog.set_level(logging.INFO, "assistant")
        caplog.clear()
        await end_job(chats, finished(OTHER, "failed"))
        await end_job(chats, finished(OTHER, "failed"))  # handled again: no second turn
        return sent

    sent = asyncio.run(run())

    assert len(model.requests) == 3
    assert model.requests[2].purpose == "chat"
    data = wake_data(model.requests[2].messages[-1])
    assert data == {
        "note": NOTE,
        "jobs": [
            {"job_id": JOB, "status": "done", "run_id": RUN, "link": f"{LINK}?lang=en",
             "error": None},
            {"job_id": OTHER, "status": "failed", "run_id": None, "link": None,
             "error": "took too long"},
        ],
    }  # fmt: skip
    assert [m.state for m in marks(store, sent.chat.id)] == ["woke"]
    assert "wake-up trader=ann" in caplog.text
    assert f"jobs={JOB},{OTHER}" in caplog.text
    assert "secret-note" not in caplog.text


def test_aa_ac10_a_wake_up_turn_is_replayed_unchanged_by_later_requests(store: Store) -> None:
    model = ScriptedModel(marking(JOB), answer("I wait."), answer("Ended."), answer("Sure."))
    chats = service(store, model)

    async def run() -> None:
        sent = await send(chats, "Search")
        await end_job(chats)
        await send(chats, "And?", sent.chat.id)

    asyncio.run(run())

    later = model.requests[3].messages
    assert later[: len(model.requests[2].messages)] == model.requests[2].messages


def test_aa_ac10_a_summary_in_a_wake_up_reply_leaves_its_wake_up_turn_out_of_later_requests(
    store: Store,
) -> None:
    summary = {"type": "compaction", "content": "<summary>A search ran; JOB ended.</summary>"}
    woke = [summary, {"type": "text", "text": "Woke."}]
    summarised = [TextDelta("Woke."), USAGE, TurnEnd("end_turn", "req_s", woke)]
    model = ScriptedModel(marking(JOB), answer("I wait."), summarised, answer("Sure."))
    chats = service(store, model)

    async def run() -> None:
        sent = await send(chats, "Search")
        await end_job(chats)
        await send(chats, "And?", sent.chat.id)

    asyncio.run(run())

    assert wake_data(model.requests[2].messages[-1])["note"] == NOTE
    assert model.requests[3].messages == [
        {"role": "assistant", "content": woke},
        {"role": "user", "content": [{"type": "text", "text": "And?"}]},
    ]


def test_aa_ac12_a_chain_of_wake_ups_keeps_the_model_and_effort_of_its_message(
    store: Store,
) -> None:
    model = ScriptedModel(
        marking(JOB), answer("I wait."), marking(OTHER), answer("Again."), answer("Done.")
    )
    chats = service(store, model)

    async def run() -> None:
        await send(chats, "Search", choice=ModelChoice(DEFAULT, "low"))
        store.set_model_choice("ann", ModelChoice(DEFAULT, "high"), NOW)
        await end_job(chats)
        await end_job(chats, finished(OTHER))

    asyncio.run(run())

    assert [(r.model, r.effort) for r in model.requests] == [(DEFAULT, "low")] * 5


def test_aa_ac13_the_wake_up_reply_is_announced_unread_with_no_trader_message(
    store: Store,
) -> None:
    model = ScriptedModel(marking(JOB), answer("I wait."), answer("Ended."))
    chats = service(store, model)

    async def run() -> tuple[Sent, list[dict[str, Any]]]:
        sent = await send(chats, "Search")
        chats.read("ann", sent.chat.id)
        with chats.trader_events("ann") as events:
            await end_job(chats)
            seen = [events._queue.get_nowait() for _ in range(events._queue.qsize())]
        return sent, seen

    sent, seen = asyncio.run(run())

    assert [m.role for m in messages(store, sent.chat.id)] == ["user", "assistant", "assistant"]
    assert store.chat("ann", sent.chat.id).unread
    assert seen[0]["type"] == "mark" and seen[0]["mark"]["state"] == "woke"
    assert seen[1]["type"] == "chat" and seen[1]["chat"].unread
    assert seen[2]["type"] == "message" and seen[2]["message"].status == "writing"


def test_aa_ac14_a_wake_up_waits_for_the_reply_being_written_and_the_report_backs(
    store: Store,
) -> None:
    gate = Gate()
    model = ScriptedModel(marking(JOB), answer("I wait."), answer("Busy.", gate), answer("Ended."))
    chats = service(store, model)
    backs = ReportBacks(
        store, FakeBacktester(), chats.relay_notices, lambda: NOW, new_id, chats.job_ended
    )

    async def run() -> Sent:
        sent = await send(chats, "Search")
        store.add_chat_job("ann", sent.chat.id, JOB, job(), None)
        busy = chats.send("ann", sent.chat.id, "Meanwhile", NOW)
        chats.start(busy.reply.id)
        await gate.reached.wait()
        await backs.job_finished(finished())
        assert len(model.requests) == 3
        gate.opened.set()
        await settle(chats)
        return sent

    sent = asyncio.run(run())

    roles = [(m.role, m.parts[0]["type"]) for m in messages(store, sent.chat.id)]
    assert roles[-3:] == [("assistant", "text"), ("notice", "card"), ("assistant", "wake")]


def test_aa_ac14_a_job_final_when_marked_wakes_after_its_report_back(store: Store) -> None:
    model = ScriptedModel(marking(JOB), answer("I wait."), answer("Woke."))
    fake = FakeBacktester(jobs={JOB: job(status="done")})
    chats = ChatService(
        store, model, "Instructions", MODELS, lambda: NOW, new_id, backtester=fake,
        budget_default=Decimal(200),
    )  # fmt: skip
    backs = ReportBacks(
        store, FakeBacktester(), chats.relay_notices, lambda: NOW, new_id, chats.job_ended
    )

    async def run() -> Sent:
        sent = chats.send("ann", None, "Search", NOW)
        store.add_chat_job("ann", sent.chat.id, JOB, job(), None)  # a call there returned it
        chats.start(sent.reply.id)
        await chats.wait(sent.reply.id)
        await settle(chats)
        # Ended at once (AC-11), and the wake-up waits for the job's event
        [mark] = marks(store, sent.chat.id)
        assert (mark.state, mark.jobs[0].status) == ("waiting", "done")
        assert len(model.requests) == 2
        await backs.job_finished(finished())
        await settle(chats)
        return sent

    sent = asyncio.run(run())

    roles = [(m.role, m.parts[0]["type"]) for m in messages(store, sent.chat.id)]
    assert roles == [
        ("user", "text"),
        ("assistant", "tool"),
        ("notice", "card"),
        ("assistant", "wake"),
    ]
    assert len(model.requests) == 3


def test_aa_ac14_a_job_whose_final_card_the_chat_shows_wakes_at_once(store: Store) -> None:
    model = ScriptedModel(marking(JOB), answer("I wait."), answer("Woke."))
    fake = FakeBacktester(jobs={JOB: job(status="done")})
    chats = ChatService(
        store, model, "Instructions", MODELS, lambda: NOW, new_id, backtester=fake,
        budget_default=Decimal(200),
    )  # fmt: skip

    async def run() -> Sent:
        sent = chats.send("ann", None, "Search", NOW)
        # An earlier reply's run_backtest returned the job final, so its card shows that; the
        # job's event was handled over FINISHED_KEPT ago: no report-back is held or to come
        card = {
            "type": "card",
            "key": JOB,
            "job": job(status="done"),
            "summary": None,
            "summary_error": None,
            "read_at": None,
        }
        store.add_message("ann", Message("old", sent.chat.id, "assistant", [card], "complete", NOW))
        store.add_chat_job("ann", sent.chat.id, JOB, job(status="done"), None)
        chats.start(sent.reply.id)
        await chats.wait(sent.reply.id)
        await settle(chats)
        return sent

    sent = asyncio.run(run())

    [mark] = marks(store, sent.chat.id)
    assert (mark.state, mark.jobs[0].status) == ("woke", "done")
    assert len(wakes(store, sent.chat.id)) == 1
    assert len(model.requests) == 3


def mark_ready(store: Store, chat_id: str, mark_id: str) -> None:
    ended = MarkJob(JOB, "done", RUN, LINK, None)
    store.add_mark(
        Mark(mark_id, "ann", chat_id, "r0", NOTE, CHOICE, (ended,), "waiting", NOW, None)
    )


@pytest.mark.slow  # 50 replies in the store
def test_aa_ac15_after_50_wake_ups_in_a_row_the_chats_marks_are_cancelled_with_a_notice(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    model = ScriptedModel(*[answer("Ok.")] * 4)
    chats = service(store, model)

    async def run() -> Sent:
        sent = await send(chats, "Search")
        assert WAKE_LIMIT == 50
        woke = {"type": "wake", "mark_id": "old", "note": NOTE, "jobs": []}
        for _ in range(WAKE_LIMIT - 1):  # wake-up replies already in the chat
            earlier = Message(new_id(), sent.chat.id, "assistant", [woke], "complete", NOW)
            store.add_message("ann", earlier)
        mark_ready(store, sent.chat.id, "fiftieth")
        chats.wake_due()
        await settle(chats)
        assert len(wakes(store, sent.chat.id)) == WAKE_LIMIT  # the 50th still starts
        mark_ready(store, sent.chat.id, "last")
        store.add_mark(
            Mark("open", "ann", sent.chat.id, "r0", NOTE, CHOICE,
                 (MarkJob(OTHER, None, None, None, None),), "waiting", NOW, None)
        )  # fmt: skip
        caplog.set_level(logging.INFO, "assistant")
        caplog.clear()
        chats.wake_due()
        await settle(chats)
        assert len(wakes(store, sent.chat.id)) == WAKE_LIMIT
        assert [m.state for m in marks(store, sent.chat.id)][-2:] == ["cancelled"] * 2
        [notice] = notices(store, sent.chat.id)
        assert (notice["reason"], notice["job_ids"], notice["in_a_row"]) == (
            "paused",
            [JOB, OTHER],
            50,
        )
        assert caplog.text.count("by=wake limit") == 2 and "secret-note" not in caplog.text
        # A trader message starts the count again, and its request holds the notice
        await send(chats, "Go on", sent.chat.id)
        [line] = [
            t for t in turn_texts(model.requests[-1].messages[-1]) if t.startswith("<notice>")
        ]
        assert JOB in line and OTHER in line and "secret-note" not in line
        mark_ready(store, sent.chat.id, "new")
        chats.wake_due()
        await settle(chats)
        return sent

    sent = asyncio.run(run())

    assert len(wakes(store, sent.chat.id)) == WAKE_LIMIT + 1


@pytest.mark.parametrize("wake_up", [False, True], ids=["reply", "wake-up reply"])
def test_aa_ac16_stopping_a_reply_cancels_every_waiting_mark_of_the_chat(
    store: Store, caplog: pytest.LogCaptureFixture, wake_up: bool
) -> None:
    gate = Gate()
    model = ScriptedModel(marking(OTHER), answer("I wait."), answer("Busy.", gate))
    chats = service(store, model)

    async def run() -> Sent:
        sent = await send(chats, "Search")
        if wake_up:
            mark_ready(store, sent.chat.id, "due")
            chats.wake_due()
            reply_id = messages(store, sent.chat.id)[-1].id
        else:
            busy = chats.send("ann", sent.chat.id, "Meanwhile", NOW)
            chats.start(busy.reply.id)
            reply_id = busy.reply.id
        await gate.reached.wait()
        caplog.set_level(logging.INFO, "assistant")
        caplog.clear()
        chats.stop("ann", sent.chat.id, reply_id)
        await settle(chats)
        await end_job(chats, finished(OTHER))
        return sent

    sent = asyncio.run(run())

    assert marks(store, sent.chat.id)[0].state == "cancelled"
    assert "by=stop" in caplog.text
    assert len(model.requests) == 3


def test_aa_ac17_a_retry_cancels_the_marks_the_replaced_reply_made(store: Store) -> None:
    failed = [ModelFailed("unavailable", "req_f")]
    model = ScriptedModel(marking(OTHER), failed, answer("Ok."))
    chats = service(store, model)

    async def run() -> Sent:
        sent = await send(chats, "Search")
        mark_ready(store, sent.chat.id, "other-reply")
        store.end_mark("ann", "other-reply", "woke", NOW)
        store.add_mark(
            Mark("kept", "ann", sent.chat.id, "r0", NOTE, CHOICE,
                 (MarkJob(OTHER, None, None, None, None),), "waiting", NOW, None)
        )  # fmt: skip
        reply = chats.retry("ann", sent.chat.id, sent.reply.id, NOW)
        chats.start(reply.id)
        await settle(chats)
        return sent

    sent = asyncio.run(run())

    states = {m.id: m.state for m in marks(store, sent.chat.id)}
    assert [s for i, s in states.items() if i not in ("kept", "other-reply")] == ["cancelled"]
    assert states["kept"] == "waiting"


def test_aa_ac18_with_the_budget_used_up_the_mark_ends_with_a_notice_and_no_turn(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    model = ScriptedModel(marking(JOB), answer("I wait."))
    chats = service(store, model)

    async def run() -> Sent:
        sent = await send(chats, "Search")
        chats.read("ann", sent.chat.id)
        chats.budget_default = Decimal(0)  # used up
        caplog.set_level(logging.INFO, "assistant")
        caplog.clear()
        await end_job(chats)
        return sent

    sent = asyncio.run(run())

    assert len(model.requests) == 2
    assert [m.state for m in marks(store, sent.chat.id)] == ["budget"]
    [notice] = notices(store, sent.chat.id)
    assert notice["reason"] == "budget" and notice["job_ids"] == [JOB]
    assert notice["budget_usd"] == "0.00" and notice["spend_usd"] and notice["resets_at"]
    assert store.chat("ann", sent.chat.id).unread
    assert "mark ended by the budget" in caplog.text and "secret-note" not in caplog.text


def test_aa_ac25_the_wake_up_reply_starts_with_the_note_and_each_job(store: Store) -> None:
    model = ScriptedModel(marking(JOB), answer("I wait."), answer("Ended."))
    chats = service(store, model)

    async def run() -> Sent:
        sent = await send(chats, "Search")
        await end_job(chats)
        return sent

    sent = asyncio.run(run())

    [reply] = wakes(store, sent.chat.id)
    [mark] = marks(store, sent.chat.id)
    assert reply.status == "complete"
    assert reply.parts[0] == {
        "type": "wake",
        "mark_id": mark.id,
        "note": NOTE,
        "jobs": [
            {"job_id": JOB, "status": "done", "run_id": RUN, "link": f"{LINK}?lang=en",
             "error": None}
        ],
    }  # fmt: skip
    assert reply.parts[1] == {"type": "text", "text": "Ended."}


def test_aa_ac29_a_retried_wake_up_has_the_same_note_jobs_model_and_effort(
    store: Store,
) -> None:
    failed = [ModelFailed("unavailable", "req_f")]
    model = ScriptedModel(marking(JOB), answer("I wait."), failed, answer("Ended."))
    chats = service(store, model)

    async def run() -> Sent:
        sent = await send(chats, "Search", choice=ModelChoice(DEFAULT, "low"))
        await end_job(chats)
        [first] = wakes(store, sent.chat.id)
        reply = chats.retry(
            "ann", sent.chat.id, first.id, NOW, ModelChoice(DEFAULT, "high")
        )  # the composer's choice
        chats.start(reply.id)
        await settle(chats)
        return sent

    sent = asyncio.run(run())

    assert (model.requests[3].effort, model.requests[2].effort) == ("low", "low")
    assert model.requests[3].messages == model.requests[2].messages
    [reply] = wakes(store, sent.chat.id)
    assert reply.status == "complete"
