"""The SQLite store and its write probe (A0-skeleton AC-5, AC-6, AC-8)."""

import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from assistant.adapters.store import Store, StoreError
from assistant.app.ports import CalendarState
from assistant.domain.calendar import CalendarEvent, SourceWeek
from assistant.domain.chats import Message, ModelTurn
from assistant.domain.usage import Purpose, Tokens, UsageEntry

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)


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


def reply(message_id: str, chat_id: str = "c1", at: datetime = NOW) -> Message:
    parts = [
        {"type": "thinking", "text": "hm"},
        {"type": "tool", "id": "t1", "name": "current_time", "status": "done",
         "args": {}, "result": "12:00"},
        {"type": "text", "text": "полдень"},
    ]  # fmt: skip
    return Message(message_id, chat_id, "assistant", parts, "writing", at)


def test_a_chat_reads_back_as_written_and_lists_the_latest_activity_first(path: Path) -> None:
    store = Store.open(path)
    store.add_chat("anna", "c1", "first", NOW)
    store.add_chat("anna", "c2", "second", NOW + timedelta(seconds=1))
    message = reply("m1", at=NOW + timedelta(seconds=2))
    turn = ModelTurn("m1", "anthropic", "f1", [{"type": "thinking", "signature": "s", "n": 1}])

    assert store.add_message("anna", message)
    assert store.add_turn("anna", "c1", turn)

    assert store.messages("anna", "c1") == [message]
    assert store.turns("anna", "c1") == [turn]
    assert [(c.id, c.writing) for c in store.chats("anna")] == [("c1", True), ("c2", False)]
    assert store.delete_message("anna", "c1", "m1")
    assert store.messages("anna", "c1") == []
    assert store.turns("anna", "c1") == []


def test_rt_ac12_another_traders_chat_reads_as_missing_and_takes_no_write(path: Path) -> None:
    store = Store.open(path)
    store.add_chat("anna", "c1", "hers", NOW)
    message = reply("m1")
    store.add_message("anna", message)
    store.add_turn("anna", "c1", ModelTurn("m1", "anthropic", "f1", []))
    before = store.chats("anna")

    assert store.chats("boris") == []
    assert store.chat("boris", "c1") is None
    assert store.messages("boris", "c1") == []
    assert store.message("boris", "c1", "m1") is None
    assert store.turns("boris", "c1") == []
    assert not store.add_message("boris", reply("m2"))
    assert not store.update_message("boris", Message("m1", "c1", "assistant", [], "failed", NOW))
    assert not store.set_unread("boris", "c1", True)
    assert not store.add_turn("boris", "c1", ModelTurn("m1", "anthropic", "f2", []))
    assert not store.delete_message("boris", "c1", "m1")

    assert store.chats("anna") == before
    assert store.messages("anna", "c1") == [message]
    assert len(store.turns("anna", "c1")) == 1


def test_the_ledger_keeps_an_entry_exactly_with_its_empty_fields(path: Path) -> None:
    store = Store.open(path)
    full = UsageEntry("anna", Purpose.CHAT, "anthropic", "m", Tokens(1, 2, 3, 4),
                      Decimal("0.0000061"), "req_1", NOW, NOW, True)  # fmt: skip
    later = NOW + timedelta(hours=1)
    partial = UsageEntry("boris", Purpose.EVAL, "openrouter", "m", Tokens(input=1),
                         None, None, later, later, False)  # fmt: skip
    store.add_usage(partial)
    store.add_usage(full)

    assert store.usage(NOW, NOW + timedelta(hours=2)) == [full, partial]
    assert store.usage(NOW, NOW + timedelta(hours=1)) == [full]


def test_a_failed_read_or_write_is_a_store_error(path: Path) -> None:
    store = Store.open(path)
    path.unlink()

    with pytest.raises(StoreError):
        store.chats("anna")


SUNDAY = datetime(2026, 12, 20, 5, 0, tzinfo=UTC)
WEEK = timedelta(days=7)


def timed(title: str, at: datetime) -> CalendarEvent:
    return CalendarEvent(at.date(), at, None, "USD", "high", title, "1%", None)


def untimed(title: str, day: date, mark: str = "all_day") -> CalendarEvent:
    return CalendarEvent(day, None, mark, None, "holiday", title, None, None)


def all_titles(store: Store) -> list[str]:
    events = store.calendar_events(SUNDAY - 4 * WEEK, SUNDAY + 4 * WEEK)
    return [e.title for e in events]


def test_a_reopened_store_keeps_the_calendar_events_and_state(path: Path) -> None:
    store = Store.open(path)
    assert store.calendar_state() == CalendarState(None, None)
    events = [
        untimed("holiday", date(2026, 12, 23)),
        untimed("speech", date(2026, 12, 23), "tentative"),
        timed("cpi", datetime(2026, 12, 23, 13, 30, tzinfo=UTC)),
    ]

    store.replace_calendar([SourceWeek(SUNDAY, SUNDAY + WEEK, events)], NOW)
    store = Store.open(path)

    assert store.calendar_events(SUNDAY, SUNDAY + WEEK) == events
    assert store.calendar_state() == CalendarState(NOW, SUNDAY + WEEK)


def test_a_calendar_replace_covers_only_the_fetched_weeks(path: Path) -> None:
    store = Store.open(path)
    earlier = [
        timed("old cpi", SUNDAY - timedelta(minutes=1)),
        untimed("old holiday", date(2026, 12, 19)),
    ]
    first = [
        timed("moved", SUNDAY),
        timed("dropped", SUNDAY + WEEK - timedelta(minutes=1)),
        untimed("dropped holiday", date(2026, 12, 26)),
    ]
    store.replace_calendar([SourceWeek(SUNDAY - WEEK, SUNDAY, earlier)], NOW - WEEK)
    store.replace_calendar([SourceWeek(SUNDAY, SUNDAY + WEEK, first)], NOW)

    moved = [timed("moved", SUNDAY + timedelta(days=1))]
    store.replace_calendar([SourceWeek(SUNDAY, SUNDAY + WEEK, moved)], NOW)

    assert all_titles(store) == ["old holiday", "old cpi", "moved"]


def test_calendar_events_go_by_the_callers_days(path: Path) -> None:
    store = Store.open(path)
    events = [
        timed("late", datetime(2026, 12, 22, 23, 0, tzinfo=UTC)),  # the 23rd in Kyiv
        timed("next", datetime(2026, 12, 23, 22, 0, tzinfo=UTC)),  # the 24th in Kyiv
        untimed("the 22nd", date(2026, 12, 22)),
        untimed("the 23rd", date(2026, 12, 23)),
        untimed("the 24th", date(2026, 12, 24)),
    ]
    store.replace_calendar([SourceWeek(SUNDAY, SUNDAY + WEEK, events)], NOW)
    kyiv = timezone(timedelta(hours=2))
    since = datetime(2026, 12, 23, tzinfo=kyiv)

    day = store.calendar_events(since, since + timedelta(days=1))
    from_noon = store.calendar_events(since + timedelta(hours=12), since + timedelta(hours=36))

    assert [e.title for e in day] == ["the 23rd", "late"]
    assert [e.title for e in from_noon] == ["the 23rd", "the 24th", "next"]
