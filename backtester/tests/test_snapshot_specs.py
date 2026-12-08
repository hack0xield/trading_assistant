"""`snapshot_specs` with fakes (B1-reference-data AC-34, AC-51, 6.7, 6.8)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fakes import FakeDatasetStore, FakeTerminal, spec_values

from backtester.adapters.mt5.client import Mt5Error
from backtester.app.specs import SPECS, AccountMismatch, check_account, instrument, snapshot_specs
from backtester.domain.market.broker import BrokerProfile
from backtester.domain.market.instrument import Instrument
from backtester.domain.refdata.definition import parse_definition
from backtester.domain.refdata.rows import RowErrors

D = parse_definition(
    json.loads((Path(__file__).parents[1] / "datasets" / "instrument_specs.json").read_text()),
    "instrument_specs.json",
)
NOW = datetime(2026, 12, 8, 0, 30, tzinfo=UTC)
LATER = NOW + timedelta(days=1)


def profile(*symbols: str) -> BrokerProfile:
    return BrokerProfile.model_validate(
        {
            "id": "metaquotes-demo",
            "mt5_server": "MetaQuotes-Demo",
            "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
            "symbols": {s: s for s in symbols},
            "demo_expiry": {"rule": "r", "source": "s"},
        }
    )


PROFILE = profile("EURUSD", "XAUUSD")


def terminal(**changes: dict) -> FakeTerminal:
    specs = {
        "EURUSD": spec_values(),
        "XAUUSD": spec_values(digits=2, contract_size=100.0, currency_base="XAU"),
    }
    for symbol, values in changes.items():
        specs[symbol] = specs.get(symbol, spec_values()) | values
    return FakeTerminal(specs_by_symbol=specs)


def rows(store: FakeDatasetStore, number: int) -> list[dict]:
    [info] = [v for v in store.versions(SPECS, "metaquotes-demo") if v.number == number]
    return store.rows(info)


# AC-34


def test_first_snapshot_stores_every_profile_symbol(tmp_path: Path) -> None:
    store = FakeDatasetStore()
    t = terminal()
    out = snapshot_specs(PROFILE, t, store, D, NOW)
    assert not out.unchanged
    info = out.info
    assert (info.name, info.scope, info.number, info.rows) == (SPECS, "metaquotes-demo", 1, 2)
    assert (info.first_utc, info.last_utc, info.source) == (NOW, NOW, "mt5 symbols")
    stored = rows(store, 1)
    assert [r["symbol"] for r in stored] == ["EURUSD", "XAUUSD"]
    assert stored[1] == {"symbol": "XAUUSD", "valid_from": NOW} | spec_values(
        digits=2, contract_size=100.0, currency_base="XAU"
    )
    assert t.ops() == ["specs"]  # one symbols request; the caller checks the account


def test_same_values_are_unchanged() -> None:
    store = FakeDatasetStore()
    snapshot_specs(PROFILE, terminal(), store, D, NOW)
    out = snapshot_specs(PROFILE, terminal(), store, D, LATER)
    assert out.unchanged and out.info.number == 1


def test_a_changed_symbol_adds_one_row() -> None:
    store = FakeDatasetStore()
    snapshot_specs(PROFILE, terminal(), store, D, NOW)
    out = snapshot_specs(PROFILE, terminal(XAUUSD={"swap_long": -30.0}), store, D, LATER)
    assert (out.unchanged, out.info.number, out.info.rows) == (False, 2, 3)
    stored = rows(store, 2)
    assert [(r["symbol"], r["valid_from"]) for r in stored] == [
        ("EURUSD", NOW),
        ("XAUUSD", NOW),
        ("XAUUSD", LATER),
    ]
    assert stored[2]["swap_long"] == -30.0
    assert stored[1]["swap_long"] == -7.5


def test_a_new_profile_symbol_is_added_and_a_removed_one_kept() -> None:
    store = FakeDatasetStore()
    snapshot_specs(PROFILE, terminal(), store, D, NOW)
    out = snapshot_specs(profile("EURUSD", "GBPUSD"), terminal(GBPUSD={}), store, D, LATER)
    stored = rows(store, out.info.number)
    assert [(r["symbol"], r["valid_from"]) for r in stored] == [
        ("EURUSD", NOW),
        ("GBPUSD", LATER),
        ("XAUUSD", NOW),
    ]


def test_profiles_keep_their_own_versions() -> None:
    store = FakeDatasetStore()
    snapshot_specs(PROFILE, terminal(), store, D, NOW)
    other = BrokerProfile.model_validate(
        PROFILE.model_dump() | {"id": "other", "mt5_server": "Other"}
    )
    out = snapshot_specs(other, terminal(), store, D, NOW)
    assert (out.info.scope, out.info.number) == ("other", 1)


# AC-51


def test_unknown_symbol_stores_nothing() -> None:
    store = FakeDatasetStore()
    with pytest.raises(Mt5Error, match="unknown symbol: GBPUSD"):
        snapshot_specs(profile("EURUSD", "GBPUSD"), terminal(), store, D, NOW)
    assert store.stored == {}


def test_a_value_the_definition_refuses_stores_nothing() -> None:
    store = FakeDatasetStore()
    with pytest.raises(RowErrors):
        snapshot_specs(PROFILE, terminal(EURUSD={"swap_long": float("nan")}), store, D, NOW)
    assert store.stored == {}


# ARCH-3.10


def test_account_check() -> None:
    t = FakeTerminal()
    check_account(t, 5012345, "MetaQuotes-Demo")
    with pytest.raises(AccountMismatch) as e:
        check_account(t, 5012345, "Other-Demo")
    assert str(e.value) == (
        "the terminal is logged in to 5012345 on MetaQuotes-Demo, not 5012345 on Other-Demo"
    )


# AC-35


def test_instrument_from_a_row() -> None:
    row = {"symbol": "XAUUSD", "valid_from": NOW} | spec_values(digits=2, contract_size=100.0)
    assert instrument("XAUUSD", row) == Instrument("XAUUSD", 2, 100.0, "USD")
