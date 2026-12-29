"""Which messages are pushed, to whom, and what is done with the push service's answer
(`A3-push` AC-11–AC-13, AC-17, AC-20–AC-22), on the scripted fake model, a fake sender and the
real store."""

from __future__ import annotations

import asyncio
import json
import logging
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import FakeBacktester, Gate, ScriptedModel
from test_review_messages import BARE, CLEAN, add_trader, poll
from test_wake_ups import JOB, MODELS, NOW, answer, end_job, finished, job, marking, new_id, send

from assistant.adapters.store import Store
from assistant.app.chat import ChatService, add_notice
from assistant.app.ports import ModelFailed, PushFailed, TurnEnd
from assistant.app.push import Notifier
from assistant.domain.push import PushSubscription
from assistant.entrypoints import api
from assistant.entrypoints.api import create_app

PHONE = "https://fcm.googleapis.com/fcm/send/secret-phone"
LAPTOP = "https://updates.push.services.mozilla.com/wpush/v2/secret-laptop"
BORIS = "https://web.push.apple.com/secret-boris"


def subscription(endpoint: str) -> PushSubscription:
    return PushSubscription(endpoint, "secret-p256dh", "secret-auth")


class FakeSender:
    """Records each push; `answers` by endpoint is the status, or the error raised."""

    def __init__(self, gate: Gate | None = None, **answers: int | Exception) -> None:
        self.sent: list[tuple[str, dict[str, str]]] = []
        self.answers: dict[str, int | Exception] = {}
        self.gate = gate

    async def send(self, sub: PushSubscription, payload: bytes) -> int:
        self.sent.append((sub.endpoint, json.loads(payload)))
        if self.gate is not None:
            self.gate.reached.set()
            await self.gate.opened.wait()
        found = self.answers.get(sub.endpoint, 201)
        if isinstance(found, Exception):
            raise found
        return found


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    add_trader(store, "ann", "11")
    store.put_push_subscription("ann", subscription(PHONE), NOW)
    return store


def service(
    store: Store, *scripts: list, sender: FakeSender | None = None, budget: str = "200"
) -> tuple[ChatService, FakeSender]:
    sender = sender or FakeSender()
    chats = ChatService(
        store,
        ScriptedModel(*scripts),
        "Instructions",
        MODELS,
        lambda: NOW,
        new_id,
        backtester=FakeBacktester(jobs={JOB: job()}),
        budget_default=Decimal(budget),
        notifier=Notifier(store, sender),
    )
    return chats, sender


async def settle(chats: ChatService) -> None:
    """Until no reply is being written and no push is being sent."""
    async with asyncio.timeout(20):
        while chats._tasks:
            await asyncio.gather(*list(chats._tasks.values()), return_exceptions=True)
        assert chats.notifier is not None
        await chats.notifier.drain()


def test_pu_ac11_a_notice_is_pushed_once_to_each_device_whoever_stored_it(store: Store) -> None:
    store.put_push_subscription("ann", subscription(LAPTOP), NOW)
    chats, sender = service(store)

    async def run() -> str:
        # as `asst notify` stores it, from a process of its own
        chat_id, _ = add_notice(store, "ann", "**EURUSD** alert", NOW, new_id)
        chats.relay_notices()
        chats.relay_notices()
        await settle(chats)
        return chat_id

    chat_id = asyncio.run(run())

    shown = {"title": "**EURUSD** alert", "body": "EURUSD alert", "chat_id": chat_id}
    assert sorted(sender.sent) == sorted([(PHONE, shown), (LAPTOP, shown)])


def test_pu_ac11_the_budget_notice_is_pushed_and_the_reply_to_the_trader_is_not(
    store: Store,
) -> None:
    chats, sender = service(store, answer("Here."), budget="0.0045")  # the call costs 0.004

    async def run() -> None:
        await send(chats, "hello")
        await settle(chats)

    asyncio.run(run())

    [(endpoint, shown)] = sender.sent
    assert (endpoint, shown["body"]) == (PHONE, "You have a new message.")


def test_pu_ac12_a_wake_up_reply_is_pushed_when_it_completes(store: Store) -> None:
    chats, sender = service(store, marking(JOB), answer("On it."), answer("Up."))

    async def run() -> str:
        sent = await send(chats, "wait for it")
        await settle(chats)
        assert sender.sent == []  # the reply to the trader's own message (spec 3.2)
        await end_job(chats)
        await settle(chats)
        return sent.chat.id

    chat_id = asyncio.run(run())

    assert sender.sent == [(PHONE, {"title": "wait for it", "body": "Up.", "chat_id": chat_id})]


def test_pu_ac12_a_review_reply_is_pushed_when_it_completes(store: Store) -> None:
    chats, sender = service(store, answer("No stop loss."))
    poll(store, BARE)

    async def run() -> None:
        chats.review_due()
        await settle(chats)

    asyncio.run(run())

    [(endpoint, shown)] = sender.sent
    assert (endpoint, shown["title"], shown["body"]) == (
        PHONE,
        "Discipline alerts",
        "No stop loss.",
    )


def test_pu_ac11_a_clean_review_notice_is_pushed(store: Store) -> None:
    chats, sender = service(store)
    poll(store, CLEAN)

    async def run() -> None:
        chats.review_due()
        await settle(chats)

    asyncio.run(run())

    [(_, shown)] = sender.sent
    assert shown["title"] == "Trade reviews"


FAILED = [ModelFailed("unavailable", None)]
REFUSED = [TurnEnd("refusal", "req_r", [])]


@pytest.mark.parametrize("ends", ["failed", "refused", "stopped"])
def test_pu_ac13_a_wake_up_that_ends_without_completing_is_not_pushed(
    store: Store, ends: str
) -> None:
    gate = Gate()
    script = {"failed": FAILED, "refused": REFUSED, "stopped": [gate]}[ends]
    chats, sender = service(store, marking(JOB), answer("On it."), script)

    async def run() -> None:
        sent = await send(chats, "wait for it")
        chats.job_ended(finished())
        if ends == "stopped":
            async with asyncio.timeout(20):
                await gate.reached.wait()
            [reply_id] = chats._tasks
            chats.stop("ann", sent.chat.id, reply_id)
        await settle(chats)

    asyncio.run(run())

    last = store.messages("ann", store.chats("ann")[0].id)[-1]
    assert last.status == ends
    assert sender.sent == []


def test_pu_ac13_a_failed_review_pushes_only_its_notice(store: Store) -> None:
    chats, sender = service(store, FAILED)
    poll(store, BARE)

    async def run() -> None:
        chats.review_due()
        await settle(chats)

    asyncio.run(run())

    [(_, shown)] = sender.sent
    [chat] = store.chats("ann")
    [_, notice] = store.messages("ann", chat.id)
    assert notice.role == "notice"
    assert shown["body"].startswith(notice.parts[0]["text"][:20])


def test_pu_ac17_a_push_goes_only_to_the_devices_of_the_chats_trader(store: Store) -> None:
    store.add_trader("boris", "hash", NOW)
    store.put_push_subscription("boris", subscription(BORIS), NOW)
    chats, sender = service(store)

    async def run() -> None:
        chats.notify("boris", "for boris")
        await settle(chats)

    asyncio.run(run())

    assert [endpoint for endpoint, _ in sender.sent] == [BORIS]


@pytest.mark.parametrize("status", [404, 410])
def test_pu_ac20_a_gone_subscription_is_deleted(store: Store, status: int) -> None:
    store.put_push_subscription("ann", subscription(LAPTOP), NOW)
    chats, sender = service(store)
    sender.answers[PHONE] = status

    async def run() -> None:
        chats.notify("ann", "one")
        await settle(chats)

    asyncio.run(run())

    assert [s.endpoint for s in store.push_subscriptions("ann")] == [LAPTOP]


@pytest.mark.parametrize(
    ("answered", "named"),
    [(500, "status=500"), (PushFailed("no answer within 10 s"), "no answer within 10 s")],
)
def test_pu_ac21_another_failure_logs_one_line_and_is_not_retried(
    store: Store, caplog: pytest.LogCaptureFixture, answered: int | Exception, named: str
) -> None:
    chats, sender = service(store)
    sender.answers[PHONE] = answered

    async def run() -> str:
        chat, _ = chats.notify("ann", "kept")
        await settle(chats)
        return chat.id

    caplog.clear()
    caplog.set_level(logging.INFO, logger="assistant.push")
    chat_id = asyncio.run(run())

    assert len(sender.sent) == 1
    [line] = [r.getMessage() for r in caplog.records if r.name == "assistant.push"]
    assert "trader=ann" in line and f"chat={chat_id}" in line and named in line
    assert [s.endpoint for s in store.push_subscriptions("ann")] == [PHONE]
    [message] = store.messages("ann", chat_id)
    assert message.parts == [{"type": "text", "text": "kept"}]


def test_pu_ac21_the_message_does_not_wait_and_shutdown_drops_a_pending_push(
    store: Store,
) -> None:
    gate = Gate()
    chats, sender = service(store, sender=FakeSender(gate))

    async def run() -> None:
        events = chats.trader_events("ann")
        chats.notify("ann", "now")  # returns with the push still unanswered (spec 7.1)
        async with asyncio.timeout(20):
            await gate.reached.wait()
            assert (await anext(events))["type"] == "chat"
            await chats.shutdown()
        assert chats.notifier is not None
        await chats.notifier.drain()

    asyncio.run(run())

    assert len(sender.sent) == 1


def test_pu_ac21_with_no_event_loop_nothing_is_sent_and_the_message_stays(store: Store) -> None:
    chats, sender = service(store)

    chat, _ = chats.notify("ann", "kept")

    assert sender.sent == []
    assert len(store.messages("ann", chat.id)) == 1


def test_pu_ac22_each_push_logs_the_host_and_status_and_nothing_secret(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    store.put_push_subscription("ann", subscription(LAPTOP), NOW)
    chats, sender = service(store)
    sender.answers[LAPTOP] = RuntimeError(f"cannot reach {LAPTOP}")  # not the sender's contract

    async def run() -> str:
        chat, _ = chats.notify("ann", "private words")
        await settle(chats)
        return chat.id

    caplog.clear()
    caplog.set_level(logging.DEBUG)
    chat_id = asyncio.run(run())

    lines = sorted(r.getMessage() for r in caplog.records if r.name == "assistant.push")
    assert len(lines) == 2
    assert all(f"trader=ann chat={chat_id}" in line for line in lines)
    [sent] = [line for line in lines if "host=fcm.googleapis.com" in line]
    assert "status=201" in sent
    assert "secret" not in caplog.text and "private words" not in caplog.text


@pytest.mark.parametrize(
    ("base_url", "subject"),
    [("https://chat.example", "https://chat.example"), ("http://localhost:8100", None)],
)
def test_pu_ac11_the_app_sends_with_its_stored_keys_and_its_https_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, base_url: str, subject: str | None
) -> None:
    built = []
    sender = FakeSender()
    monkeypatch.setattr(api, "WebPushSender", lambda *args: built.append(args) or sender)

    app = create_app(
        db_path=tmp_path / "db",
        web_dist=tmp_path / "no-dist",
        chat_base_url=base_url,
        model=ScriptedModel(),
    )

    [(keys, given, _)] = built
    assert keys == app.state.chats.store.push_keys()
    assert given == subject
    assert app.state.chats.notifier.sender is sender
