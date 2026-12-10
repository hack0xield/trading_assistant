"""A run reads again the month and dataset versions a record gives (B1-run-store AC-19, AC-20,
AC-23, AC-24, 6.14, 6.16)."""

from dataclasses import replace
from datetime import date, timedelta

import pytest
from fakes import calendar_rows, spec_values, store_calendar
from test_run_backtest import (
    CALENDAR_FIRST,
    CALENDAR_LAST,
    DEMO,
    LOGIN,
    NOW,
    PROFILES,
    SERVER,
    Env,
)

from backtester.app.backtest import RunRequest, run_backtest
from backtester.app.datasets import CALENDAR
from backtester.app.specs import SPECS, snapshot_specs
from backtester.domain.runs.record import Pins, pins_from_record
from backtester.domain.strategy import registry
from backtester.domain.strategy.config import parse_config

PROFILE_ID, SYMBOL, MONTH = "metaquotes-demo", "EURUSD", "2025-01"
FROM, TO = date(2025, 1, 1), date(2025, 1, 10)


def request(pins: Pins | None = None, symbol: str = SYMBOL, datasets: list[str] | None = None):
    data = {
        "type": "sample_ma_cross",
        "instruments": [symbol],
        "timeframes": ["H1"],
        "costs": {"spread_points": 10},
        "params": {"fast": 2, "slow": 3},
        "datasets": datasets or [],
    }
    parsed = parse_config(data, registry.STRATEGY_TYPES)
    return RunRequest(
        parsed.config, parsed.params, parsed.strategy, FROM, TO, 0, LOGIN, SERVER, pins=pins
    )


def run(env: Env, run_id: str, pins: Pins | None = None, **kw) -> dict:
    run_backtest(
        request(pins, **kw),
        profiles=PROFILES,
        catalog=env.catalog,
        cache=env.cache,
        terminal_for=env.terminal_for,
        runs=env.runs,
        now=NOW,
        run_id=run_id,
        make_rng=env.make_rng,
        app_version="x" if pins is None else "y",
        progress=env.progress.append,
        definitions=env.definitions,
        datasets=env.datasets,
    )
    return env.runs.runs[run_id].record


def add_newer_versions(env: Env) -> None:
    """A newer version of the month, of the calendar and of `instrument_specs`."""
    older = env.cache.months[(PROFILE_ID, SYMBOL, MONTH)][0]
    env.cache.add(PROFILE_ID, SYMBOL, MONTH, [replace(b, close=b.close + 0.01) for b in older])
    rows = calendar_rows(["EURUSD", "EURGBP"], DEMO.server_time, CALENDAR_FIRST, CALENDAR_LAST)
    rows[0] = rows[0] | {"status": "closed"}
    store_calendar(env.datasets, PROFILE_ID, rows, NOW)
    env.terminal.specs_by_symbol["EURUSD"] = spec_values(swap_long=-1.0)
    later = NOW + timedelta(days=1)
    snapshot_specs(DEMO, env.terminal, env.datasets, env.definitions[SPECS], later)


def comparable(env: Env, run_id: str) -> tuple:
    r = env.runs.runs[run_id]
    return (r.trades, r.orders, r.signals, r.elements, r.equity, r.metrics, r.quality, r.record)


def month_entry(record: dict) -> dict:
    return next(m for m in record["data_snapshot"]["months"] if m["month"] == MONTH)


def warnings(env: Env) -> list[str]:
    return [p for p in env.progress if p.startswith("warning:") and " v" in p]


@pytest.mark.parametrize("listed", [[], ["instrument_specs"]])
def test_a_rerun_reads_the_versions_the_record_gives(listed: list[str]) -> None:
    env = Env()
    if listed:  # a listed dataset must already have a version
        snapshot_specs(DEMO, env.terminal, env.datasets, env.definitions[SPECS], NOW)
    first = run(env, "01JFZ0000000000000000000A1", datasets=listed)
    add_newer_versions(env)
    unpinned = run(env, "01JFZ0000000000000000000A2", datasets=listed)
    assert unpinned["record_sha256"] != first["record_sha256"]  # the newer versions are read
    env.progress.clear()
    again = run(env, "01JFZ0000000000000000000A3", pins_from_record(first), datasets=listed)
    assert warnings(env) == []
    a = env.runs.runs["01JFZ0000000000000000000A1"]
    b = env.runs.runs["01JFZ0000000000000000000A3"]
    assert a.trades  # the invariant is not on an empty run
    assert (a.trades, a.orders, a.signals, a.elements, a.equity, a.metrics, a.quality) == (
        b.trades,
        b.orders,
        b.signals,
        b.elements,
        b.equity,
        b.metrics,
        b.quality,
    )
    assert again["record_sha256"] == first["record_sha256"]
    assert again["data_snapshot"] == first["data_snapshot"]
    assert again["datasets"] == first["datasets"]


def test_a_missing_month_version_warns_and_is_read_as_bt_run_does() -> None:
    env = Env()
    first = run(env, "01JFZ0000000000000000000B1")
    env.cache.months[(PROFILE_ID, SYMBOL, MONTH)] = []
    env.progress.clear()
    again = run(env, "01JFZ0000000000000000000B2", pins_from_record(first))
    assert f"warning: {SYMBOL} {MONTH} v1 missing" in env.progress
    assert again["data_snapshot"] == first["data_snapshot"]  # fetched again and stored as v1


def test_a_changed_month_version_warns_and_reads_the_latest() -> None:
    env = Env()
    first = run(env, "01JFZ0000000000000000000C1")
    stored = env.cache.months[(PROFILE_ID, SYMBOL, MONTH)]
    stored[0] = [replace(b, close=b.close + 0.01) for b in stored[0]]
    env.progress.clear()
    again = run(env, "01JFZ0000000000000000000C2", pins_from_record(first))
    assert f"warning: {SYMBOL} {MONTH} v1 changed" in env.progress
    assert month_entry(again)["sha256"] != month_entry(first)["sha256"]


def test_month_pins_of_another_symbol_or_profile_are_ignored() -> None:
    env = Env()
    first = run(env, "01JFZ0000000000000000000D1")
    older = env.cache.months[(PROFILE_ID, SYMBOL, MONTH)][0]
    env.cache.add(PROFILE_ID, SYMBOL, MONTH, [replace(b, close=b.close + 0.01) for b in older])
    pins = pins_from_record(first)
    for other in (replace(pins, symbol="EURGBP"), replace(pins, profile_id="other-broker")):
        env.progress.clear()
        again = run(env, f"01JFZ00000000000000000D{len(env.runs.runs)}", other)
        assert warnings(env) == []
        assert month_entry(again)["version"] == 2  # the latest, not v1


def test_dataset_pins_warn_when_missing_or_changed() -> None:
    env = Env()
    first = run(env, "01JFZ0000000000000000000E1")
    real = pins_from_record(first).datasets[CALENDAR]
    for pin, text in (
        ((real[0], 99, real[2]), "warning: dataset trading_calendar v99 missing"),
        ((real[0], real[1], "0" * 64), f"warning: dataset trading_calendar v{real[1]} changed"),
    ):
        env.progress.clear()
        run(
            env,
            f"01JFZ00000000000000000E{len(env.runs.runs)}",
            Pins(PROFILE_ID, SYMBOL, {}, {CALENDAR: pin}),
        )
        assert text in env.progress


def test_a_dataset_pin_of_another_scope_is_ignored() -> None:
    env = Env()
    first = run(env, "01JFZ0000000000000000000F1")
    add_newer_versions(env)
    real = pins_from_record(first).datasets[CALENDAR]
    pins = Pins(PROFILE_ID, SYMBOL, {}, {CALENDAR: ("global", real[1], "0" * 64)})
    run(env, "01JFZ0000000000000000000F2", pins)
    assert warnings(env) == []


def test_an_old_record_pins_nothing() -> None:
    env = Env()
    first = run(env, "01JFZ0000000000000000000G1")
    for key in ("data_snapshot", "datasets"):
        first.pop(key)
    again = run(env, "01JFZ0000000000000000000G2", pins_from_record(first))
    assert warnings(env) == []
    assert again["data_snapshot"]["months"]
