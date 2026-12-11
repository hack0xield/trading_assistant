"""`instrument_specs` from the terminal (B1-reference-data AC-34, AC-35, AC-51, D-6, D-9)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime

from backtester.app.datasets import ImportOutcome, import_rows, latest
from backtester.app.ports import DatasetStore, Terminal
from backtester.domain.execution.costs import Terms
from backtester.domain.market.broker import BrokerProfile
from backtester.domain.market.instrument import Instrument
from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.refdata.rows import Row, check_rows
from backtester.domain.strategy.parts.sizing import VolumeRules

SPECS = "instrument_specs"
SOURCE = "mt5 symbols"


class AccountMismatch(Exception):
    """The terminal is logged in to another account than the target's (ARCH-3.10)."""


def check_account(terminal: Terminal, login: int, server: str) -> None:
    """Before any other bridge request (B1-walking-skeleton D-3)."""
    found = terminal.account()
    if found != (login, server):
        raise AccountMismatch(
            f"the terminal is logged in to {found[0]} on {found[1]}, not {login} on {server}"
        )


def _latest_rows(rows: list[Row], d: DatasetDefinition) -> dict[object, Row]:
    """Each symbol's row with the latest `valid_from`."""
    out: dict[object, Row] = {}
    for r in rows:
        known = out.get(r["symbol"])
        if known is None or r[d.time_column] > known[d.time_column]:  # type: ignore[operator]
            out[r["symbol"]] = r
    return out


def snapshot_specs(
    profile: BrokerProfile,
    terminal: Terminal,
    store: DatasetStore,
    d: DatasetDefinition,
    now: datetime,
) -> ImportOutcome:
    """The previous version's rows plus one row per profile symbol whose values changed or that
    has none, valid from `now` (AC-34). The terminal's account must be checked first. An unknown
    symbol raises from the terminal before anything is stored (AC-51)."""
    answer = terminal.specs(sorted(profile.symbols))
    previous = latest(store, d.name, profile.id)
    old = store.rows(previous) if previous is not None else []
    last = _latest_rows(old, d)
    values = [c for c in d.columns if c not in ("symbol", d.time_column)]
    added: list[Row] = []
    for spec in answer:
        row = {"symbol": spec["symbol"], d.time_column: now} | {c: spec[c] for c in values}
        before = last.get(spec["symbol"])
        if before is None or any(before.get(c) != row[c] for c in values):
            added.append(row)
    columns = list(d.columns)
    rows = check_rows(columns, [*old, *added], d, SOURCE)
    source_bytes = json.dumps(answer, sort_keys=True, separators=(",", ":")).encode()
    return import_rows(
        d, rows, SOURCE, hashlib.sha256(source_bytes).hexdigest(), profile.id, now, store
    )


def instrument(symbol: str, row: Row) -> Instrument:
    """What a run takes from an `instrument_specs` row (AC-35)."""
    return Instrument(
        symbol,
        int(row["digits"]),  # type: ignore[call-overload]
        float(row["contract_size"]),  # type: ignore[arg-type]
        str(row["currency_profit"]),
    )


def volume_rules(row: Row) -> VolumeRules:
    """What `size` takes from an `instrument_specs` row (B1-shared-parts AC-44)."""
    return VolumeRules(
        float(row["contract_size"]),  # type: ignore[arg-type]
        float(row["volume_min"]),  # type: ignore[arg-type]
        float(row["volume_step"]),  # type: ignore[arg-type]
    )


def terms(row: Row) -> Terms:
    """What the costs and the margin take from an `instrument_specs` row (plan 1.7); the margin
    is in the base currency when that is not USD."""
    return Terms(
        int(row["swap_mode"]),  # type: ignore[call-overload]
        float(row["swap_long"]),  # type: ignore[arg-type]
        float(row["swap_short"]),  # type: ignore[arg-type]
        int(row["swap_rollover3days"]),  # type: ignore[call-overload]
        int(row["calc_mode"]),  # type: ignore[call-overload]
        float(row["contract_size"]),  # type: ignore[arg-type]
        row["currency_margin"] == row["currency_base"] != "USD",
    )
