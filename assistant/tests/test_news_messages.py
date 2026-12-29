"""The news warnings the service sends (`A3-reminders` AC-14, AC-15, AC-18 to AC-24, AC-26 to
AC-28), on the scripted fake model and the real store."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from fakes import FakeBacktester, Gate, ScriptedModel

from assistant.adapters.calendar import ForexFactory
from assistant.adapters.store import Store
from assistant.app.chat import ChatService
from assistant.app.news import run_news
from assistant.app.ports import ModelFailed, TextDelta, TurnEnd, Usage
from assistant.domain.accounts import AccountRead, AccountState, Position, SourceAccount
from assistant.domain.calendar import CalendarEvent, SourceWeek
from assistant.domain.challenge import merge
from assistant.domain.chats import Message
from assistant.domain.traders import EVAL_TRADER, TEST_TRADERS, ModelChoice, Profile
from assistant.domain.usage import parse_models
from assistant.entrypoints.api import create_app, send_briefs

PROJECT = Path(__file__).resolve().parent.parent
MODELS = parse_models(json.loads((PROJECT / "config" / "prices.json").read_text()))
ADDED = datetime(2026, 3, 9, 12, 0, tzinfo=UTC)
CPI = datetime(2026, 3, 10, 14, 30, tzinfo=UTC)  # a Tuesday
DUE = CPI - timedelta(minutes=30)  # the default lead
NOON = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
DEFAULT = "claude-sonnet-5-6"
USAGE = Usage(1000, 200, 0, 0, None, True)
RULES = {
    "starting_balance": 10000,
    "daily_drawdown_pct": 5,
    "news_restriction": {"minutes_before": 2, "minutes_after": 2},
}
_ids = itertools.count(1)


def new_id() -> str:
    return f"id{next(_ids)}"


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "assistant.sqlite3"


def profile(store: Store, trader: str, language: str = "en", **settings: Any) -> None:
    """UTC, and no brief unless one is given."""
    settings.setdefault("brief_time", "off")
    brief_time = settings.pop("brief_time")
    stored = Profile(language, "soft", "short", "UTC", None, brief_time, **settings)
    store.set_profile(trader, stored, ADDED)


@pytest.fixture
def store(path: Path) -> Store:
    store = Store.open(path)
    store.add_trader("ann", "hash", ADDED)
    profile(store, "ann")
    return store


def event(at: datetime = CPI, currency: str = "USD", title: str = "CPI m/m") -> CalendarEvent:
    return CalendarEvent(at.date(), at, None, currency, "high", title, None, None)


def calendar(store: Store, *events: CalendarEvent) -> None:
    start = datetime(2026, 3, 8, tzinfo=UTC)
    store.replace_calendar([SourceWeek(start, start + timedelta(days=7), list(events))], ADDED)


def account(store: Store, trader: str, account_id: str, symbol: str) -> None:
    """With one open position and a news restriction of 2 min before and after."""
    source = SourceAccount(account_id, "5001", "MetaQuotes", f"Demo {account_id}")
    position = Position(symbol, "buy", Decimal("0.10"), datetime(2026, 3, 10, 9, 0), profit=None)
    state = AccountState(ADDED, Decimal("10000"), Decimal("10000"), (position,))
    store.link_account(trader, AccountRead(source, "USD", state, []), "Europe/Kyiv", ADDED)
    assert store.set_challenge_rules(trader, account_id, merge(None, RULES), ADDED)


def answer(text: str, gate: Gate | None = None) -> list:
    end = TurnEnd("end_turn", "req_a", [{"type": "text", "text": text}])
    return [*([gate] if gate else []), TextDelta(text), USAGE, end]


class Clock:
    def __init__(self, now: datetime = DUE) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def service(
    store: Store, *scripts: list, clock: Clock | None = None
) -> tuple[ChatService, ScriptedModel]:
    model = ScriptedModel(*scripts)
    chats = ChatService(
        store, model, "Instructions", MODELS, clock or Clock(), new_id, budget_default=Decimal(200)
    )
    return chats, model


async def settle(chats: ChatService) -> None:
    async with asyncio.timeout(20):
        while chats._tasks:
            await asyncio.gather(*list(chats._tasks.values()), return_exceptions=True)


async def a_round(chats: ChatService, now: datetime) -> int:
    """One round of the news part of the brief task."""
    added = run_news(chats.store, now)
    chats.review_due()
    return added


def news(chats: ChatService, now: datetime = DUE) -> int:
    chats.clock.now = now  # type: ignore[attr-defined]

    async def run() -> int:
        added = await a_round(chats, now)
        await settle(chats)
        return added

    return asyncio.run(run())


def chats_of(store: Store, trader: str = "ann") -> dict[str, list[Message]]:
    """By title."""
    return {c.title: store.messages(trader, c.id) for c in store.chats(trader)}


def warnings_of(store: Store, trader: str = "ann") -> list[Message]:
    return chats_of(store, trader).get("Morning brief", [])


def text_of(message: Message) -> str:
    return "".join(p["text"] for p in message.parts if p["type"] == "text")


def bundle_of(turn: dict[str, Any]) -> dict[str, Any]:
    assert turn["role"] == "user"
    [text] = [b["text"] for b in turn["content"] if b.get("type") == "text"]
    assert text.startswith("<news>")
    return json.loads(text.removeprefix("<news>").removesuffix("</news>"))


def logged(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("news ")]


def skipped(events: str, positions: str = "no") -> str:
    """The log line of a skip."""
    return f"news trader=ann events={events} positions={positions} outcome=skipped"


def titles_of(store: Store) -> list[list[str]]:
    """The event titles of each warning in the chat."""
    parts = [p for m in warnings_of(store) for p in m.parts if p["type"] == "review"]
    return [[e["title"] for e in p["bundle"]["events"]] for p in parts]


def test_rm_ac14_a_due_warning_starts_one_turn_in_the_morning_brief_chat(store: Store) -> None:
    calendar(store, event())
    chats, model = service(store, answer("CPI soon."))

    assert news(chats, DUE - timedelta(minutes=1)) == 0
    assert news(chats) == 1

    [(title, [message])] = chats_of(store).items()
    assert (title, message.role, text_of(message)) == ("Morning brief", "assistant", "CPI soon.")
    part = message.parts[0]
    assert (part["type"], part["kind"]) == ("review", "news")
    assert bundle_of(model.requests[0].messages[-1]) == part["bundle"]
    assert part["bundle"]["send_time"] == "2026-03-10T14:00:00Z"


def test_rm_ac14_a_lead_of_off_sends_nothing(store: Store) -> None:
    profile(store, "ann", news_lead="off")
    calendar(store, event())
    chats, model = service(store)

    assert news(chats) == 0

    assert (chats_of(store), model.requests, store.news_covered("ann")) == ({}, [], set())


def test_rm_ac15_an_event_is_warned_once_and_a_moved_one_again(store: Store) -> None:
    calendar(store, event())
    chats, _ = service(store, answer("First."), answer("Moved."))
    news(chats)
    assert news(chats, DUE + timedelta(minutes=1)) == 0
    assert store.add_news("ann", [event()], DUE, {}) is None

    later = CPI + timedelta(hours=3)
    calendar(store, event(later))

    assert news(chats, later - timedelta(minutes=30)) == 1
    assert [text_of(m) for m in warnings_of(store)] == ["First.", "Moved."]
    assert store.news_covered("ann") == {("USD", "CPI m/m", CPI), ("USD", "CPI m/m", later)}


def test_rm_ac15_changed_settings_apply_to_the_next_round_and_covered_events_stay(
    store: Store,
) -> None:
    """Spec 6.10."""
    ecb = CPI + timedelta(minutes=90)
    calendar(store, event(), event(title="ISM", currency="CAD"), event(ecb, "EUR", "ECB"))
    chats, _ = service(store, answer("CAD."), answer("EUR."))

    # Both changed after the due time of CPI, before a round
    profile(store, "ann", news_currencies=("CAD",), news_lead=25)
    assert news(chats, DUE + timedelta(minutes=1)) == 0
    assert news(chats, DUE + timedelta(minutes=5)) == 1
    assert titles_of(store) == [["ISM"]]

    profile(store, "ann", news_currencies=("CAD", "EUR"), news_lead=120)
    assert news(chats, DUE + timedelta(minutes=6)) == 1
    assert titles_of(store) == [["ISM"], ["ECB"]]


def test_rm_ac18_a_start_after_the_due_time_still_warns(store: Store) -> None:
    calendar(store, event())
    chats, _ = service(store, answer("Late."))

    assert news(chats, CPI - timedelta(minutes=1)) == 1

    assert [text_of(m) for m in warnings_of(store)] == ["Late."]


def test_rm_ac18_only_the_started_event_of_a_group_is_skipped_and_logged(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    calendar(store, event(), event(CPI + timedelta(minutes=20), title="FOMC"))
    chats, _ = service(store, answer("FOMC soon."))
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    assert news(chats, CPI) == 1  # at once: FOMC's due time has passed
    assert news(chats, CPI + timedelta(minutes=1)) == 0

    assert logged(caplog) == [skipped("USD CPI m/m 2026-03-10T14:30:00Z")] + [
        "news trader=ann events=USD FOMC 2026-03-10T14:50:00Z positions=no outcome=model message"
    ]
    assert titles_of(store) == [["FOMC"]]
    assert len(store.news_covered("ann")) == 2


def test_rm_ac18_an_event_that_qualifies_after_its_start_leaves_the_later_one(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    """Spec 6.17."""
    calendar(store, event(NOON, "JPY", "BOJ"), event(NOON + timedelta(minutes=50)))
    chats, _ = service(store, answer("CPI soon."))
    assert news(chats, NOON) == 0
    account(store, "ann", "11", "USDJPY")
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    assert news(chats, NOON + timedelta(minutes=5)) == 0
    assert logged(caplog) == [skipped("JPY BOJ 2026-03-10T12:00:00Z", "yes")]
    assert news(chats, NOON + timedelta(minutes=19)) == 0
    assert news(chats, NOON + timedelta(minutes=20)) == 1

    assert titles_of(store) == [["CPI m/m"]]


def test_rm_ac18_a_missed_event_is_logged_only_within_24_hours(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    """Spec 6.19, for events no warning was made for."""
    back = CPI + timedelta(days=3)
    recent = back - timedelta(hours=24)
    calendar(store, event(), event(recent - timedelta(minutes=1)), event(recent, title="PPI"))
    chats, model = service(store)
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    assert news(chats, back) == 0

    assert logged(caplog) == [skipped("USD PPI 2026-03-12T14:30:00Z")]
    assert (chats_of(store), model.requests) == ({}, [])


def test_rm_ac18_an_event_from_before_the_trader_is_neither_warned_nor_skipped(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    calendar(store, event(ADDED - timedelta(minutes=1)))
    chats, _ = service(store)
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    assert news(chats, ADDED + timedelta(minutes=1)) == 0

    assert (logged(caplog), store.news_covered("ann")) == ([], set())


def test_rm_ac19_a_warning_waits_for_the_reply_running_in_its_chat(store: Store) -> None:
    second = CPI + timedelta(hours=2)
    calendar(store, event(), event(second, title="FOMC"))
    gate = Gate()
    chats, model = service(store, answer("First."), answer("Busy.", gate), answer("Second."))
    news(chats)
    [chat] = store.chats("ann")

    async def run() -> None:
        sent = chats.send("ann", chat.id, "Why?", DUE)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        chats.clock.now = second - timedelta(minutes=30)  # type: ignore[attr-defined]
        assert await a_round(chats, second - timedelta(minutes=30)) == 1
        assert len(model.requests) == 2  # none while the reply runs
        gate.opened.set()
        await settle(chats)

    asyncio.run(run())

    assert [text_of(m) for m in warnings_of(store)] == ["First.", "Why?", "Busy.", "Second."]


def test_rm_ac19_a_reply_that_ends_after_the_event_leaves_no_warning(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    second = CPI + timedelta(hours=2)
    calendar(store, event(), event(second, title="FOMC"))
    gate = Gate()
    chats, model = service(store, answer("First."), answer("Busy.", gate))
    news(chats)
    [chat] = store.chats("ann")
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    async def run() -> None:
        sent = chats.send("ann", chat.id, "Why?", DUE)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        chats.clock.now = second - timedelta(minutes=30)  # type: ignore[attr-defined]
        await a_round(chats, second - timedelta(minutes=30))
        chats.clock.now = second  # type: ignore[attr-defined]
        gate.opened.set()
        await settle(chats)

    asyncio.run(run())

    assert [text_of(m) for m in warnings_of(store)] == ["First.", "Why?", "Busy."]
    assert len(model.requests) == 2
    assert logged(caplog) == [
        "news trader=ann events=USD FOMC 2026-03-10T16:30:00Z positions=no outcome=skipped"
    ]


@pytest.mark.parametrize(
    ("ends", "warned"),
    [(5, 20), (30, 30)],  # minutes after 12:00: the reply's end, and the second warning
)
def test_rm_ac19_a_held_back_warning_leaves_its_later_events_to_a_new_one(
    store: Store, caplog: pytest.LogCaptureFixture, ends: int, warned: int
) -> None:
    """Spec 6.18."""
    early = NOON - timedelta(hours=3)
    calendar(
        store,
        event(early, title="Early"),
        event(NOON),
        event(NOON + timedelta(minutes=50), title="FOMC"),
    )
    gate = Gate()
    chats, _ = service(store, answer("First."), answer("Busy.", gate), answer("FOMC soon."))
    news(chats, early - timedelta(minutes=30))
    [chat] = store.chats("ann")
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    async def run() -> None:
        sent = chats.send("ann", chat.id, "Why?", NOON - timedelta(minutes=40))
        chats.start(sent.reply.id)
        await gate.reached.wait()
        chats.clock.now = NOON - timedelta(minutes=30)  # type: ignore[attr-defined]
        assert await a_round(chats, chats.clock()) == 1
        chats.clock.now = NOON + timedelta(minutes=ends)  # type: ignore[attr-defined]
        gate.opened.set()
        await settle(chats)

    asyncio.run(run())

    assert titles_of(store) == [["Early"]]
    assert logged(caplog) == [skipped("USD CPI m/m 2026-03-10T12:00:00Z")]
    if warned > ends:
        assert news(chats, NOON + timedelta(minutes=warned - 1)) == 0
    assert news(chats, NOON + timedelta(minutes=warned)) == 1
    assert news(chats, NOON + timedelta(minutes=warned + 1)) == 0
    assert titles_of(store) == [["Early"], ["FOMC"]]


def test_rm_ac20_a_failed_turn_leaves_a_notice_with_the_facts(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    account(store, "ann", "11", "EURUSD")
    calendar(store, event())
    chats, _ = service(store, [ModelFailed("unavailable", None)])
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    news(chats)

    reply, notice = warnings_of(store)
    assert (reply.status, notice.role) == ("failed", "notice")
    assert text_of(notice).startswith(
        "The news warning could not be written. Here are its facts.\nHigh-impact events:\n"
        "- 2026-03-10 14:30 (UTC+00:00): USD, CPI m/m\n"
    )
    assert "- EURUSD: buy 0.10 lots" in text_of(notice)
    assert logged(caplog) == [
        f"news trader=ann events=USD CPI m/m 2026-03-10T14:30:00Z positions=yes outcome={outcome}"
        for outcome in ("model message", "fallback notice")
    ]


@pytest.mark.parametrize(("late", "replies"), [(False, 1), (True, 0)])
def test_rm_ac21_a_warning_not_sent_at_a_stop_is_sent_once_unless_late(
    store: Store, late: bool, replies: int
) -> None:
    calendar(store, event())
    assert run_news(store, DUE) == 1  # stopped before the send
    after = Clock(CPI if late else CPI - timedelta(minutes=1))
    again, model = service(store, answer("Soon."), clock=after)

    again.recover()
    news(again, after.now)
    news(again, after.now)

    assert len(warnings_of(store)) == len(model.requests) == replies


@pytest.mark.parametrize(("late", "notices"), [(False, 1), (True, 0)])
def test_rm_ac21_a_reply_cut_by_a_stop_leaves_one_notice_unless_late(
    store: Store, monkeypatch: pytest.MonkeyPatch, late: bool, notices: int
) -> None:
    calendar(store, event())
    chats, _ = service(store)
    monkeypatch.setattr(chats, "start", lambda *_: None)  # killed before the reply was written
    news(chats)
    again, _ = service(store, clock=Clock(CPI if late else CPI - timedelta(minutes=1)))

    again.recover()
    again.recover()

    assert [m.role for m in warnings_of(store)] == ["assistant", *["notice"] * notices]


@pytest.mark.parametrize("cut", [False, True])
def test_rm_ac21_a_stop_past_the_first_event_leaves_the_later_one_its_warning(
    store: Store, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, cut: bool
) -> None:
    calendar(store, event(), event(CPI + timedelta(minutes=50), title="FOMC"))
    if cut:  # killed while the reply was written
        chats, _ = service(store)
        monkeypatch.setattr(chats, "start", lambda *_: None)
        news(chats)
    else:  # killed before the send
        assert run_news(store, DUE) == 1
    again, model = service(store, answer("FOMC soon."), clock=Clock(CPI))
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    again.recover()
    again.recover()

    assert logged(caplog) == [skipped("USD CPI m/m 2026-03-10T14:30:00Z")]
    assert store.news_covered("ann") == {("USD", "CPI m/m", CPI)}
    assert news(again, CPI + timedelta(minutes=19)) == 0
    assert news(again, CPI + timedelta(minutes=20)) == 1
    assert news(again, CPI + timedelta(minutes=21)) == 0
    assert len(model.requests) == 1
    assert [text_of(m) for m in warnings_of(store)] == [*[""] * cut, "FOMC soon."]
    assert titles_of(store)[-1] == ["FOMC"]


@pytest.mark.parametrize("cut", [False, True])
def test_rm_ac21_a_warning_dropped_after_24_hours_is_not_logged(
    store: Store, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, cut: bool
) -> None:
    """Spec 6.19: only the event of the last 24 h is, though one warning held both."""
    calendar(store, event(), event(CPI + timedelta(minutes=50), title="FOMC"))
    if cut:
        chats, _ = service(store)
        monkeypatch.setattr(chats, "start", lambda *_: None)
        news(chats)
    else:
        assert run_news(store, DUE) == 1
    back = CPI + timedelta(hours=24, minutes=1)
    again, model = service(store, clock=Clock(back))
    caplog.set_level(logging.INFO, "assistant")
    caplog.clear()

    again.recover()
    assert news(again, back) == 0

    assert logged(caplog) == [skipped("USD FOMC 2026-03-10T15:20:00Z")]
    assert (len(store.news_covered("ann")), model.requests) == (2, [])


def test_rm_ac22_a_brief_due_at_the_same_moment_comes_first(path: Path) -> None:
    eight = datetime(2026, 3, 10, 8, 0, tzinfo=UTC)
    store = Store.open(path)
    store.add_trader("ann", "hash", ADDED)
    profile(store, "ann", brief_time="08:00")
    calendar(store, event(eight + timedelta(minutes=30)))
    model = ScriptedModel(answer("Brief."), answer("Warning."))
    offline = httpx.MockTransport(lambda _: httpx.Response(503))
    app = create_app(
        db_path=path,
        web_dist=path.parent / "dist",
        model=model,
        backtester=FakeBacktester(),
        make_calendar=lambda _: ForexFactory(transport=offline),
        now=lambda: eight,
        chat_base_url="http://testserver",
    )

    async def run() -> None:
        async with app.router.lifespan_context(app), asyncio.timeout(1):
            while len(model.requests) < 2 or app.state.chats._tasks:
                await asyncio.sleep(0.001)

    asyncio.run(run())

    assert [text_of(m) for m in warnings_of(store)] == ["Brief.", "Warning."]
    assert [m.parts[0]["kind"] for m in warnings_of(store)] == ["brief", "news"]
    assert store.briefs_done("ann") == {date(2026, 3, 10)}


def test_rm_ac22_a_moment_that_comes_during_a_round_keeps_the_order(store: Store) -> None:
    eight = datetime(2026, 3, 10, 8, 0, tzinfo=UTC)
    profile(store, "ann", brief_time="08:00")
    calendar(store, event(eight + timedelta(minutes=30)))
    chats, _ = service(store, answer("Brief."), answer("Warning."), clock=Clock(eight))
    reads = itertools.chain([eight - timedelta(seconds=1)], itertools.repeat(eight))

    async def run() -> None:
        rounds = asyncio.create_task(
            send_briefs(store, FakeBacktester(), chats, lambda: next(reads), 0.001)
        )
        async with asyncio.timeout(5):
            while len(warnings_of(store)) < 2 or chats._tasks:
                await asyncio.sleep(0.001)
        rounds.cancel()

    asyncio.run(run())

    assert [m.parts[0]["kind"] for m in warnings_of(store)] == ["brief", "news"]


def test_rm_ac23_a_warning_runs_on_the_default_model_under_purpose_news(store: Store) -> None:
    store.set_model_choice("ann", ModelChoice("claude-opus-5-6", "max"), ADDED)
    store.set_budget("ann", Decimal("0"), ADDED)
    calendar(store, event())
    chats, model = service(store, answer("CPI soon."))

    news(chats)

    [request] = model.requests
    assert (request.model, request.effort, request.purpose) == (DEFAULT, "medium", "news")
    [entry] = store.usage(DUE - timedelta(1), DUE + timedelta(1))
    assert (entry.trader_id, entry.purpose) == ("ann", "news")


def test_rm_ac24_the_warning_reaches_an_open_app_and_tops_the_list(store: Store) -> None:
    store.add_chat("ann", "older", "Older", DUE - timedelta(hours=1))
    calendar(store, event())
    chats, _ = service(store, answer("CPI soon."))

    async def run() -> list[dict[str, Any]]:
        with chats.trader_events("ann") as events:
            await a_round(chats, DUE)
            await settle(chats)
            found: list[dict[str, Any]] = []
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(0.01):
                    async for change in events:
                        found.append(change)
            return found

    events = asyncio.run(run())

    top = store.chats("ann")[0]
    assert (top.title, top.unread) == ("Morning brief", True)
    assert {"chat", "message"} <= {e["type"] for e in events}


def test_rm_ac26_no_test_trader_gets_a_warning(store: Store) -> None:
    for trader in sorted(TEST_TRADERS):
        store.add_trader(trader, "hash", ADDED)
    calendar(store, event())

    assert run_news(store, DUE) == 1

    assert [b.trader_id for b in store.review_batches("checked")] == ["ann"]
    assert store.news_covered(EVAL_TRADER) == set()


def test_rm_ac27_each_traders_warning_holds_only_their_own(store: Store) -> None:
    store.add_trader("bob", "hash", ADDED)
    profile(store, "bob", "ru", news_currencies=("EUR",))
    account(store, "ann", "11", "USDJPY")
    account(store, "bob", "22", "EURUSD")
    calendar(
        store,
        event(currency="JPY", title="BOJ"),  # ann's by her open position alone
        event(CPI + timedelta(minutes=90), "EUR", "ECB"),
    )
    chats, _ = service(store, answer("One."))

    assert news(chats) == 1

    [message] = warnings_of(store)
    bundle = message.parts[0]["bundle"]
    assert [a["account_id"] for a in bundle["accounts"]] == ["11"]
    assert [e["title"] for e in bundle["events"]] == ["BOJ"]
    assert chats_of(store, "bob") == {}
    assert store.news_covered("bob") == set()


def test_rm_ac28_a_covered_event_stays_covered_after_a_restart(store: Store, path: Path) -> None:
    calendar(store, event())
    chats, _ = service(store, answer("CPI soon."))
    news(chats)

    again, model = service(Store.open(path))

    assert news(again, DUE + timedelta(minutes=1)) == 0
    assert model.requests == []
