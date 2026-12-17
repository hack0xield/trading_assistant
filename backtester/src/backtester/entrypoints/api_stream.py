"""`GET /api/v1/runs/{run_id}/stream`: the update stream of a run, for the web UI only, outside the
v1 contract and MCP (B3-live-view D-1, D-2, 7.1, 7.2).

It reads only what the run folder already holds: one message at once, another each time the live
runner rewrites `record.json` or `log.parquet`, a named `ping` event when nothing was sent for a
while, and the end after a message whose status is not `running`. The ping is an event, not a
comment, because `EventSource` hides comments, and the page reads silence as a lost connection
(AC-11). File reads run in the thread pool, so a stream never blocks the event loop.
"""

from __future__ import annotations

import asyncio
import signal
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from backtester.adapters.mt5.client import clean
from backtester.adapters.storage.live_runs import stop_requests
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.ulid import is_run_id
from backtester.entrypoints.api_jobs import Detail
from backtester.entrypoints.api_runs import (
    OFF_NOTE,
    OPEN_NOTE,
    POSITION_NOTE,
    STOP_NOTE,
    LogCountsOut,
    OpenPositionsOut,
    PositionOut,
)

POLL_S = 1.0  # how often the folder is checked for a change
PING_S = 5.0  # the longest time with nothing sent
PING = b"event: ping\ndata: \n\n"
HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


class StreamCountsOut(BaseModel):
    trades: int
    orders: int = Field(description="every order event, of every type")
    signals: int
    log: LogCountsOut = Field(description="log rows per level")


class RunStreamOut(BaseModel):
    """One `data:` message of the update stream: the run as its folder holds it now."""

    status: Literal["running", "stopped", "failed", "done"]
    error: str | None = Field(description="the error of a failed run, as logged")
    position: PositionOut | None = Field(description=POSITION_NOTE)
    open_positions: OpenPositionsOut | None = Field(description=OPEN_NOTE)
    terminal_off_since: str | None = Field(description=OFF_NOTE)
    stop_requested: str | None = Field(description=STOP_NOTE)
    end_utc: str = Field(description="the record's `period.end_utc`: the end of the last bar")
    counts: StreamCountsOut = Field(description="the rows the run's tables hold now")


class _EventStreamDoc(JSONResponse):
    """Only documents the messages' model under `text/event-stream` in OpenAPI, so the web UI's
    generated schema has the type; the handler answers a `StreamingResponse`."""

    media_type = "text/event-stream"


def uvicorn_exiting() -> bool:
    """Whether the uvicorn server of this process has been told to stop.

    uvicorn waits for open connections before its lifespan shutdown, so a stream can't learn of
    a shutdown from the app; it reads the flag of the server whose `handle_exit` holds SIGTERM.
    False when uvicorn runs off the main thread, which installs no handler.
    """
    server = getattr(signal.getsignal(signal.SIGTERM), "__self__", None)
    return bool(getattr(server, "should_exit", False))


def _message(state: dict) -> bytes:
    return b"data: " + RunStreamOut.model_validate(state).model_dump_json().encode() + b"\n\n"


def stream_router(
    reader: RunReader,
    db_path: Path | None = None,
    *,
    poll_s: float = POLL_S,
    ping_s: float = PING_S,
    exiting: Callable[[], bool] = uvicorn_exiting,
    wait: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> APIRouter:
    """The stream endpoint over the runs `reader` reads and the stop requests in the SQLite file
    `db_path`; `exiting`, `wait` and `clock` are injected for tests."""
    router = APIRouter(prefix="/api/v1/runs")

    def asked(run_id: str) -> str | None:
        return stop_requests(db_path, [run_id]).get(run_id) if db_path is not None else None

    def read(run_id: str) -> tuple[tuple, dict]:
        # The stamp first: a write after it shows as a change at the next check.
        stamp = reader.stream_stamp(run_id)
        state = reader.stream_state(run_id)
        return stamp, state | {
            "stop_requested": asked(run_id) if state["status"] == "running" else None
        }

    def moved(run_id: str, stamp: tuple, stop: str | None) -> bool:
        """Whether the run folder or its stop request differs from what was last sent."""
        return reader.stream_stamp(run_id) != stamp or asked(run_id) != stop

    async def events(run_id: str, stamp: tuple, state: dict) -> AsyncIterator[bytes]:
        yield _message(state)
        sent = clock()
        while state["status"] == "running" and not exiting():
            await wait(poll_s)
            try:
                changed = await run_in_threadpool(moved, run_id, stamp, state["stop_requested"])
                if changed:
                    stamp, state = await run_in_threadpool(read, run_id)
            except FileNotFoundError:  # the run was deleted meanwhile
                return
            if changed:
                yield _message(state)
                sent = clock()
            elif clock() - sent >= ping_s:
                yield PING
                sent = clock()

    @router.get(
        "/{run_id}/stream",
        response_class=_EventStreamDoc,
        response_model=RunStreamOut,
        responses={404: {"model": Detail, "description": "no such run"}},
    )
    async def stream_run(run_id: str) -> StreamingResponse:
        """The run's updates as server-sent events, each a `data:` line of one `RunStreamOut`:
        one at once, one after each change of the run folder (checked about every second),
        an `event: ping` after 5 s with nothing sent; the stream ends after a message whose
        `status` is not `running`, so an ended run gets one message (B3-live-view D-1)."""
        if not is_run_id(run_id):
            raise HTTPException(404, f"run not found: {clean(run_id)}")
        try:
            stamp, state = await run_in_threadpool(read, run_id)
        except FileNotFoundError:
            raise HTTPException(404, f"run not found: {clean(run_id)}") from None
        return StreamingResponse(
            events(run_id, stamp, state), media_type="text/event-stream", headers=HEADERS
        )

    return router
