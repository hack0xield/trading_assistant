"""The reviews and notices the service adds to a trader's two review chats (`A2-discipline`
AC-23 to AC-36, AC-41, AC-43), on the scripted fake model and the real store."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes import Gate, ScriptedModel

from assistant.adapters.store import Store
from assistant.app.chat import ChatError, ChatService, Sent
from assistant.app.ports import ModelFailed, TextDelta, TurnEnd, Usage
from assistant.domain.accounts import (
    AccountRead,
    AccountState,
    ClosedTrade,
    Position,
    SourceAccount,
)
from assistant.domain.chats import Message
from assistant.domain.traders import ModelChoice, Profile
from assistant.domain.usage import parse_models
from assistant.entrypoints.chat_api import relay_notices

PROJECT = Path(__file__).resolve().parent.parent
MODELS = parse_models(json.loads((PROJECT / "config" / "prices.json").read_text()))
NOW = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
UPDATED = datetime(2026, 3, 10, 11, 0, tzinfo=UTC)
DEFAULT = "claude-sonnet-5-6"
USAGE = Usage(1000, 200, 0, 0, None, True)
_ids = itertools.count(1)


def new_id() -> str:
    return f"id{next(_ids)}"


def trade(opened: datetime, closed: datetime, profit: str, stop: str) -> ClosedTrade:
    """A buy at 2650; risk at a stop of 2645 and a close 5 away is 500 USD, 0.5 % of the
    balance."""
    won = not profit.startswith("-")
    return ClosedTrade(
        "XAUUSD", "buy", Decimal("1"), opened, closed, Decimal("2650"),
        Decimal("2655" if won else "2645"), Decimal(profit), Decimal("0"), Decimal("0"),
        stop_loss=Decimal(stop), take_profit=Decimal("2660"),
    )  # fmt: skip


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, day, hour, minute)


def open_of(trade: ClosedTrade) -> Position:
    """A closed trade's position as a state showed it open."""
    return Position(
        trade.symbol, trade.side, trade.volume, trade.opened, trade.open_price,
        stop_loss=trade.stop_loss, take_profit=trade.take_profit,
    )  # fmt: skip


CLEAN = trade(at(2, 8), at(2, 9), "500", "2645")
LOSS = trade(at(3, 8), at(3, 9), "-500", "2645")
# opens 10 minutes after LOSS closed: `revenge_entry`, minor
REVENGE = trade(at(3, 9, 10), at(3, 10), "500", "2645")
BARE = trade(at(4, 8), at(4, 9), "500", "0")  # `no_stop_loss`, severe


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "assistant.sqlite3"


@pytest.fixture
def store(path: Path) -> Store:
    store = Store.open(path)
    add_trader(store, "ann", "11")
    return store


def add_trader(store: Store, trader: str, account_id: str) -> None:
    store.add_trader(trader, "hash", NOW)
    account = SourceAccount(account_id, "5001", "MetaQuotes", f"Demo {account_id}")
    # A state before the polls shows BARE open without a stop loss (A2-closed-trade-values AC-3)
    state = AccountState(
        UPDATED - timedelta(hours=1),
        Decimal("100000"),
        None,
        (open_of(BARE), open_of(replace(BARE, opened=at(5, 8)))),
    )
    store.link_account(trader, AccountRead(account, "USD", state, []), None, NOW)


_polls = itertools.count(1)


def poll(store: Store, *trades: ClosedTrade, account_id: str = "11") -> None:
    updated = UPDATED + timedelta(minutes=next(_polls))
    state = AccountState(updated, Decimal("100000"), None, ())
    account = SourceAccount(account_id, "5001", "MetaQuotes", f"Demo {account_id}")
    store.save_account_read(account_id, AccountRead(account, "USD", state, list(trades)), NOW)


def answer(text: str, gate: Gate | None = None) -> list:
    end = TurnEnd("end_turn", "req_a", [{"type": "text", "text": text}])
    return [*([gate] if gate else []), TextDelta(text), USAGE, end]


def service(store: Store, *scripts: list) -> tuple[ChatService, ScriptedModel]:
    model = ScriptedModel(*scripts)
    chats = ChatService(
        store, model, "Instructions", MODELS, lambda: NOW, new_id, budget_default=Decimal(200)
    )
    return chats, model


async def settle(chats: ChatService) -> None:
    async with asyncio.timeout(20):
        while chats._tasks:
            await asyncio.gather(*list(chats._tasks.values()), return_exceptions=True)


def review(chats: ChatService) -> None:
    async def run() -> None:
        chats.review_due()
        await settle(chats)

    asyncio.run(run())


async def send(chats: ChatService, text: str, chat_id: str) -> Sent:
    sent = chats.send("ann", chat_id, text, NOW)
    chats.start(sent.reply.id)
    await settle(chats)
    return sent


def chats_of(store: Store, trader: str = "ann") -> dict[str, list[Message]]:
    """By title."""
    return {c.title: store.messages(trader, c.id) for c in store.chats(trader)}


def chat_id(store: Store, title: str) -> str:
    [found] = [c.id for c in store.chats("ann") if c.title == title]
    return found


def text_of(message: Message) -> str:
    return "".join(p["text"] for p in message.parts if p["type"] == "text")


def texts(turn: dict[str, Any]) -> list[str]:
    return [b["text"] for b in turn["content"] if b.get("type") == "text"]


def bundle_of(turn: dict[str, Any]) -> dict[str, Any]:
    assert turn["role"] == "user"
    [text] = [t for t in texts(turn) if t.startswith("<review>")]
    return json.loads(text.removeprefix("<review>").removesuffix("</review>"))


def test_dc_ac23_a_clean_batch_gets_a_notice_and_no_model_call(store: Store) -> None:
    store.set_profile("ann", Profile("en", "soft", "short", "Europe/Athens", None), NOW)
    chats, model = service(store)
    poll(store, CLEAN)
    updated = store.latest_account_state("ann", "11")
    assert updated is not None

    review(chats)

    [notice] = chats_of(store)["Trade reviews"]
    # Athens is UTC+2 on that day
    local = (updated.updated + timedelta(hours=2)).strftime("%H:%M")
    assert notice.role == "notice"
    assert text_of(notice) == (
        "Account Demo 11: 1 new closed trade(s) reviewed, no rule was broken. "
        f"Myfxbook's update time: 2026-03-10 {local} (UTC+02:00)."
    )
    assert store.chats("ann")[0].unread
    assert model.requests == []


def test_dc_ac24_a_batch_with_minor_flags_is_reviewed_in_trade_reviews(store: Store) -> None:
    chats, model = service(store, answer("A quick re-entry."))
    poll(store, LOSS, REVENGE)

    review(chats)

    assert list(chats_of(store)) == ["Trade reviews"]
    [reply] = chats_of(store)["Trade reviews"]
    assert (reply.role, reply.status, text_of(reply)) == (
        "assistant",
        "complete",
        "A quick re-entry.",
    )
    [request] = model.requests
    assert [f["rule"] for f in bundle_of(request.messages[-1])["flags"]] == ["revenge_entry"]


def test_dc_ac25_a_severe_flag_sends_the_whole_batch_to_discipline_alerts(store: Store) -> None:
    chats, model = service(store, answer("No stop loss."))
    poll(store, LOSS, REVENGE, BARE)

    review(chats)

    assert list(chats_of(store)) == ["Discipline alerts"]
    bundle = bundle_of(model.requests[0].messages[-1])
    assert len(bundle["trades"]) == 3
    assert sorted(f["rule"] for f in bundle["flags"]) == ["no_stop_loss", "revenge_entry"]


def test_dc_ac28_later_messages_go_to_the_same_chat_named_in_the_traders_language(
    store: Store,
) -> None:
    store.set_profile("ann", Profile("ru", "soft", "short", "UTC", None), NOW)
    chats, _ = service(store)
    poll(store, CLEAN)
    review(chats)
    poll(store, LOSS)

    review(chats)

    assert [(title, len(found)) for title, found in chats_of(store).items()] == [
        ("Разбор сделок", 2)
    ]


def test_dc_ac29_a_notice_and_a_review_reach_the_open_chat_app(store: Store) -> None:
    chats, _ = service(store, answer("Reviewed."))

    async def run() -> list[Any]:
        events = chats.trader_events("ann")
        found: list[Any] = []
        for batch in (CLEAN, BARE):
            poll(store, batch)
            chats.review_due()
            await settle(chats)
        with events:
            try:
                while True:
                    found.append(await asyncio.wait_for(anext(events), 0.01))
            except TimeoutError:
                return found

    found = asyncio.run(run())

    roles = [e["message"].role for e in found if e["type"] == "message"]
    assert roles[:2] == ["notice", "assistant"]
    assert {e["chat"].title for e in found if e["type"] == "chat"} == {
        "Trade reviews",
        "Discipline alerts",
    }


def test_dc_ac30_a_reply_in_a_review_chat_sees_its_reviews_and_notices(store: Store) -> None:
    chats, model = service(store, answer("A quick re-entry."), answer("Because."))
    poll(store, CLEAN)
    review(chats)
    poll(store, LOSS, REVENGE)
    review(chats)

    asyncio.run(send(chats, "Why?", chat_id(store, "Trade reviews")))

    sent = model.requests[1].messages
    assert texts(sent[0])[0].startswith("<notice>Account Demo 11: 1 new closed trade(s)")
    assert sent[0]["content"][-1]["text"].startswith("<review>")
    assert bundle_of(sent[0]) == bundle_of(model.requests[0].messages[-1])
    assert texts(sent[1]) == ["A quick re-entry."]
    assert texts(sent[2]) == ["Why?"]


def test_dc_ac30_a_refused_review_leaves_the_traders_message_before_it(store: Store) -> None:
    refusal = [USAGE, TurnEnd("refusal", "req_r", [])]
    chats, model = service(store, answer("First."), answer("Yes."), refusal, answer("Sure."))
    poll(store, BARE)
    review(chats)
    alerts = chat_id(store, "Discipline alerts")
    asyncio.run(send(chats, "Is that bad?", alerts))
    poll(store, replace(BARE, opened=at(5, 8), closed=at(5, 9)))
    review(chats)

    asyncio.run(send(chats, "And now?", alerts))

    said = [t for turn in model.requests[3].messages for t in texts(turn)]
    assert "Is that bad?" in said
    assert sum(t.startswith("<review>") for t in said) == 1  # not the refused one


FLAG_LINE = "- No stop loss (no_stop_loss): XAUUSD, closed 2026-03-04 09:00 (broker time)"


@pytest.mark.parametrize(
    "script",
    [
        [ModelFailed("unavailable", None)],
        [USAGE, TurnEnd("refusal", "req_r", [])],
        [USAGE, TurnEnd("end_turn", "req_e", [])],
    ],
    ids=["provider error", "refusal", "no text"],
)
def test_dc_ac31_a_failed_review_gets_a_notice_that_lists_the_flags(
    store: Store, script: list
) -> None:
    chats, _ = service(store, script)
    poll(store, BARE)

    review(chats)

    notice = chats_of(store)["Discipline alerts"][-1]
    assert notice.role == "notice"
    assert text_of(notice) == (
        f"The review of account Demo 11 could not be written. Rules broken:\n{FLAG_LINE}"
    )


def test_dc_ac31_a_review_cut_by_a_restart_with_no_text_gets_the_notice(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    chats, _ = service(store)
    monkeypatch.setattr(chats, "start", lambda *_: None)  # killed before the reply was written
    poll(store, LOSS, REVENGE)
    chats.review_due()
    again, _ = service(store)

    again.recover()

    reply, notice = chats_of(store)["Trade reviews"]
    assert reply.status == "interrupted"
    assert text_of(notice).endswith(
        "- Revenge entry (revenge_entry): XAUUSD, closed 2026-03-03 10:00 (broker time), "
        "measured 10 minutes, limit 15 minutes"
    )


def test_dc_ac32_a_review_waits_for_the_reply_running_in_its_chat(store: Store) -> None:
    gate = Gate()
    chats, model = service(store, answer("First."), answer("Busy.", gate), answer("Second."))
    poll(store, BARE)
    review(chats)
    alerts = chat_id(store, "Discipline alerts")

    async def run() -> None:
        sent = chats.send("ann", alerts, "Why?", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        poll(store, replace(BARE, opened=at(5, 8), closed=at(5, 9)))
        chats.review_due()
        assert len(model.requests) == 2  # none while the reply runs
        gate.opened.set()
        await settle(chats)

    asyncio.run(run())

    assert [text_of(m) for m in store.messages("ann", alerts)] == [
        "First.",
        "Why?",
        "Busy.",
        "Second.",
    ]


def test_dc_ac33_a_batch_stored_before_a_stop_is_sent_once_after_the_start(
    store: Store,
) -> None:
    poll(store, CLEAN)  # no service runs
    chats, _ = service(store)

    async def run() -> None:
        relay = asyncio.create_task(relay_notices(chats, 0.001))
        async with asyncio.timeout(0.1):
            while not store.chats("ann"):
                await asyncio.sleep(0.001)
        await asyncio.sleep(0.01)  # more ticks
        relay.cancel()

    asyncio.run(run())

    assert [len(found) for found in chats_of(store).values()] == [1]


def test_dc_ac34_a_failed_review_reply_cannot_be_retried(store: Store) -> None:
    chats, _ = service(store, [ModelFailed("unavailable", None)])
    poll(store, BARE)
    review(chats)
    alerts = chat_id(store, "Discipline alerts")
    reply = store.messages("ann", alerts)[0]

    with pytest.raises(ChatError) as refused:
        chats.retry("ann", alerts, reply.id, NOW)

    assert refused.value.code == "not_retryable"


def test_dc_ac34_a_later_review_holds_only_the_later_trades(store: Store) -> None:
    chats, model = service(store, answer("First."), answer("Second."))
    poll(store, BARE)
    review(chats)
    poll(store, BARE, replace(BARE, opened=at(5, 8), closed=at(5, 9)))  # Myfxbook gives both

    review(chats)
    review(chats)  # nothing left to send

    later = bundle_of(model.requests[1].messages[-1])
    assert [t["opened"] for t in later["trades"]] == ["2026-03-05T08:00:00"]
    assert [f["on"]["opened"] for f in later["flags"]] == ["2026-03-05T08:00:00"]
    assert len(model.requests) == 2


def test_dc_ac35_a_review_runs_on_the_default_model_under_purpose_review(store: Store) -> None:
    store.set_model_choice("ann", ModelChoice("claude-opus-5-6", "max"), NOW)
    chats, model = service(store, answer("Reviewed."))
    poll(store, BARE)

    review(chats)

    [request] = model.requests
    assert (request.model, request.effort, request.purpose) == (DEFAULT, "medium", "review")
    [entry] = store.usage(NOW - timedelta(1), NOW + timedelta(1))
    assert (entry.trader_id, entry.purpose) == ("ann", "review")


def test_dc_ac36_a_used_up_budget_stops_neither_a_review_nor_a_notice(store: Store) -> None:
    store.set_budget("ann", Decimal("0"), NOW)
    chats, _ = service(store, answer("Reviewed."))
    poll(store, CLEAN)
    review(chats)
    poll(store, BARE)

    review(chats)

    assert {t: [m.role for m in found] for t, found in chats_of(store).items()} == {
        "Trade reviews": ["notice"],
        "Discipline alerts": ["assistant"],
    }


def test_dc_ac41_each_traders_review_holds_only_their_own_account(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    add_trader(store, "bob", "22")
    chats, model = service(store, answer("For ann."), answer("For bob."))
    poll(store, BARE)
    poll(store, BARE, account_id="22")
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    review(chats)

    for trader, account_id in (("ann", "11"), ("bob", "22")):
        [[reply]] = chats_of(store, trader).values()
        assert reply.parts[0]["type"] == "review"
        assert reply.parts[0]["bundle"]["account"]["name"] == f"Demo {account_id}"
        assert len(store.flags(trader, account_id)) == 1
    assert (
        "review trader=bob account=22 batch=2 trades=1 flags=no_stop_loss:1 outcome=model review"
        in caplog.text
    )
    assert "For bob." not in caplog.text


def test_dc_ac43_reviews_flags_and_review_chats_survive_a_restart(store: Store, path: Path) -> None:
    chats, _ = service(store, answer("Reviewed."))
    poll(store, BARE)
    review(chats)
    before = chats_of(store)

    again = Store.open(path)

    assert chats_of(again) == before
    assert [f.rule for f in again.flags("ann", "11")] == ["no_stop_loss"]
    assert again.review_chat("ann", "alerts") == chat_id(store, "Discipline alerts")
    assert [b.state for b in again.review_batches("sent")] == ["sent"]
