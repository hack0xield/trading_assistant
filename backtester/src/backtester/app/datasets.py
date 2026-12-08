"""Dataset use cases: storing a new version (B1-reference-data AC-5, AC-11, AC-12, AC-13)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from backtester.app.ports import Catalog, DatasetStore, VersionInfo
from backtester.domain.market.broker import BrokerProfile, ServerTimeRule
from backtester.domain.refdata.asof import AsOfDataset
from backtester.domain.refdata.calendar import CalendarAsOf, calendar_last_day
from backtester.domain.refdata.definition import DatasetDefinition, definition_sha256
from backtester.domain.refdata.rows import Row, canonical, rows_sha256
from backtester.domain.strategy.config import dataset_ref

GLOBAL = "global"
CALENDAR = "trading_calendar"
SPECS = "instrument_specs"
# What builds a dataset that has no version (B1-market-data AC-43, AC-44, D-11).
_BUILD_HINT = {CALENDAR: "; run bt data infer-calendar", SPECS: ""}
_IMPORT_HINT = "; import it with bt data import"


@dataclass(frozen=True)
class ImportOutcome:
    """The version the rows are now in; `unchanged` when it was already stored (AC-11)."""

    info: VersionInfo
    unchanged: bool


class ProfileNotFound(Exception):
    """No broker profile fits the account; the text says why."""


def account_profile(
    login: int, server: str, profiles: list[BrokerProfile], catalog: Catalog, now: datetime
) -> BrokerProfile:
    """The account's stored profile, or the one for its server, stored now; no terminal request
    (B1-walking-skeleton D-3, B1-reference-data AC-16)."""
    stored = catalog.account_profile(login, server)
    if stored is not None:
        for p in profiles:
            if p.id == stored:
                return p
        raise ProfileNotFound(f"broker profile {stored} of account {login} on {server} not found")
    for p in profiles:
        if p.mt5_server == server:
            catalog.add_account(login, server, p.id, now)
            return p
    raise ProfileNotFound(f"no broker profile for server {server}")


def latest(store: DatasetStore, name: str, scope: str) -> VersionInfo | None:
    found = store.versions(name, scope)
    return found[0] if found else None


def import_rows(
    d: DatasetDefinition,
    rows: list[Row],
    source: str,
    source_sha256: str,
    scope: str,
    now: datetime,
    store: DatasetStore,
) -> ImportOutcome:
    """Stores checked rows as the next version, unless they and the definition equal the
    latest version's (AC-11). Rows are stored in canonical order (AC-12)."""
    if (d.scope == "global") != (scope == GLOBAL):
        raise ValueError(f"scope {scope} does not fit a {d.scope} dataset")
    if not rows:
        raise ValueError("a version needs rows")
    ordered = canonical(rows, d)
    digest = rows_sha256(ordered, d)
    previous = latest(store, d.name, scope)
    if (
        previous is not None
        and previous.rows_sha256 == digest
        and definition_sha256(previous.definition) == definition_sha256(d)
    ):
        return ImportOutcome(previous, unchanged=True)
    times = [r[d.time_column] for r in ordered]
    info = VersionInfo(
        name=d.name,
        scope=scope,
        number=0,
        definition=d,
        source=source,
        source_sha256=source_sha256,
        rows_sha256=digest,
        rows=len(ordered),
        first_utc=min(times),  # type: ignore[type-var]
        last_utc=max(times),  # type: ignore[type-var]
        imported_utc=now,
    )
    return ImportOutcome(store.add(info, ordered), unchanged=False)


class DatasetUnavailable(Exception):
    """A dataset a run needs can't be read; the text is AC-22's."""


@dataclass(frozen=True)
class ResolvedDataset:
    """The version a run reads, with its as-of view."""

    info: VersionInfo
    data: AsOfDataset

    def record(self) -> dict:
        """The run record's entry (AC-29)."""
        return {
            "name": self.info.name,
            "profile": self.info.scope,
            "version": self.info.number,
            "rows_sha256": self.info.rows_sha256,
            "earliest_used": self.data.earliest_used,
        }


def resolve(
    name: str,
    pin: int | None,
    definitions: Mapping[str, DatasetDefinition],
    store: DatasetStore,
    profile_id: str,
    rule: ServerTimeRule,
) -> ResolvedDataset:
    """The pinned version, or the latest, read with its own definition copy (AC-21, AC-22,
    AC-48). `trading_calendar` reads through `CalendarAsOf` with the profile's server time rule
    (B1-market-data AC-40, AC-41)."""
    d = definitions.get(name)
    if d is None:
        raise DatasetUnavailable(f"unknown dataset: {name}")
    scope = GLOBAL if d.scope == "global" else profile_id
    versions = store.versions(name, scope)
    if not versions:
        hint = _BUILD_HINT.get(name, _IMPORT_HINT)
        if scope != GLOBAL and (name == CALENDAR or store.scopes(name)):
            raise DatasetUnavailable(
                f"dataset {name} has no version for broker profile {scope}{hint}"
            )
        raise DatasetUnavailable(f"dataset {name} has no versions{hint}")
    if pin is None:
        info = versions[0]
    else:
        found = [v for v in versions if v.number == pin]
        if not found:
            raise DatasetUnavailable(f"dataset {name} has no version {pin}")
        info = found[0]
    rows = store.rows(info)
    if name == CALENDAR:
        last_day = calendar_last_day(info.last_utc, rule)
        return ResolvedDataset(info, CalendarAsOf(info.definition, rows, last_day, rule))
    return ResolvedDataset(info, AsOfDataset(info.definition, rows))


def resolve_datasets(
    refs: list[str],
    definitions: Mapping[str, DatasetDefinition],
    store: DatasetStore,
    profile_id: str,
    rule: ServerTimeRule,
) -> list[ResolvedDataset]:
    """Every dataset a config lists, in its order (AC-21, AC-22)."""
    return [resolve(*dataset_ref(ref), definitions, store, profile_id, rule) for ref in refs]


def coverage_notes(
    resolved: list[ResolvedDataset],
    start: datetime,
    end: datetime,
    show_time: Callable[[datetime], str],
) -> list[str]:
    """AC-31's warning or note for each dataset that does not cover the run's `[start, end)`.

    An `effective_dated` row holds until a newer one replaces it, so only `series` and `events`
    sets warn for ending before the run's end (D-14)."""
    lines = []
    for r in resolved:
        info = r.info
        label = f"dataset {info.name} v{info.number}"
        first, last = show_time(info.first_utc), show_time(info.last_utc)
        late_start = info.first_utc > start
        early_end = info.definition.kind != "effective_dated" and info.last_utc < end
        if info.definition.earliest_applies_before and late_start:
            lines.append(f"note: {label} starts {first}; earlier bars use its earliest values")
            late_start = False
        if late_start or early_end:
            lines.append(f"warning: {label} covers {first} – {last}, not the whole run period")
    return lines
