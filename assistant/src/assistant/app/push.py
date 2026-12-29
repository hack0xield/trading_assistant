"""Sends a push for a message to each device of its trader (`A3-push` AC-11–AC-13, AC-17,
AC-20–AC-22), without making the chat wait (spec 7.1).

The log lines name the push service's host, never a subscription's endpoint or keys, the
message's text, or an unexpected error's own text, which may hold any of them (AC-22).
"""

from __future__ import annotations

import asyncio
import json
import logging
from urllib.parse import urlsplit

from assistant.app.ports import PushFailed, PushSender, Store, StoreError
from assistant.domain.chats import Message
from assistant.domain.push import PushSubscription, notification

log = logging.getLogger("assistant.push")

GONE = frozenset({404, 410})  # the push service has no such subscription (RFC 8030)


class Notifier:
    def __init__(self, store: Store, sender: PushSender) -> None:
        self.store = store
        self.sender = sender
        self._tasks: set[asyncio.Task[None]] = set()

    def message_added(self, trader_id: str, message: Message) -> None:
        """Starts one send for each subscription of the trader and returns at once; it never
        raises, so the message goes on as it would without push."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            log.warning("no push sent, no event loop trader=%s chat=%s", trader_id, message.chat_id)
            return
        try:
            subscriptions = self.store.push_subscriptions(trader_id)
            chat = self.store.chat(trader_id, message.chat_id) if subscriptions else None
        except StoreError:
            log.exception("no push sent trader=%s chat=%s", trader_id, message.chat_id)
            return
        if chat is None:
            return
        shown = {**notification(chat.title, message.parts), "chat_id": chat.id}
        payload = json.dumps(shown, ensure_ascii=False).encode()
        for sub in subscriptions:
            task = loop.create_task(self._send(trader_id, chat.id, sub, payload))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def drain(self) -> None:
        """Until every send started has ended."""
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    def cancel(self) -> None:
        for task in self._tasks:
            task.cancel()

    async def _send(
        self, trader_id: str, chat_id: str, sub: PushSubscription, payload: bytes
    ) -> None:
        """One try; its outcome is one log line."""
        to = (trader_id, chat_id, urlsplit(sub.endpoint).hostname)
        try:
            status = await self.sender.send(sub, payload)
        except PushFailed as e:
            log.warning("push failed trader=%s chat=%s host=%s status=- reason=%s", *to, e.reason)
            return
        except Exception as e:
            log.error(
                "push failed trader=%s chat=%s host=%s status=- reason=%s", *to, type(e).__name__
            )
            return
        if status in GONE:
            try:
                self.store.delete_push_subscription(sub.endpoint)
            except StoreError:
                log.exception("subscription not deleted trader=%s chat=%s", trader_id, chat_id)
            log.info("push subscription gone trader=%s chat=%s host=%s status=%s", *to, status)
        elif status >= 400:
            log.warning("push failed trader=%s chat=%s host=%s status=%s", *to, status)
        else:
            log.info("push sent trader=%s chat=%s host=%s status=%s", *to, status)
