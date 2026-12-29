"""The ports the use cases need. `adapters.store.Store` satisfies `Store`; the model providers
in `adapters` and the scripted fake in `tests/fakes.py` satisfy `Model`;
`adapters.backtester.BacktesterClient` and the fake there satisfy `Backtester`."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, Protocol

from assistant.domain.accounts import (
    AccountPoll,
    AccountRead,
    AccountState,
    Added,
    ClosedTrade,
    LinkedAccount,
    Position,
    Removed,
    Transfer,
)
from assistant.domain.calendar import CalendarEvent, CalendarState, SourceWeek
from assistant.domain.challenge import Basis, ChallengeRules, Limit, LimitStatus
from assistant.domain.chats import Chat, Message, ModelTurn, Part
from assistant.domain.discipline import Flag, Setting, Severity
from assistant.domain.marks import Mark, MarkState
from assistant.domain.news import EventKey
from assistant.domain.push import PushKeys, PushSubscription
from assistant.domain.reviews import ChatKind, Kind
from assistant.domain.traders import ModelChoice, Profile, Session, Trader
from assistant.domain.usage import Purpose, UsageEntry


class StoreError(Exception):
    """The store cannot be opened, read or written."""


@dataclass(frozen=True)
class ChatJob:
    """A backtest job that a `run_backtest` call in a chat returned (`A1-backtests-in-chat`
    AC-23)."""

    trader_id: str
    chat_id: str
    job_id: str
    job: dict[str, Any]  # the answer the chat got
    sent: bool  # its report-back is added, or is not owed (AC-35)
    # The report-back's parts, built and not yet added: owed while not `sent`, kept for a retry
    # once closed (AC-35, AC-39); None once added
    held: list[Part] | None


@dataclass(frozen=True)
class TradeRow:
    """A stored closed trade and the review batch a poll put it in (`A2-discipline` AC-17);
    `None` for one stored by a link or before this feature."""

    trade: ClosedTrade
    batch: int | None


@dataclass(frozen=True)
class PositionRow:
    """An open position of one stored state, with the state's update time; `batch` only on the
    state that first showed it."""

    position: Position
    updated: datetime
    batch: int | None


@dataclass(frozen=True)
class StoredFlag:
    """A stored flag (`A2-discipline` AC-15); `subject` and `used` as they were when it was
    raised, their times as stored."""

    rule: str
    severity: Severity
    threshold: Decimal | None
    measured: Decimal | None
    subject: ClosedTrade | Position
    used: tuple[ClosedTrade | Position, ...]
    day: date | None
    raised_at: datetime


@dataclass(frozen=True)
class ReviewBatch:
    """What one poll brought, to be reviewed (`A2-discipline` AC-17): `pending`, then
    `checked` with its kind and fact bundle, then `sent`."""

    id: int
    trader_id: str
    account_id: str
    chat_id: str | None  # the chat its message goes to, when not the standing one of its kind
    state: Literal["pending", "checked", "sent"]
    kind: Kind | None
    bundle: dict[str, Any] | None
    updated: datetime | None  # Myfxbook's update time of the read


@dataclass(frozen=True)
class GuardState:
    """A stored account state the guard has still to check (`A2-challenge-guard` AC-13)."""

    trader_id: str
    account_id: str
    state_id: int


@dataclass(frozen=True)
class StoredWarning:
    """A warning the guard raised (`A2-challenge-guard` AC-15); the figures are unrounded."""

    trader_id: str
    account_id: str
    batch_id: int  # of the review batch that carries its message
    limit: Limit
    level: int
    share: Decimal
    basis: Basis
    used: Decimal
    floor: Decimal
    money_left: Decimal
    day_start: Decimal | None  # of a daily warning
    updated: datetime  # the state's
    raised_at: datetime


class Store(Protocol):
    """Every call raises `StoreError` when the store fails. Times are timezone-aware.

    Each read and write of a chat takes the trader's ID: another trader's chat or message reads
    as a missing one, and a write to it changes nothing and returns False (AC-12).
    """

    def add_trader(self, trader_id: str, password_hash: str, now: datetime) -> bool:
        """False, and nothing changes, when the trader exists."""
        ...

    def trader(self, trader_id: str) -> Trader | None: ...

    def password_hash(self, trader_id: str) -> str | None: ...

    def set_password(self, trader_id: str, password_hash: str) -> bool: ...

    def set_user_profile(self, trader_id: str, user_profile_id: str) -> bool: ...

    def add_session(self, token_hash: str, trader_id: str, now: datetime) -> None: ...

    def session(self, token_hash: str) -> Session | None: ...

    def delete_session(self, token_hash: str) -> None: ...

    def delete_sessions(self, trader_id: str) -> None: ...

    def add_failed_login(self, trader_id: str, now: datetime) -> None:
        """Takes any typed ID, a trader's or not."""
        ...

    def failed_logins(self, trader_id: str, since: datetime) -> list[datetime]:
        """The failures at or after `since`, oldest first."""
        ...

    def clear_failed_logins(self, trader_id: str) -> None: ...

    # The profile and the model choice (`A1-settings` AC-29); None until one is saved

    def profile(self, trader_id: str) -> Profile | None: ...

    def set_profile(self, trader_id: str, profile: Profile, now: datetime) -> None: ...

    # When the trader last changed their brief time (`A3-morning-brief` AC-9); None: never
    def brief_set_at(self, trader_id: str) -> datetime | None: ...

    # The morning briefs (`A3-morning-brief` AC-6, AC-8, AC-15): one row per trader and date of
    # the trader's zone, `sent` once its batch is stored, `skipped` when none is owed

    def trader_created(self, trader_id: str) -> datetime | None:
        """When the trader was added (AC-8 looks back no further); None: no such trader."""
        ...

    def brief_traders(self) -> list[str]:
        """Every trader a scheduled brief may go to: all but the eval trader."""
        ...

    def briefs_done(self, trader_id: str) -> set[date]:
        """The dates with a brief sent or skipped."""
        ...

    def last_brief_send(self, trader_id: str) -> datetime | None:
        """The send time of the trader's latest sent brief."""
        ...

    def add_brief(
        self, trader_id: str, day: date, send_at: datetime, bundle: dict[str, Any]
    ) -> int | None:
        """In one write: a `checked` review batch of kind `brief` holding `bundle`, and the
        date's brief. Returns the batch's ID; None, and nothing is stored, when the date already
        has a brief."""
        ...

    def skip_brief(self, trader_id: str, day: date, now: datetime) -> bool:
        """Records that no brief is owed for the date; False when it already has one."""
        ...

    def brief_of(self, trader_id: str, batch_id: int) -> tuple[date, datetime] | None:
        """The date and send time of the brief the batch carries, if it carries one."""
        ...

    def drop_brief(self, trader_id: str, batch_id: int) -> None:
        """In one write: the brief is `skipped`, and its batch is not to be sent."""
        ...

    # The news warnings (`A3-reminders` AC-15): the events a trader's warnings cover

    def news_covered(self, trader_id: str) -> set[EventKey]:
        """The events warned of or skipped."""
        ...

    def add_news(
        self,
        trader_id: str,
        group: Sequence[CalendarEvent],
        send_at: datetime,
        bundle: dict[str, Any],
    ) -> int | None:
        """In one write: a `checked` review batch of kind `news` holding `bundle`, and the
        group's events as covered by it. Returns the batch's ID; None, and nothing is stored,
        when one of them is already covered."""
        ...

    def skip_news(self, trader_id: str, group: Sequence[CalendarEvent], now: datetime) -> None:
        """Records that no warning is owed for the events."""
        ...

    def news_of(self, trader_id: str, batch_id: int) -> datetime | None:
        """The time of the first event of the warning the batch carries, if it carries one."""
        ...

    def drop_news(self, trader_id: str, batch_id: int, now: datetime) -> None:
        """In one write: the warning's events that started by `now` are `skipped`, its others
        are no longer covered, and its batch is not to be sent."""
        ...

    def model_choice(self, trader_id: str) -> ModelChoice | None: ...

    def set_model_choice(self, trader_id: str, choice: ModelChoice, now: datetime) -> None: ...

    def add_chat(self, trader_id: str, chat_id: str, title: str, now: datetime) -> None: ...

    def chats(self, trader_id: str) -> list[Chat]:
        """Most recent activity first (AC-10)."""
        ...

    def chat(self, trader_id: str, chat_id: str) -> Chat | None: ...

    def set_unread(self, trader_id: str, chat_id: str, unread: bool) -> bool: ...

    def add_message(self, trader_id: str, message: Message) -> bool:
        """Also moves the chat's last activity to the message's time."""
        ...

    def update_message(self, trader_id: str, message: Message) -> bool:
        """Replaces the parts and the status."""
        ...

    def messages(self, trader_id: str, chat_id: str) -> list[Message]:
        """In the order they were added."""
        ...

    def message(self, trader_id: str, chat_id: str, message_id: str) -> Message | None: ...

    def delete_message(
        self, trader_id: str, chat_id: str, message_id: str, reopen: Sequence[str] = ()
    ) -> bool:
        """With its model turns. In the same write, the closed report-backs of the jobs in
        `reopen` are owed again in the chat (`A1-backtests-in-chat` AC-39)."""
        ...

    def last_notice_seq(self) -> int:
        """The place of the newest notice of any trader in the order they were added; 0 for
        none."""
        ...

    def notices_after(self, seq: int) -> list[tuple[int, str, Message]]:
        """Every trader's notices added after place `seq`, oldest first, each with its place and
        trader ID."""
        ...

    # Report-backs (`A1-backtests-in-chat` AC-23–AC-26, AC-39)

    def add_chat_job(
        self,
        trader_id: str,
        chat_id: str,
        job_id: str,
        job: dict[str, Any],
        held: list[Part] | None = None,
    ) -> None:
        """Once per chat and job, in one write with its report-back's `held` parts when given:
        a later call changes nothing. It outlives the reply."""
        ...

    def chat_jobs(self, job_id: str) -> list[ChatJob]:
        """The job in every trader's chats: an event names no chat."""
        ...

    def chat_job(self, trader_id: str, chat_id: str, job_id: str) -> ChatJob | None:
        """The job in that trader's chat, when a call there returned it."""
        ...

    def held_jobs(self, trader_id: str | None = None, chat_id: str | None = None) -> list[ChatJob]:
        """Those whose report-back waits, of one chat or, with no arguments, of all; in the
        order the chats got the jobs."""
        ...

    def hold_report_back(
        self, trader_id: str, chat_id: str, job_id: str, parts: list[Part]
    ) -> None: ...

    def send_report_back(self, trader_id: str, job_id: str, notice: Message) -> bool:
        """In one write, adds the notice to its chat, marks the chat unread and the job sent in
        it. False, and nothing changes, when the job is already sent or not the chat's."""
        ...

    def close_report_back(
        self, trader_id: str, chat_id: str, job_id: str, parts: list[Part] | None = None
    ) -> None:
        """Marks the job sent in the chat with no notice (AC-35), keeping `parts`, or the parts
        held, for a retry that removes the card that showed it (AC-39)."""
        ...

    def add_finished_job(
        self, job_id: str, kept: dict[str, Any], now: datetime, forget_before: datetime
    ) -> None:
        """Keeps what the job's `job.finished` event brought (`kept`), replacing what an earlier
        one did, and forgets those kept before `forget_before`."""
        ...

    def finished_job(self, job_id: str, since: datetime) -> dict[str, Any] | None:
        """What the job's `job.finished` event brought, kept at or after `since`."""
        ...

    # Marks (`A1-autonomous-analysis` AC-8–AC-19)

    def add_mark(self, mark: Mark) -> bool:
        """With its jobs, in one write. False, and nothing changes, when the chat is not the
        mark's trader's."""
        ...

    def mark(self, trader_id: str, chat_id: str, mark_id: str) -> Mark | None: ...

    def marks(self, trader_id: str, chat_id: str) -> list[Mark]:
        """In the order they were made."""
        ...

    def waiting_marks(self, trader_id: str | None = None) -> list[Mark]:
        """Those still `waiting`, of one trader or, with no argument, of all; oldest first."""
        ...

    def end_mark_job(
        self,
        job_id: str,
        status: str,
        run_id: str | None,
        link: str | None,
        error: str | None,
    ) -> list[Mark]:
        """Records the job's end in every trader's waiting marks that had none, and returns
        those marks; a later call changes nothing."""
        ...

    def end_mark(self, trader_id: str, mark_id: str, state: MarkState, now: datetime) -> bool:
        """From `waiting` only; False when the mark is not the trader's or waits no more."""
        ...

    def add_turn(self, trader_id: str, chat_id: str, turn: ModelTurn) -> bool: ...

    def turns(self, trader_id: str, chat_id: str) -> list[ModelTurn]:
        """In the order they were added."""
        ...

    def add_usage(self, entry: UsageEntry) -> None: ...

    def budget(self, trader_id: str) -> Decimal | None:
        """The trader's own monthly budget, None where the default applies."""
        ...

    def set_budget(self, trader_id: str, usd: Decimal | None, now: datetime) -> None:
        """None removes the trader's own budget."""
        ...

    def spend(self, trader_id: str, since: datetime, until: datetime) -> Decimal:
        """The cost of the trader's calls of every purpose that started in `[since, until)`; a
        call with no cost adds nothing (`A1-runtime-limits` AC-8)."""
        ...

    def add_budget_notice(self, trader_id: str, month: str) -> bool:
        """False when the trader's notice of `month` (`YYYY-MM`) exists."""
        ...

    def usage(self, since: datetime, until: datetime) -> list[UsageEntry]:
        """Every trader's calls that started at or after `since` and before `until`."""
        ...

    def writing_replies(self) -> list[tuple[str, Message]]:
        """Every trader's replies still marked `writing`, with their trader's ID (spec 6.2)."""
        ...

    def save_open_call(self, call_id: str, entry: UsageEntry) -> None:
        """Keeps what a model call in progress has reported so far, so a restart still records
        it (AC-43, spec 6.2). Replaces the call's earlier state."""
        ...

    def close_call(self, call_id: str, entry: UsageEntry | None) -> None:
        """Adds `entry` to the ledger, when given, and forgets the open call, in one write."""
        ...

    def open_calls(self) -> list[tuple[str, UsageEntry]]: ...

    # The economic calendar: market data every trader shares, so no trader ID
    # (`A0-calendar` D-3)

    def replace_calendar(self, weeks: list[SourceWeek], fetched_at: datetime) -> None:
        """In one write, replaces the stored events of each week's range with the week's, and
        records `fetched_at`, the first week's start and the last week's end (AC-6). `weeks` is
        not empty, oldest first."""
        ...

    def calendar_events(self, since: datetime, until: datetime) -> list[CalendarEvent]:
        """The events timed in `[since, until)`, and those without a time whose day has a part
        in it, both as days of `since`'s zone. Oldest first; on a day, those without a time
        come first."""
        ...

    def calendar_state(self) -> CalendarState: ...

    # Trading accounts (`A2-accounts`): the admin's and the poller's calls take no trader ID

    def link_account(
        self, trader_id: str, read: AccountRead, zone: str | None, now: datetime
    ) -> Added:
        """Links the account and stores its first read in one transaction. The history of
        that read decides `capped`."""
        ...

    def save_account_read(self, account_id: str, read: AccountRead, now: datetime) -> Added:
        """Refreshes the details and marks the account held and polled. Adds the state when
        its update time differs from the latest one, and the history entries not stored
        yet; in the same write, a pending review batch for the trades it added and the
        positions the previous state did not show (`A2-discipline` AC-17). Nothing for an
        account that is not linked."""
        ...

    def set_account_held(self, account_id: str, held: bool) -> None: ...

    def set_account_zone(self, account_id: str, zone: str | None) -> bool: ...

    def remove_account(self, account_id: str) -> Removed | None:
        """The link and everything stored for the account, its flags, review batches,
        `overtrading_due` days, challenge rules and warnings too;
        `None` when it is not linked."""
        ...

    def linked_account(self, account_id: str) -> LinkedAccount | None: ...

    def linked_accounts(self) -> list[LinkedAccount]: ...

    def trader_accounts(self, trader_id: str) -> list[LinkedAccount]: ...

    def latest_account_state(self, trader_id: str, account_id: str) -> AccountState | None: ...

    def account_history(self, trader_id: str, account_id: str) -> list[ClosedTrade | Transfer]:
        """Oldest first by close or transfer time; an entry without one comes last."""
        ...

    def stored_trades(self, trader_id: str, account_id: str) -> list[TradeRow]:
        """In the order they were stored."""
        ...

    def stored_positions(self, trader_id: str, account_id: str) -> list[PositionRow]:
        """The positions of every stored state, in the order they were stored."""
        ...

    # Challenge rules (`A2-challenge-guard`): each takes the trader's ID

    def challenge_rules(self, trader_id: str, account_id: str) -> ChallengeRules | None: ...

    def set_challenge_rules(
        self, trader_id: str, account_id: str, rules: ChallengeRules, now: datetime
    ) -> bool:
        """False, storing nothing, for an account that is not the trader's."""
        ...

    def clear_challenge_rules(self, trader_id: str, account_id: str) -> bool:
        """False when the account had no rules of the trader's."""
        ...

    def pending_guard_states(self) -> list[GuardState]:
        """Every trader's states marked for the guard, oldest first. A poll marks a new state
        of an account with challenge rules."""
        ...

    def state_and_previous(
        self, trader_id: str, account_id: str, state_id: int
    ) -> tuple[AccountState, AccountState | None] | None:
        """That state and the one stored before it for the account, without their positions;
        None when it is gone."""
        ...

    def save_checked_state(
        self,
        trader_id: str,
        state_id: int,
        warnings: Sequence[LimitStatus],
        bundle: dict[str, Any] | None,
        now: datetime,
    ) -> bool:
        """In one write, marks the pending state checked and, with warnings, stores them and a
        `checked` review batch of kind `warning` holding `bundle`. False, storing nothing,
        when the state is not pending."""
        ...

    def challenge_warnings(self, trader_id: str, account_id: str) -> list[StoredWarning]:
        """In the order they were raised."""
        ...

    # The discipline rules and flags (`A2-discipline`): each takes the trader's ID

    def discipline_rules(self, trader_id: str) -> dict[str, Setting]:
        """The rules the trader changed; the others are at their defaults (AC-18)."""
        ...

    def set_discipline_rules(self, trader_id: str, settings: Mapping[str, Setting]) -> None:
        """In one write; rules not named stay as they are."""
        ...

    def add_flags(
        self, trader_id: str, account_id: str, flags: Sequence[Flag], now: datetime
    ) -> list[Flag]:
        """Returns those it added: one rule once per account and trade or position (AC-11's
        match key), a day rule once per account and day (AC-16). Nothing for an account that
        is not the trader's."""
        ...

    def flags(self, trader_id: str, account_id: str) -> list[StoredFlag]:
        """Oldest first by the time raised."""
        ...

    # Review batches: the service reads every trader's; each write takes the trader's ID

    def review_batches(self, state: str) -> list[ReviewBatch]:
        """Every trader's batches in `state`, oldest first."""
        ...

    def review_batch(self, trader_id: str, batch_id: int) -> ReviewBatch | None: ...

    def overtrading_due(self, trader_id: str, account_id: str) -> frozenset[date]:
        """The account's days whose `overtrading` flag waits for a closed trade (AC-11)."""
        ...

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
        """In one write: adds the flags as `add_flags` does, stores the kind and bundle that
        `describe` makes of those it added, sets the account's `overtrading_due` days to
        `due`, and marks the batch `checked`. False, and nothing changes, when it is not the
        trader's pending batch."""
        ...

    def add_checked_batch(
        self,
        trader_id: str,
        chat_id: str,
        kind: Kind,
        bundle: dict[str, Any],
        now: datetime,
        account_id: str = "",
    ) -> int:
        """A batch already checked, whose message goes to that chat (the eval's review turn);
        returns its ID."""
        ...

    def review_chat(self, trader_id: str, chat_kind: ChatKind) -> str | None:
        """The trader's standing chat of that kind, while it exists (AC-28)."""
        ...

    def send_review(
        self,
        trader_id: str,
        batch_id: int,
        message: Message | None,
        new_chat: tuple[ChatKind, str] | None = None,
    ) -> bool:
        """In one write: marks the `checked` batch `sent` and adds its message, a notice or a
        reply, to the message's chat, marked unread; with `new_chat`, a kind and a title, that
        chat is added first as the trader's standing one of the kind. No message for a quiet
        batch. False, and nothing changes, when the batch is not the trader's `checked` one or
        the chat is not the trader's."""
        ...

    def end_reply_with_notice(self, trader_id: str, reply: Message, notice: Message) -> None:
        """In one write: the reply's parts and status, and the notice in its chat, marked
        unread (AC-31)."""
        ...

    def account_poll(self) -> AccountPoll: ...

    def set_account_poll(self, poll: AccountPoll) -> None: ...

    # `backtester`'s event feed: one cursor for the service (`A1-backtests-in-chat` AC-25)

    def event_cursor(self) -> int | None:
        """The last event ID handled or skipped; `None` before the first catch-up (AC-21)."""
        ...

    def set_event_cursor(self, event_id: int) -> None: ...

    # Push notifications (`A3-push` AC-10): the service's one key pair, and the browsers'
    # subscriptions, each one trader's at a time (D-3)

    def push_keys(self) -> PushKeys | None: ...

    def add_push_keys(self, keys: PushKeys) -> PushKeys:
        """Returns the stored pair: the one stored first stays."""
        ...

    def put_push_subscription(self, trader_id: str, sub: PushSubscription, now: datetime) -> None:
        """A subscription with a stored endpoint replaces it and moves it to the trader
        (AC-9)."""
        ...

    def holds_push_subscription(self, trader_id: str, endpoint: str) -> bool: ...

    def push_subscriptions(self, trader_id: str) -> list[PushSubscription]: ...

    def delete_push_subscription(self, endpoint: str, trader_id: str | None = None) -> bool:
        """With a trader ID, only when that trader holds it; without one, whoever does, for a
        subscription its push service reported gone (AC-20)."""
        ...


# The push port (`A3-push` D-1): `adapters.webpush.WebPushSender` and a test fake satisfy it.


class PushFailed(Exception):
    """The push service gave no answer; `reason` holds nothing of the subscription."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class PushSender(Protocol):
    async def send(self, sub: PushSubscription, payload: bytes) -> int:
        """The push service's HTTP status; raises `PushFailed` when it gave none in time."""
        ...


# The `backtester` port (`A1-backtests-in-chat` AC-3, AC-5).


class BacktesterError(Exception):
    """`backtester` cannot be reached, did not answer in time, or answered an HTTP error,
    whose status is `status`."""

    def __init__(self, reason: str, status: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


@dataclass(frozen=True)
class ToolAnswer:
    """What a `backtester` tool answered: its JSON result, or the error text when `error`."""

    error: bool
    result: Any


class Backtester(Protocol):
    """Every call raises `BacktesterError`."""

    async def call_tool(
        self, name: str, args: dict[str, Any], requester: str, timeout_s: float
    ) -> ToolAnswer:
        """One MCP tool call made as `requester`, given up after `timeout_s` seconds."""
        ...

    async def job(self, job_id: str) -> dict[str, Any]: ...

    async def list_runs(self, params: dict[str, str]) -> dict[str, Any]:
        """`GET /api/v1/runs` with these query values."""
        ...

    async def run_summary(self, run_id: str, since: datetime | None = None) -> dict[str, Any]:
        """With `since`, the answer's `since` holds what a live or signal run did after it."""
        ...

    async def events(self, after: int, limit: int) -> dict[str, Any]:
        """The feed's events with an ID above `after`, oldest first, at most `limit`."""
        ...


# The model port (`A0-runtime` 1.4 of the plan). A provider streams one model call as events.


@dataclass(frozen=True)
class CallStarted:
    """The provider's ID of the call, as soon as the provider gives it, so a call stopped or
    cut off before its end is still recorded and logged with it (AC-26, AC-43, spec 7.2)."""

    request_id: str


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ThinkingDone:
    """One whole thinking summary, as the provider showed it (AC-15)."""

    text: str


@dataclass(frozen=True)
class ToolUse:
    id: str
    name: str
    args: Any  # as the model sent them: the loop validates them (spec 6.5)
    caller: str | None = None  # the `server_tool_use` ID of a call from code


@dataclass(frozen=True)
class CodeRun:
    """The model started code in the provider's sandbox (`A1-autonomous-analysis` D-1). `name`
    is the server tool's: `code_execution`, `bash_code_execution` or
    `text_editor_code_execution`."""

    id: str
    name: str
    input: dict[str, Any]


@dataclass(frozen=True)
class CodeResult:
    """The end of the `CodeRun` of the same ID. `error` is set when the run failed: its error
    code, or the `stderr` of a non-zero exit."""

    id: str
    output: str
    error: str | None


@dataclass(frozen=True)
class Usage:
    """What the provider has reported so far; a later one replaces an earlier one (AC-43).

    `cost_usd` only when the provider reports the cost itself (OpenRouter, AC-29); otherwise
    the loop prices the counts (AC-28). `complete` when nothing more will be reported.

    The counts include the tokens of a summary the call wrote of the chat's older turns;
    `summary_input` and `summary_output` give those alone, None when it wrote none
    (`A1-runtime-limits` AC-17)."""

    input: int | None
    output: int | None
    cache_read: int | None
    cache_write: int | None
    cost_usd: Decimal | None
    complete: bool
    summary_input: int | None = None
    summary_output: int | None = None


Stop = Literal["end_turn", "tool_use", "max_tokens", "refusal", "pause_turn"]


@dataclass(frozen=True)
class TurnEnd:
    """The call ended. `raw_content` is the assistant turn as the provider sent it, in the
    Messages API's block shape (`text`, `thinking`, `redacted_thinking`, `tool_use`,
    `server_tool_use` with its code execution result, and `compaction`, a summary of the chat's
    older turns that stands in for them), kept to replay it unchanged (plan 1.3). `container`
    is the sandbox the call used, for the reply's next call. After `pause_turn` the provider
    goes on when the turn is sent back as it is."""

    stop: Stop
    request_id: str | None
    raw_content: list[dict[str, Any]]
    container: str | None = None


@dataclass(frozen=True)
class ModelFailed:
    """The call failed after the client's retries (AC-24), or the chat is too long (AC-23)."""

    kind: Literal["unavailable", "too_long"]
    request_id: str | None


ModelEvent = (
    CallStarted
    | TextDelta
    | ThinkingDone
    | ToolUse
    | CodeRun
    | CodeResult
    | Usage
    | TurnEnd
    | ModelFailed
)


@dataclass(frozen=True)
class ModelRequest:
    """`system` is the instructions with the model facts, the same for every trader (AC-31);
    `trader_context`, the trader's profile and own instructions, follows it, before the messages
    (`A1-settings` AC-10). `tools` are `{name, description,
    input_schema}`; `messages` are `{role: "user" | "assistant", content: [block]}` in the
    Messages API's shape, roles alternating, starting with `user` and ending with it too, or with
    a paused turn to go on. A provider of another shape translates them."""

    system: str
    tools: list[dict[str, Any]]
    messages: list[dict[str, Any]]
    purpose: Purpose
    trader_user_profile_id: str | None  # sent as a header, never in the prompt (AC-37)
    model: str  # of this call: the ledger's model and the key of its price (`A0-runtime` AC-28)
    effort: str | None  # None where the provider has no effort levels (`A1-settings` AC-27)
    trader_context: str  # one text for all of a reply's calls (`A1-settings` AC-12)
    container: str | None = None  # the sandbox of the reply's earlier calls


class Model(Protocol):
    provider: str  # `anthropic`, `openrouter`: the ledger's provider (AC-26)
    model: str  # the target's `MODEL`, the default model (`A1-settings` AC-24)

    def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        """An async generator: closing it ends the call (AC-19). Ends with one `TurnEnd` or
        `ModelFailed`; raises nothing for a provider failure."""
        ...
