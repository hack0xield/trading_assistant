"""The reader of `backtester`'s event feed on the fake `backtester` and the real store, and the
webhook on the started service (`A1-backtests-in-chat` AC-20–AC-22, AC-25, AC-28, AC-29)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fakes import FakeBacktester, ScriptedModel
from test_cards import JOB, job
from test_report_backs import finished

from assistant.adapters.calendar import ForexFactory
from assistant.adapters.store import Store
from assistant.app.events import EventFeed
from assistant.app.ports import BacktesterError, StoreError
from assistant.entrypoints.api import WEBHOOK, create_app

NOW = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)


class FlakyBacktester(FakeBacktester):
    """The fake whose feed fails with `down` while it is set, or answers `bad` when given."""

    def __init__(self, **given: Any) -> None:
        super().__init__(**given)
        self.down: BacktesterError | None = None
        self.bad: dict[str, Any] | None = None

    async def events(self, after: int, limit: int) -> dict[str, Any]:
        if self.down is not None:
            self.calls.append(("events", {"after": after, "limit": limit}, None))
            raise self.down
        if self.bad is not None:
            return self.bad
        return await super().events(after, limit)


def event(event_id: int, type_: str = "job.finished") -> dict[str, Any]:
    return {
        "event_id": event_id,
        "type": type_,
        "time_utc": "2026-12-26T10:05:00Z",
        "job_id": f"job-{event_id}",
        "run_id": None,
        "requester": "ann",
        "data": {"status": "cancelled", "link": None, "reused": False},
    }


class Handled:
    """The `job_finished` handler: records each event's ID and the cursor stored when it came,
    and raises `StoreError` for the IDs in `failing`."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self.ids: list[int] = []
        self.cursors: list[int | None] = []
        self.failing: set[int] = set()

    async def __call__(self, e: dict[str, Any]) -> None:
        if e["event_id"] in self.failing:
            raise StoreError("the database is locked")
        self.ids.append(e["event_id"])
        self.cursors.append(self.store.event_cursor())


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store.open(tmp_path / "assistant.sqlite3")


def reader(store: Store, fake: FakeBacktester, **more: Any) -> tuple[EventFeed, Handled]:
    handled = Handled(store)
    return EventFeed(store, fake, handled, lambda: NOW, **more), handled


async def until(done: Callable[[], bool], seconds: float = 2.0) -> None:
    async with asyncio.timeout(seconds):
        while not done():
            await asyncio.sleep(0.005)


def test_bc_ac20_at_start_the_events_after_the_cursor_are_handled_in_id_order(
    store: Store,
) -> None:
    store.set_event_cursor(5)
    fake = FakeBacktester(feed=[event(i) for i in range(3, 10)])
    feed, handled = reader(store, fake)

    asyncio.run(feed.read())

    assert handled.ids == [6, 7, 8, 9]
    assert handled.cursors == [5, 6, 7, 8]  # stored as each is handled
    assert store.event_cursor() == 9
    assert fake.calls[0] == ("events", {"after": 5, "limit": 200}, None)


def test_bc_ac20_a_webhook_during_the_catch_up_is_served_after_it(store: Store) -> None:
    store.set_event_cursor(1)
    fake = FakeBacktester(feed=[event(i) for i in range(1, 4)])
    gate, reading = asyncio.Event(), []
    fake_events = fake.events

    async def held(after: int, limit: int) -> dict[str, Any]:
        reading.append(after)
        if len(reading) == 1:
            await gate.wait()  # the catch-up's read is slow
        answer = await fake_events(after, limit)
        reading.append(-after)
        return answer

    fake.events = held  # type: ignore[method-assign]
    feed, handled = reader(store, fake, every=3600)

    async def main() -> None:
        task = asyncio.create_task(feed.run())
        await until(lambda: reading == [1])
        feed.wake()  # the webhook comes while the catch-up reads
        gate.set()
        await until(lambda: len(reading) == 4)
        task.cancel()

    asyncio.run(main())

    assert handled.ids == [2, 3]
    assert reading == [1, -1, 3, -3]  # one read at a time, from the cursor the catch-up left


def test_bc_ac21_with_no_cursor_the_feed_is_read_to_its_end_and_nothing_handled(
    store: Store,
) -> None:
    fake = FakeBacktester(feed=[event(i) for i in range(1, 451)])
    feed, handled = reader(store, fake)

    asyncio.run(feed.read())

    assert handled.ids == []
    assert store.event_cursor() == 450
    assert [c[1] for c in fake.calls] == [
        {"after": 0, "limit": 200},
        {"after": 200, "limit": 200},
        {"after": 400, "limit": 200},
    ]

    fake.feed.append(event(451))
    asyncio.run(feed.read())

    assert handled.ids == [451]


def test_bc_ac21_an_empty_feed_sets_the_cursor_to_zero(store: Store) -> None:
    feed, handled = reader(store, FakeBacktester())

    asyncio.run(feed.read())

    assert store.event_cursor() == 0
    assert feed.events_read == NOW


def test_bc_ac22_a_wake_up_reads_and_handles_the_new_events(store: Store) -> None:
    store.set_event_cursor(0)
    fake = FakeBacktester()
    feed, handled = reader(store, fake, every=3600)  # no timed read in this test

    async def main() -> None:
        task = asyncio.create_task(feed.run())
        await until(lambda: len(fake.calls) == 1)
        fake.feed.append(event(1))
        feed.wake()
        await until(lambda: handled.ids == [1])
        task.cancel()

    asyncio.run(main())

    assert store.event_cursor() == 1


def test_bc_ac25_an_event_not_kept_holds_the_cursor_until_it_is(store: Store) -> None:
    store.set_event_cursor(0)
    fake = FakeBacktester(feed=[event(1), event(2), event(3)])
    feed, handled = reader(store, fake)
    handled.failing = {2}

    asyncio.run(feed.read())

    assert (handled.ids, store.event_cursor()) == ([1], 1)

    handled.failing = set()
    asyncio.run(feed.read())

    assert (handled.ids, store.event_cursor()) == ([1, 2, 3], 3)


def test_bc_ac25_a_restart_handles_no_event_again(store: Store) -> None:
    store.set_event_cursor(0)
    fake = FakeBacktester(feed=[event(1), event(2)])
    first, handled = reader(store, fake)
    asyncio.run(first.read())

    again, handled_again = reader(Store.open(store.path), fake)  # the service after a restart
    asyncio.run(again.read())

    assert (handled.ids, handled_again.ids) == ([1, 2], [])


def test_bc_ac25_a_repeated_event_id_in_an_answer_is_handled_once(store: Store) -> None:
    store.set_event_cursor(1)
    fake = FakeBacktester(feed=[event(1), event(2), event(2)])
    fake_events = fake.events

    async def repeating(after: int, limit: int) -> dict[str, Any]:
        answer = await fake_events(after, limit)
        return {**answer, "events": [event(1), *answer["events"]]}

    fake.events = repeating  # type: ignore[method-assign]
    feed, handled = reader(store, fake)

    asyncio.run(feed.read())

    assert handled.ids == [2]


@pytest.mark.parametrize("fault", ["unreachable", "not the envelope"])
def test_bc_ac28_a_failed_read_keeps_the_cursor_and_the_next_one_catches_up(
    store: Store, caplog: pytest.LogCaptureFixture, fault: str
) -> None:
    store.set_event_cursor(1)
    fake = FlakyBacktester(feed=[event(1), event(2), event(3)])
    if fault == "unreachable":
        fake.down = BacktesterError("unreachable")
    else:
        fake.bad = {"events": [{"type": "job.finished"}], "last_event_id": 9}
    feed, handled = reader(store, fake)

    with caplog.at_level(logging.WARNING, logger="assistant.events"):
        asyncio.run(feed.read())

    assert (handled.ids, store.event_cursor()) == ([], 1)
    assert (feed.reachable, feed.events_read) == (False, None)
    assert [r.getMessage() for r in caplog.records] == [
        "event feed not read: unreachable"
        if fault == "unreachable"
        else "event feed not read: an event has no integer event_id"
    ]

    fake.down = fake.bad = None
    asyncio.run(feed.read())

    assert (handled.ids, store.event_cursor()) == ([2, 3], 3)
    assert (feed.reachable, feed.events_read) == (True, NOW)


def test_bc_ac28_the_feed_is_read_again_without_a_webhook(store: Store) -> None:
    store.set_event_cursor(0)
    fake = FlakyBacktester(feed=[event(1)])
    fake.down = BacktesterError("timed out")
    feed, handled = reader(store, fake, every=0.01)

    async def main() -> None:
        task = asyncio.create_task(feed.run())
        await until(lambda: len(fake.calls) >= 1)
        fake.down = None
        await until(lambda: handled.ids == [1])
        task.cancel()

    asyncio.run(main())

    assert store.event_cursor() == 1


def test_other_types_and_events_outside_the_envelope_only_move_the_cursor(store: Store) -> None:
    """Spec 3.10, 9.3."""
    store.set_event_cursor(0)
    broken = {**event(3), "data": "not an object"}
    fake = FakeBacktester(
        feed=[event(1, "live_run.status"), event(2, "something.new"), broken, event(4)]
    )
    feed, handled = reader(store, fake)

    asyncio.run(feed.read())

    assert (handled.ids, store.event_cursor()) == ([4], 4)


def started(
    tmp_path: Path, fake: FakeBacktester, scenario: Callable[[httpx.AsyncClient], Awaitable[None]]
) -> None:
    """Runs `scenario` against the started service, on one event loop."""
    app = create_app(
        db_path=tmp_path / "assistant.sqlite3",
        web_dist=tmp_path / "no-dist",
        chat_base_url="http://chat.test",
        model=ScriptedModel(),
        now=lambda: NOW,
        backtester=fake,
        feed_every=3600,  # only the start and the webhook read
        make_calendar=lambda _: ForexFactory(
            transport=httpx.MockTransport(lambda _: httpx.Response(503))
        ),
    )

    async def main() -> None:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://x") as client:
                await scenario(client)

    asyncio.run(main())


def test_bc_ac22_the_webhook_needs_no_session_or_origin_and_wakes_the_reader(
    tmp_path: Path,
) -> None:
    Store.open(tmp_path / "assistant.sqlite3").set_event_cursor(0)
    fake = FakeBacktester()

    async def scenario(client: httpx.AsyncClient) -> None:
        await until(lambda: len(fake.calls) == 1)  # the start's catch-up
        response = await client.post(WEBHOOK, content=b"{}")
        assert response.status_code == 204
        await until(lambda: len(fake.calls) == 2)

    started(tmp_path, fake, scenario)


def test_bc_ac29_a_webhook_body_holding_an_event_the_feed_lacks_adds_no_message(
    tmp_path: Path,
) -> None:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    store.add_chat("ann", "chat-1", "Backtest", NOW)
    store.add_chat_job("ann", "chat-1", JOB, job("queued", strategy="sample_ma_cross/a"))
    store.set_event_cursor(0)
    fake = FakeBacktester()
    planted = {**finished("cancelled"), "event_id": 1}

    async def scenario(client: httpx.AsyncClient) -> None:
        await until(lambda: len(fake.calls) == 1)
        response = await client.post(WEBHOOK, json=planted)
        assert response.status_code == 204
        await until(lambda: len(fake.calls) == 2)

    started(tmp_path, fake, scenario)

    assert store.messages("ann", "chat-1") == []
    assert store.event_cursor() == 0

    fake.feed.append(planted)  # the same event, now in the feed: the control
    started(tmp_path, fake, lambda client: until(lambda: store.event_cursor() == 1))

    assert [m.role for m in store.messages("ann", "chat-1")] == ["notice"]
