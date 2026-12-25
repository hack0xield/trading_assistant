"""The SQLite store and its write probe (A0-skeleton AC-5, AC-6, AC-8)."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from assistant.adapters.store import Store, StoreError


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "assistant.sqlite3"


def test_open_creates_a_writable_store_in_wal_mode(path: Path) -> None:
    store = Store.open(path)

    assert store.writable()
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)


def test_a_reopened_store_keeps_its_rows(path: Path) -> None:
    Store.open(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE kept (x)")
        db.execute("INSERT INTO kept VALUES (1)")

    Store.open(path)

    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT x FROM kept").fetchall() == [(1,)]


def test_a_read_only_store_is_not_writable(path: Path) -> None:
    store = Store.open(path)
    path.chmod(0o400)

    assert not store.writable()


def test_a_removed_store_is_not_writable_and_is_not_recreated(path: Path) -> None:
    store = Store.open(path)
    path.unlink()

    assert not store.writable()
    assert not path.exists()


@pytest.mark.parametrize("content", [None, b"not a database " * 100])
def test_open_fails_on_a_store_that_cannot_be_opened(tmp_path: Path, content: bytes | None) -> None:
    path = tmp_path / "missing" / "assistant.sqlite3"
    if content is not None:
        path.parent.mkdir()
        path.write_bytes(content)

    with pytest.raises(StoreError):
        Store.open(path)
