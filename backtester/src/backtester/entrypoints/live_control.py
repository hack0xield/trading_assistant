"""The request half of starting and stopping a live or signal run, shared by `bt live` and the
API (B3-live-launcher D-1). Both act on the run state in SQLite; the `live` service takes the
run or the stop request from it (B3-live-runner D-2). The waits take their clock, sleep and
monotonic timer, so tests don't wait.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from backtester.adapters.storage.live_runs import LiveRow, SqliteLiveRuns
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.ulid import new_run_id
from backtester.app.backtest import ProfileFile
from backtester.app.live import LiveRefused, LiveRequest, check_start
from backtester.app.ports import Catalog, OrderTerminal

__all__ = [
    "PAGE_SECONDS",
    "POLL_SECONDS",
    "TAKE_SECONDS",
    "LiveRefused",
    "NoLiveRun",
    "NotRunning",
    "NotTaken",
    "StartResult",
    "page_status",
    "start_run",
    "stop_run",
    "wait_until",
]

TAKE_SECONDS = 30.0  # the service takes a run or a stop request within this long (AC-8, AC-53)
# after the take, the run's folder exists within this long, else the start is "starting" (D-1)
PAGE_SECONDS = 60.0
POLL_SECONDS = 0.5


class NotTaken(Exception):
    """The live service did not take the run in `TAKE_SECONDS`; it was abandoned and will not
    start (`B3-live-runner` AC-8)."""

    def __init__(self, run_id: str) -> None:
        super().__init__(run_id)
        self.run_id = run_id


class NoLiveRun(Exception):
    """No live or signal run has this ID."""

    def __init__(self, run_id: str) -> None:
        super().__init__(run_id)
        self.run_id = run_id


class NotRunning(Exception):
    """The run is not `running`, so it takes no stop request (`B3-live-runner` AC-31)."""

    def __init__(self, run_id: str, status: str) -> None:
        super().__init__(run_id, status)
        self.run_id = run_id
        self.status = status


@dataclass(frozen=True)
class StartResult:
    """How a start ended: `opened` (the run's page exists), `starting` (the row is still
    `running` with no page after `PAGE_SECONDS`) or `failed` (the row or the page's record is
    `failed`; the row holds the error once it ended)."""

    outcome: Literal["opened", "starting", "failed"]
    row: LiveRow


def page_status(reader: RunReader) -> Callable[[str], str | None]:
    """The `status` in a run's `record.json`, None while the run has no readable record, so no
    page."""

    def status(run_id: str) -> str | None:
        if not reader.exists(run_id):
            return None
        try:
            return str(reader.record(run_id).get("status"))
        except (OSError, ValueError):
            return None

    return status


def wait_until(
    done: Callable[[], bool],
    seconds: float,
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
) -> bool:
    """True once `done()`, False after `seconds` without it."""
    start = monotonic()
    while True:
        if done():
            return True
        if monotonic() - start >= seconds:
            return False
        sleep(POLL_SECONDS)


def start_run(
    store: SqliteLiveRuns,
    request: LiveRequest,
    config: dict,
    *,
    terminal: OrderTerminal,
    catalog: Catalog,
    profiles: list[ProfileFile],
    page: Callable[[str], str | None],
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
) -> StartResult:
    """Check the start, create the run, wait for the service to take it, then up to
    `PAGE_SECONDS` for its page (`page(run_id)`, the record's status) or its failure. A run the
    live process refused before its folder gets a `failed` record before its row ends `failed`
    (live-start AC-6), so such a page waits for the row and its error (AC-7). Raises `LiveRefused`
    (nothing stored), `NotTaken` after the run was abandoned; `Mt5Unavailable` and `Mt5Error`
    pass through."""
    check_start(request, terminal, catalog, profiles)
    run_id = new_run_id()
    store.create(
        run_id,
        mode=request.mode,
        config=config,
        name=request.name,
        requester=request.requester,
        warmup_from=request.warmup_from.isoformat(),
        login=request.login,
        server=request.server,
        seed=request.seed,
        now=now(),
        signals=request.signals,
    )

    def taken() -> bool:
        row = store.get(run_id)
        return row is None or row.status != "starting"

    if not wait_until(taken, TAKE_SECONDS, sleep, monotonic) and store.abandon(run_id, now()):
        raise NotTaken(run_id)
    if store.get(run_id) is None:
        raise NoLiveRun(run_id)

    seen: tuple[LiveRow | None, str | None] = (None, None)

    def settled() -> bool:
        # The outcome uses the pair read here: reading row and page again could see a run that
        # failed in between with its page sealed `failed` but its row not yet ended, and no error.
        nonlocal seen
        row = store.get(run_id)
        if row is None or row.status != "running":
            seen = (row, page(run_id) if row is not None else None)
            return True
        status = page(run_id)
        seen = (row, status)
        return status is not None and status != "failed"

    wait_until(settled, PAGE_SECONDS, sleep, monotonic)
    row, status = seen
    if row is None:
        raise NoLiveRun(run_id)
    if row.status == "failed" or status == "failed":
        return StartResult("failed", row)
    if status is not None:
        return StartResult("opened", row)
    return StartResult("starting", row)


def stop_run(store: SqliteLiveRuns, run_id: str, keep_positions: bool, now: datetime) -> bool:
    """Store the run's stop request: True when this call stored it, False when one was already
    stored. Raises `NoLiveRun` and `NotRunning`."""
    row = store.get(run_id)
    if row is None:
        raise NoLiveRun(run_id)
    if row.status != "running":
        raise NotRunning(run_id, row.status)
    if store.request_stop(run_id, keep_positions, now):
        return True
    current = store.get(run_id)  # another stop may have stored its request since `row`
    if current is None or current.stop_requested_utc is None:
        raise NotRunning(run_id, current.status if current else "gone")
    return False
