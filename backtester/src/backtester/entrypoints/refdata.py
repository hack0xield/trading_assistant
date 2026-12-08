"""The `refdata` service: the daily instrument specs snapshot (B1-reference-data AC-38, AC-39,
AC-52, D-7, D-13, plan 1.13), then the trading calendar rebuild once the last ended month is not
covered (B1-market-data AC-45, AC-46, D-10, plan 1.12).

`python -m backtester.entrypoints.refdata` runs the loop; `--health` exits 0 only when a snapshot
of the account's broker profile succeeded within the last 25 h. One JSON line per attempt goes to
stdout. The process exits 1 when it can't do its job at all (an unusable setting, no broker
profile, a database it can't open), so the restart policy acts; a failed snapshot is retried.
"""

from __future__ import annotations

import json
import signal
import sqlite3
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backtester.adapters.mt5.client import BridgeClient, Mt5, Mt5Error, clean
from backtester.adapters.mt5.profiles import ProfileError, load_profiles
from backtester.adapters.mt5.terminal import BadBar, Mt5Terminal
from backtester.adapters.storage.catalog import SqliteCatalog
from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.adapters.storage.price_cache import ParquetPriceCache
from backtester.app.datasets import ProfileNotFound, account_profile, latest
from backtester.app.infer_calendar import CALENDAR, infer_calendar
from backtester.app.snapshot_schedule import calendar_due, next_attempt, next_rebuild
from backtester.app.specs import SPECS, AccountMismatch, check_account, snapshot_specs
from backtester.domain.market.broker import BrokerProfile, iso_utc
from backtester.domain.refdata.calendar import calendar_last_day
from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.refdata.rows import RowErrors
from backtester.entrypoints import cli, cli_data

HEALTHY_WITHIN = timedelta(hours=25)  # AC-52, D-13


def log(event: str, now: datetime, **fields: object) -> None:
    line = {"time": iso_utc(now), "event": event} | fields
    print(json.dumps(line, ensure_ascii=False), flush=True)


class Unusable(Exception):
    """The service can't do its job at all; it exits 1."""


@dataclass
class Service:
    profile: BrokerProfile
    login: int
    server: str
    bridge_url: str
    definition: DatasetDefinition
    store: FileDatasetStore
    catalog: SqliteCatalog
    calendar_definition: DatasetDefinition
    cache_dir: Path

    def terminal(self) -> Mt5Terminal:
        """A terminal checked against the target's account (ARCH-3.10)."""
        terminal = Mt5Terminal(Mt5(BridgeClient(self.bridge_url), self.profile))
        check_account(terminal, self.login, self.server)
        return terminal

    def calendar_due(self, now: datetime) -> bool:
        """True also when the store can't be read, so `rebuild` meets the error and logs it."""
        try:
            info = latest(self.store, CALENDAR, self.profile.id)
        except (OSError, ValueError):
            return True
        rule = self.profile.server_time
        last_day = None if info is None else calendar_last_day(info.last_utc, rule)
        return calendar_due(last_day, rule, now)

    def rebuild(self, now: datetime) -> bool:
        """One calendar rebuild and its log line; True when it stored or kept a version."""
        checked: list[Mt5Terminal] = []

        def terminal() -> Mt5Terminal:
            if not checked:
                checked.append(self.terminal())
            return checked[0]

        try:
            outcome = infer_calendar(
                self.profile,
                terminal,
                ParquetPriceCache(self.cache_dir),
                self.store,
                self.calendar_definition,
                now,
                lambda line: None,
                iso_utc,
            )
        # ValueError: a cached month that is not Parquet (pyarrow's ArrowInvalid) or bars out of
        # order; the service logs it and retries instead of exiting.
        except (
            Mt5Error,
            AccountMismatch,
            BadBar,
            RowErrors,
            OSError,
            ValueError,
            sqlite3.Error,
        ) as e:
            text = "; ".join(e.lines()) if isinstance(e, RowErrors) else str(e)
            log("calendar", now, profile=self.profile.id, outcome="failed", error=clean(text))
            return False
        if outcome is None:
            text = f"no M1 bars for any symbol of broker profile {self.profile.id}"
            log("calendar", now, profile=self.profile.id, outcome="failed", error=text)
            return False
        log(
            "calendar",
            now,
            profile=self.profile.id,
            outcome="unchanged" if outcome.unchanged else "stored",
            version=outcome.info.number,
        )
        return True

    def attempt(self, now: datetime) -> bool:
        """One snapshot and its log line; True when it succeeded."""
        try:
            terminal = self.terminal()
            outcome = snapshot_specs(self.profile, terminal, self.store, self.definition, now)
            self.catalog.snapshot_succeeded(self.profile.id, now)
        except (Mt5Error, AccountMismatch, RowErrors, OSError, sqlite3.Error) as e:
            text = "; ".join(e.lines()) if isinstance(e, RowErrors) else str(e)
            log("snapshot", now, profile=self.profile.id, outcome="failed", error=clean(text))
            return False
        log(
            "snapshot",
            now,
            profile=self.profile.id,
            outcome="unchanged" if outcome.unchanged else "stored",
            version=outcome.info.number,
        )
        return True


def setup(now: datetime) -> Service:
    """Reads every setting and opens the database; raises `Unusable`."""
    try:
        login, server = cli_data.account_from_env()
        url, brokers = cli.settings()
        definitions = cli_data.load_definitions(cli_data.definitions_dir())
        for name in (SPECS, CALENDAR):
            if name not in definitions:
                raise Unusable(f"unknown dataset: {name}")
        catalog = SqliteCatalog(cli._db_path())
        profile = account_profile(login, server, load_profiles(brokers), catalog, now)
    except (cli_data.DataError, ProfileError, ProfileNotFound, sqlite3.Error, OSError) as e:
        raise Unusable(clean(str(e))) from e
    store = FileDatasetStore(cli_data.datasets_dir())
    cache_dir = cli._env_path("BT_CACHE_DIR", "data/price-cache")
    return Service(
        profile,
        login,
        server,
        url,
        definitions[SPECS],
        store,
        catalog,
        definitions[CALENDAR],
        cache_dir,
    )


def serve(
    service: Service,
    now: Callable[[], datetime],
    stop: threading.Event,
    max_attempts: int | None = None,
    wait: Callable[[float], bool] | None = None,
) -> None:
    """Snapshots on schedule until `stop` is set (or `max_attempts`, for tests). After each
    successful snapshot the calendar is rebuilt when due; a failed rebuild is retried every 15 min
    while that UTC day lasts and the calendar is still due (B1-market-data AC-45, AC-46). An
    attempt is a snapshot or a rebuild retry. `wait(seconds)` returns True when the service
    should stop; by default it waits on `stop`."""
    wait = wait or stop.wait
    last_success = service.catalog.last_snapshot(service.profile.id)
    last_failure: datetime | None = None
    rebuild_failure: datetime | None = None
    attempts = 0
    while not stop.is_set() and (max_attempts is None or attempts < max_attempts):
        at = next_attempt(now(), last_success, last_failure)
        retry = None if rebuild_failure is None else next_rebuild(rebuild_failure)
        is_retry = retry is not None and retry < at
        if retry is not None and is_retry:
            at = retry
        seconds = (at - now()).total_seconds()
        if seconds > 0 and wait(seconds):
            return
        t = now()
        attempts += 1
        if is_retry:
            rebuild_failure = None
        elif service.attempt(t):
            last_success, last_failure, rebuild_failure = t, None, None
        else:
            last_failure = t
            continue
        if service.calendar_due(t) and not service.rebuild(t):
            # Retries count from the end of the rebuild and stay on the UTC day whose snapshot
            # succeeded (AC-45, AC-46, spec 6.21).
            end = now()
            rebuild_failure = end if end.date() == t.date() else None


def health(now: datetime) -> int:
    """0 only when the account's profile has a snapshot within 25 h (AC-52)."""
    try:
        service = setup(now)
    except Unusable:
        return 1
    last = service.catalog.last_snapshot(service.profile.id)
    service.catalog.close()
    return 0 if last is not None and now - last <= HEALTHY_WITHIN else 1


def main(argv: list[str] | None = None, now: Callable[[], datetime] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    clock = now or (lambda: datetime.now(UTC))
    if args == ["--health"]:
        return health(clock())
    if args:
        print("usage: python -m backtester.entrypoints.refdata [--health]", file=sys.stderr)
        return 2
    try:
        service = setup(clock())
    except Unusable as e:
        log("start", clock(), outcome="failed", error=str(e))
        return 1
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda signum, frame: stop.set())
    log("start", clock(), profile=service.profile.id)
    try:
        serve(service, clock, stop)
    finally:
        service.catalog.close()
    log("stop", clock())
    return 0


if __name__ == "__main__":
    sys.exit(main())
