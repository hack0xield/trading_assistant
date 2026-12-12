"""What `bt run`, `bt rerun` and the job child share: one run from request to stored folder, the
line printed for each run error, and the run index row (B4-jobs plan 1.8)."""

from __future__ import annotations

import os
import random
import sqlite3
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from backtester.adapters.mt5.client import BridgeClient, Mt5, Mt5Error
from backtester.adapters.mt5.profiles import ProfileError, load_profile_files
from backtester.adapters.mt5.terminal import BadBar, Mt5Terminal
from backtester.adapters.storage.catalog import SqliteCatalog
from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.adapters.storage.price_cache import ParquetPriceCache
from backtester.adapters.storage.run_files import RunFiles, RunReader
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.app.backtest import ReusedRun, RunError, RunRequest, RunResult, run_backtest
from backtester.app.engine import StrategyFailed
from backtester.domain.market.broker import BrokerProfile, format_time
from backtester.domain.runs.index import NotIndexable, index_row
from backtester.entrypoints import cli_data


def settings() -> tuple[str, Path]:
    """`MT5_BRIDGE_URL` and `BT_BROKERS_DIR`, with their defaults (plan 1.11)."""
    url = os.environ.get("MT5_BRIDGE_URL") or "http://mt5:8100"
    brokers = Path(os.environ.get("BT_BROKERS_DIR") or "brokers")
    return url, brokers


def env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name) or default)


def db_path() -> Path:
    return env_path("BT_DB_PATH", "data/db/backtester.sqlite3")


def execute(
    request: RunRequest,
    *,
    admit: Callable[[int, int], None] | None,
    loaded: Callable[[], None] | None,
    reuse: Callable[[list[str]], str | None] | None,
    progress: Callable[[str], None],
    zone: ZoneInfo | None,
    now: Callable[[], datetime],
    run_id: str,
) -> RunResult | ReusedRun:
    """Run the request on the stored settings. `run_backtest`'s errors pass through; use
    `error_text` for the line to show."""
    url, brokers = settings()
    profiles = load_profile_files(brokers)
    definitions = cli_data.load_definitions(cli_data.definitions_dir())
    catalog = SqliteCatalog(db_path())

    def terminal_for(profile: BrokerProfile) -> Mt5Terminal:
        return Mt5Terminal(Mt5(BridgeClient(url), profile))

    try:
        return run_backtest(
            request,
            profiles=profiles,
            catalog=catalog,
            cache=ParquetPriceCache(env_path("BT_CACHE_DIR", "data/price-cache")),
            terminal_for=terminal_for,
            runs=RunFiles(env_path("BT_RUNS_DIR", "runs")),
            now=now(),
            run_id=run_id,
            make_rng=random.Random,
            app_version=os.environ.get("APP_VERSION") or "dev",
            progress=progress,
            definitions=definitions,
            datasets=FileDatasetStore(cli_data.datasets_dir()),
            show_time=lambda t: format_time(t, zone),
            admit=admit,
            loaded=loaded,
            reuse=reuse,
        )
    finally:
        catalog.close()


def error_text(exc: BaseException, zone: ZoneInfo | None) -> str | None:
    """The text `bt` prints for a run error (exit 1), or None for an error that is not one of
    the run's. May hold several lines."""
    if isinstance(exc, StrategyFailed):  # B1-strategy-sdk AC-12, AC-13
        if exc.time_utc is None:
            return f"strategy {exc.type_id} failed in setup: {exc.error}"
        when = format_time(exc.time_utc, zone, seconds=False)
        return f"strategy {exc.type_id} failed at {when}: {exc.error}"
    if isinstance(exc, BadBar):
        when = format_time(exc.time_utc, zone, seconds=False)
        return f"bad bar from MT5: {exc.symbol} {exc.tf} {when}"
    if isinstance(exc, RunError | Mt5Error | ProfileError):
        return str(exc)
    return None


def add_to_index(run_id: str) -> None:
    """The run's `runs` row; a failure leaves the folder and says how to repair (AC-28, AC-29)."""
    reader = RunReader(env_path("BT_RUNS_DIR", "runs"))
    try:
        row = index_row(run_id, reader.record(run_id), reader.metrics(run_id))
        index = SqliteRunIndex(db_path())
        try:
            index.add(row)
        finally:
            index.close()
    except (sqlite3.Error, OSError, ValueError, NotIndexable):
        print("run stored but not indexed; run bt runs reindex", file=sys.stderr, flush=True)
