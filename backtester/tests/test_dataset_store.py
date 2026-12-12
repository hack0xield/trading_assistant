"""Dataset versions as files (B1-reference-data AC-12, AC-13, AC-15, plan 1.3)."""

import json
import shutil
import threading
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pyarrow.parquet as pq

from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.app.ports import VersionInfo
from backtester.domain.refdata.definition import definition_json, parse_definition
from backtester.domain.refdata.rows import canonical, check_rows, rows_sha256

D = parse_definition(
    {
        "name": "specs",
        "kind": "effective_dated",
        "scope": "broker",
        "description": "test",
        "key": ["symbol"],
        "columns": {
            "symbol": "text",
            "valid_from": "time",
            "digits": "integer",
            "size": "number?",
            "active": "bool?",
            "until": "time?",
        },
    },
    "specs.json",
)
NOW = datetime(2026, 12, 8, 10, 30, tzinfo=UTC)
RECORDS = [
    {"symbol": "XAUUSD", "valid_from": "2026-12-01T00:00Z", "digits": "2", "size": "100",
     "active": "true", "until": ""},
    {"symbol": "EURUSD", "valid_from": "2026-12-01T02:00+02:00", "digits": "5", "size": "",
     "active": "", "until": "2027-01-01T00:00:00.123456Z"},
]  # fmt: skip


def rows():
    return canonical(check_rows(list(RECORDS[0]), RECORDS, D, "f.csv"), D)


def info(scope: str = "metaquotes-demo") -> VersionInfo:
    r = rows()
    return VersionInfo(
        name="specs",
        scope=scope,
        number=0,
        definition=D,
        source="f.csv",
        source_sha256="ab" * 32,
        rows_sha256=rows_sha256(r, D),
        rows=len(r),
        first_utc=datetime(2026, 12, 1, tzinfo=UTC),
        last_utc=datetime(2026, 12, 1, tzinfo=UTC),
        imported_utc=NOW,
    )


def named(name: str) -> VersionInfo:
    """A global version of the dataset under another name."""
    d = parse_definition({**definition_json(D), "name": name, "scope": "global"}, f"{name}.json")
    return replace(info("global"), name=name, definition=d)


def test_round_trip(tmp_path: Path) -> None:
    store = FileDatasetStore(tmp_path)
    stored = store.add(info(), rows())
    assert stored.number == 1
    assert store.versions("specs", "metaquotes-demo") == [stored]
    back = store.rows(stored)
    assert back == rows()
    assert rows_sha256(back, D) == stored.rows_sha256  # AC-12
    assert back[0]["until"] == datetime(2027, 1, 1, 0, 0, 0, 123456, tzinfo=UTC)
    assert isinstance(back[1]["size"], float)


def test_layout_and_meta(tmp_path: Path) -> None:
    FileDatasetStore(tmp_path).add(info(), rows())
    folder = tmp_path / "specs" / "metaquotes-demo" / "v1"
    assert sorted(p.name for p in folder.iterdir()) == ["meta.json", "rows.parquet"]
    meta = json.loads((folder / "meta.json").read_text())
    assert meta == {
        "definition": definition_json(D),
        "source": "f.csv",
        "source_sha256": "ab" * 32,
        "rows_sha256": rows_sha256(rows(), D),
        "rows": 2,
        "first_utc": "2026-12-01T00:00:00Z",
        "last_utc": "2026-12-01T00:00:00Z",
        "imported_utc": "2026-12-08T10:30:00Z",
        "profile": "metaquotes-demo",
    }
    schema = pq.read_schema(folder / "rows.parquet")
    assert str(schema.field("valid_from").type) == "timestamp[us, tz=UTC]"
    assert str(schema.field("digits").type) == "int64"
    assert not list((tmp_path / ".partial").iterdir())


def test_versions_newest_first_and_scopes(tmp_path: Path) -> None:
    store = FileDatasetStore(tmp_path)
    store.add(info(), rows())
    store.add(info(), rows()[:1])
    store.add(info("other-broker"), rows())
    assert [v.number for v in store.versions("specs", "metaquotes-demo")] == [2, 1]
    assert [v.number for v in store.versions("specs", "other-broker")] == [1]
    assert store.scopes("specs") == ["metaquotes-demo", "other-broker"]
    assert store.scopes("nothing") == []
    assert store.versions("nothing", "global") == []


# B2-data-view: listings (plan 2.2, AC-12)


def test_datasets_list_name_and_scope_with_a_version(tmp_path: Path) -> None:
    store = FileDatasetStore(tmp_path)
    assert store.datasets() == []
    store.add(info("other-broker"), rows())
    store.add(info(), rows())
    store.add(named("margins"), rows())
    (tmp_path / "specs" / "empty-scope").mkdir()  # no version: skipped
    version = tmp_path / "specs" / "other-broker" / "v1"
    for where in ["specs/bad scope/v1", ".partial/global/v1", "Bad-Name/global/v1"]:
        shutil.copytree(version, tmp_path / where)
    (tmp_path / "loose.json").write_text("{}")
    assert store.datasets() == [
        ("margins", "global"),
        ("specs", "metaquotes-demo"),
        ("specs", "other-broker"),
    ]


def test_versions_of_an_ill_formed_name_pattern_are_empty(tmp_path: Path) -> None:
    store = FileDatasetStore(tmp_path / "store")
    FileDatasetStore(tmp_path).add(named("outside"), rows())
    store.add(info(), rows())
    escapes = [("../outside", "global"), ("..", "store"), ("specs", "../../outside/global")]
    for name, scope in escapes:
        assert store.versions(name, scope) == []
    assert store.scopes("../outside") == []
    assert store.versions("specs", ".hidden") == []


def test_a_version_is_never_rewritten(tmp_path: Path) -> None:
    store = FileDatasetStore(tmp_path)
    store.add(info(), rows())
    before = {p: p.read_bytes() for p in (tmp_path / "specs").rglob("*") if p.is_file()}
    store.add(info(), rows())
    after = {p: p.read_bytes() for p in (tmp_path / "specs").rglob("*") if p.is_file()}
    assert {p: b for p, b in after.items() if p in before} == before


# AC-15


def test_two_stores_adding_at_once_get_their_own_numbers(tmp_path: Path) -> None:
    a, b = FileDatasetStore(tmp_path), FileDatasetStore(tmp_path)
    barrier = threading.Barrier(2)
    results = []

    def add(store: FileDatasetStore, n: int) -> None:
        part = rows()[:n]
        barrier.wait()
        results.append(store.add(replace(info(), rows=n, rows_sha256=rows_sha256(part, D)), part))

    threads = [threading.Thread(target=add, args=(a, 1)), threading.Thread(target=add, args=(b, 2))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(v.number for v in results) == [1, 2]
    for v in a.versions("specs", "metaquotes-demo"):
        back = b.rows(v)
        assert len(back) == v.rows
        assert rows_sha256(back, D) == v.rows_sha256


def test_a_taken_number_moves_to_the_next(tmp_path: Path) -> None:
    store = FileDatasetStore(tmp_path)
    taken = tmp_path / "specs" / "metaquotes-demo" / "v1"
    taken.mkdir(parents=True)
    (taken / "x").write_text("in the way")
    assert store.add(info(), rows()).number == 2
    assert (taken / "x").read_text() == "in the way"
