"""The SQLite store: one file in WAL mode (`assistant/main-spec` 4.3.1, D-8).

Tables are created on open and only ever added (forward-only). Times are stored as UTC ISO 8601
text of one width, so they compare as text; costs as decimal text.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from assistant.app.ports import CalendarState, ChatJob, StoreError
from assistant.domain.calendar import CalendarEvent, SourceWeek
from assistant.domain.chats import Chat, Message, ModelTurn, Part
from assistant.domain.marks import Mark, MarkJob, MarkState
from assistant.domain.traders import ModelChoice, Profile, Session, Trader
from assistant.domain.usage import Purpose, Tokens, UsageEntry

log = logging.getLogger("assistant.store")

BUSY_TIMEOUT = 2.0  # seconds a write waits for another writer

PROBE_TABLE = "CREATE TABLE IF NOT EXISTS health_probe (id INTEGER PRIMARY KEY, beats INTEGER)"
PROBE_WRITE = (
    "INSERT INTO health_probe (id, beats) VALUES (1, 1) "
    "ON CONFLICT (id) DO UPDATE SET beats = beats + 1"
)

# `trader_id` is on every table with trader data (`assistant/main-spec` 4.3.2).
TABLES = (
    PROBE_TABLE,
    """CREATE TABLE IF NOT EXISTS traders (
        id TEXT PRIMARY KEY, password_hash TEXT NOT NULL, user_profile_id TEXT,
        created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY, trader_id TEXT NOT NULL, created_at TEXT NOT NULL)""",
    "CREATE TABLE IF NOT EXISTS failed_logins (trader_id TEXT NOT NULL, at TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS failed_logins_by_trader ON failed_logins (trader_id, at)",
    """CREATE TABLE IF NOT EXISTS profiles (
        trader_id TEXT PRIMARY KEY, language TEXT NOT NULL, tone TEXT NOT NULL,
        detail TEXT NOT NULL, time_zone TEXT NOT NULL, instructions TEXT,
        updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS model_choices (
        trader_id TEXT PRIMARY KEY, model TEXT NOT NULL, effort TEXT,
        updated_at TEXT NOT NULL)""",
    # A trader's own monthly budget; without a row the target's default applies, and a
    # month's 80 % notice is added once (`A1-runtime-limits` AC-3, AC-11)
    """CREATE TABLE IF NOT EXISTS budgets (
        trader_id TEXT PRIMARY KEY, usd TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS budget_notices (
        trader_id TEXT NOT NULL, month TEXT NOT NULL, PRIMARY KEY (trader_id, month))""",
    """CREATE TABLE IF NOT EXISTS chats (
        id TEXT PRIMARY KEY, trader_id TEXT NOT NULL, title TEXT NOT NULL,
        updated_at TEXT NOT NULL, unread INTEGER NOT NULL DEFAULT 0)""",
    "CREATE INDEX IF NOT EXISTS chats_by_trader ON chats (trader_id, updated_at)",
    """CREATE TABLE IF NOT EXISTS messages (
        id TEXT PRIMARY KEY, chat_id TEXT NOT NULL, trader_id TEXT NOT NULL, role TEXT NOT NULL,
        parts TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS messages_by_chat ON messages (chat_id)",
    """CREATE TABLE IF NOT EXISTS model_turns (
        message_id TEXT NOT NULL, chat_id TEXT NOT NULL, trader_id TEXT NOT NULL,
        provider TEXT NOT NULL, fingerprint TEXT NOT NULL, raw_content TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS model_turns_by_chat ON model_turns (chat_id)",
    # The jobs a chat started, for their report-backs (`A1-backtests-in-chat` AC-23)
    """CREATE TABLE IF NOT EXISTS chat_jobs (
        trader_id TEXT NOT NULL, chat_id TEXT NOT NULL, job_id TEXT NOT NULL, job TEXT NOT NULL,
        held TEXT, sent INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (chat_id, job_id))""",
    "CREATE INDEX IF NOT EXISTS chat_jobs_by_job ON chat_jobs (job_id)",
    # Recent `job.finished` events, for a `run_backtest` call that returns after its job's event
    """CREATE TABLE IF NOT EXISTS finished_jobs (
        job_id TEXT PRIMARY KEY, event TEXT NOT NULL, at TEXT NOT NULL)""",
    # The jobs a reply waits for, to wake the model when they end (`A1-autonomous-analysis`
    # AC-8, AC-19); a job's `status` is NULL until it ended
    """CREATE TABLE IF NOT EXISTS marks (
        id TEXT PRIMARY KEY, trader_id TEXT NOT NULL, chat_id TEXT NOT NULL,
        reply_id TEXT NOT NULL, note TEXT NOT NULL, model TEXT NOT NULL, effort TEXT,
        state TEXT NOT NULL, made_at TEXT NOT NULL, ended_at TEXT)""",
    "CREATE INDEX IF NOT EXISTS marks_by_chat ON marks (chat_id)",
    "CREATE INDEX IF NOT EXISTS marks_by_state ON marks (state)",
    """CREATE TABLE IF NOT EXISTS mark_jobs (
        mark_id TEXT NOT NULL, trader_id TEXT NOT NULL, job_id TEXT NOT NULL, status TEXT,
        run_id TEXT, link TEXT, error TEXT, PRIMARY KEY (mark_id, job_id))""",
    "CREATE INDEX IF NOT EXISTS mark_jobs_by_job ON mark_jobs (job_id)",
    """CREATE TABLE IF NOT EXISTS ledger (
        trader_id TEXT NOT NULL, purpose TEXT NOT NULL, provider TEXT NOT NULL,
        model TEXT NOT NULL, input INTEGER, output INTEGER, cache_read INTEGER,
        cache_write INTEGER, cost_usd TEXT, request_id TEXT, started_at TEXT NOT NULL,
        ended_at TEXT NOT NULL, complete INTEGER NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS ledger_by_start ON ledger (started_at)",
    # A model call in progress, moved to the ledger when it ends or after a restart (AC-43)
    """CREATE TABLE IF NOT EXISTS open_calls (
        id TEXT PRIMARY KEY, trader_id TEXT NOT NULL, purpose TEXT NOT NULL,
        provider TEXT NOT NULL, model TEXT NOT NULL, input INTEGER, output INTEGER,
        cache_read INTEGER, cache_write INTEGER, cost_usd TEXT, request_id TEXT,
        started_at TEXT NOT NULL, ended_at TEXT NOT NULL, complete INTEGER NOT NULL)""",
    # Market data shared by every trader, so no `trader_id` (`A0-calendar` D-3)
    """CREATE TABLE IF NOT EXISTS calendar_events (
        day TEXT NOT NULL, at TEXT, mark TEXT, currency TEXT, impact TEXT NOT NULL,
        title TEXT NOT NULL, forecast TEXT, previous TEXT)""",
    "CREATE INDEX IF NOT EXISTS calendar_events_by_time ON calendar_events (at)",
    "CREATE INDEX IF NOT EXISTS calendar_events_by_day ON calendar_events (day)",
    """CREATE TABLE IF NOT EXISTS calendar_state (
        id INTEGER PRIMARY KEY, fetched_at TEXT NOT NULL, covered_until TEXT NOT NULL)""",
    # The last `backtester` event handled or skipped (`A1-backtests-in-chat` AC-20, AC-21, AC-25)
    """CREATE TABLE IF NOT EXISTS event_cursor (
        id INTEGER PRIMARY KEY, last_event_id INTEGER NOT NULL)""",
)

USAGE_COLUMNS = (
    "trader_id, purpose, provider, model, input, output, cache_read, cache_write, cost_usd, "
    "request_id, started_at, ended_at, complete"
)
ADD_USAGE = f"INSERT INTO ledger ({USAGE_COLUMNS}) VALUES ({', '.join('?' * 13)})"

CHATS = """SELECT id, title, updated_at, unread, EXISTS (
    SELECT 1 FROM messages WHERE chat_id = chats.id AND status = 'writing') AS writing
    FROM chats WHERE trader_id = ?"""


def _text(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="microseconds")


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _chat(row: sqlite3.Row) -> Chat:
    return Chat(
        id=row["id"],
        title=row["title"],
        updated_at=datetime.fromisoformat(row["updated_at"]),
        unread=bool(row["unread"]),
        writing=bool(row["writing"]),
    )


# Every message read: `rounds` is counted for a reply stopped at the round ceiling only
_MESSAGES = """SELECT messages.rowid AS seq, messages.*,
    CASE WHEN status = 'limit' THEN (SELECT count(*) FROM model_turns AS t
        WHERE t.chat_id = messages.chat_id AND t.message_id = messages.id) END AS rounds
    FROM messages"""


def _message(row: sqlite3.Row) -> Message:
    return Message(
        id=row["id"],
        chat_id=row["chat_id"],
        role=row["role"],
        parts=json.loads(row["parts"]),
        status=row["status"],
        created_at=datetime.fromisoformat(row["created_at"]),
        rounds=row["rounds"],
    )


def _chat_job(row: sqlite3.Row) -> ChatJob:
    return ChatJob(
        trader_id=row["trader_id"],
        chat_id=row["chat_id"],
        job_id=row["job_id"],
        job=json.loads(row["job"]),
        sent=bool(row["sent"]),
        held=None if row["held"] is None else json.loads(row["held"]),
    )


def _marks(db: sqlite3.Connection, where: str, params: tuple) -> list[Mark]:
    """The marks that fit `where`, in the order they were made, each with its jobs."""
    found = []
    for row in db.execute(f"SELECT * FROM marks WHERE {where} ORDER BY rowid", params).fetchall():
        jobs = db.execute(
            "SELECT job_id, status, run_id, link, error FROM mark_jobs "
            "WHERE trader_id = ? AND mark_id = ? ORDER BY rowid",
            (row["trader_id"], row["id"]),
        ).fetchall()
        found.append(
            Mark(
                id=row["id"],
                trader_id=row["trader_id"],
                chat_id=row["chat_id"],
                reply_id=row["reply_id"],
                note=row["note"],
                choice=ModelChoice(row["model"], row["effort"]),
                jobs=tuple(MarkJob(**job) for job in jobs),
                state=row["state"],
                made_at=datetime.fromisoformat(row["made_at"]),
                ended_at=None
                if row["ended_at"] is None
                else datetime.fromisoformat(row["ended_at"]),
            )
        )
    return found


def _add_message(db: sqlite3.Connection, trader_id: str, message: Message) -> bool:
    """Also moves the chat's last activity; False when the chat is not the trader's."""
    at = _text(message.created_at)
    owned = db.execute(
        "UPDATE chats SET updated_at = max(updated_at, ?) WHERE trader_id = ? AND id = ?",
        (at, trader_id, message.chat_id),
    ).rowcount
    if not owned:
        return False
    db.execute(
        "INSERT INTO messages (id, chat_id, trader_id, role, parts, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            message.id,
            message.chat_id,
            trader_id,
            message.role,
            _json(message.parts),
            message.status,
            at,
        ),
    )
    return True


def _usage_values(entry: UsageEntry) -> tuple:
    return (
        entry.trader_id,
        entry.purpose,
        entry.provider,
        entry.model,
        entry.tokens.input,
        entry.tokens.output,
        entry.tokens.cache_read,
        entry.tokens.cache_write,
        None if entry.cost_usd is None else str(entry.cost_usd),
        entry.request_id,
        _text(entry.started_at),
        _text(entry.ended_at),
        entry.complete,
    )


def _usage(row: sqlite3.Row) -> UsageEntry:
    return UsageEntry(
        trader_id=row["trader_id"],
        purpose=Purpose(row["purpose"]),
        provider=row["provider"],
        model=row["model"],
        tokens=Tokens(row["input"], row["output"], row["cache_read"], row["cache_write"]),
        cost_usd=None if row["cost_usd"] is None else Decimal(row["cost_usd"]),
        request_id=row["request_id"],
        started_at=datetime.fromisoformat(row["started_at"]),
        ended_at=datetime.fromisoformat(row["ended_at"]),
        complete=bool(row["complete"]),
    )


def _event(row: sqlite3.Row) -> CalendarEvent:
    return CalendarEvent(
        day=date.fromisoformat(row["day"]),
        at=None if row["at"] is None else datetime.fromisoformat(row["at"]),
        mark=row["mark"],
        currency=row["currency"],
        impact=row["impact"],
        title=row["title"],
        forecast=row["forecast"],
        previous=row["previous"],
    )


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path

    @classmethod
    def open(cls, path: Path) -> Store:
        """Creates the file when it is missing (never its folder) and proves it takes a write."""
        store = cls(path)
        try:
            with closing(store._connect("rwc")) as db:
                db.execute("PRAGMA journal_mode = WAL")
                with db:
                    for table in TABLES:
                        db.execute(table)
            store._probe()
        except (sqlite3.Error, OSError) as e:
            raise StoreError(f"cannot open the database {path}: {e}") from e
        return store

    def writable(self) -> bool:
        try:
            self._probe()
        except (sqlite3.Error, OSError):
            return False
        return True

    @contextmanager
    def held_open(self) -> Iterator[None]:
        """Empties the write log, then holds one idle connection, which empties it again at the end.
        A log that cannot be emptied, as when a backup reads it or the disk is full, is only warned
        about.

        When no connection is open, the next one re-reads the whole log and SQLite never starts it
        over, so without this it grows with every write and slows every call. The connection must
        stay idle: an open transaction on it would keep the log growing too."""
        with closing(self._connect("rw")) as db:
            db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, False)
            db.execute("SELECT count(*) FROM health_probe").fetchall()  # opens the log
            try:
                busy = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
                if busy:
                    log.warning("the write log was not emptied: the database is in use")
            except sqlite3.OperationalError as e:
                log.warning("the write log was not emptied: %s", e)
            yield

    # Traders, sessions and failed logins

    def add_trader(self, trader_id: str, password_hash: str, now: datetime) -> bool:
        return self._write(
            "INSERT INTO traders (id, password_hash, created_at) VALUES (?, ?, ?) "
            "ON CONFLICT (id) DO NOTHING",
            (trader_id, password_hash, _text(now)),
        )

    def trader(self, trader_id: str) -> Trader | None:
        rows = self._read("SELECT id, user_profile_id FROM traders WHERE id = ?", (trader_id,))
        return Trader(rows[0]["id"], rows[0]["user_profile_id"]) if rows else None

    def password_hash(self, trader_id: str) -> str | None:
        rows = self._read("SELECT password_hash FROM traders WHERE id = ?", (trader_id,))
        return rows[0]["password_hash"] if rows else None

    def set_password(self, trader_id: str, password_hash: str) -> bool:
        return self._write(
            "UPDATE traders SET password_hash = ? WHERE id = ?", (password_hash, trader_id)
        )

    def set_user_profile(self, trader_id: str, user_profile_id: str) -> bool:
        return self._write(
            "UPDATE traders SET user_profile_id = ? WHERE id = ?", (user_profile_id, trader_id)
        )

    def add_session(self, token_hash: str, trader_id: str, now: datetime) -> None:
        self._write(
            "INSERT INTO sessions (token_hash, trader_id, created_at) VALUES (?, ?, ?)",
            (token_hash, trader_id, _text(now)),
        )

    def session(self, token_hash: str) -> Session | None:
        rows = self._read(
            "SELECT trader_id, created_at FROM sessions WHERE token_hash = ?", (token_hash,)
        )
        if not rows:
            return None
        return Session(rows[0]["trader_id"], datetime.fromisoformat(rows[0]["created_at"]))

    def delete_session(self, token_hash: str) -> None:
        self._write("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def delete_sessions(self, trader_id: str) -> None:
        self._write("DELETE FROM sessions WHERE trader_id = ?", (trader_id,))

    def add_failed_login(self, trader_id: str, now: datetime) -> None:
        self._write(
            "INSERT INTO failed_logins (trader_id, at) VALUES (?, ?)", (trader_id, _text(now))
        )

    def failed_logins(self, trader_id: str, since: datetime) -> list[datetime]:
        rows = self._read(
            "SELECT at FROM failed_logins WHERE trader_id = ? AND at >= ? ORDER BY at",
            (trader_id, _text(since)),
        )
        return [datetime.fromisoformat(row["at"]) for row in rows]

    def clear_failed_logins(self, trader_id: str) -> None:
        self._write("DELETE FROM failed_logins WHERE trader_id = ?", (trader_id,))

    # The profile and the model choice, one row per trader (`A1-settings` AC-29)

    def profile(self, trader_id: str) -> Profile | None:
        rows = self._read(
            "SELECT language, tone, detail, time_zone, instructions FROM profiles "
            "WHERE trader_id = ?",
            (trader_id,),
        )
        return Profile(**rows[0]) if rows else None

    def set_profile(self, trader_id: str, profile: Profile, now: datetime) -> None:
        self._write(
            "INSERT OR REPLACE INTO profiles "
            "(trader_id, language, tone, detail, time_zone, instructions, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                trader_id,
                profile.language,
                profile.tone,
                profile.detail,
                profile.time_zone,
                profile.instructions,
                _text(now),
            ),
        )

    def model_choice(self, trader_id: str) -> ModelChoice | None:
        rows = self._read(
            "SELECT model, effort FROM model_choices WHERE trader_id = ?", (trader_id,)
        )
        return ModelChoice(**rows[0]) if rows else None

    def set_model_choice(self, trader_id: str, choice: ModelChoice, now: datetime) -> None:
        self._write(
            "INSERT OR REPLACE INTO model_choices (trader_id, model, effort, updated_at) "
            "VALUES (?, ?, ?, ?)",
            (trader_id, choice.model, choice.effort, _text(now)),
        )

    # Chats, messages and model turns: each filters by the trader (AC-12)

    def add_chat(self, trader_id: str, chat_id: str, title: str, now: datetime) -> None:
        self._write(
            "INSERT INTO chats (id, trader_id, title, updated_at) VALUES (?, ?, ?, ?)",
            (chat_id, trader_id, title, _text(now)),
        )

    def chats(self, trader_id: str) -> list[Chat]:
        rows = self._read(f"{CHATS} ORDER BY updated_at DESC, rowid DESC", (trader_id,))
        return [_chat(row) for row in rows]

    def chat(self, trader_id: str, chat_id: str) -> Chat | None:
        rows = self._read(f"{CHATS} AND id = ?", (trader_id, chat_id))
        return _chat(rows[0]) if rows else None

    def set_unread(self, trader_id: str, chat_id: str, unread: bool) -> bool:
        return self._write(
            "UPDATE chats SET unread = ? WHERE trader_id = ? AND id = ?",
            (unread, trader_id, chat_id),
        )

    def add_message(self, trader_id: str, message: Message) -> bool:
        with self._transaction() as db:
            return _add_message(db, trader_id, message)

    def update_message(self, trader_id: str, message: Message) -> bool:
        return self._write(
            "UPDATE messages SET parts = ?, status = ? "
            "WHERE trader_id = ? AND chat_id = ? AND id = ?",
            (_json(message.parts), message.status, trader_id, message.chat_id, message.id),
        )

    def messages(self, trader_id: str, chat_id: str) -> list[Message]:
        rows = self._read(
            f"{_MESSAGES} WHERE trader_id = ? AND chat_id = ? ORDER BY rowid",
            (trader_id, chat_id),
        )
        return [_message(row) for row in rows]

    def message(self, trader_id: str, chat_id: str, message_id: str) -> Message | None:
        rows = self._read(
            f"{_MESSAGES} WHERE trader_id = ? AND chat_id = ? AND id = ?",
            (trader_id, chat_id, message_id),
        )
        return _message(rows[0]) if rows else None

    def delete_message(
        self, trader_id: str, chat_id: str, message_id: str, reopen: Sequence[str] = ()
    ) -> bool:
        key = (trader_id, chat_id, message_id)
        with self._transaction() as db:
            db.execute(
                "DELETE FROM model_turns WHERE trader_id = ? AND chat_id = ? AND message_id = ?",
                key,
            )
            deleted = db.execute(
                "DELETE FROM messages WHERE trader_id = ? AND chat_id = ? AND id = ?", key
            ).rowcount
            # A closed report-back kept its parts; an added one has none, so it stays added
            for job_id in reopen if deleted else ():
                db.execute(
                    "UPDATE chat_jobs SET sent = 0 WHERE trader_id = ? AND chat_id = ? "
                    "AND job_id = ? AND sent = 1 AND held IS NOT NULL",
                    (trader_id, chat_id, job_id),
                )
        return deleted > 0

    def writing_replies(self) -> list[tuple[str, Message]]:
        rows = self._read(f"{_MESSAGES} WHERE status = 'writing' ORDER BY rowid", ())
        return [(row["trader_id"], _message(row)) for row in rows]

    # A notice's rowid is its place: notices are never deleted, so a later one gets a higher one.

    def last_notice_seq(self) -> int:
        rows = self._read("SELECT max(rowid) AS seq FROM messages WHERE role = 'notice'", ())
        return rows[0]["seq"] or 0

    def notices_after(self, seq: int) -> list[tuple[int, str, Message]]:
        rows = self._read(
            f"{_MESSAGES} WHERE messages.rowid > ? AND role = 'notice' ORDER BY messages.rowid",
            (seq,),
        )
        return [(row["seq"], row["trader_id"], _message(row)) for row in rows]

    # Report-backs

    def add_chat_job(
        self,
        trader_id: str,
        chat_id: str,
        job_id: str,
        job: dict[str, Any],
        held: list[Part] | None = None,
    ) -> None:
        self._write(
            "INSERT OR IGNORE INTO chat_jobs (trader_id, chat_id, job_id, job, held) "
            "SELECT trader_id, id, ?, ?, ? FROM chats WHERE trader_id = ? AND id = ?",
            (job_id, _json(job), None if held is None else _json(held), trader_id, chat_id),
        )

    def chat_jobs(self, job_id: str) -> list[ChatJob]:
        rows = self._read("SELECT * FROM chat_jobs WHERE job_id = ? ORDER BY rowid", (job_id,))
        return [_chat_job(row) for row in rows]

    def chat_job(self, trader_id: str, chat_id: str, job_id: str) -> ChatJob | None:
        rows = self._read(
            "SELECT * FROM chat_jobs WHERE trader_id = ? AND chat_id = ? AND job_id = ?",
            (trader_id, chat_id, job_id),
        )
        return _chat_job(rows[0]) if rows else None

    def held_jobs(self, trader_id: str | None = None, chat_id: str | None = None) -> list[ChatJob]:
        sql = "SELECT * FROM chat_jobs WHERE sent = 0 AND held IS NOT NULL"
        params: tuple = ()
        if trader_id is not None or chat_id is not None:
            sql += " AND trader_id = ? AND chat_id = ?"
            params = (trader_id, chat_id)
        return [_chat_job(row) for row in self._read(f"{sql} ORDER BY rowid", params)]

    def hold_report_back(
        self, trader_id: str, chat_id: str, job_id: str, parts: list[Part]
    ) -> None:
        self._write(
            "UPDATE chat_jobs SET held = ? "
            "WHERE trader_id = ? AND chat_id = ? AND job_id = ? AND sent = 0",
            (_json(parts), trader_id, chat_id, job_id),
        )

    def send_report_back(self, trader_id: str, job_id: str, notice: Message) -> bool:
        key = (trader_id, notice.chat_id, job_id)
        with self._transaction() as db:
            owed = db.execute(
                "UPDATE chat_jobs SET sent = 1, held = NULL "
                "WHERE trader_id = ? AND chat_id = ? AND job_id = ? AND sent = 0",
                key,
            ).rowcount
            if not owed or not _add_message(db, trader_id, notice):
                return False
            db.execute(
                "UPDATE chats SET unread = 1 WHERE trader_id = ? AND id = ?",
                (trader_id, notice.chat_id),
            )
        return True

    def close_report_back(
        self, trader_id: str, chat_id: str, job_id: str, parts: list[Part] | None = None
    ) -> None:
        self._write(
            "UPDATE chat_jobs SET sent = 1, held = coalesce(?, held) "
            "WHERE trader_id = ? AND chat_id = ? AND job_id = ? AND sent = 0",
            (None if parts is None else _json(parts), trader_id, chat_id, job_id),
        )

    def add_finished_job(
        self, job_id: str, kept: dict[str, Any], now: datetime, forget_before: datetime
    ) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM finished_jobs WHERE at < ?", (_text(forget_before),))
            db.execute(
                "INSERT OR REPLACE INTO finished_jobs (job_id, event, at) VALUES (?, ?, ?)",
                (job_id, _json(kept), _text(now)),
            )

    def finished_job(self, job_id: str, since: datetime) -> dict[str, Any] | None:
        rows = self._read(
            "SELECT event FROM finished_jobs WHERE job_id = ? AND at >= ?", (job_id, _text(since))
        )
        return json.loads(rows[0]["event"]) if rows else None

    # Marks (`A1-autonomous-analysis`): each filters by the trader, but for a job's end, since
    # an event names no chat

    def add_mark(self, mark: Mark) -> bool:
        with self._transaction() as db:
            added = db.execute(
                "INSERT INTO marks (id, trader_id, chat_id, reply_id, note, model, effort, "
                "state, made_at, ended_at) "
                "SELECT ?, trader_id, id, ?, ?, ?, ?, ?, ?, ? FROM chats "
                "WHERE trader_id = ? AND id = ?",
                (
                    mark.id,
                    mark.reply_id,
                    mark.note,
                    mark.choice.model,
                    mark.choice.effort,
                    mark.state,
                    _text(mark.made_at),
                    None if mark.ended_at is None else _text(mark.ended_at),
                    mark.trader_id,
                    mark.chat_id,
                ),
            ).rowcount
            if not added:
                return False
            db.executemany(
                "INSERT INTO mark_jobs (mark_id, trader_id, job_id, status, run_id, link, "
                "error) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (mark.id, mark.trader_id, j.job_id, j.status, j.run_id, j.link, j.error)
                    for j in mark.jobs
                ],
            )
        return True

    def mark(self, trader_id: str, chat_id: str, mark_id: str) -> Mark | None:
        with self._transaction() as db:
            found = _marks(
                db, "trader_id = ? AND chat_id = ? AND id = ?", (trader_id, chat_id, mark_id)
            )
        return found[0] if found else None

    def marks(self, trader_id: str, chat_id: str) -> list[Mark]:
        with self._transaction() as db:
            return _marks(db, "trader_id = ? AND chat_id = ?", (trader_id, chat_id))

    def waiting_marks(self, trader_id: str | None = None) -> list[Mark]:
        where, params = "state = 'waiting'", ()
        if trader_id is not None:
            where, params = f"{where} AND trader_id = ?", (trader_id,)
        with self._transaction() as db:
            return _marks(db, where, params)

    def end_mark_job(
        self,
        job_id: str,
        status: str,
        run_id: str | None,
        link: str | None,
        error: str | None,
    ) -> list[Mark]:
        open_jobs = (
            "job_id = ? AND status IS NULL "
            "AND mark_id IN (SELECT id FROM marks WHERE state = 'waiting')"
        )
        with self._transaction() as db:
            ids = [
                row["mark_id"]
                for row in db.execute(f"SELECT mark_id FROM mark_jobs WHERE {open_jobs}", (job_id,))
            ]
            if not ids:
                return []
            db.execute(
                f"UPDATE mark_jobs SET status = ?, run_id = ?, link = ?, error = ? "
                f"WHERE {open_jobs}",
                (status, run_id, link, error, job_id),
            )
            return _marks(db, f"id IN ({', '.join('?' * len(ids))})", tuple(ids))

    def end_mark(self, trader_id: str, mark_id: str, state: MarkState, now: datetime) -> bool:
        return self._write(
            "UPDATE marks SET state = ?, ended_at = ? "
            "WHERE trader_id = ? AND id = ? AND state = 'waiting'",
            (state, _text(now), trader_id, mark_id),
        )

    def add_turn(self, trader_id: str, chat_id: str, turn: ModelTurn) -> bool:
        return self._write(
            "INSERT INTO model_turns "
            "(message_id, chat_id, trader_id, provider, fingerprint, raw_content) "
            "SELECT id, chat_id, trader_id, ?, ?, ? FROM messages "
            "WHERE trader_id = ? AND chat_id = ? AND id = ?",
            (
                turn.provider,
                turn.fingerprint,
                _json(turn.raw_content),
                trader_id,
                chat_id,
                turn.message_id,
            ),
        )

    def turns(self, trader_id: str, chat_id: str) -> list[ModelTurn]:
        rows = self._read(
            "SELECT * FROM model_turns WHERE trader_id = ? AND chat_id = ? ORDER BY rowid",
            (trader_id, chat_id),
        )
        return [
            ModelTurn(
                message_id=row["message_id"],
                provider=row["provider"],
                fingerprint=row["fingerprint"],
                raw_content=json.loads(row["raw_content"]),
            )
            for row in rows
        ]

    # The usage ledger

    def add_usage(self, entry: UsageEntry) -> None:
        self._write(ADD_USAGE, _usage_values(entry))

    def save_open_call(self, call_id: str, entry: UsageEntry) -> None:
        self._write(
            f"INSERT OR REPLACE INTO open_calls (id, {USAGE_COLUMNS}) "
            f"VALUES (?, {', '.join('?' * 13)})",
            (call_id, *_usage_values(entry)),
        )

    def close_call(self, call_id: str, entry: UsageEntry | None) -> None:
        with self._transaction() as db:
            if entry is not None:
                db.execute(ADD_USAGE, _usage_values(entry))
            db.execute("DELETE FROM open_calls WHERE id = ?", (call_id,))

    def open_calls(self) -> list[tuple[str, UsageEntry]]:
        rows = self._read("SELECT * FROM open_calls ORDER BY started_at", ())
        return [(row["id"], _usage(row)) for row in rows]

    def usage(self, since: datetime, until: datetime) -> list[UsageEntry]:
        rows = self._read(
            "SELECT * FROM ledger WHERE started_at >= ? AND started_at < ? ORDER BY started_at",
            (_text(since), _text(until)),
        )
        return [_usage(row) for row in rows]

    # Budgets (`A1-runtime-limits`)

    def budget(self, trader_id: str) -> Decimal | None:
        rows = self._read("SELECT usd FROM budgets WHERE trader_id = ?", (trader_id,))
        return Decimal(rows[0]["usd"]) if rows else None

    def set_budget(self, trader_id: str, usd: Decimal | None, now: datetime) -> None:
        if usd is None:
            self._write("DELETE FROM budgets WHERE trader_id = ?", (trader_id,))
            return
        self._write(
            "INSERT OR REPLACE INTO budgets (trader_id, usd, updated_at) VALUES (?, ?, ?)",
            (trader_id, str(usd), _text(now)),
        )

    def spend(self, trader_id: str, since: datetime, until: datetime) -> Decimal:
        rows = self._read(
            "SELECT cost_usd FROM ledger WHERE trader_id = ? AND started_at >= ? "
            "AND started_at < ? AND cost_usd IS NOT NULL",
            (trader_id, _text(since), _text(until)),
        )
        return sum((Decimal(row["cost_usd"]) for row in rows), Decimal(0))

    def add_budget_notice(self, trader_id: str, month: str) -> bool:
        return self._write(
            "INSERT OR IGNORE INTO budget_notices (trader_id, month) VALUES (?, ?)",
            (trader_id, month),
        )

    # The economic calendar

    def replace_calendar(self, weeks: list[SourceWeek], fetched_at: datetime) -> None:
        with self._transaction() as db:
            # Every range is cleared before any event is added: weeks cannot delete each other's
            for week in weeks:
                db.execute(
                    "DELETE FROM calendar_events WHERE (at >= ? AND at < ?) "
                    "OR (at IS NULL AND day >= ? AND day < ?)",
                    (
                        _text(week.start),
                        _text(week.end),
                        week.start.date().isoformat(),
                        week.end.date().isoformat(),
                    ),
                )
            db.executemany(
                "INSERT INTO calendar_events "
                "(day, at, mark, currency, impact, title, forecast, previous) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        e.day.isoformat(),
                        None if e.at is None else _text(e.at),
                        e.mark,
                        e.currency,
                        e.impact,
                        e.title,
                        e.forecast,
                        e.previous,
                    )
                    for week in weeks
                    for e in week.events
                ],
            )
            db.execute(
                "INSERT OR REPLACE INTO calendar_state (id, fetched_at, covered_until) "
                "VALUES (1, ?, ?)",
                (_text(fetched_at), _text(weeks[-1].end)),
            )

    def calendar_events(self, since: datetime, until: datetime) -> list[CalendarEvent]:
        if until <= since:
            return []
        zone = since.tzinfo
        last_day = (until.astimezone(zone) - timedelta.resolution).date()
        rows = self._read(
            "SELECT * FROM calendar_events WHERE (at >= ? AND at < ?) "
            "OR (at IS NULL AND day >= ? AND day <= ?) ORDER BY at, rowid",
            (_text(since), _text(until), since.date().isoformat(), last_day.isoformat()),
        )

        def place(event: CalendarEvent) -> tuple[date, bool]:
            if event.at is None:
                return event.day, False
            return event.at.astimezone(zone).date(), True

        # A stable sort: the timed events of a day stay in the order of their times
        return sorted((_event(row) for row in rows), key=place)

    def calendar_state(self) -> CalendarState:
        rows = self._read("SELECT fetched_at, covered_until FROM calendar_state", ())
        if not rows:
            return CalendarState(None, None)
        return CalendarState(
            datetime.fromisoformat(rows[0]["fetched_at"]),
            datetime.fromisoformat(rows[0]["covered_until"]),
        )

    # The cursor of `backtester`'s event feed: service-wide, so no trader ID

    def event_cursor(self) -> int | None:
        rows = self._read("SELECT last_event_id FROM event_cursor", ())
        return rows[0]["last_event_id"] if rows else None

    def set_event_cursor(self, event_id: int) -> None:
        self._write(
            "INSERT OR REPLACE INTO event_cursor (id, last_event_id) VALUES (1, ?)", (event_id,)
        )

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """One connection per call, committed on success; any failure is a `StoreError`."""
        try:
            with closing(self._connect("rw")) as db:
                db.row_factory = sqlite3.Row
                with db:
                    yield db
        except (sqlite3.Error, OSError) as e:
            raise StoreError(f"the database {self.path} failed: {e}") from e

    def _read(self, sql: str, params: tuple) -> list[sqlite3.Row]:
        with self._transaction() as db:
            return db.execute(sql, params).fetchall()

    def _write(self, sql: str, params: tuple) -> bool:
        """True when a row changed."""
        with self._transaction() as db:
            return db.execute(sql, params).rowcount > 0

    def _probe(self) -> None:
        # A new connection each time, `rw` so a removed file is an error and not a new database.
        with closing(self._connect("rw")) as db, db:
            db.execute(PROBE_WRITE)

    def _connect(self, mode: str) -> sqlite3.Connection:
        uri = f"{self.path.resolve().as_uri()}?mode={mode}"
        db = sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT)
        # A write then waits for no fsync and closing checkpoints nothing: 0.6 ms, not 7 to 17 ms
        # on the event loop for each write of a streamed reply. WAL keeps the file consistent; a
        # power loss may undo the last commits. The service's `held_open` keeps the log small.
        db.execute("PRAGMA synchronous = NORMAL")
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        return db
