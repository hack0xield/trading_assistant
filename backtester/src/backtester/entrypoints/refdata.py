"""The `refdata` service: the daily instrument specs snapshot (B1-reference-data AC-38, AC-39,
AC-52, D-7, D-13, plan 1.13).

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

from backtester.adapters.mt5.client import BridgeClient, Mt5, Mt5Error, clean
from backtester.adapters.mt5.profiles import ProfileError, load_profiles
from backtester.adapters.mt5.terminal import Mt5Terminal
from backtester.adapters.storage.catalog import SqliteCatalog
from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.app.datasets import ProfileNotFound, account_profile
from backtester.app.snapshot_schedule import next_attempt
from backtester.app.specs import SPECS, AccountMismatch, check_account, snapshot_specs
from backtester.domain.market.broker import BrokerProfile, iso_utc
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

    def attempt(self, now: datetime) -> bool:
        """One snapshot and its log line; True when it succeeded."""
        try:
            terminal = Mt5Terminal(Mt5(BridgeClient(self.bridge_url), self.profile))
            check_account(terminal, self.login, self.server)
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
        if SPECS not in definitions:
            raise Unusable(f"unknown dataset: {SPECS}")
        catalog = SqliteCatalog(cli._db_path())
        profile = account_profile(login, server, load_profiles(brokers), catalog, now)
    except (cli_data.DataError, ProfileError, ProfileNotFound, sqlite3.Error, OSError) as e:
        raise Unusable(clean(str(e))) from e
    store = FileDatasetStore(cli_data.datasets_dir())
    return Service(profile, login, server, url, definitions[SPECS], store, catalog)


def serve(
    service: Service,
    now: Callable[[], datetime],
    stop: threading.Event,
    max_attempts: int | None = None,
    wait: Callable[[float], bool] | None = None,
) -> None:
    """Snapshots on schedule until `stop` is set (or `max_attempts`, for tests). `wait(seconds)`
    returns True when the service should stop; by default it waits on `stop`."""
    wait = wait or stop.wait
    last_success = service.catalog.last_snapshot(service.profile.id)
    last_failure: datetime | None = None
    attempts = 0
    while not stop.is_set() and (max_attempts is None or attempts < max_attempts):
        at = next_attempt(now(), last_success, last_failure)
        seconds = (at - now()).total_seconds()
        if seconds > 0 and wait(seconds):
            return
        t = now()
        attempts += 1
        if service.attempt(t):
            last_success, last_failure = t, None
        else:
            last_failure = t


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
