"""The messages the service adds for the guard's warnings (`A2-challenge-guard` AC-16, AC-18,
AC-20–AC-24, AC-29), on the scripted fake model and the real store."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes import Gate, ScriptedModel

from assistant.adapters.store import Store
from assistant.app.chat import ChatService
from assistant.app.ports import ModelFailed, TextDelta, TurnEnd, Usage
from assistant.domain.accounts import (
    AccountRead,
    AccountState,
    ClosedTrade,
    Position,
    SourceAccount,
)
from assistant.domain.challenge import merge
from assistant.domain.chats import Message
from assistant.domain.traders import ModelChoice, Profile
from assistant.domain.usage import parse_models

PROJECT = Path(__file__).resolve().parent.parent
MODELS = parse_models(json.loads((PROJECT / "config" / "prices.json").read_text()))
NOW = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
UPDATED = datetime(2026, 3, 10, 9, 0, tzinfo=UTC)
DEFAULT = "claude-sonnet-5-6"
USAGE = Usage(1000, 200, 0, 0, None, True)
# Floor 9000, so an equity of 9400 is 60 % used (level 50) with 400 left
RULES = {"starting_balance": 10000, "max_drawdown_pct": 10}
_ids = itertools.count(1)
_polls = itertools.count(1)


def new_id() -> str:
    return f"id{next(_ids)}"


def trade(opened: datetime, closed: datetime, profit: str, stop: str) -> ClosedTrade:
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


LOSS = trade(at(3, 8), at(3, 9), "-50", "2645")
# opens 10 minutes after LOSS closed: `revenge_entry`, minor
REVENGE = trade(at(3, 9, 10), at(3, 10), "50", "2645")
BARE = trade(at(4, 8), at(4, 9), "50", "0")  # `no_stop_loss`, severe


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "assistant.sqlite3"


@pytest.fixture
def store(path: Path) -> Store:
    store = Store.open(path)
    add_trader(store, "ann", "11")
    return store


def add_trader(store: Store, trader: str, account_id: str) -> None:
    """A trader with an account, rules and a zone."""
    store.add_trader(trader, "hash", NOW)
    account = SourceAccount(account_id, "5001", "MetaQuotes", f"Demo {account_id}")
    # A state before the polls shows BARE open without a stop loss (A2-closed-trade-values AC-3)
    state = AccountState(UPDATED - timedelta(hours=1), Decimal("10000"), None, (open_of(BARE),))
    store.link_account(trader, AccountRead(account, "USD", state, []), "Europe/Kyiv", NOW)
    assert store.set_challenge_rules(trader, account_id, merge(None, RULES), NOW)


def poll(store: Store, equity: str, *trades: ClosedTrade, account_id: str = "11") -> None:
    updated = UPDATED + timedelta(minutes=next(_polls))
    state = AccountState(updated, Decimal("10000"), Decimal(equity), ())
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


def run_due(chats: ChatService) -> None:
    async def run() -> None:
        chats.review_due()
        await settle(chats)

    asyncio.run(run())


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


def warning_of(turn: dict[str, Any]) -> dict[str, Any]:
    assert turn["role"] == "user"
    [text] = [t for t in texts(turn) if t.startswith("<warning>")]
    return json.loads(text.removeprefix("<warning>").removesuffix("</warning>"))


def test_cg_ac16_one_turn_in_discipline_alerts_holds_the_states_bundle(store: Store) -> None:
    chats, model = service(store, answer("Careful."), answer("Because."))
    poll(store, "9400")

    run_due(chats)

    [(title, [reply])] = chats_of(store).items()
    assert title == "Discipline alerts"
    assert (reply.role, reply.status, text_of(reply)) == ("assistant", "complete", "Careful.")
    part = reply.parts[0]
    assert (part["type"], part["kind"]) == ("review", "warning")
    [request] = model.requests
    bundle = warning_of(request.messages[-1])
    assert bundle == part["bundle"]
    assert [(w["limit"], w["level"]) for w in bundle["warnings"]] == [("max", 50)]

    async def ask() -> None:
        sent = chats.send("ann", chat_id(store, "Discipline alerts"), "Why?", NOW)
        chats.start(sent.reply.id)
        await settle(chats)

    asyncio.run(ask())

    assert warning_of(model.requests[1].messages[0]) == bundle  # the same in later requests


def both_limits(store: Store) -> None:
    """Adds a daily limit of 5 % (500), so an equity of 9400 on a day that starts at 10000 is
    (10000 - 9400) / 500 = 120 % used (level 100, floor 9500, -100 left) and the max limit
    60 % (level 50, floor 9000, 400 left), both on the same poll (edge case 6.3)."""
    rules = merge(None, RULES | {"daily_drawdown_pct": 5})
    assert store.set_challenge_rules("ann", "11", rules, NOW)


def test_cg_ac16_two_warnings_on_one_state_give_one_batch_and_one_turn(store: Store) -> None:
    both_limits(store)
    chats, model = service(store, answer("Careful."))
    poll(store, "9400")

    run_due(chats)

    [batch] = store.review_batches("sent")
    assert batch.kind == "warning"
    [request] = model.requests
    bundle = warning_of(request.messages[-1])
    assert [(w["limit"], w["level"]) for w in bundle["warnings"]] == [("daily", 100), ("max", 50)]
    [(title, [reply])] = chats_of(store).items()
    assert (title, text_of(reply)) == ("Discipline alerts", "Careful.")


def test_cg_ac18_a_failed_turn_with_two_warnings_lists_both(store: Store) -> None:
    both_limits(store)
    chats, model = service(store, [ModelFailed("unavailable", None)])
    poll(store, "9400")
    state = store.latest_account_state("ann", "11")
    assert state is not None
    shown = state.updated.strftime("%Y-%m-%d %H:%M") + " (UTC+00:00)"  # the default zone, UTC

    run_due(chats)

    assert len(model.requests) == 1
    [(_, [reply, notice])] = chats_of(store).items()
    assert (reply.status, notice.role) == ("failed", "notice")
    assert text_of(notice) == (
        "The warning for account Demo 11 could not be written. Drawdown warnings:\n"
        "- Daily limit: level 100 %, 120.00 % used, floor 9500.00 USD, money left -100.00 USD, "
        f"Myfxbook's update time: {shown}\n"
        "- Max limit: level 50 %, 60.00 % used, floor 9000.00 USD, money left 400.00 USD, "
        f"Myfxbook's update time: {shown}"
    )


def test_cg_ac28_a_warning_turn_offers_the_challenge_tools(store: Store) -> None:
    chats, model = service(store, answer("Careful."))
    poll(store, "9400")

    run_due(chats)

    [request] = model.requests
    assert request.purpose == "warning"
    offered = {tool["name"] for tool in request.tools}
    assert {"get_challenge", "set_challenge_rules"} <= offered


@pytest.mark.parametrize(
    ("script", "language", "said"),
    [
        (
            [ModelFailed("unavailable", None)],
            "en",
            "The warning for account Demo 11 could not be written. Drawdown warnings:\n"
            "- Max limit: level 50 %, 60.00 % used, floor 9000.00 USD, money left 400.00 USD, "
            "Myfxbook's update time: {time} (UTC+02:00)",
        ),
        (
            [USAGE, TurnEnd("refusal", "req_r", [])],
            "ru",
            "Не удалось написать предупреждение по счёту Demo 11. Предупреждения о просадке:\n"
            "- Общий лимит: уровень 50 %, использовано 60.00 %, порог 9000.00 USD, остаток "
            "400.00 USD, время обновления Myfxbook: {time} (UTC+02:00)",
        ),
        (
            [USAGE, TurnEnd("end_turn", "req_e", [])],
            "en",
            "The warning for account Demo 11 could not be written. Drawdown warnings:\n"
            "- Max limit: level 50 %, 60.00 % used, floor 9000.00 USD, money left 400.00 USD, "
            "Myfxbook's update time: {time} (UTC+02:00)",
        ),
    ],
    ids=["provider error", "refusal", "no text"],
)
def test_cg_ac18_a_failed_warning_turn_gets_a_notice(
    store: Store, script: list, language: str, said: str
) -> None:
    store.set_profile("ann", Profile(language, "soft", "short", "Europe/Athens", None), NOW)
    chats, _ = service(store, script)
    poll(store, "9400")
    state = store.latest_account_state("ann", "11")
    assert state is not None
    # Athens is UTC+2 on that day
    local = (state.updated + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")

    run_due(chats)

    [messages] = chats_of(store).values()
    notice = messages[-1]
    assert notice.role == "notice"
    assert text_of(notice) == said.format(time=local)


def test_cg_ac18_a_figure_taken_from_the_balance_is_marked(store: Store) -> None:
    chats, _ = service(store, [ModelFailed("unavailable", None)])
    updated = UPDATED + timedelta(minutes=next(_polls))
    account = SourceAccount("11", "5001", "MetaQuotes", "Demo 11")
    state = AccountState(updated, Decimal("9400"), None, ())
    store.save_account_read("11", AccountRead(account, "USD", state, []), NOW)

    run_due(chats)

    [messages] = chats_of(store).values()
    assert text_of(messages[-1]).endswith("(UTC+00:00), measured on the balance")


def test_cg_ac20_the_review_of_a_poll_comes_before_its_warning(store: Store) -> None:
    chats, model = service(store, answer("No stop loss."), answer("Close to the floor."))
    poll(store, "9400", BARE)

    async def run() -> None:
        chats.review_due()
        await settle(chats)  # the reply's end sends what waited for it

    asyncio.run(run())

    assert [text_of(m) for m in chats_of(store)["Discipline alerts"]] == [
        "No stop loss.",
        "Close to the floor.",
    ]


def test_cg_ac20_a_warning_waits_for_an_unsent_review_in_another_chat(store: Store) -> None:
    gate = Gate()
    chats, model = service(
        store, answer("First."), answer("Busy.", gate), answer("Second."), answer("Warned.")
    )
    poll(store, "10000", LOSS, REVENGE)
    run_due(chats)
    reviews = chat_id(store, "Trade reviews")

    async def run() -> None:
        sent = chats.send("ann", reviews, "Why?", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        later = [
            trade(at(5, 8), at(5, 9), "-50", "2645"),
            trade(at(5, 9, 10), at(5, 10), "50", "2645"),
        ]
        poll(store, "9400", *later)
        chats.review_due()
        assert list(chats_of(store)) == ["Trade reviews"]  # the warning waits too
        gate.opened.set()
        await settle(chats)

    asyncio.run(run())

    assert [text_of(m) for m in chats_of(store)["Trade reviews"]][-1] == "Second."
    assert [text_of(m) for m in chats_of(store)["Discipline alerts"]] == ["Warned."]
    assert ["<warning>" in str(r.messages[-1]) for r in model.requests[-2:]] == [False, True]


def test_cg_ac21_a_warning_waits_for_the_reply_running_in_discipline_alerts(
    store: Store,
) -> None:
    gate = Gate()
    chats, model = service(store, answer("First."), answer("Busy.", gate), answer("Second."))
    poll(store, "9400")
    run_due(chats)
    alerts = chat_id(store, "Discipline alerts")

    async def run() -> None:
        sent = chats.send("ann", alerts, "Why?", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        poll(store, "9200")  # 80 %: level 75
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


def test_cg_ac22_a_warning_stored_before_a_stop_is_sent_once_after_the_start(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    chats, _ = service(store)
    monkeypatch.setattr(chats, "start", lambda *_: None)  # killed before the reply was written
    poll(store, "9400")
    chats.review_due()
    again, model = service(store)

    again.recover()
    run_due(again)
    run_due(again)

    [(_, [reply, notice])] = chats_of(store).items()
    assert (reply.status, notice.role) == ("interrupted", "notice")
    assert text_of(notice).startswith("The warning for account Demo 11 could not be written.")
    assert model.requests == []


def test_cg_ac23_a_warning_runs_on_the_default_model_with_a_used_up_budget(store: Store) -> None:
    store.set_model_choice("ann", ModelChoice("claude-opus-5-6", "max"), NOW)
    store.set_budget("ann", Decimal("0"), NOW)
    chats, model = service(store, answer("Careful."))
    poll(store, "9400")

    run_due(chats)

    [request] = model.requests
    assert (request.model, request.effort, request.purpose) == (DEFAULT, "medium", "warning")
    [entry] = store.usage(NOW - timedelta(1), NOW + timedelta(1))
    assert (entry.trader_id, entry.purpose) == ("ann", "warning")


def test_cg_ac24_the_reply_and_the_notice_reach_the_open_chat_app(store: Store) -> None:
    chats, _ = service(store, answer("Careful."), [ModelFailed("unavailable", None)])

    async def run() -> list[Any]:
        events = chats.trader_events("ann")
        found: list[Any] = []
        for equity in ("9400", "9200"):
            poll(store, equity)
            chats.review_due()
            await settle(chats)
        with events:
            try:
                while True:
                    found.append(await asyncio.wait_for(anext(events), 0.01))
            except TimeoutError:
                return found

    found = asyncio.run(run())

    messages = {e["message"].id: e["message"] for e in found if e["type"] == "message"}
    assert [m.role for m in messages.values()] == ["assistant", "assistant", "notice"]


def test_cg_ac29_each_traders_warning_holds_only_their_own(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    add_trader(store, "bob", "22")
    chats, _ = service(store, answer("For ann."), answer("For bob."))
    poll(store, "9400")
    poll(store, "9200", account_id="22")
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    run_due(chats)

    for trader, account_id, level in (("ann", "11", 50), ("bob", "22", 75)):
        [[reply]] = chats_of(store, trader).values()
        bundle = reply.parts[0]["bundle"]
        assert bundle["account"]["name"] == f"Demo {account_id}"
        assert [w["level"] for w in bundle["warnings"]] == [level]
    assert "warning trader=bob account=22 batch=2 warnings=max:75 outcome=model message" in (
        caplog.text
    )
    assert "For bob." not in caplog.text
