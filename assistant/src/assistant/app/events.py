"""The reader of `backtester`'s event feed, the one owner of the event cursor
(`A1-backtests-in-chat` AC-20–AC-22, AC-25, AC-28, AC-29, D-7).

The feed is the record: a webhook only wakes the reader, whose body is never read, and the reader
also reads every `every` seconds. Reads run one at a time, so a wake-up waits for the start's
catch-up, and a wake-up during a read brings one more read.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from assistant.app.ports import Backtester, BacktesterError, Store, StoreError

log = logging.getLogger("assistant.events")

PAGE = 200  # events per read, the feed's largest page
EVERY = 30.0  # seconds between reads without a webhook (plan 1.11)

# The v1 envelope: each field and the types it may take (`backtester` contract `EventOut`)
ENVELOPE: dict[str, tuple[type, ...]] = {
    "type": (str,),
    "time_utc": (str,),
    "job_id": (str, type(None)),
    "run_id": (str, type(None)),
    "requester": (str, type(None)),
    "data": (dict,),
}


class FeedError(Exception):
    """The feed's answer is not in the v1 envelope."""


def _event_id(event: Any) -> int:
    if not isinstance(event, dict):
        raise FeedError("an event is not an object")
    event_id = event.get("event_id")
    if not isinstance(event_id, int) or isinstance(event_id, bool):
        raise FeedError("an event has no integer event_id")
    return event_id


def _in_envelope(event: dict[str, Any]) -> bool:
    return all(isinstance(event.get(k), types) for k, types in ENVELOPE.items())


class EventFeed:
    """`job_finished` takes each `job.finished` event, and raises `StoreError` when it kept
    nothing of it; the cursor then stays before that event."""

    def __init__(
        self,
        store: Store,
        backtester: Backtester,
        job_finished: Callable[[dict[str, Any]], Awaitable[None]],
        clock: Callable[[], datetime],
        every: float = EVERY,
        page: int = PAGE,
    ) -> None:
        self.store = store
        self.backtester = backtester
        self.job_finished = job_finished
        self.clock = clock
        self.every = every
        self.page = page
        self.events_read: datetime | None = None  # the last read to the feed's end (AC-32)
        self.reachable = True  # False while the last read of the feed failed (AC-28, AC-32)
        self._woken = asyncio.Event()

    def wake(self) -> None:
        """The webhook: the reader reads the feed at once, or once more after its current read."""
        self._woken.set()

    async def run(self) -> None:
        """Reads at start, then on each wake-up and every `every` seconds, until cancelled."""
        while True:
            self._woken.clear()
            try:
                await self.read()
            except Exception:  # a bug must not end the reader: the next read tries again
                log.exception("event feed read failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._woken.wait(), self.every)

    async def read(self) -> None:
        """One read from the stored cursor to the feed's end, or the start's skip to its end when
        there is no cursor (AC-21). A failure is logged and keeps the cursor (AC-28)."""
        try:
            cursor = self.store.event_cursor()
            if cursor is None:
                await self._skip_to_end()
            else:
                await self._handle_after(cursor)
        except (BacktesterError, FeedError) as e:
            self.reachable = False
            log.warning("event feed not read: %s", e)
        except StoreError as e:
            log.error("event feed not handled: %s", e)
        else:
            self.events_read = self.clock()

    async def _page(self, after: int) -> list[dict[str, Any]]:
        answer = await self.backtester.events(after, self.page)
        events = answer.get("events") if isinstance(answer, dict) else None
        if not isinstance(events, list):
            raise FeedError("the answer has no events list")
        for event in events:
            _event_id(event)
        self.reachable = True
        return events

    async def _skip_to_end(self) -> None:
        last = 0
        while True:
            events = await self._page(last)
            newer = [e["event_id"] for e in events if e["event_id"] > last]
            if newer:
                last = max(newer)
            if len(events) < self.page or not newer:
                break
        self.store.set_event_cursor(last)
        log.info("event cursor set to %d at the feed's end; no event up to it handled", last)

    async def _handle_after(self, cursor: int) -> None:
        while True:
            events = await self._page(cursor)
            moved = False
            for event in events:
                if event["event_id"] <= cursor:
                    continue  # a repeat: each event ID is handled once (AC-25)
                await self._handle(event)
                cursor = event["event_id"]
                self.store.set_event_cursor(cursor)
                moved = True
            if len(events) < self.page or not moved:
                return

    async def _handle(self, event: dict[str, Any]) -> None:
        event_id = event["event_id"]
        if not _in_envelope(event):
            log.warning("event %d skipped: not in the v1 envelope", event_id)
            return
        if event["type"] == "job.finished":
            await self.job_finished(event)
        # Other types, known or not, only move the cursor (spec 3.10, 9.3)
        log.info("event %d handled type=%s job=%s", event_id, event["type"], event["job_id"])
