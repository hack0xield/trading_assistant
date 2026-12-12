"""The job webhook (B4-jobs AC-34–AC-38, plan 1.10)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from backtester.domain.jobs.jobs import Job, JobStatus
from backtester.entrypoints.webhook import WebhookSender, http_post, webhook_url
from backtester.entrypoints.worker import Settings

URL = "http://agents:9000/hook"
JOB = Job(
    job_id="01JJOB0000000000000000000A", status=JobStatus.DONE, type="sample_ma_cross",
    name="eurusd_h1", config={}, from_day="2025-01-01", to_day="2025-12-31", seed=0,
    accept_short_history=False, requester="trader-7", request_sha256="0" * 64,
    created_utc="2026-12-12T10:00:00Z", run_id="01JRUN0000000000000000000A",
    link="http://localhost:8000/runs/01JRUN0000000000000000000A",
)  # fmt: skip
BODY = {
    "event": "job.finished", "job_id": "01JJOB0000000000000000000A", "status": "done",
    "run_id": "01JRUN0000000000000000000A",
    "link": "http://localhost:8000/runs/01JRUN0000000000000000000A", "reused": False,
    "requester": "trader-7", "error_code": None, "error": None,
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


def deliver(receiver: Receiver, *jobs: Job) -> tuple[list[float], list[dict]]:
    sleeps: list[float] = []
    logs: list[dict] = []
    sender = WebhookSender(URL, receiver, sleeps.append, logs.append)
    for job in jobs:
        sender.send(job)
    sender.close(timeout=2)
    return sleeps, logs


# AC-34


def test_one_post_with_the_job_values() -> None:
    receiver = Receiver(204)
    sleeps, logs = deliver(receiver, JOB)
    assert receiver.calls == [(URL, BODY, 5.0)]
    assert (sleeps, logs) == ([], [])


# AC-35


def test_retries_wait_10_then_60_s() -> None:
    receiver = Receiver(500, httpx.ReadTimeout("timed out"), 200)
    sleeps, logs = deliver(receiver, JOB)
    assert len(receiver.calls) == 3
    assert sleeps == [10, 60]
    assert logs == [
        {"event": "webhook_failed", "job_id": JOB.job_id, "try": 1, "reason": "status 500"},
        {"event": "webhook_failed", "job_id": JOB.job_id, "try": 2,
         "reason": "ReadTimeout: timed out"},
    ]  # fmt: skip


def test_three_failures_drop_it_and_the_next_job_is_sent() -> None:
    other = Job(**{**JOB.__dict__, "job_id": "01JJOB0000000000000000000B"})
    receiver = Receiver(302, 404, httpx.ConnectError("refused"), 200)
    sleeps, logs = deliver(receiver, JOB, other)
    assert [c[1]["job_id"] for c in receiver.calls] == [JOB.job_id] * 3 + [other.job_id]
    assert sleeps == [10, 60]
    assert [(e["try"], e["reason"]) for e in logs] == [
        (1, "status 302"), (2, "status 404"), (3, "ConnectError: refused"),
    ]  # fmt: skip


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


# AC-35 over HTTP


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
        sender.send(JOB)
        sender.close(timeout=10)
    finally:
        server.shutdown()
        server.server_close()
    assert seen == [BODY, BODY]
    assert sleeps == [10]
    assert logs == [
        {"event": "webhook_failed", "job_id": JOB.job_id, "try": 1, "reason": "status 500"}
    ]
