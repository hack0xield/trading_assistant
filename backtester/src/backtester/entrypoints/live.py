"""The `live` service: runs every live and signal run, each in a child process of its own, like
`worker` does for jobs (B3-live-runner D-2, AC-35, AC-49, 7.3, 7.4, plan 1.5).

`python -m backtester.entrypoints.live` is the supervisor. On start, and each turn after, it
claims each `starting` row, starts a child for it (`run_live`), and starts a child for each
`running` row that has none (`resume_live`); a child that dies is started again after
`RESTART_S`. A child is `python -m backtester.entrypoints.live --run <run_id>`: it rebuilds the
run from its row, resumes it when its folder exists, and records how it ended. The supervisor
and the children log one JSON line per event to stderr, which `./logs.sh` shows (7.4). The
service takes no memory hold, since a live run never ends on its own (AC-49, D-10).
`python -m backtester.entrypoints.live --health` exits 0 while the heartbeat is under 60 s old.
On SIGTERM the supervisor passes the signal on and waits `STOP_GRACE_S` for its children, which
leave between two polls with their runs `running`, before it kills the rest; compose gives it
`stop_grace_period` for that.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from backtester.adapters.mt5.client import BridgeClient, Mt5, Mt5Error
from backtester.adapters.mt5.profiles import ProfileError, load_profile_files
from backtester.adapters.mt5.terminal import Mt5Terminal
from backtester.adapters.storage.catalog import SqliteCatalog
from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.adapters.storage.live_runs import LiveRow, SqliteLiveRuns
from backtester.adapters.storage.price_cache import ParquetPriceCache
from backtester.adapters.storage.run_files import LiveRunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.app.backtest import ProfileFile, RunError
from backtester.app.live import (
    EVENT_TYPE,
    LiveEnd,
    LiveRefused,
    LiveRequest,
    LiveRunState,
    RefusedStart,
    ResumableRunStore,
    RunIndexWriter,
    Standing,
    StopRequest,
    _run_profile,
    fail_stored,
    fail_unstarted,
    resume_live,
    run_live,
    stored_end,
)
from backtester.app.ports import Catalog
from backtester.domain.jobs.jobs import escape_controls
from backtester.domain.market.broker import BrokerProfile, iso_utc
from backtester.domain.runs.index import tier
from backtester.domain.strategy.config import ConfigError, UnknownType, parse_config
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.entrypoints import cli_data, cli_runs, run_exec

TICK_S = 0.5
HEARTBEAT_S = 10.0
HEALTHY = timedelta(seconds=60)
RESTART_S = 5.0  # a child that died is started again after this long
STOP_GRACE_S = 20.0  # how long a stopping service waits for its children (compose gives 30 s)


class Child(Protocol):
    """What the service needs of a child process; `subprocess.Popen` fits."""

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float | None = None) -> int: ...


def spawn_child(run_id: str) -> Child:
    """The run's child; its stdout and stderr are the service's."""
    return subprocess.Popen([sys.executable, "-m", "backtester.entrypoints.live", "--run", run_id])


def json_log(line: dict) -> None:
    stamped = {"time": iso_utc(datetime.now(UTC)), **line}
    print(json.dumps(stamped), file=sys.stderr, flush=True)


class LiveService:
    """The supervisor: one child per active run, none for a run that ended."""

    def __init__(
        self,
        store: SqliteLiveRuns,
        spawn: Callable[[str], Child],
        now: Callable[[], datetime],
        monotonic: Callable[[], float],
        *,
        log: Callable[[dict], None] = json_log,
    ) -> None:
        self._store = store
        self._spawn = spawn
        self._now = now
        self._monotonic = monotonic
        self._log = log
        self._children: dict[str, Child] = {}
        self._retry_at: dict[str, float] = {}
        self._beat_at: float | None = None

    def tick(self) -> None:
        """One turn: heartbeat, children that ended, then children for runs that have none."""
        mono = self._monotonic()
        if self._beat_at is None or mono - self._beat_at >= HEARTBEAT_S:
            self._store.heartbeat(self._now())
            self._beat_at = mono
        for run_id, child in list(self._children.items()):
            code = child.poll()
            if code is None:
                continue
            del self._children[run_id]
            row = self._store.get(run_id)
            if row is not None and row.status in ("starting", "running"):
                self._retry_at[run_id] = mono + RESTART_S
                self._log({"event": "live_run_process_died", "run_id": run_id, "exit_code": code})
        for row in self._store.active():
            if row.run_id not in self._children and self._retry_at.get(row.run_id, 0.0) <= mono:
                self._begin(row)

    def _begin(self, row: LiveRow) -> None:
        resumed = row.status == "running"
        if not resumed and not self._store.claim(row.run_id, self._now()):
            return  # abandoned meanwhile (AC-8)
        self._retry_at.pop(row.run_id, None)
        self._children[row.run_id] = self._spawn(row.run_id)
        self._log(
            {"event": "live_run_resumed" if resumed else "live_run_started"}
            | {"run_id": row.run_id, "mode": row.mode, "magic": row.magic}
        )

    def stop(self) -> None:
        """Ask every child to end (SIGTERM), kill those still there after `STOP_GRACE_S`, and
        leave their runs `running`, so the next start resumes them."""
        children = list(self._children.values())
        for child in children:
            child.terminate()
        deadline = self._monotonic() + STOP_GRACE_S
        for child in children:
            try:
                child.wait(timeout=max(0.0, deadline - self._monotonic()))
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5.0)
        self._children.clear()


def state_from_row(row: LiveRow, web_base_url: str | None) -> LiveRunState:
    """The run as its row holds it (AC-35): strategy, mode, requester, start time, warm-up start.
    Raises what `parse_config` raises for a config that is no longer valid."""
    # A live row stores no Costs (B3-live-launcher D-8); an older one's are not checked.
    parsed = parse_config(row.config, STRATEGY_TYPES, live=row.mode == "live")
    assert row.started_utc is not None
    request = LiveRequest(
        parsed.config,
        parsed.params,
        parsed.strategy,
        "signal" if row.mode == "signal" else "live",
        date.fromisoformat(row.warmup_from),
        row.login,
        row.server,
        name=row.name,
        requester=row.requester,
        seed=row.seed,
        signals=row.signals,
    )
    link = None if web_base_url is None else f"{web_base_url}/runs/{row.run_id}"
    return LiveRunState(row.run_id, row.magic, request, row.started_utc, link)


class IndexStanding:
    """`StrategyRuns` over the run index: a strategy name's tier as `GET /api/v1/strategies`
    gives it (`BT_TIER_N`) and its newest backtest, linked under `WEB_BASE_URL` when it is set
    (B3-live-events AC-19, D-6)."""

    def __init__(self, index: SqliteRunIndex, tier_n: int, web_base_url: str | None) -> None:
        self._index, self._tier_n, self._web = index, tier_n, web_base_url

    def standing(self, type_: str, name: str) -> Standing:
        count = self._index.counts().get((type_, name), 0)
        run_id = self._index.newest_backtest(type_, name)
        link = None if run_id is None or self._web is None else f"{self._web}/runs/{run_id}"
        return Standing(tier(count, self._tier_n), run_id, link)


Runner = Callable[[LiveRunState, Callable[[], StopRequest | None]], LiveEnd]


def _failed_event(row: LiveRow, error: str, link: str | None, now: datetime) -> dict:
    """AC-48: the `failed` event of a run that never got as far as storing one."""
    return {
        "type": EVENT_TYPE,
        "time_utc": iso_utc(now),
        "job_id": None,
        "run_id": row.run_id,
        "requester": row.requester,
        "data": {
            "status": "failed",
            "mode": row.mode,
            "strategy": {"type": str(row.config.get("type")), "name": row.name},
            "link": link,
            "error": error,
        },
    }


def fail_run(
    row: LiveRow,
    error: str,
    *,
    store: SqliteLiveRuns,
    runs_root: Path,
    files: ResumableRunStore,
    index: RunIndexWriter,
    link: str | None,
    now: datetime,
    log: Callable[[dict], None] = json_log,
    profiles: Sequence[ProfileFile] = (),
    catalog: Catalog | None = None,
    app_version: str = "dev",
) -> int:
    """End `failed` a run that cannot go on (its config, profile or history is refused): its
    folder and index row, then its row and event, so a caller that sees the row `failed` finds
    the run's page (D-1, AC-33; live-start AC-6). A run with no folder gets one, its record built
    from the row and what `profiles` and `catalog` resolve. A folder that ended already ends the
    row as it says, with no new event. A live run that ran is not closed out, so its error says
    so (cf. AC-32, AC-40). Returns 0."""
    text = escape_controls(error)
    if not (runs_root / row.run_id).is_dir():
        assert row.started_utc is not None  # a claimed run (`run_child`)
        refused = RefusedStart(
            row.run_id, row.mode, row.config, row.name, row.requester, row.seed, row.login,
            row.server, row.warmup_from, row.started_utc, row.magic, row.signals,
        )  # fmt: skip
        end = fail_unstarted(
            refused, text, types=STRATEGY_TYPES, profiles=profiles, catalog=catalog, runs=files,
            index=index, app_version=app_version, now=now,
        )  # fmt: skip
    else:
        stored = files.load(row.run_id)
        ended = stored_end(stored.record)
        if ended is not None:
            store.finish(row.run_id, ended.status, ended.error, ended.ended_utc or now)
            return 0
        if row.mode == "live":
            text += (
                f"; its MT5 orders and positions (magic {row.magic}) were not cancelled or closed"
            )
        end = fail_stored(stored, row.run_id, text, runs=files, index=index, now=now)
    if store.finish(row.run_id, end.status, end.error, now):
        store.add(_failed_event(row, text, link, now))
    log({"event": "live_run_ended", "run_id": row.run_id, "mode": row.mode, "status": "failed"})
    return 0


def run_child(
    run_id: str,
    store: SqliteLiveRuns,
    runs_root: Path,
    *,
    start: Runner,
    resume: Runner,
    now: Callable[[], datetime],
    web_base_url: str | None,
    files: ResumableRunStore,
    index: RunIndexWriter,
    log: Callable[[dict], None] = json_log,
    profiles: Sequence[ProfileFile] = (),
    catalog: Catalog | None = None,
    app_version: str = "dev",
) -> int:
    """Run one run to its end and record it; 0 once the run ended `stopped` or `failed`. A
    terminal that does not answer, or a bug, ends the process nonzero with the run still
    `running`, so the supervisor starts it again (AC-35). `files` and `index` are the run
    folders and the run index, and `profiles`, `catalog` and `app_version` what its record is
    built from, for a run that fails before it runs (live-start AC-6)."""
    row = store.get(run_id)
    if row is None or row.status != "running":
        return 0  # ended or abandoned meanwhile
    link = None if web_base_url is None else f"{web_base_url}/runs/{run_id}"

    def refused(error: str) -> int:
        return fail_run(
            row, error, store=store, runs_root=runs_root, files=files, index=index, link=link,
            now=now(), log=log, profiles=profiles, catalog=catalog, app_version=app_version,
        )  # fmt: skip

    try:
        state = state_from_row(row, web_base_url)
    except (ConfigError, UnknownType) as e:
        return refused(f"the run's config is not valid: {e}")

    def stop_requested() -> StopRequest | None:
        stop = store.stop_request(run_id)
        if stop is not None:
            store.stop_taken(run_id, now())  # AC-53
        return stop

    go = resume if (runs_root / run_id).is_dir() else start
    try:
        end = go(state, stop_requested)
    except (LiveRefused, RunError, ProfileError) as e:
        return refused(str(e))
    store.finish(run_id, end.status, end.error, end.ended_utc or now())
    return 0


def _web_base_url() -> str | None:
    value = (os.environ.get("WEB_BASE_URL") or "").rstrip("/")
    return value or None


def health(store: SqliteLiveRuns, now: datetime) -> int:
    """0 while the heartbeat is under 60 s old."""
    beat = store.last_heartbeat()
    return 0 if beat is not None and now - beat < HEALTHY else 1


def sleep_or_end(ending: threading.Event) -> Callable[[float], None]:
    """A run's sleep between polls that ends the process once `ending` is set (SIGTERM), so a
    child leaves between two polls with its run `running` (AC-35)."""

    def sleep(seconds: float) -> None:
        if ending.wait(seconds):
            raise SystemExit(128 + signal.SIGTERM)

    return sleep


def _child_main(run_id: str) -> int:
    ending = threading.Event()
    signal.signal(signal.SIGTERM, lambda signum, frame: ending.set())
    url, brokers = run_exec.settings()
    db = run_exec.db_path()
    store = SqliteLiveRuns(db)
    catalog = SqliteCatalog(db)
    index = SqliteRunIndex(db)
    try:
        return _child(run_id, url, brokers, store, catalog, index, ending)
    finally:
        index.close()
        catalog.close()
        store.close()


def _child(
    run_id: str,
    url: str,
    brokers: Path,
    store: SqliteLiveRuns,
    catalog: SqliteCatalog,
    index: SqliteRunIndex,
    ending: threading.Event,
) -> int:
    row = store.get(run_id)
    if row is None or row.status != "running":
        return 0
    runs_root = run_exec.env_path("BT_RUNS_DIR", "runs")
    files = LiveRunFiles(runs_root)
    web = _web_base_url()
    profiles = load_profile_files(brokers)
    app_version = os.environ.get("APP_VERSION") or "dev"
    try:
        profile = _run_profile(row.login, row.server, catalog, profiles)
    except LiveRefused as e:
        link = None if web is None else f"{web}/runs/{run_id}"
        return fail_run(
            row, str(e), store=store, runs_root=runs_root, files=files, index=index, link=link,
            now=datetime.now(UTC), profiles=profiles, catalog=catalog, app_version=app_version,
        )  # fmt: skip
    client = BridgeClient(url)

    def terminal_for(p: BrokerProfile) -> Mt5Terminal:
        return Mt5Terminal(Mt5(client, p))

    ports: Mapping[str, object] = {
        "profiles": profiles,
        "catalog": catalog,
        "cache": ParquetPriceCache(run_exec.env_path("BT_CACHE_DIR", "data/price-cache")),
        "terminal_for": terminal_for,
        "orders": Mt5(client, profile),
        "runs": files,
        "index": index,
        "events": store,
        "strategies": IndexStanding(index, cli_runs.tier_n(), web),
        "definitions": cli_data.load_definitions(cli_data.definitions_dir()),
        "datasets": FileDatasetStore(cli_data.datasets_dir()),
        "make_rng": random.Random,
        "app_version": app_version,
        "now": lambda: datetime.now(UTC),
        "sleep": sleep_or_end(ending),
        "log": json_log,
        "retry_on": (Mt5Error,),  # real bugs reach the supervisor's restart (AC-38)
    }

    def runner(use_case: Callable[..., LiveEnd]) -> Runner:
        def call(state: LiveRunState, stop_requested: Callable[[], StopRequest | None]) -> LiveEnd:
            return use_case(state, stop_requested=stop_requested, **ports)

        return call

    return run_child(
        run_id,
        store,
        runs_root,
        start=runner(run_live),
        resume=runner(resume_live),
        now=lambda: datetime.now(UTC),
        web_base_url=web,
        files=files,
        index=index,
        profiles=profiles,
        catalog=catalog,
        app_version=app_version,
    )


def main(
    argv: list[str] | None = None,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    monotonic: Callable[[], float] = time.monotonic,
    spawn: Callable[[str], Child] = spawn_child,
) -> int:
    parser = argparse.ArgumentParser(prog="live", description="Runs live and signal runs.")
    parser.add_argument("--health", action="store_true", help="exit 0 while the loop is alive")
    parser.add_argument("--run", help="(internal) run this run's child process")
    args = parser.parse_args(argv)
    if args.run:
        return _child_main(args.run)
    store = SqliteLiveRuns(run_exec.db_path())
    if args.health:
        try:
            return health(store, now())
        finally:
            store.close()
    stopping = threading.Event()
    signal.signal(signal.SIGTERM, lambda signum, frame: stopping.set())
    service = LiveService(store, spawn, now, monotonic)
    json_log({"event": "live_service_started"})
    try:
        while not stopping.is_set():
            service.tick()
            stopping.wait(TICK_S)
    finally:
        service.stop()
        store.close()
        json_log({"event": "live_service_stopped"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
