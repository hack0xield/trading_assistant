"""SQLite: MT5 accounts and instrument data (B1-walking-skeleton AC-11, AC-14, D-3, D-4, 6.6)."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backtester.adapters.storage.catalog import SqliteCatalog
from backtester.domain.market.instrument import Instrument

ADDED = datetime(2026, 12, 7, 10, 2, 11, tzinfo=UTC)
EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "db" / "backtester.sqlite3"


def test_account_round_trip(db: Path) -> None:
    catalog = SqliteCatalog(db)
    assert catalog.account_profile(5012345, "MetaQuotes-Demo") is None
    catalog.add_account(5012345, "MetaQuotes-Demo", "metaquotes-demo", ADDED)
    assert catalog.account_profile(5012345, "MetaQuotes-Demo") == "metaquotes-demo"
    assert catalog.account_profile(5012345, "Other-Server") is None
    assert catalog.account_profile(1, "MetaQuotes-Demo") is None


def test_account_row_holds_the_time_added_in_utc(db: Path) -> None:
    SqliteCatalog(db).add_account(5012345, "MetaQuotes-Demo", "metaquotes-demo", ADDED)
    rows = sqlite3.connect(db).execute("SELECT * FROM mt5_accounts").fetchall()
    assert rows == [(5012345, "MetaQuotes-Demo", "metaquotes-demo", "2026-12-07T10:02:11Z")]


def test_second_account_insert_keeps_the_first_row(db: Path) -> None:
    a, b = SqliteCatalog(db), SqliteCatalog(db)
    a.add_account(5012345, "MetaQuotes-Demo", "first", ADDED)
    b.add_account(5012345, "MetaQuotes-Demo", "second", ADDED)
    assert a.account_profile(5012345, "MetaQuotes-Demo") == "first"


def test_instrument_round_trip(db: Path) -> None:
    catalog = SqliteCatalog(db)
    assert catalog.instrument("metaquotes-demo", "EURUSD") is None
    catalog.add_instrument("metaquotes-demo", EURUSD, ADDED)
    assert catalog.instrument("metaquotes-demo", "EURUSD") == EURUSD
    assert catalog.instrument("other", "EURUSD") is None
    row = sqlite3.connect(db).execute("SELECT read_utc FROM instruments").fetchone()
    assert row == ("2026-12-07T10:02:11Z",)


def test_second_instrument_insert_keeps_the_first_row(db: Path) -> None:
    catalog = SqliteCatalog(db)
    catalog.add_instrument("p", EURUSD, ADDED)
    catalog.add_instrument("p", Instrument("EURUSD", 3, 1.0, "EUR"), ADDED)
    assert catalog.instrument("p", "EURUSD") == EURUSD


def test_kept_across_opens(db: Path) -> None:
    first = SqliteCatalog(db)
    first.add_account(1, "S", "p", ADDED)
    first.close()
    assert SqliteCatalog(db).account_profile(1, "S") == "p"


def test_wal_mode_and_schema_version(db: Path) -> None:
    SqliteCatalog(db)
    conn = sqlite3.connect(db)
    assert conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    assert conn.execute("PRAGMA user_version").fetchone() == (1,)
