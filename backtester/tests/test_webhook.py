"""The job webhook (B4-jobs AC-34–AC-38, plan 1.10)."""

import json
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from backtester.entrypoints.webhook import WebhookSender, http_post, webhook_url
from backtester.entrypoints.worker import Settings

URL = "http://agents:9000/hook"
EVENT = {
    "event_id": 7, "type": "job.finished", "time_utc": "2026-12-12T10:05:00Z",
    "job_id": "01JJOB0000000000000000000A", "run_id": "01JRUN0000000000000000000A",
    "requester": "trader-7",
    "data": {
        "status": "done", "link": "http://localhost:8000/runs/01JRUN0000000000000000000A",
        "reused": False, "error_code": None, "error": None,
    },
}  # fmt: skip


class Receiver:
    """A fake `post`: answers from a list; an exception in the list is raised."""

    def __init__(self, *answers: int | Exception) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[str, dict, float]] = []

    def __call__(self, url: str, body: dict, timeout: float) -> int:
        self.calls.append((url, body, timeout))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def deliver(
    receiver: Receiver, *events: dict, done: list[int] | None = None
) -> tuple[list[float], list[dict]]:
    sleeps: list[float] = []
    logs: list[dict] = []
    sender = WebhookSender(
        URL, receiver, sleeps.append, logs.append, None if done is None else done.append
    )
    for event in events:
        sender.send(event)
    sender.close(timeout=2)
    return sleeps, logs


# AC-28


def test_one_post_with_the_event_as_the_feed_answers_it() -> None:
    receiver = Receiver(204)
    done: list[int] = []
    sleeps, logs = deliver(receiver, EVENT, done=done)
    assert receiver.calls == [(URL, EVENT, 5.0)]
    assert (sleeps, logs, done) == ([], [], [7])


# B4-jobs AC-35, B4-api 7.3


def test_retries_wait_10_then_60_s_and_log_the_event_id() -> None:
    receiver = Receiver(500, httpx.ReadTimeout("timed out"), 200)
    done: list[int] = []
    sleeps, logs = deliver(receiver, EVENT, done=done)
    assert len(receiver.calls) == 3
    assert sleeps == [10, 60]
    base = {"event": "webhook_failed", "event_id": 7, "job_id": EVENT["job_id"]}
    assert logs == [
        base | {"try": 1, "reason": "status 500"},
        base | {"try": 2, "reason": "ReadTimeout: timed out"},
    ]
    assert done == [7]


def test_three_failures_save_the_cursor_and_the_next_event_is_sent() -> None:
    other = {**EVENT, "event_id": 8, "job_id": None}
    receiver = Receiver(302, 404, httpx.ConnectError("refused"), 200)
    done: list[int] = []
    sleeps, logs = deliver(receiver, EVENT, other, done=done)
    assert [c[1]["event_id"] for c in receiver.calls] == [7, 7, 7, 8]
    assert sleeps == [10, 60]
    assert [(e["try"], e["reason"]) for e in logs] == [
        (1, "status 302"), (2, "status 404"), (3, "ConnectError: refused"),
    ]  # fmt: skip
    assert done == [7, 8]  # once an event's tries are over, sent or not
    no_job = Receiver(500, 500, 500)
    _, logs = deliver(no_job, other)
    assert all("job_id" not in line and line["event_id"] == 8 for line in logs)


def test_a_cursor_save_that_fails_is_logged_and_the_next_event_is_sent() -> None:
    """A locked store must not stop the sender thread; a restart resends from the old cursor."""
    other = {**EVENT, "event_id": 8}
    receiver = Receiver(200, 200)
    saved: list[int] = []

    def done(event_id: int) -> None:
        if event_id == 7:
            raise sqlite3.OperationalError("database is locked")
        saved.append(event_id)

    logs: list[dict] = []
    sender = WebhookSender(URL, receiver, lambda _: None, logs.append, done)
    sender.send(EVENT)
    sender.send(other)
    sender.close(timeout=2)
    assert [c[1]["event_id"] for c in receiver.calls] == [7, 8]
    assert saved == [8]
    assert logs == [
        {
            "event": "webhook_cursor_failed",
            "event_id": 7,
            "reason": "OperationalError: database is locked",
        }
    ]


# AC-37, AC-38


@pytest.mark.parametrize("value", [None, ""])
def test_no_url_means_no_webhook(value: str | None) -> None:
    assert webhook_url(value) is None
    env = (
        {"RUN_MEMORY_MIB": "1"}
        if value is None
        else {"RUN_MEMORY_MIB": "1", "AGENTS_WEBHOOK_URL": ""}
    )
    assert Settings.from_env(env).webhook_url is None


@pytest.mark.parametrize("value", ["http://agents:9000/hook", "https://agents.example/b4?x=1"])
def test_good_urls(value: str) -> None:
    assert webhook_url(value) == value


@pytest.mark.parametrize(
    ("value", "error"),
    [
        ("agents:9000/hook", "bad AGENTS_WEBHOOK_URL: agents:9000/hook"),
        ("ftp://agents/hook", "bad AGENTS_WEBHOOK_URL: ftp://agents/hook"),
        ("HTTP://agents/hook", "bad AGENTS_WEBHOOK_URL: HTTP://agents/hook"),
        (" http://agents/hook", "bad AGENTS_WEBHOOK_URL:  http://agents/hook"),
        ("http://agents /hook", "bad AGENTS_WEBHOOK_URL: http://agents /hook"),
        ("http://agents /hook", "bad AGENTS_WEBHOOK_URL: http://agents /hook"),
        ("http://agents/\thook", "bad AGENTS_WEBHOOK_URL: http://agents/\\x09hook"),
        ("http://agents/\x1b[31m", "bad AGENTS_WEBHOOK_URL: http://agents/\\x1b[31m"),
        ("http://agents/‎hook", "bad AGENTS_WEBHOOK_URL: http://agents/\\u200ehook"),
        ("http://agents/\x7f", "bad AGENTS_WEBHOOK_URL: http://agents/\\x7f"),
    ],
)
def test_bad_urls(value: str, error: str) -> None:
    with pytest.raises(ValueError) as e:
        webhook_url(value)
    assert str(e.value) == error


# B4-jobs AC-35 over HTTP


@pytest.mark.slow
def test_a_real_receiver_answering_500_then_200() -> None:
    answers = [500, 200]
    seen: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers["Content-Length"])
            seen.append(json.loads(self.rfile.read(length)))
            self.send_response(answers.pop(0))
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/hook"
    sleeps: list[float] = []
    logs: list[dict] = []
    try:
        sender = WebhookSender(url, http_post, sleeps.append, logs.append)
        sender.send(EVENT)
        sender.close(timeout=10)
    finally:
        server.shutdown()
        server.server_close()
    assert seen == [EVENT, EVENT]
    assert sleeps == [10]
    assert logs == [
        {
            "event": "webhook_failed",
            "event_id": 7,
            "job_id": EVENT["job_id"],
            "try": 1,
            "reason": "status 500",
        }
    ]
