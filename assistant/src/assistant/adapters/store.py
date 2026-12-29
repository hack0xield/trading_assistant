"""The SQLite store: one file in WAL mode (`assistant/main-spec` 4.3.1, D-8).

Tables are created on open and only ever added (forward-only). Times are stored as UTC ISO 8601
text of one width, so they compare as text; costs as decimal text.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import fields, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from assistant.app.ports import (
    CalendarState,
    ChatJob,
    GuardState,
    PositionRow,
    ReviewBatch,
    StoredFlag,
    StoredWarning,
    StoreError,
    TradeRow,
)
from assistant.domain.accounts import (
    HISTORY_CAP,
    AccountPoll,
    AccountRead,
    AccountState,
    Added,
    ClosedTrade,
    LinkedAccount,
    Position,
    Removed,
    Transfer,
    clean,
)
from assistant.domain.calendar import CalendarEvent, SourceWeek
from assistant.domain.challenge import ChallengeRules, LimitStatus
from assistant.domain.chats import Chat, Message, ModelTurn, Part
from assistant.domain.discipline import Flag, Setting, StoredTrade, Subject
from assistant.domain.marks import Mark, MarkJob, MarkState
from assistant.domain.news import EventKey, event_key
from assistant.domain.push import PushKeys, PushSubscription
from assistant.domain.reviews import ChatKind, Kind
from assistant.domain.traders import (
    DEFAULT_PROFILE,
    NEWS_OFF,
    TEST_TRADERS,
    ModelChoice,
    Profile,
    Session,
    Trader,
)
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
    # Trading accounts (`A2-accounts` D-2). `id` is Myfxbook's, so one trader per account (D-7).
    # Trade and transfer times are kept as Myfxbook gives them (D-4).
    """CREATE TABLE IF NOT EXISTS accounts (
        id TEXT PRIMARY KEY, trader_id TEXT NOT NULL, zone TEXT, login TEXT, broker TEXT,
        name TEXT, currency TEXT, held INTEGER NOT NULL, capped INTEGER NOT NULL,
        polled TEXT)""",
    """CREATE TABLE IF NOT EXISTS account_states (
        id INTEGER PRIMARY KEY, trader_id TEXT NOT NULL, account_id TEXT NOT NULL,
        updated TEXT NOT NULL, balance TEXT, equity TEXT)""",
    "CREATE INDEX IF NOT EXISTS account_states_by_account ON account_states (account_id)",
    """CREATE TABLE IF NOT EXISTS account_positions (
        state_id INTEGER NOT NULL, trader_id TEXT NOT NULL, account_id TEXT NOT NULL,
        symbol TEXT, side TEXT, volume TEXT, opened TEXT, open_price TEXT, stop_loss TEXT,
        take_profit TEXT, swap TEXT, profit TEXT)""",
    "CREATE INDEX IF NOT EXISTS account_positions_by_state ON account_positions (state_id)",
    """CREATE TABLE IF NOT EXISTS account_trades (
        trader_id TEXT NOT NULL, account_id TEXT NOT NULL, symbol TEXT, side TEXT, volume TEXT,
        opened TEXT, closed TEXT, open_price TEXT, close_price TEXT, profit TEXT,
        commission TEXT, swap TEXT)""",
    # A missing field is NULL, which a unique index would count as never equal
    """CREATE UNIQUE INDEX IF NOT EXISTS account_trades_once ON account_trades (
        account_id, ifnull(symbol, ''), ifnull(side, ''), ifnull(volume, ''),
        ifnull(opened, ''), ifnull(closed, ''), ifnull(open_price, ''),
        ifnull(close_price, ''), ifnull(profit, ''), ifnull(commission, ''), ifnull(swap, ''))""",
    """CREATE TABLE IF NOT EXISTS account_transfers (
        trader_id TEXT NOT NULL, account_id TEXT NOT NULL, kind TEXT, at TEXT, amount TEXT)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS account_transfers_once ON account_transfers (
        account_id, ifnull(kind, ''), ifnull(at, ''), ifnull(amount, ''))""",
    # What one poll brought, to be reviewed (`A2-discipline` AC-17); `updated` is Myfxbook's
    # update time of that read
    """CREATE TABLE IF NOT EXISTS review_batches (
        id INTEGER PRIMARY KEY AUTOINCREMENT, trader_id TEXT NOT NULL, account_id TEXT NOT NULL,
        chat_id TEXT, state TEXT NOT NULL, kind TEXT, bundle TEXT, updated TEXT,
        created_at TEXT NOT NULL)""",
    # A trader's standing review chats (`A2-discipline` AC-28)
    """CREATE TABLE IF NOT EXISTS review_chats (
        trader_id TEXT NOT NULL, kind TEXT NOT NULL, chat_id TEXT NOT NULL,
        PRIMARY KEY (trader_id, kind))""",
    # The rules a trader changed (`A2-discipline` AC-18, AC-20)
    """CREATE TABLE IF NOT EXISTS discipline_rules (
        trader_id TEXT NOT NULL, rule TEXT NOT NULL, "on" INTEGER NOT NULL, threshold TEXT,
        PRIMARY KEY (trader_id, rule))""",
    # `subject` and `used` as JSON; `subject_key` tells subjects apart (`_subject_key`, AC-16)
    """CREATE TABLE IF NOT EXISTS flags (
        trader_id TEXT NOT NULL, account_id TEXT NOT NULL, rule TEXT NOT NULL,
        severity TEXT NOT NULL, threshold TEXT, measured TEXT, subject TEXT NOT NULL,
        subject_key TEXT NOT NULL, used TEXT NOT NULL, day TEXT, raised_at TEXT NOT NULL)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS flags_once ON flags (account_id, rule, subject_key)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS flags_once_a_day ON flags (account_id, rule, day)
        WHERE rule IN ('daily_loss', 'overtrading')""",
    # Days whose `overtrading` flag waits for a poll that brings a closed trade of that day
    # (`A2-discipline` AC-11, spec 6.16)
    """CREATE TABLE IF NOT EXISTS overtrading_due (
        trader_id TEXT NOT NULL, account_id TEXT NOT NULL, day TEXT NOT NULL,
        PRIMARY KEY (account_id, day))""",
    # An account's challenge rules, as the trader stated them (`A2-challenge-guard` AC-2)
    """CREATE TABLE IF NOT EXISTS challenge_rules (
        trader_id TEXT NOT NULL, account_id TEXT NOT NULL, rules TEXT NOT NULL,
        updated_at TEXT NOT NULL, PRIMARY KEY (trader_id, account_id))""",
    # The warnings the guard raised (`A2-challenge-guard` AC-15). `batch_id` is the review
    # batch whose message or notice carries it
    """CREATE TABLE IF NOT EXISTS challenge_warnings (
        trader_id TEXT NOT NULL, account_id TEXT NOT NULL, state_id INTEGER NOT NULL,
        batch_id INTEGER NOT NULL, limit_name TEXT NOT NULL, level INTEGER NOT NULL,
        share TEXT NOT NULL, basis TEXT NOT NULL, used TEXT NOT NULL, floor TEXT NOT NULL,
        money_left TEXT NOT NULL, day_start TEXT, updated TEXT NOT NULL,
        raised_at TEXT NOT NULL)""",
    # One morning brief per trader and date (`A3-morning-brief` AC-6): `sent` with the review
    # batch that carries it, or `skipped`
    """CREATE TABLE IF NOT EXISTS briefs (
        trader_id TEXT NOT NULL, day TEXT NOT NULL, state TEXT NOT NULL, batch_id INTEGER,
        send_at TEXT NOT NULL, PRIMARY KEY (trader_id, day))""",
    # The events a trader's news warnings cover (`A3-reminders` AC-15): `sent` with the review
    # batch that carries them, or `skipped`
    """CREATE TABLE IF NOT EXISTS news_warnings (
        trader_id TEXT NOT NULL, currency TEXT NOT NULL, title TEXT NOT NULL, at TEXT NOT NULL,
        state TEXT NOT NULL, batch_id INTEGER, PRIMARY KEY (trader_id, currency, title, at))""",
    # The poller's own state, one row for the service, so no `trader_id`
    """CREATE TABLE IF NOT EXISTS account_poll (
        id INTEGER PRIMARY KEY, polled TEXT, error TEXT)""",
    # The service's push key pair, one row, so no `trader_id` (`A3-push` D-2)
    """CREATE TABLE IF NOT EXISTS push_keys (
        id INTEGER PRIMARY KEY, private_key TEXT NOT NULL, public_key TEXT NOT NULL)""",
    # A browser's push subscription, one trader's at a time (`A3-push` D-3)
    """CREATE TABLE IF NOT EXISTS push_subscriptions (
        endpoint TEXT PRIMARY KEY, trader_id TEXT NOT NULL, p256dh TEXT NOT NULL,
        auth TEXT NOT NULL, created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS push_subscriptions_by_trader ON push_subscriptions (trader_id)",
)

# Columns added to a table after it was made: added on open where it lacks them
ADDED_COLUMNS = (
    ("account_trades", "stop_loss", "TEXT"),
    ("account_trades", "take_profit", "TEXT"),
    ("account_trades", "batch", "INTEGER"),
    ("account_positions", "batch", "INTEGER"),
    ("account_states", "guard", "TEXT"),  # `pending`, then `checked`; NULL: nothing to check
    ("profiles", "brief_time", "TEXT"),  # NULL: the default
    ("profiles", "brief_set_at", "TEXT"),  # when the trader last changed it
    ("calendar_state", "covered_from", "TEXT"),  # NULL until the next fetch
    ("profiles", "market_dates", "TEXT"),  # NULL in these three: the default
    ("profiles", "news_lead", "TEXT"),  # minutes, or `off`
    ("profiles", "news_currencies", "TEXT"),  # a JSON list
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


def _linked(row: sqlite3.Row) -> LinkedAccount:
    return LinkedAccount(
        id=row["id"],
        trader_id=row["trader_id"],
        zone=row["zone"],
        login=row["login"],
        broker=row["broker"],
        name=row["name"],
        currency=row["currency"],
        held=bool(row["held"]),
        capped=bool(row["capped"]),
        polled=_moment(row["polled"]),
    )


def _cleaned(text: str | None) -> str | None:
    """Text from Myfxbook, before it is stored (`A2-accounts` 9.1)."""
    return None if text is None else clean(text) or None


def _amount(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _given(value: datetime | None) -> str | None:
    """A time as Myfxbook gave it: a naive one stays naive (`A2-accounts` D-4)."""
    return None if value is None else value.isoformat()


def _decimal(text: str | None) -> Decimal | None:
    return None if text is None else Decimal(text)


def _moment(text: str | None) -> datetime | None:
    return None if text is None else datetime.fromisoformat(text)


def _position(row: sqlite3.Row) -> Position:
    return Position(
        symbol=row["symbol"],
        side=row["side"],
        volume=_decimal(row["volume"]),
        opened=_moment(row["opened"]),
        open_price=_decimal(row["open_price"]),
        stop_loss=_decimal(row["stop_loss"]),
        take_profit=_decimal(row["take_profit"]),
        swap=_decimal(row["swap"]),
        profit=_decimal(row["profit"]),
    )


def _trade(row: sqlite3.Row) -> ClosedTrade:
    return ClosedTrade(
        symbol=row["symbol"],
        side=row["side"],
        volume=_decimal(row["volume"]),
        opened=_moment(row["opened"]),
        closed=_moment(row["closed"]),
        open_price=_decimal(row["open_price"]),
        close_price=_decimal(row["close_price"]),
        profit=_decimal(row["profit"]),
        commission=_decimal(row["commission"]),
        swap=_decimal(row["swap"]),
        stop_loss=_decimal(row["stop_loss"]),
        take_profit=_decimal(row["take_profit"]),
    )


# The match key of `A2-discipline` AC-11
def _key(p: Position) -> tuple:
    return (p.symbol, p.side, p.volume, p.opened, p.open_price)


def _save_read(
    db: sqlite3.Connection,
    trader_id: str,
    account_id: str,
    read: AccountRead,
    review_at: datetime | None = None,
) -> Added:
    """The state and the history of a read; with `review_at`, also a review batch made then
    for what is new in it, and a new state of an account with challenge rules is marked for
    the guard. Call it after a write, which holds the lock that keeps another
    writer from adding the same state in between."""
    states = entries = 0
    new_positions: list[int] = []  # rowids
    new_trades: list[int] = []
    key = (trader_id, account_id)
    state = read.state
    if state is not None:
        latest = db.execute(
            "SELECT id, updated FROM account_states WHERE account_id = ? ORDER BY id DESC LIMIT 1",
            (account_id,),
        ).fetchone()
        if latest is None or latest["updated"] != _text(state.updated):
            states = 1
            shown: Counter[tuple] = Counter()  # equal positions each count
            if latest is not None:
                rows = db.execute(
                    "SELECT * FROM account_positions WHERE state_id = ?", (latest["id"],)
                )
                shown = Counter(_key(_position(row)) for row in rows)
            state_id = db.execute(
                "INSERT INTO account_states (trader_id, account_id, updated, balance, equity) "
                "VALUES (?, ?, ?, ?, ?)",
                (*key, _text(state.updated), _amount(state.balance), _amount(state.equity)),
            ).lastrowid
            if review_at is not None:
                db.execute(
                    "UPDATE account_states SET guard = 'pending' WHERE id = ? AND EXISTS "
                    "(SELECT 1 FROM challenge_rules WHERE trader_id = ? AND account_id = ?)",
                    (state_id, *key),
                )
            for position in state.positions:
                position = replace(position, symbol=_cleaned(position.symbol))
                rowid = db.execute(
                    "INSERT INTO account_positions (state_id, trader_id, account_id, symbol, "
                    "side, volume, opened, open_price, stop_loss, take_profit, swap, profit) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        state_id,
                        *key,
                        position.symbol,
                        position.side,
                        _amount(position.volume),
                        _given(position.opened),
                        _amount(position.open_price),
                        _amount(position.stop_loss),
                        _amount(position.take_profit),
                        _amount(position.swap),
                        _amount(position.profit),
                    ),
                ).lastrowid
                if shown[_key(position)]:
                    shown[_key(position)] -= 1
                else:
                    new_positions.append(rowid)
    for entry in read.history or []:
        if isinstance(entry, Transfer):
            entries += db.execute(
                "INSERT OR IGNORE INTO account_transfers (trader_id, account_id, kind, at, "
                "amount) VALUES (?, ?, ?, ?, ?)",
                (*key, entry.kind, _given(entry.at), _amount(entry.amount)),
            ).rowcount
        else:
            added = db.execute(
                "INSERT OR IGNORE INTO account_trades (trader_id, account_id, symbol, side, "
                "volume, opened, closed, open_price, close_price, profit, commission, swap, "
                "stop_loss, take_profit) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    *key,
                    _cleaned(entry.symbol),
                    entry.side,
                    _amount(entry.volume),
                    _given(entry.opened),
                    _given(entry.closed),
                    _amount(entry.open_price),
                    _amount(entry.close_price),
                    _amount(entry.profit),
                    _amount(entry.commission),
                    _amount(entry.swap),
                    _amount(entry.stop_loss),
                    _amount(entry.take_profit),
                ),
            )
            if added.rowcount:
                entries += 1
                new_trades.append(added.lastrowid)
    batch = None
    if review_at is not None and (new_trades or new_positions):
        batch = db.execute(
            "INSERT INTO review_batches (trader_id, account_id, state, updated, created_at) "
            "VALUES (?, ?, 'pending', ?, ?)",
            (*key, None if state is None else _text(state.updated), _text(review_at)),
        ).lastrowid
        for table, rowids in (
            ("account_trades", new_trades),
            ("account_positions", new_positions),
        ):
            db.executemany(
                f"UPDATE {table} SET batch = ? WHERE rowid = ?", [(batch, i) for i in rowids]
            )
    return Added(states, entries, batch)


def _record(subject: Subject) -> dict[str, str | None]:
    """A flag's trade or position, to be stored as JSON."""
    closed = isinstance(subject, StoredTrade)
    record = subject.trade if isinstance(subject, StoredTrade) else subject.position
    values: dict[str, str | None] = {"kind": "trade" if closed else "position"}
    for field in fields(record):
        value = getattr(record, field.name)
        if isinstance(value, datetime):
            value = value.isoformat()
        values[field.name] = None if value is None else str(value)
    return values


def _restored(values: dict[str, str | None]) -> ClosedTrade | Position:
    kind = ClosedTrade if values.pop("kind") == "trade" else Position

    def value(name: str, text: str | None) -> Any:
        if name in ("symbol", "side"):
            return text
        return _moment(text) if name in ("opened", "closed") else _decimal(text)

    return kind(**{name: value(name, text) for name, text in values.items()})


def _subject_key(subject: Subject) -> str:
    """What a flag is once per (`A2-discipline` AC-16). A closed trade: the stored trade, by
    the columns of `account_trades_once` as stored, so two trades sharing the match key of
    AC-11 (equal partial closes, spec 6.8) each get their flags and a batch is never told "no
    rule was broken" for a trade that broke one (AC-23). A position: the match key of AC-11,
    the same for `0.1` and `0.10`, so it is flagged once across states; apart from its closed
    trade, which gets its own flags (spec 6.7); with its place among equal positions after the
    first (`StoredPosition.nth`), so equal positions each get their flags."""
    if isinstance(subject, StoredTrade):
        t = subject.trade
        return _json(
            [
                "trade", t.symbol, t.side, _amount(t.volume), _given(t.opened),
                _given(t.closed), _amount(t.open_price), _amount(t.close_price),
                _amount(t.profit), _amount(t.commission), _amount(t.swap),
            ]
        )  # fmt: skip
    symbol, side, volume, opened, price = subject.key

    def number(value: Decimal | None) -> str | None:
        return None if value is None else f"{value.normalize():f}"

    key = ["position", symbol, side, number(volume), _given(opened), number(price)]
    return _json(key + [subject.nth] if subject.nth else key)


def _batch(row: sqlite3.Row) -> ReviewBatch:
    return ReviewBatch(
        id=row["id"],
        trader_id=row["trader_id"],
        account_id=row["account_id"],
        chat_id=row["chat_id"],
        state=row["state"],
        kind=row["kind"],
        bundle=None if row["bundle"] is None else json.loads(row["bundle"]),
        updated=_moment(row["updated"]),
    )


def _add_flags(
    db: sqlite3.Connection,
    trader_id: str,
    account_id: str,
    flags: Sequence[Flag],
    now: datetime,
) -> list[Flag]:
    added = []
    for flag in flags:
        inserted = db.execute(
            "INSERT OR IGNORE INTO flags (trader_id, account_id, rule, severity, threshold, "
            "measured, subject, subject_key, used, day, raised_at) "
            "SELECT trader_id, id, ?, ?, ?, ?, ?, ?, ?, ?, ? FROM accounts "
            "WHERE trader_id = ? AND id = ?",
            (
                flag.rule,
                flag.severity,
                _amount(flag.threshold),
                _amount(flag.measured),
                _json(_record(flag.subject)),
                _subject_key(flag.subject),
                _json([_record(s) for s in flag.used]),
                None if flag.day is None else flag.day.isoformat(),
                _text(now),
                trader_id,
                account_id,
            ),
        ).rowcount
        if inserted:
            added.append(flag)
    return added


def _stored_flag(row: sqlite3.Row) -> StoredFlag:
    return StoredFlag(
        rule=row["rule"],
        severity=row["severity"],
        threshold=_decimal(row["threshold"]),
        measured=_decimal(row["measured"]),
        subject=_restored(json.loads(row["subject"])),
        used=tuple(_restored(values) for values in json.loads(row["used"])),
        day=None if row["day"] is None else date.fromisoformat(row["day"]),
        raised_at=datetime.fromisoformat(row["raised_at"]),
    )


def _stored_state(row: sqlite3.Row) -> AccountState:
    """A state without its positions."""
    return AccountState(
        updated=datetime.fromisoformat(row["updated"]),
        balance=_decimal(row["balance"]),
        equity=_decimal(row["equity"]),
        positions=(),
    )


def _warning(row: sqlite3.Row) -> StoredWarning:
    return StoredWarning(
        trader_id=row["trader_id"],
        account_id=row["account_id"],
        batch_id=row["batch_id"],
        limit=row["limit_name"],
        level=row["level"],
        share=Decimal(row["share"]),
        basis=row["basis"],
        used=Decimal(row["used"]),
        floor=Decimal(row["floor"]),
        money_left=Decimal(row["money_left"]),
        day_start=_decimal(row["day_start"]),
        updated=datetime.fromisoformat(row["updated"]),
        raised_at=datetime.fromisoformat(row["raised_at"]),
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
                    for table, column, kind in ADDED_COLUMNS:
                        columns = db.execute(f"PRAGMA table_info({table})").fetchall()
                        if column not in [c[1] for c in columns]:
                            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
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

    def trader_created(self, trader_id: str) -> datetime | None:
        rows = self._read("SELECT created_at FROM traders WHERE id = ?", (trader_id,))
        return datetime.fromisoformat(rows[0]["created_at"]) if rows else None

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
            "SELECT language, tone, detail, time_zone, instructions, "
            "COALESCE(brief_time, ?) AS brief_time, market_dates, news_lead, news_currencies "
            "FROM profiles WHERE trader_id = ?",
            (DEFAULT_PROFILE.brief_time, trader_id),
        )
        if not rows:
            return None
        row = dict(rows[0])
        market_dates, lead = row.pop("market_dates"), row.pop("news_lead")
        codes = row.pop("news_currencies")
        return Profile(
            **row,
            market_dates=market_dates or DEFAULT_PROFILE.market_dates,
            news_lead=DEFAULT_PROFILE.news_lead
            if lead is None
            else lead
            if lead == NEWS_OFF
            else int(lead),
            news_currencies=DEFAULT_PROFILE.news_currencies
            if codes is None
            else tuple(json.loads(codes)),
        )

    def set_profile(self, trader_id: str, profile: Profile, now: datetime) -> None:
        """`brief_set_at` moves to `now` only when the brief time differs from the stored one,
        or from the default where none is stored (`A3-morning-brief` AC-9)."""
        default = DEFAULT_PROFILE.brief_time
        self._write(
            "INSERT INTO profiles (trader_id, language, tone, detail, time_zone, instructions, "
            "updated_at, brief_time, brief_set_at, market_dates, news_lead, news_currencies) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (trader_id) DO UPDATE SET language = excluded.language, "
            "tone = excluded.tone, detail = excluded.detail, time_zone = excluded.time_zone, "
            "instructions = excluded.instructions, updated_at = excluded.updated_at, "
            "market_dates = excluded.market_dates, news_lead = excluded.news_lead, "
            "news_currencies = excluded.news_currencies, "
            "brief_time = excluded.brief_time, brief_set_at = CASE "
            "WHEN COALESCE(profiles.brief_time, ?) = excluded.brief_time "
            "THEN profiles.brief_set_at ELSE excluded.updated_at END",
            (
                trader_id,
                profile.language,
                profile.tone,
                profile.detail,
                profile.time_zone,
                profile.instructions,
                _text(now),
                profile.brief_time,
                None if profile.brief_time == default else _text(now),
                profile.market_dates,
                str(profile.news_lead),
                json.dumps(list(profile.news_currencies)),
                default,
            ),
        )

    def brief_set_at(self, trader_id: str) -> datetime | None:
        rows = self._read("SELECT brief_set_at FROM profiles WHERE trader_id = ?", (trader_id,))
        at = rows[0]["brief_set_at"] if rows else None
        return datetime.fromisoformat(at) if at else None

    # The morning briefs (`A3-morning-brief`)

    def brief_traders(self) -> list[str]:
        rows = self._read("SELECT id FROM traders ORDER BY id", ())
        return [row["id"] for row in rows if row["id"] not in TEST_TRADERS]

    def briefs_done(self, trader_id: str) -> set[date]:
        rows = self._read("SELECT day FROM briefs WHERE trader_id = ?", (trader_id,))
        return {date.fromisoformat(row["day"]) for row in rows}

    def last_brief_send(self, trader_id: str) -> datetime | None:
        rows = self._read(
            "SELECT MAX(send_at) AS at FROM briefs WHERE trader_id = ? AND state = 'sent'",
            (trader_id,),
        )
        return _moment(rows[0]["at"])

    def add_brief(
        self, trader_id: str, day: date, send_at: datetime, bundle: dict[str, Any]
    ) -> int | None:
        with self._transaction() as db:
            taken = db.execute(
                "INSERT OR IGNORE INTO briefs (trader_id, day, state, send_at) "
                "VALUES (?, ?, 'sent', ?)",
                (trader_id, day.isoformat(), _text(send_at)),
            )
            if not taken.rowcount:
                return None
            batch_id = db.execute(
                "INSERT INTO review_batches (trader_id, account_id, state, kind, bundle, "
                "created_at) VALUES (?, '', 'checked', 'brief', ?, ?)",
                (trader_id, _json(bundle), _text(send_at)),
            ).lastrowid
            db.execute(
                "UPDATE briefs SET batch_id = ? WHERE trader_id = ? AND day = ?",
                (batch_id, trader_id, day.isoformat()),
            )
        return batch_id

    def skip_brief(self, trader_id: str, day: date, now: datetime) -> bool:
        return self._write(
            "INSERT OR IGNORE INTO briefs (trader_id, day, state, send_at) "
            "VALUES (?, ?, 'skipped', ?)",
            (trader_id, day.isoformat(), _text(now)),
        )

    def brief_of(self, trader_id: str, batch_id: int) -> tuple[date, datetime] | None:
        rows = self._read(
            "SELECT day, send_at FROM briefs WHERE trader_id = ? AND batch_id = ?",
            (trader_id, batch_id),
        )
        if not rows:
            return None
        return date.fromisoformat(rows[0]["day"]), datetime.fromisoformat(rows[0]["send_at"])

    def drop_brief(self, trader_id: str, batch_id: int) -> None:
        with self._transaction() as db:
            db.execute(
                "UPDATE review_batches SET state = 'sent' "
                "WHERE trader_id = ? AND id = ? AND state = 'checked'",
                (trader_id, batch_id),
            )
            db.execute(
                "UPDATE briefs SET state = 'skipped' WHERE trader_id = ? AND batch_id = ?",
                (trader_id, batch_id),
            )

    # The news warnings (`A3-reminders`)

    def news_covered(self, trader_id: str) -> set[EventKey]:
        rows = self._read(
            "SELECT currency, title, at FROM news_warnings WHERE trader_id = ?", (trader_id,)
        )
        return {(r["currency"], r["title"], datetime.fromisoformat(r["at"])) for r in rows}

    def add_news(
        self,
        trader_id: str,
        group: Sequence[CalendarEvent],
        send_at: datetime,
        bundle: dict[str, Any],
    ) -> int | None:
        with self._transaction() as db:
            batch_id = db.execute(
                "INSERT INTO review_batches (trader_id, account_id, state, kind, bundle, "
                "created_at) VALUES (?, '', 'checked', 'news', ?, ?)",
                (trader_id, _json(bundle), _text(send_at)),
            ).lastrowid
            for key in map(event_key, group):
                taken = db.execute(
                    "INSERT OR IGNORE INTO news_warnings (trader_id, currency, title, at, "
                    "state, batch_id) VALUES (?, ?, ?, ?, 'sent', ?)",
                    (trader_id, key[0], key[1], _text(key[2]), batch_id),
                )
                if not taken.rowcount:
                    db.rollback()
                    return None
        return batch_id

    def skip_news(self, trader_id: str, group: Sequence[CalendarEvent], now: datetime) -> None:
        with self._transaction() as db:
            db.executemany(
                "INSERT OR IGNORE INTO news_warnings (trader_id, currency, title, at, state) "
                "VALUES (?, ?, ?, ?, 'skipped')",
                [(trader_id, c, title, _text(at)) for c, title, at in map(event_key, group)],
            )

    def news_of(self, trader_id: str, batch_id: int) -> datetime | None:
        rows = self._read(
            "SELECT MIN(at) AS at FROM news_warnings WHERE trader_id = ? AND batch_id = ?",
            (trader_id, batch_id),
        )
        return _moment(rows[0]["at"])

    def drop_news(self, trader_id: str, batch_id: int, now: datetime) -> None:
        with self._transaction() as db:
            db.execute(
                "UPDATE review_batches SET state = 'sent' "
                "WHERE trader_id = ? AND id = ? AND state = 'checked'",
                (trader_id, batch_id),
            )
            db.execute(
                "DELETE FROM news_warnings WHERE trader_id = ? AND batch_id = ? AND at > ?",
                (trader_id, batch_id, _text(now)),
            )
            db.execute(
                "UPDATE news_warnings SET state = 'skipped' WHERE trader_id = ? AND batch_id = ?",
                (trader_id, batch_id),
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
                "INSERT OR REPLACE INTO calendar_state "
                "(id, fetched_at, covered_until, covered_from) VALUES (1, ?, ?, ?)",
                (_text(fetched_at), _text(weeks[-1].end), _text(weeks[0].start)),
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
        rows = self._read("SELECT * FROM calendar_state", ())
        if not rows:
            return CalendarState(None, None)
        return CalendarState(
            datetime.fromisoformat(rows[0]["fetched_at"]),
            datetime.fromisoformat(rows[0]["covered_until"]),
            None
            if rows[0]["covered_from"] is None
            else datetime.fromisoformat(rows[0]["covered_from"]),
        )

    # Trading accounts (`A2-accounts`)

    def link_account(
        self, trader_id: str, read: AccountRead, zone: str | None, now: datetime
    ) -> Added:
        account = read.account
        capped = read.history is not None and len(read.history) >= HISTORY_CAP
        with self._transaction() as db:
            db.execute(
                "INSERT INTO accounts (id, trader_id, zone, login, broker, name, currency, "
                "held, capped, polled) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                (
                    account.id,
                    trader_id,
                    zone,
                    _cleaned(account.login),
                    _cleaned(account.server),
                    _cleaned(account.name),
                    _cleaned(read.currency),
                    capped,
                    _text(now),
                ),
            )
            return _save_read(db, trader_id, account.id, read)

    def save_account_read(self, account_id: str, read: AccountRead, now: datetime) -> Added:
        account = read.account
        with self._transaction() as db:
            linked = db.execute(
                "UPDATE accounts SET login = ?, broker = ?, name = ?, currency = ?, held = 1, "
                "polled = ? WHERE id = ? RETURNING trader_id",
                (
                    _cleaned(account.login),
                    _cleaned(account.server),
                    _cleaned(account.name),
                    _cleaned(read.currency),
                    _text(now),
                    account_id,
                ),
            ).fetchall()
            if not linked:
                return Added(0, 0)
            return _save_read(db, linked[0]["trader_id"], account_id, read, review_at=now)

    def set_account_held(self, account_id: str, held: bool) -> None:
        self._write("UPDATE accounts SET held = ? WHERE id = ?", (held, account_id))

    def set_account_zone(self, account_id: str, zone: str | None) -> bool:
        return self._write("UPDATE accounts SET zone = ? WHERE id = ?", (zone, account_id))

    def remove_account(self, account_id: str) -> Removed | None:
        with self._transaction() as db:
            if not db.execute("DELETE FROM accounts WHERE id = ?", (account_id,)).rowcount:
                return None

            def delete(table: str) -> int:
                sql = f"DELETE FROM {table} WHERE account_id = ?"
                return db.execute(sql, (account_id,)).rowcount

            delete("flags")
            delete("review_batches")
            delete("overtrading_due")
            delete("challenge_rules")
            delete("challenge_warnings")
            return Removed(
                states=delete("account_states"),
                positions=delete("account_positions"),
                trades=delete("account_trades"),
                transfers=delete("account_transfers"),
            )

    def linked_account(self, account_id: str) -> LinkedAccount | None:
        rows = self._read("SELECT * FROM accounts WHERE id = ?", (account_id,))
        return _linked(rows[0]) if rows else None

    def linked_accounts(self) -> list[LinkedAccount]:
        return [_linked(row) for row in self._read("SELECT * FROM accounts ORDER BY rowid", ())]

    def trader_accounts(self, trader_id: str) -> list[LinkedAccount]:
        rows = self._read("SELECT * FROM accounts WHERE trader_id = ? ORDER BY rowid", (trader_id,))
        return [_linked(row) for row in rows]

    def latest_account_state(self, trader_id: str, account_id: str) -> AccountState | None:
        with self._transaction() as db:
            state = db.execute(
                "SELECT * FROM account_states WHERE trader_id = ? AND account_id = ? "
                "ORDER BY id DESC LIMIT 1",
                (trader_id, account_id),
            ).fetchone()
            if state is None:
                return None
            positions = db.execute(
                "SELECT * FROM account_positions WHERE trader_id = ? AND state_id = ? "
                "ORDER BY rowid",
                (trader_id, state["id"]),
            ).fetchall()
        return AccountState(
            updated=datetime.fromisoformat(state["updated"]),
            balance=_decimal(state["balance"]),
            equity=_decimal(state["equity"]),
            positions=tuple(_position(row) for row in positions),
        )

    def account_history(self, trader_id: str, account_id: str) -> list[ClosedTrade | Transfer]:
        sql = "SELECT * FROM {} WHERE trader_id = ? AND account_id = ? ORDER BY rowid"
        key = (trader_id, account_id)
        with self._transaction() as db:
            trades = db.execute(sql.format("account_trades"), key).fetchall()
            transfers = db.execute(sql.format("account_transfers"), key).fetchall()
        entries: list[ClosedTrade | Transfer] = [_trade(row) for row in trades]
        entries += [
            Transfer(row["kind"], _moment(row["at"]), _decimal(row["amount"])) for row in transfers
        ]

        def place(entry: ClosedTrade | Transfer) -> tuple[bool, datetime]:
            at = entry.closed if isinstance(entry, ClosedTrade) else entry.at
            return at is None, at or datetime.min

        return sorted(entries, key=place)

    def stored_trades(self, trader_id: str, account_id: str) -> list[TradeRow]:
        rows = self._read(
            "SELECT * FROM account_trades WHERE trader_id = ? AND account_id = ? ORDER BY rowid",
            (trader_id, account_id),
        )
        return [TradeRow(_trade(row), row["batch"]) for row in rows]

    def stored_positions(self, trader_id: str, account_id: str) -> list[PositionRow]:
        rows = self._read(
            "SELECT p.*, s.updated FROM account_positions AS p "
            "JOIN account_states AS s ON s.id = p.state_id "
            "WHERE p.trader_id = ? AND p.account_id = ? ORDER BY p.rowid",
            (trader_id, account_id),
        )
        return [
            PositionRow(_position(row), datetime.fromisoformat(row["updated"]), row["batch"])
            for row in rows
        ]

    # The discipline rules and flags: each filters by the trader

    def discipline_rules(self, trader_id: str) -> dict[str, Setting]:
        rows = self._read(
            'SELECT rule, "on", threshold FROM discipline_rules WHERE trader_id = ?', (trader_id,)
        )
        return {row["rule"]: Setting(bool(row["on"]), _decimal(row["threshold"])) for row in rows}

    def set_discipline_rules(self, trader_id: str, settings: Mapping[str, Setting]) -> None:
        with self._transaction() as db:
            db.executemany(
                'INSERT OR REPLACE INTO discipline_rules (trader_id, rule, "on", threshold) '
                "VALUES (?, ?, ?, ?)",
                [(trader_id, rule, s.on, _amount(s.threshold)) for rule, s in settings.items()],
            )

    def add_flags(
        self, trader_id: str, account_id: str, flags: Sequence[Flag], now: datetime
    ) -> list[Flag]:
        with self._transaction() as db:
            return _add_flags(db, trader_id, account_id, flags, now)

    def flags(self, trader_id: str, account_id: str) -> list[StoredFlag]:
        rows = self._read(
            "SELECT * FROM flags WHERE trader_id = ? AND account_id = ? ORDER BY raised_at, rowid",
            (trader_id, account_id),
        )
        return [_stored_flag(row) for row in rows]

    # Challenge rules (`A2-challenge-guard`): each filters by the trader

    def challenge_rules(self, trader_id: str, account_id: str) -> ChallengeRules | None:
        rows = self._read(
            "SELECT rules FROM challenge_rules WHERE trader_id = ? AND account_id = ?",
            (trader_id, account_id),
        )
        return ChallengeRules.model_validate_json(rows[0]["rules"]) if rows else None

    def set_challenge_rules(
        self, trader_id: str, account_id: str, rules: ChallengeRules, now: datetime
    ) -> bool:
        # Only the fields the trader stated, so the others stay defaults
        return self._write(
            "INSERT OR REPLACE INTO challenge_rules (trader_id, account_id, rules, updated_at) "
            "SELECT trader_id, id, ?, ? FROM accounts WHERE trader_id = ? AND id = ?",
            (rules.model_dump_json(exclude_unset=True), _text(now), trader_id, account_id),
        )

    def clear_challenge_rules(self, trader_id: str, account_id: str) -> bool:
        return self._write(
            "DELETE FROM challenge_rules WHERE trader_id = ? AND account_id = ?",
            (trader_id, account_id),
        )

    # The guard (`A2-challenge-guard`)

    def pending_guard_states(self) -> list[GuardState]:
        rows = self._read(
            "SELECT id, trader_id, account_id FROM account_states WHERE guard = 'pending' "
            "ORDER BY id",
            (),
        )
        return [GuardState(row["trader_id"], row["account_id"], row["id"]) for row in rows]

    def state_and_previous(
        self, trader_id: str, account_id: str, state_id: int
    ) -> tuple[AccountState, AccountState | None] | None:
        rows = self._read(
            "SELECT * FROM account_states WHERE trader_id = ? AND account_id = ? AND id <= ? "
            "ORDER BY id DESC LIMIT 2",
            (trader_id, account_id, state_id),
        )
        if not rows or rows[0]["id"] != state_id:
            return None
        previous = _stored_state(rows[1]) if len(rows) > 1 else None
        return _stored_state(rows[0]), previous

    def save_checked_state(
        self,
        trader_id: str,
        state_id: int,
        warnings: Sequence[LimitStatus],
        bundle: dict[str, Any] | None,
        now: datetime,
    ) -> bool:
        with self._transaction() as db:
            taken = db.execute(
                "UPDATE account_states SET guard = 'checked' "
                "WHERE trader_id = ? AND id = ? AND guard = 'pending' "
                "RETURNING account_id, updated",
                (trader_id, state_id),
            ).fetchall()
            if not taken:
                return False
            if not warnings:
                return True
            account_id, updated = taken[0]["account_id"], taken[0]["updated"]
            batch_id = db.execute(
                "INSERT INTO review_batches (trader_id, account_id, state, kind, bundle, "
                "updated, created_at) VALUES (?, ?, 'checked', 'warning', ?, ?, ?)",
                (trader_id, account_id, _json(bundle), updated, _text(now)),
            ).lastrowid
            db.executemany(
                "INSERT INTO challenge_warnings (trader_id, account_id, state_id, batch_id, "
                "limit_name, level, share, basis, used, floor, money_left, day_start, "
                "updated, raised_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        trader_id,
                        account_id,
                        state_id,
                        batch_id,
                        w.limit,
                        w.level,
                        _amount(w.share),
                        w.basis,
                        _amount(w.used),
                        _amount(w.floor),
                        _amount(w.money_left),
                        _amount(w.day_start),
                        updated,
                        _text(now),
                    )
                    for w in warnings
                ],
            )
        return True

    def challenge_warnings(self, trader_id: str, account_id: str) -> list[StoredWarning]:
        rows = self._read(
            "SELECT * FROM challenge_warnings WHERE trader_id = ? AND account_id = ? "
            "ORDER BY rowid",
            (trader_id, account_id),
        )
        return [_warning(row) for row in rows]

    # Review batches (`A2-discipline`)

    def review_batches(self, state: str) -> list[ReviewBatch]:
        rows = self._read("SELECT * FROM review_batches WHERE state = ? ORDER BY id", (state,))
        return [_batch(row) for row in rows]

    def review_batch(self, trader_id: str, batch_id: int) -> ReviewBatch | None:
        rows = self._read(
            "SELECT * FROM review_batches WHERE trader_id = ? AND id = ?", (trader_id, batch_id)
        )
        return _batch(rows[0]) if rows else None

    def overtrading_due(self, trader_id: str, account_id: str) -> frozenset[date]:
        rows = self._read(
            "SELECT day FROM overtrading_due WHERE trader_id = ? AND account_id = ?",
            (trader_id, account_id),
        )
        return frozenset(date.fromisoformat(row["day"]) for row in rows)

    def save_checked_batch(
        self,
        trader_id: str,
        batch_id: int,
        flags: Sequence[Flag],
        now: datetime,
        describe: Callable[[list[Flag]], tuple[Kind, dict[str, Any]]],
        *,
        due: Collection[date],
    ) -> bool:
        key = (trader_id, batch_id)
        with self._transaction() as db:
            taken = db.execute(
                "UPDATE review_batches SET state = 'checked' "
                "WHERE trader_id = ? AND id = ? AND state = 'pending' RETURNING account_id",
                key,
            ).fetchall()
            if not taken:
                return False
            account_id = taken[0]["account_id"]
            added = _add_flags(db, trader_id, account_id, flags, now)
            db.execute(
                "DELETE FROM overtrading_due WHERE trader_id = ? AND account_id = ?",
                (trader_id, account_id),
            )
            db.executemany(
                "INSERT INTO overtrading_due (trader_id, account_id, day) VALUES (?, ?, ?)",
                [(trader_id, account_id, day.isoformat()) for day in sorted(due)],
            )
            kind, bundle = describe(added)
            db.execute(
                "UPDATE review_batches SET kind = ?, bundle = ? WHERE trader_id = ? AND id = ?",
                (kind, _json(bundle), *key),
            )
        return True

    def add_checked_batch(
        self,
        trader_id: str,
        chat_id: str,
        kind: Kind,
        bundle: dict[str, Any],
        now: datetime,
        account_id: str = "",
    ) -> int:
        with self._transaction() as db:
            added = db.execute(
                "INSERT INTO review_batches (trader_id, account_id, chat_id, state, kind, "
                "bundle, created_at) VALUES (?, ?, ?, 'checked', ?, ?, ?)",
                (trader_id, account_id, chat_id, kind, _json(bundle), _text(now)),
            )
            assert added.lastrowid is not None
            return added.lastrowid

    def review_chat(self, trader_id: str, chat_kind: ChatKind) -> str | None:
        rows = self._read(
            "SELECT c.id FROM review_chats AS r JOIN chats AS c "
            "ON c.id = r.chat_id AND c.trader_id = r.trader_id "
            "WHERE r.trader_id = ? AND r.kind = ?",
            (trader_id, chat_kind),
        )
        return rows[0]["id"] if rows else None

    def send_review(
        self,
        trader_id: str,
        batch_id: int,
        message: Message | None,
        new_chat: tuple[ChatKind, str] | None = None,
    ) -> bool:
        with self._transaction() as db:
            taken = db.execute(
                "UPDATE review_batches SET state = 'sent' "
                "WHERE trader_id = ? AND id = ? AND state = 'checked'",
                (trader_id, batch_id),
            ).rowcount
            if not taken:
                return False
            if message is None:
                return True
            if new_chat is not None:
                chat_kind, title = new_chat
                db.execute(
                    "INSERT INTO chats (id, trader_id, title, updated_at) VALUES (?, ?, ?, ?)",
                    (message.chat_id, trader_id, title, _text(message.created_at)),
                )
                db.execute(
                    "INSERT OR REPLACE INTO review_chats (trader_id, kind, chat_id) "
                    "VALUES (?, ?, ?)",
                    (trader_id, chat_kind, message.chat_id),
                )
            if not _add_message(db, trader_id, message):
                db.rollback()
                return False
            db.execute(
                "UPDATE chats SET unread = 1 WHERE trader_id = ? AND id = ?",
                (trader_id, message.chat_id),
            )
        return True

    def end_reply_with_notice(self, trader_id: str, reply: Message, notice: Message) -> None:
        with self._transaction() as db:
            db.execute(
                "UPDATE messages SET parts = ?, status = ? "
                "WHERE trader_id = ? AND chat_id = ? AND id = ?",
                (_json(reply.parts), reply.status, trader_id, reply.chat_id, reply.id),
            )
            if _add_message(db, trader_id, notice):
                db.execute(
                    "UPDATE chats SET unread = 1 WHERE trader_id = ? AND id = ?",
                    (trader_id, notice.chat_id),
                )

    def account_poll(self) -> AccountPoll:
        rows = self._read("SELECT polled, error FROM account_poll", ())
        if not rows:
            return AccountPoll(None, None)
        return AccountPoll(_moment(rows[0]["polled"]), rows[0]["error"])

    def set_account_poll(self, poll: AccountPoll) -> None:
        self._write(
            "INSERT OR REPLACE INTO account_poll (id, polled, error) VALUES (1, ?, ?)",
            (None if poll.polled is None else _text(poll.polled), poll.error),
        )

    # The cursor of `backtester`'s event feed: service-wide, so no trader ID

    def event_cursor(self) -> int | None:
        rows = self._read("SELECT last_event_id FROM event_cursor", ())
        return rows[0]["last_event_id"] if rows else None

    def set_event_cursor(self, event_id: int) -> None:
        self._write(
            "INSERT OR REPLACE INTO event_cursor (id, last_event_id) VALUES (1, ?)", (event_id,)
        )

    # The push key pair and the browsers' subscriptions (`A3-push` AC-10)

    def push_keys(self) -> PushKeys | None:
        rows = self._read("SELECT private_key, public_key FROM push_keys", ())
        return PushKeys(rows[0]["private_key"], rows[0]["public_key"]) if rows else None

    def add_push_keys(self, keys: PushKeys) -> PushKeys:
        with self._transaction() as db:
            db.execute(
                "INSERT OR IGNORE INTO push_keys (id, private_key, public_key) VALUES (1, ?, ?)",
                (keys.private_key, keys.public_key),
            )
            row = db.execute("SELECT private_key, public_key FROM push_keys").fetchone()
            return PushKeys(row["private_key"], row["public_key"])

    def put_push_subscription(self, trader_id: str, sub: PushSubscription, now: datetime) -> None:
        self._write(
            "INSERT OR REPLACE INTO push_subscriptions "
            "(endpoint, trader_id, p256dh, auth, created_at) VALUES (?, ?, ?, ?, ?)",
            (sub.endpoint, trader_id, sub.p256dh, sub.auth, _text(now)),
        )

    def holds_push_subscription(self, trader_id: str, endpoint: str) -> bool:
        return bool(
            self._read(
                "SELECT 1 FROM push_subscriptions WHERE trader_id = ? AND endpoint = ?",
                (trader_id, endpoint),
            )
        )

    def push_subscriptions(self, trader_id: str) -> list[PushSubscription]:
        rows = self._read(
            "SELECT endpoint, p256dh, auth FROM push_subscriptions WHERE trader_id = ? "
            "ORDER BY rowid",
            (trader_id,),
        )
        return [PushSubscription(row["endpoint"], row["p256dh"], row["auth"]) for row in rows]

    def delete_push_subscription(self, endpoint: str, trader_id: str | None = None) -> bool:
        return self._write(
            "DELETE FROM push_subscriptions "
            "WHERE endpoint = ? AND trader_id = COALESCE(?, trader_id)",
            (endpoint, trader_id),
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
