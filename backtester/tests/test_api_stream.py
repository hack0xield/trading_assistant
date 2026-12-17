"""`GET /api/v1/runs/{run_id}/stream`: the update stream of a run (B3-live-view D-1, 7.2, 9.2)."""

from __future__ import annotations

import json
import os
import signal
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from api_server import api_client
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_api_live_view import POSITION, at, make
from test_api_runs import api_process, order, record, vm_hwm_kib

from backtester.adapters.storage.run_files import LiveRunFiles, RunFiles, RunReader
from backtester.domain.runs.log import LogRow, lost_row, run_row
from backtester.entrypoints.api_stream import stream_router

ID = "01JFZ00000000000000001{:04d}"
LIVE, ENDED, BACKTEST, MISSING = (ID.format(n) for n in (1, 2, 3, 4))
COUNTS = {"trades": 0, "orders": 0, "signals": 0, "log": {"info": 1, "warning": 0, "error": 0}}


def messages(body: str) -> list[dict | str]:
    """Each event of an SSE body: a `data:` message as its JSON, any other event as its text."""
    out: list[dict | str] = []
    for event in body.split("\n\n")[:-1]:
        if event.startswith("event: "):
            out.append(event)
            continue
        assert event.count("\n") == 0, event
        out.append(json.loads(event[6:]) if event.startswith("data: ") else event)
    return out


def rewrite(files: LiveRunFiles, run_id: str, body: dict) -> None:
    """`record.json` replaced whole, as the live runner writes it."""
    temp = files.root / run_id / ".record.json.tmp"
    temp.write_text(json.dumps(body), encoding="utf-8")
    os.replace(temp, files.root / run_id / "record.json")


def test_stream_404_and_one_message_for_a_run_that_is_not_running(tmp_path: Path) -> None:
    files = LiveRunFiles(tmp_path)
    started = [run_row(at(0), "started")]
    ended = make(files, ENDED, "failed", POSITION, [*started, lost_row(at(3), "x")])
    ended["live"]["error"] = "MT5 refused the login"
    rewrite(files, ENDED, ended)
    orders = [order(1, "market")]
    RunFiles(tmp_path).write(BACKTEST, record(BACKTEST), {}, [], {}, [], {}, orders, [])
    client = api_client(runs_dir=tmp_path)

    for path in (MISSING, "not-a-run", "..", "%2e%2e"):  # 9.2
        r = client.get(f"/api/v1/runs/{path}/stream")
        assert r.status_code == 404, path

    r = client.get(f"/api/v1/runs/{ENDED}/stream")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["x-accel-buffering"] == "no"
    assert messages(r.text) == [
        {
            "status": "failed", "error": "MT5 refused the login", "position": None,
            "open_positions": None,
            "terminal_off_since": None, "stop_requested": None,
            "end_utc": "2025-03-03T22:00:00Z",
            "counts": COUNTS | {"log": {"info": 1, "warning": 1, "error": 0}},
        }
    ]  # fmt: skip

    done = messages(client.get(f"/api/v1/runs/{BACKTEST}/stream").text)
    assert [(m["status"], m["error"], m["counts"]["orders"]) for m in done] == [("done", None, 1)]  # type: ignore[index]


class Script:
    """The stream's `wait`, `clock` and `exiting`: each wait moves the clock and runs the next
    step, which changes the run folder or not."""

    def __init__(self, steps: list[Callable[[], None]], seconds: float = 1.0) -> None:
        self.steps, self.seconds, self.t, self.waits = steps, seconds, 0.0, 0

    async def wait(self, s: float) -> None:
        assert s == 1.0  # checked about every second
        self.t += self.seconds
        self.waits += 1
        if self.steps:
            self.steps.pop(0)()

    def clock(self) -> float:
        return self.t


def stream(root: Path, script: Script, exiting: Callable[[], bool] = lambda: False) -> str:
    app = FastAPI()
    app.include_router(
        stream_router(RunReader(root), exiting=exiting, wait=script.wait, clock=script.clock)
    )
    with TestClient(app) as client:
        return client.get(f"/api/v1/runs/{LIVE}/stream").text


def test_stream_sends_each_folder_change_pings_and_ends_after_the_run_ends(
    tmp_path: Path,
) -> None:
    files = LiveRunFiles(tmp_path)
    started = [run_row(at(0), "started")]
    body = make(files, LIVE, "running", None, started)
    lost = [*started, lost_row(at(2), "no answer")]

    def bar() -> None:
        body["period"]["end_utc"] = "2025-03-03T23:00:00Z"
        body["live"]["position"] = POSITION
        rewrite(files, LIVE, body)

    def orders() -> None:
        files.update(
            LIVE, record=body, metrics={}, trades=[], bars={}, elements=[],
            orders=[order(1, "market"), order(2, "limit")], signals=[], equity=[], log=lost,
        )  # fmt: skip

    def end() -> None:
        files.seal(LIVE, body | {"status": "stopped"} | {"live": body["live"] | {"position": None}})

    nothing = lambda: None  # noqa: E731
    script = Script([nothing, nothing, nothing, nothing, nothing, bar, nothing, orders, end])
    events = messages(stream(tmp_path, script))

    first = {
        "status": "running", "error": None, "position": None, 
            "open_positions": None, "terminal_off_since": None,
        "stop_requested": None, "end_utc": "2025-03-03T22:00:00Z", "counts": COUNTS,
    }  # fmt: skip
    moved = first | {"position": POSITION, "end_utc": "2025-03-03T23:00:00Z"}
    lost_counts = COUNTS | {"orders": 2, "log": {"info": 1, "warning": 1, "error": 0}}
    off = moved | {"terminal_off_since": "2025-03-03T09:02:00Z", "counts": lost_counts}
    stopped = off | {"status": "stopped", "position": None, "terminal_off_since": None}
    # a ping once 5 s pass with nothing sent; the changes then reset that count
    assert events == [first, "event: ping\ndata: ", moved, off, stopped]
    assert script.waits == 9  # it ended with the message of the stopped run


def test_stream_ends_at_server_shutdown_and_when_the_run_is_deleted(tmp_path: Path) -> None:
    files = LiveRunFiles(tmp_path)
    make(files, LIVE, "running", None, [run_row(at(0), "started")])
    asked: list[int] = []

    def exiting() -> bool:
        asked.append(1)
        return len(asked) > 2

    script = Script([], seconds=0.0)
    assert [m["status"] for m in messages(stream(tmp_path, script, exiting))] == ["running"]  # type: ignore[index]
    assert script.waits == 2

    def delete() -> None:
        for p in (tmp_path / LIVE).iterdir():
            p.unlink()
        (tmp_path / LIVE).rmdir()

    gone = Script([lambda: None, delete])
    assert len(messages(stream(tmp_path, gone))) == 1
    assert gone.waits == 2


# 7.2: memory with 5 viewers of running runs


GROW_S = 0.5
LOG_ROWS = 200_000


@pytest.mark.slow
@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="needs Linux /proc")
def test_stream_memory_of_5_streams_on_a_growing_run_within_300_mib_and_end_at_sigterm(
    tmp_path: Path,
) -> None:
    root = tmp_path / "runs"
    root.mkdir()
    files = LiveRunFiles(root)
    t0 = datetime(2025, 3, 3, tzinfo=UTC)
    log = [
        LogRow(t0 + timedelta(seconds=i), ("info", "warning")[i % 2], "execution", f"row {i}",
               None, None, None)
        for i in range(LOG_ROWS)
    ]  # fmt: skip
    body = make(files, LIVE, "running", POSITION, log)
    stop = threading.Event()

    def grow() -> None:
        n = 0
        while not stop.wait(GROW_S):
            n += 1
            log.append(LogRow(t0 + timedelta(days=5, minutes=n), "info", "run", "x", *[None] * 3))
            body["period"]["end_utc"] = f"2025-03-04T{n // 60 % 24:02d}:{n % 60:02d}:00Z"
            files.write_log(LIVE, log)
            rewrite(files, LIVE, body)

    seen = [0] * 5
    ended = [False] * 5

    def watch(i: int, url: str) -> None:
        with httpx.Client(trust_env=False, timeout=30) as c:
            with c.stream("GET", f"{url}/api/v1/runs/{LIVE}/stream") as r:
                for line in r.iter_lines():
                    if line.startswith("data: "):
                        seen[i] += 1
        ended[i] = True

    with api_process(tmp_path, root) as (c, pid):
        url = str(c.base_url).rstrip("/")
        grower = threading.Thread(target=grow, daemon=True)
        grower.start()
        watchers = [threading.Thread(target=watch, args=(i, url), daemon=True) for i in range(5)]
        for w in watchers:
            w.start()
        deadline = time.monotonic() + 30
        while min(seen) < 6 and time.monotonic() < deadline:
            time.sleep(0.1)
        stop.set()
        grower.join(5)
        assert min(seen) >= 6, seen  # each stream took the folder's changes as they came
        assert vm_hwm_kib(pid) < 300 * 1024
        # SIGTERM: the open streams end, so uvicorn stops without its graceful timeout
        os.kill(pid, signal.SIGTERM)
        start = time.monotonic()
        for w in watchers:
            w.join(10)
        assert all(ended), ended
        assert time.monotonic() - start < 5
