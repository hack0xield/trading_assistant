"""Fan-out of the replies being written and of each trader's events (`A0-runtime` AC-14, AC-25,
AC-48).

One process, one event loop (plan 1.14): subscribing and publishing never await, so a
subscriber that takes a snapshot misses no event after it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Hashable
from typing import Any, Literal, NotRequired, TypedDict

from assistant.domain.chats import CardPart, Chat, CodePart, Message, Status
from assistant.domain.marks import MarkState


class TextEvent(TypedDict):
    type: Literal["text"]
    delta: str


class ThinkingEvent(TypedDict):
    type: Literal["thinking"]
    text: str


class ToolEvent(TypedDict):
    type: Literal["tool"]
    id: str
    name: str
    status: Literal["running", "done", "failed"]
    args: Any
    result: Any


class CardsEvent(TypedDict):
    """The reply's result cards, which replace those sent before."""

    type: Literal["cards"]
    cards: list[CardPart]


class EndEvent(TypedDict):
    type: Literal["end"]
    status: Status
    rounds: NotRequired[int]  # of a `limit` reply (`A1-chat-restyle` AC-19)


def end_event(status: Status, rounds: int | None) -> EndEvent:
    event = EndEvent(type="end", status=status)
    if rounds is not None:
        event["rounds"] = rounds
    return event


# A `CodePart` is its own event: the run as it is now, which replaces the one of the same ID
ReplyEvent = TextEvent | ThinkingEvent | ToolEvent | CodePart | CardsEvent | EndEvent


class ChatEvent(TypedDict):
    """A chat was added or changed: title, activity, unread or writing (AC-10, AC-25)."""

    type: Literal["chat"]
    chat: Chat


class MessageEvent(TypedDict):
    """A message was added to a chat, or a reply ended (AC-25)."""

    type: Literal["message"]
    chat_id: str
    message: Message


class MarkInfo(TypedDict):
    """A mark as the chat app gets it (`A1-autonomous-analysis` AC-26, AC-27)."""

    id: str
    reply_id: str  # that made it
    jobs: int  # how many it names, ended or not
    state: MarkState


class MarkEvent(TypedDict):
    """A mark was made, woke the model or ended."""

    type: Literal["mark"]
    chat_id: str
    mark: MarkInfo


TraderEvent = ChatEvent | MessageEvent | MarkEvent


class Subscription:
    """Events in the order they were published. A reply's subscription ends after its `end`
    event; a trader's does not end. `close()` (or leaving `with`) stops it."""

    def __init__(
        self,
        queue: asyncio.Queue[Any],
        on_close: Callable[[asyncio.Queue[Any]], None],
        snapshot: Message | None = None,
    ) -> None:
        self.snapshot = snapshot  # the reply as it was when the subscription started
        self._queue = queue
        self._on_close = on_close
        self._ended = False
        self._closed = False

    @classmethod
    def ended(cls, message: Message) -> Subscription:
        """For a reply no longer being written: its stored message, then its end."""
        queue: asyncio.Queue[Any] = asyncio.Queue()
        queue.put_nowait(end_event(message.status, message.rounds))
        return cls(queue, lambda _: None, message)

    def __aiter__(self) -> Subscription:
        return self

    async def __anext__(self) -> Any:
        if self._ended:
            raise StopAsyncIteration
        event = await self._queue.get()
        if event["type"] == "end":
            self._ended = True
            self.close()
        return event

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._on_close(self._queue)

    def __enter__(self) -> Subscription:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class Feed:
    """Subscribers by key."""

    def __init__(self) -> None:
        self._queues: dict[Hashable, set[asyncio.Queue[Any]]] = {}

    def subscribe(self, key: Hashable, snapshot: Message | None = None) -> Subscription:
        queue: asyncio.Queue[Any] = asyncio.Queue()
        self._queues.setdefault(key, set()).add(queue)
        return Subscription(queue, lambda q: self._remove(key, q), snapshot)

    def publish(self, key: Hashable, event: Any) -> None:
        for queue in self._queues.get(key, ()):
            queue.put_nowait(event)

    def _remove(self, key: Hashable, queue: asyncio.Queue[Any]) -> None:
        queues = self._queues.get(key)
        if queues is not None:
            queues.discard(queue)
            if not queues:
                del self._queues[key]


class ReplyHub:
    """Each reply being written: how to take its snapshot, and its subscribers."""

    def __init__(self) -> None:
        self._feed = Feed()
        self._snapshots: dict[str, Callable[[], Message]] = {}

    def start(self, reply_id: str, snapshot: Callable[[], Message]) -> None:
        self._snapshots[reply_id] = snapshot

    def writing(self, reply_id: str) -> bool:
        return reply_id in self._snapshots

    def publish(self, reply_id: str, event: ReplyEvent) -> None:
        self._feed.publish(reply_id, event)

    def end(self, reply_id: str, status: Status, rounds: int | None = None) -> None:
        self._feed.publish(reply_id, end_event(status, rounds))
        self._snapshots.pop(reply_id, None)

    def subscribe(self, reply_id: str) -> Subscription | None:
        """None when the reply is not being written."""
        snapshot = self._snapshots.get(reply_id)
        if snapshot is None:
            return None
        return self._feed.subscribe(reply_id, snapshot())
