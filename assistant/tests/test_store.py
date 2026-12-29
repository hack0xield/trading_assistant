"""The SQLite store and its write probe (A0-skeleton AC-5, AC-6, AC-8)."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from assistant.adapters.store import Store, StoreError
from assistant.app.ports import CalendarState
from assistant.domain.calendar import CalendarEvent, SourceWeek
from assistant.domain.chats import Message, ModelTurn
from assistant.domain.marks import Mark, MarkJob
from assistant.domain.traders import ModelChoice, Profile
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


def test_a_store_in_use_is_held_open_with_its_write_log_kept(
    path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr("assistant.adapters.store.BUSY_TIMEOUT", 0.01)
    store = Store.open(path)
    with closing(sqlite3.connect(path)) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM health_probe").fetchall()

        with store.held_open():
            assert store.writable()

    assert "the write log was not emptied" in caplog.text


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


def test_cr_ac19_only_a_reply_at_the_round_ceiling_reads_with_its_turns_counted(
    path: Path,
) -> None:
    store = Store.open(path)
    store.add_chat("anna", "c1", "first", NOW)
    for message_id, status in [("m1", "limit"), ("m2", "complete"), ("m3", "limit")]:
        store.add_message("anna", replace(reply(message_id), status=status))
    for message_id in ["m1", "m1", "m1", "m2", "m3"]:
        store.add_turn("anna", "c1", ModelTurn(message_id, "anthropic", "f1", []))

    assert [m.rounds for m in store.messages("anna", "c1")] == [3, None, 1]
    assert store.message("anna", "c1", "m1").rounds == 3
    assert store.message("anna", "c1", "m2").rounds is None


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
    assert store.calendar_state() == CalendarState(NOW, SUNDAY + WEEK, SUNDAY)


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


def test_a_chats_job_is_kept_once_and_its_report_back_added_once(path: Path) -> None:
    store = Store.open(path)
    store.add_chat("anna", "c1", "first", NOW)
    store.add_chat_job("anna", "c1", "j1", {"status": "queued"})
    store.add_chat_job("anna", "c1", "j1", {"status": "running"})
    store.add_chat_job("boris", "c1", "j2", {})  # not boris's chat
    parts = [{"type": "text", "text": "finished"}]
    store.hold_report_back("anna", "c1", "j1", parts)

    reopened = Store.open(path)
    [held] = reopened.held_jobs()
    assert (held.job, held.sent, held.held) == ({"status": "queued"}, False, parts)
    assert reopened.held_jobs("boris", "c1") == []
    assert reopened.chat_jobs("j2") == []

    notice = Message("m1", "c1", "notice", parts, "complete", NOW)
    assert not reopened.send_report_back("boris", "j1", notice)
    assert reopened.send_report_back("anna", "j1", notice)
    assert not reopened.send_report_back("anna", "j1", replace(notice, id="m2"))

    assert reopened.messages("anna", "c1") == [notice]
    assert reopened.chat("anna", "c1").unread is True
    assert reopened.held_jobs() == []
    assert reopened.chat_jobs("j1")[0].sent is True


def test_a_closed_report_back_reopens_only_in_its_own_chat(path: Path) -> None:
    store = Store.open(path)
    store.add_chat("anna", "c1", "first", NOW)
    store.add_chat_job("anna", "c1", "j1", {})
    parts = [{"type": "text", "text": "finished"}]
    for message_id in ("m1", "m2", "m3"):
        store.add_message("anna", Message(message_id, "c1", "assistant", [], "failed", NOW))

    assert store.delete_message("anna", "c1", "m1", reopen=["j1"])  # not closed: nothing owed
    assert store.held_jobs() == []
    store.close_report_back("anna", "c1", "j1", parts)
    assert store.held_jobs() == []
    assert not store.delete_message("boris", "c1", "m2", reopen=["j1"])
    assert store.held_jobs() == []
    assert store.delete_message("anna", "c1", "m2", reopen=["j1"])

    [held] = Store.open(path).held_jobs("anna", "c1")
    assert (held.job_id, held.sent, held.held) == ("j1", False, parts)

    notice = Message("n1", "c1", "notice", parts, "complete", NOW)
    assert store.send_report_back("anna", "j1", notice)
    assert store.delete_message("anna", "c1", "m3", reopen=["j1"])  # added: never owed again
    assert store.held_jobs() == []


def test_a_chats_job_kept_with_its_report_back_holds_it_at_once(path: Path) -> None:
    store = Store.open(path)
    store.add_chat("anna", "c1", "first", NOW)
    parts = [{"type": "text", "text": "finished"}]
    store.add_chat_job("anna", "c1", "j1", {"status": "queued"}, parts)
    store.add_chat_job("anna", "c1", "j1", {"status": "queued"}, [])  # kept once

    [held] = Store.open(path).held_jobs("anna", "c1")
    assert (held.job_id, held.sent, held.held) == ("j1", False, parts)


def test_a_finished_jobs_event_is_kept_until_forgotten(path: Path) -> None:
    store = Store.open(path)
    event = {"event_id": 7, "job_id": "j1", "data": {"status": "done"}}
    later = NOW + timedelta(minutes=10)
    store.add_finished_job("j1", event, NOW, NOW - timedelta(minutes=10))

    assert Store.open(path).finished_job("j1", NOW) == event
    assert store.finished_job("j1", NOW + timedelta(seconds=1)) is None
    assert store.finished_job("j2", NOW) is None
    store.add_finished_job("j2", {**event, "job_id": "j2"}, later, later - timedelta(minutes=5))
    assert store.finished_job("j1", NOW - timedelta(days=1)) is None  # forgotten


def test_st_ac29_a_profile_and_a_model_choice_are_each_traders_own(path: Path) -> None:
    store = Store.open(path)
    ann = Profile("ru", "strict", "detailed", "Europe/Kyiv", "коротко")
    bob = Profile("en", "soft", "short", "UTC", None)

    store.set_profile("ann", ann, NOW)
    store.set_model_choice("ann", ModelChoice("claude-opus-5-6", "high"), NOW)

    assert store.profile("bob") is None
    assert store.model_choice("bob") is None
    store.set_profile("bob", bob, NOW)
    store.set_model_choice("bob", ModelChoice("qwen", None), NOW)
    reopened = Store.open(path)
    assert reopened.profile("ann") == ann
    assert reopened.model_choice("ann") == ModelChoice("claude-opus-5-6", "high")
    assert reopened.profile("bob") == bob
    assert reopened.model_choice("bob") == ModelChoice("qwen", None)


def _mark(mark_id: str, *job_ids: str, trader: str = "anna", chat: str = "c1") -> Mark:
    jobs = tuple(MarkJob(job_id, None, None, None, None) for job_id in job_ids)
    choice = ModelChoice("claude-sonnet-5-6", None)
    return Mark(mark_id, trader, chat, "r1", "note", choice, jobs, "waiting", NOW, None)


def test_aa_ac19_a_mark_is_kept_and_reads_as_missing_to_another_trader(path: Path) -> None:
    store = Store.open(path)
    store.add_chat("anna", "c1", "first", NOW)

    assert store.add_mark(_mark("m1", "j1", "j2"))
    assert not store.add_mark(_mark("m2", "j1", trader="bob"))  # not bob's chat

    reopened = Store.open(path)
    assert reopened.mark("anna", "c1", "m1") == _mark("m1", "j1", "j2")
    assert reopened.marks("anna", "c1") == [_mark("m1", "j1", "j2")]
    assert reopened.waiting_marks() == reopened.waiting_marks("anna") == [_mark("m1", "j1", "j2")]
    assert reopened.mark("bob", "c1", "m1") is None
    assert reopened.marks("bob", "c1") == []
    assert reopened.waiting_marks("bob") == []
    assert not reopened.end_mark("bob", "m1", "cancelled", NOW)


def test_aa_ac19_a_jobs_end_and_a_marks_end_are_each_recorded_once(path: Path) -> None:
    store = Store.open(path)
    store.add_chat("anna", "c1", "first", NOW)
    for mark in (_mark("m1", "j1", "j2"), _mark("m2", "j1"), _mark("m3", "j1")):
        store.add_mark(mark)
    assert store.end_mark("anna", "m3", "cancelled", NOW)

    changed = store.end_mark_job("j1", "done", "run1", "https://bt.example/r", None)

    assert [(m.id, m.due) for m in changed] == [("m1", False), ("m2", True)]
    assert changed[1].jobs == (MarkJob("j1", "done", "run1", "https://bt.example/r", None),)
    assert store.end_mark_job("j1", "failed", None, None, "later") == []
    assert store.end_mark_job("j9", "done", None, None, None) == []
    ended = store.mark("anna", "c1", "m3")
    assert ended is not None
    assert (ended.state, ended.ended_at, ended.jobs[0].status) == ("cancelled", NOW, None)
    assert store.end_mark("anna", "m2", "woke", NOW)
    assert not store.end_mark("anna", "m2", "cancelled", NOW)
    assert [m.id for m in store.waiting_marks()] == ["m1"]
