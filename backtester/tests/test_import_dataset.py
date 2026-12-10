"""The import use case (B1-reference-data AC-5, AC-11, AC-13, AC-48)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fakes import FakeDatasetStore

from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.app.datasets import import_rows
from backtester.domain.refdata.definition import parse_definition
from backtester.domain.refdata.rows import check_rows, rows_sha256

DEFINITION = {
    "name": "vix",
    "kind": "series",
    "scope": "global",
    "description": "VIX close",
    "key": [],
    "columns": {"time": "time", "close": "number"},
}
D = parse_definition(DEFINITION, "vix.json")
NOW = datetime(2026, 12, 8, 9, tzinfo=UTC)
RECORDS = [
    {"time": "2024-01-03T00:00Z", "close": "13.5"},
    {"time": "2024-01-02T00:00Z", "close": "12.5"},
    {"time": "2024-01-04T01:00+01:00", "close": "14"},
]


def rows(records=RECORDS, d=D):
    return check_rows(list(records[0]), records, d, "vix.csv")


def run(store, records=RECORDS, d=D, scope="global"):
    return import_rows(d, rows(records, d), "vix.csv", "cd" * 32, scope, NOW, store)


# AC-5, AC-13


def test_first_import_is_v1_with_its_facts() -> None:
    store = FakeDatasetStore()
    out = run(store)
    assert not out.unchanged
    info = out.info
    assert (info.name, info.scope, info.number, info.rows) == ("vix", "global", 1, 3)
    assert info.first_utc == datetime(2024, 1, 2, tzinfo=UTC)
    assert info.last_utc == datetime(2024, 1, 4, tzinfo=UTC)
    assert (info.source, info.source_sha256, info.imported_utc) == ("vix.csv", "cd" * 32, NOW)
    assert info.definition == D
    assert info.rows_sha256 == rows_sha256(rows(), D)
    assert [r["close"] for r in store.rows(info)] == [12.5, 13.5, 14.0]  # canonical order


# AC-11


def test_same_rows_in_another_order_are_unchanged() -> None:
    store = FakeDatasetStore()
    run(store)
    out = run(store, list(reversed(RECORDS)))
    assert out.unchanged and out.info.number == 1
    assert len(store.versions("vix", "global")) == 1


def test_changed_rows_make_the_next_version() -> None:
    store = FakeDatasetStore()
    run(store)
    out = run(store, RECORDS[:2])
    assert not out.unchanged and out.info.number == 2


def test_same_rows_under_a_changed_definition_make_a_new_version() -> None:
    store = FakeDatasetStore()
    run(store)
    d2 = parse_definition(DEFINITION | {"description": "VIX daily close"}, "vix.json")
    out = run(store, d=d2)
    assert not out.unchanged and out.info.number == 2


def test_scope_must_fit_the_definition() -> None:
    with pytest.raises(ValueError):
        run(FakeDatasetStore(), scope="metaquotes-demo")


def test_broker_scope_counts_per_profile() -> None:
    d = parse_definition(DEFINITION | {"scope": "broker"}, "vix.json")
    store = FakeDatasetStore()
    assert run(store, d=d, scope="a").info.number == 1
    assert run(store, d=d, scope="b").info.number == 1


# AC-48


@pytest.mark.slow
def test_versions_are_read_with_their_stored_definition(tmp_path: Path) -> None:
    file = tmp_path / "definitions" / "vix.json"
    file.parent.mkdir()
    file.write_text(json.dumps(DEFINITION))
    store = FileDatasetStore(tmp_path / "datasets")
    first = parse_definition(json.loads(file.read_text()), "vix.json")
    run(store, d=first)
    changed = DEFINITION | {"columns": {"time": "time", "close": "text", "open": "number?"}}
    file.write_text(json.dumps(changed))
    [info] = store.versions("vix", "global")
    assert info.definition == first
    assert [r["close"] for r in store.rows(info)] == [12.5, 13.5, 14.0]
    assert "open" not in store.rows(info)[0]
