"""`bt live start|stop|list` (B3-live-runner AC-1, AC-2, AC-8, AC-9, AC-31, AC-34, AC-53, 9.2).

The commands act on the run state in SQLite; the `live` service starts, resumes and stops the
runs from it (D-2). The waits take their clock, sleep and monotonic timer, so tests don't wait.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TextIO
from zoneinfo import ZoneInfo

from backtester.adapters.mt5.client import (
    CONNECT_TIMEOUT,
    DEFAULT_READ_TIMEOUT,
    READ_TIMEOUTS,
    BridgeClient,
    Mt5,
    clean,
)
from backtester.adapters.mt5.profiles import load_profile_files
from backtester.adapters.storage.catalog import SqliteCatalog
from backtester.adapters.storage.live_runs import LiveRow, SqliteLiveRuns
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.ulid import is_run_id, new_run_id
from backtester.app.live import (
    STOP_SECONDS,
    LiveRefused,
    LiveRequest,
    _run_profile,
    check_start,
)
from backtester.domain.market.broker import format_time
from backtester.domain.strategy.config import ParsedConfig

DEFAULT_WARMUP_DAYS = 90
TAKE_SECONDS = 30.0  # the service takes a run or a stop request within this long (AC-8, AC-53)
# A stop ends within this long of being taken: the run tries its cancels and closes for 60 s
# (AC-32) and starts none after that, but a bridge that does not answer can still hold one
# close and the read after it (orders, positions and deals) for their timeouts, which is longer
# than a read begun just before the 60 s; then the run writes and seals its folder and ends its
# row, which the margin covers.
END_SECONDS = (
    STOP_SECONDS.total_seconds()
    + CONNECT_TIMEOUT
    + READ_TIMEOUTS["close"]
    + 3 * (CONNECT_TIMEOUT + DEFAULT_READ_TIMEOUT)
    + 30.0
)
POLL_SECONDS = 0.5
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class LiveError(Exception):
    """A refusal or failure of a `bt live` command: one message, exit 1."""


@dataclass(frozen=True)
class LiveContext:
    now: Callable[[], datetime]
    sleep: Callable[[float], None]
    monotonic: Callable[[], float]
    out: TextIO
    zone: ZoneInfo | None
    db_path: Path
    runs_dir: Path
    bridge_url: str
    brokers: Path
    base_url: str | None
    read_config: Callable[[str], tuple[object, ParsedConfig]]
    account: Callable[[], tuple[int, str]]


def add_parser(groups: argparse._SubParsersAction) -> None:
    live = groups.add_parser("live", help="start, stop and list live and signal runs")
    commands = live.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start", help="start a run on the live service")
    start.add_argument("config", help="strategy config, strategies/<type>/<name>.json")
    start.add_argument("--mode", required=True, choices=["live", "signal"])
    start.add_argument(
        "--from",
        dest="from_day",
        help=f"first warm-up day, YYYY-MM-DD (default {DEFAULT_WARMUP_DAYS} days before now)",
    )
    start.add_argument(
        "--signals",
        action="store_true",
        help="send signal events to agents (a signal run always does)",
    )
    stop = commands.add_parser("stop", help="stop a running run")
    stop.add_argument("run_id")
    stop.add_argument(
        "--keep-positions", action="store_true", help="leave the run's MT5 positions open"
    )
    commands.add_parser("list", help="list the running live and signal runs")


def _wait(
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


def _warmup_from(value: str | None, today: date) -> date:
    """`--from`, or 90 days before the start; it must be a date before the start (AC-9)."""
    if value is None:
        return today - timedelta(days=DEFAULT_WARMUP_DAYS)
    try:
        if not _DAY.match(value):
            raise ValueError
        day = date.fromisoformat(value)
    except ValueError:
        raise LiveError(f"--from must be a date, YYYY-MM-DD, not {clean(value)}") from None
    if day >= today:
        raise LiveError(f"--from {value} must be before the start, {today.isoformat()}")
    return day


def _link(ctx: LiveContext, run_id: str) -> str | None:
    return None if ctx.base_url is None else f"{ctx.base_url}/runs/{run_id}"


def _start(args: argparse.Namespace, ctx: LiveContext, store: SqliteLiveRuns) -> int:
    data, parsed = ctx.read_config(args.config)
    now = ctx.now()
    warmup = _warmup_from(args.from_day, now.date())
    login, server = ctx.account()
    name = Path(args.config).name.removesuffix(".json")
    request = LiveRequest(
        parsed.config,
        parsed.params,
        parsed.strategy,
        args.mode,
        warmup,
        login,
        server,
        name=name,
        signals=args.signals,
    )
    catalog = SqliteCatalog(ctx.db_path)
    try:
        profiles = load_profile_files(ctx.brokers)
        profile = _run_profile(login, server, catalog, profiles)
        terminal = Mt5(BridgeClient(ctx.bridge_url), profile)
        try:
            check_start(request, terminal, catalog, profiles)
        except LiveRefused as e:
            raise LiveError(clean(str(e))) from e
    finally:
        catalog.close()
    run_id = new_run_id()
    assert isinstance(data, dict)
    store.create(
        run_id,
        mode=args.mode,
        config=data,
        name=name,
        requester=request.requester,
        warmup_from=warmup.isoformat(),
        login=login,
        server=server,
        seed=request.seed,
        now=now,
        signals=args.signals,
    )

    def taken() -> bool:
        row = store.get(run_id)
        return row is None or row.status != "starting"

    if not _wait(taken, TAKE_SECONDS, ctx.sleep, ctx.monotonic) and store.abandon(
        run_id, ctx.now()
    ):
        raise LiveError(
            f"the live service is not running: it did not take run {run_id} within "
            f"{TAKE_SECONDS:.0f} s, so the run will not start"
        )
    row = store.get(run_id)
    if row is None or row.status != "running":
        status = "missing" if row is None else row.status
        error = f": {clean(row.error)}" if row is not None and row.error else ""
        raise LiveError(f"run {run_id} did not start, it is {status}{error}")
    print(f"run: {run_id}", file=ctx.out)
    link = _link(ctx, run_id)
    print(f"link: {link}" if link else "no run link, WEB_BASE_URL is not set", file=ctx.out)
    return 0


def _left(ctx: LiveContext, run_id: str) -> list[str]:
    """The log lines of the MT5 orders and positions the run could not close, and the line of a
    stop that could not read them (`live.not_read_text`) (AC-32)."""
    try:
        raw = RunReader(ctx.runs_dir).log_json(run_id, "warning", 0, 500)
        rows = json.loads(raw)["log"]
    except (OSError, ValueError, KeyError):
        return []
    return [str(r["message"]) for r in rows if "not closed:" in str(r.get("message"))]


def _stop(args: argparse.Namespace, ctx: LiveContext, store: SqliteLiveRuns) -> int:
    run_id = args.run_id
    if not is_run_id(run_id):
        raise LiveError(f"{clean(run_id)} is not a run ID")
    row = store.get(run_id)
    if row is None:
        raise LiveError(f"no live or signal run {run_id}")
    if row.status != "running":
        raise LiveError(f"run {run_id} is {row.status}, not running")
    if not store.request_stop(run_id, args.keep_positions, ctx.now()) and (
        row.stop_requested_utc is None
    ):
        current = store.get(run_id)
        raise LiveError(f"run {run_id} is {current.status if current else 'gone'}, not running")

    def taken() -> bool:
        current = store.get(run_id)
        return current is None or current.stop_taken_utc is not None or current.status != "running"

    if not _wait(taken, TAKE_SECONDS, ctx.sleep, ctx.monotonic):
        raise LiveError(
            f"the live service is not running: it did not take the stop request for run "
            f"{run_id} within {TAKE_SECONDS:.0f} s; the request is kept"
        )

    def ended() -> bool:
        current = store.get(run_id)
        return current is None or current.status != "running"

    if not _wait(ended, END_SECONDS, ctx.sleep, ctx.monotonic):
        raise LiveError(f"run {run_id} did not end within {END_SECONDS:.0f} s of the stop")
    final = store.get(run_id)
    assert final is not None
    left = _left(ctx, run_id)
    if final.status == "failed":
        raise LiveError(f"run {run_id} failed: {clean(final.error or 'no error recorded')}")
    if left:
        raise LiveError(
            f"run {run_id} stopped, but left on MT5: " + "; ".join(clean(x) for x in left)
        )
    print(f"run {run_id} {final.status}", file=ctx.out)
    return 0


def _line(row: LiveRow, ctx: LiveContext) -> str:
    started = "-" if row.started_utc is None else format_time(row.started_utc, ctx.zone)
    link = _link(ctx, row.run_id)
    kind = clean(str(row.config.get("type", "?")))
    return (
        f"{row.run_id}  {kind}/{clean(row.name) or '-'}  {row.mode}  {clean(row.requester)}  "
        f"{started}" + (f"  {link}" if link else "")
    )


def _list(ctx: LiveContext, store: SqliteLiveRuns) -> int:
    rows = [r for r in store.active() if r.status == "running"]
    if not rows:
        print("no running live or signal runs", file=ctx.out)
    for row in rows:
        print(_line(row, ctx), file=ctx.out)
    return 0


def run(args: argparse.Namespace, ctx: LiveContext) -> int:
    store = SqliteLiveRuns(ctx.db_path)
    try:
        if args.command == "start":
            return _start(args, ctx, store)
        if args.command == "stop":
            return _stop(args, ctx, store)
        return _list(ctx, store)
    finally:
        store.close()
