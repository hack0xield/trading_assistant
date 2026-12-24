"""The job webhook to `assistant` (B4-jobs AC-34–AC-38, D-6, plan 1.10): three tries per event,
10 s after the first failure and 60 s after the second, each with a 5 s timeout, sent from a
thread of its own so the worker loop never waits on it. Only the status code is read (9.4)."""

from __future__ import annotations

import queue
import threading
import unicodedata
from collections.abc import Callable

import httpx

from backtester.domain.jobs.jobs import WEBHOOK_WAITS, escape_controls

TIMEOUT_S = 5.0

# (url, JSON body, timeout in seconds) -> status code; raises when there is no answer.
Post = Callable[[str, dict, float], int]


def webhook_url(value: str | None) -> str | None:
    """`AGENTS_WEBHOOK_URL`, None when unset or empty (AC-37); ValueError for a bad one (AC-38)."""
    if not value:
        return None
    bad = not value.startswith(("http://", "https://")) or any(
        ch.isspace() or unicodedata.category(ch)[0] == "C" for ch in value
    )
    if bad:
        raise ValueError(f"bad AGENTS_WEBHOOK_URL: {escape_controls(value)}")
    return value


def http_post(url: str, body: dict, timeout: float) -> int:
    """The status line only; the body is never read."""
    with httpx.stream("POST", url, json=body, timeout=timeout) as answer:
        return answer.status_code


class WebhookSender:
    def __init__(
        self,
        url: str,
        post: Post,
        sleep: Callable[[float], None],
        log: Callable[[dict], None],
        done: Callable[[int], None] | None = None,
    ) -> None:
        self._url = url
        self._post = post
        self._sleep = sleep
        self._log = log
        self._done = done
        self._queue: queue.Queue[dict | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="webhook", daemon=True)
        self._thread.start()

    def send(self, event: dict) -> None:
        """Queue an event, posted as the feed answers it (B4-api AC-28)."""
        self._queue.put(event)

    def close(self, timeout: float | None = None) -> None:
        """Send what is queued, then stop the thread; waits at most `timeout` seconds."""
        self._queue.put(None)
        self._thread.join(timeout)

    def _run(self) -> None:
        while (body := self._queue.get()) is not None:
            self._deliver(body)

    def _deliver(self, body: dict) -> None:
        """Up to three tries; a failed event stays in the feed unchanged (B4-api AC-30). Its ID
        is saved once its tries are over, sent or not."""
        for attempt in range(1, len(WEBHOOK_WAITS) + 2):
            reason = self._try(body)
            if reason is None:
                break
            ids: dict = {"event_id": body["event_id"]}
            if body.get("job_id") is not None:
                ids["job_id"] = body["job_id"]
            self._log({"event": "webhook_failed", **ids, "try": attempt, "reason": reason})
            if attempt <= len(WEBHOOK_WAITS):
                self._sleep(WEBHOOK_WAITS[attempt - 1])
        if self._done is None:
            return
        try:
            self._done(body["event_id"])
        except Exception as e:  # a locked store must not end the thread; a restart resends
            reason = escape_controls(f"{type(e).__name__}: {e}")
            line = {"event": "webhook_cursor_failed", "event_id": body["event_id"]}
            self._log(line | {"reason": reason})

    def _try(self, body: dict) -> str | None:
        """None on a 2xx answer, else why the try failed."""
        try:
            status = self._post(self._url, body, TIMEOUT_S)
        except Exception as e:  # no answer within the timeout, refused, reset, bad URL
            return escape_controls(f"{type(e).__name__}: {e}")
        return None if 200 <= status < 300 else f"status {status}"
