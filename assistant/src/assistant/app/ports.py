"""The ports the use cases need. `adapters.store.Store` satisfies `Store`; the model providers
in `adapters` and the scripted fake in `tests/fakes.py` satisfy `Model`."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Protocol

from assistant.domain.calendar import CalendarEvent, SourceWeek
from assistant.domain.chats import Chat, Message, ModelTurn
from assistant.domain.traders import Session, Trader
from assistant.domain.usage import Purpose, UsageEntry


class StoreError(Exception):
    """The store cannot be opened, read or written."""


@dataclass(frozen=True)
class CalendarState:
    """The last successful calendar fetch and the end of the range it covered; `None` before
    the first one."""

    fetched: datetime | None
    covered_until: datetime | None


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

    def delete_message(self, trader_id: str, chat_id: str, message_id: str) -> bool:
        """With its model turns."""
        ...

    def last_notice_seq(self) -> int:
        """The place of the newest notice of any trader in the order they were added; 0 for
        none."""
        ...

    def notices_after(self, seq: int) -> list[tuple[int, str, Message]]:
        """Every trader's notices added after place `seq`, oldest first, each with its place and
        trader ID."""
        ...

    def add_turn(self, trader_id: str, chat_id: str, turn: ModelTurn) -> bool: ...

    def turns(self, trader_id: str, chat_id: str) -> list[ModelTurn]:
        """In the order they were added."""
        ...

    def add_usage(self, entry: UsageEntry) -> None: ...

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
        records `fetched_at` and the last week's end (AC-6). `weeks` is not empty, oldest
        first."""
        ...

    def calendar_events(self, since: datetime, until: datetime) -> list[CalendarEvent]:
        """The events timed in `[since, until)`, and those without a time whose day has a part
        in it, both as days of `since`'s zone. Oldest first; on a day, those without a time
        come first."""
        ...

    def calendar_state(self) -> CalendarState: ...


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


@dataclass(frozen=True)
class Usage:
    """What the provider has reported so far; a later one replaces an earlier one (AC-43).

    `cost_usd` only when the provider reports the cost itself (OpenRouter, AC-29); otherwise
    the loop prices the counts (AC-28). `complete` when nothing more will be reported."""

    input: int | None
    output: int | None
    cache_read: int | None
    cache_write: int | None
    cost_usd: Decimal | None
    complete: bool


Stop = Literal["end_turn", "tool_use", "max_tokens", "refusal"]


@dataclass(frozen=True)
class TurnEnd:
    """The call ended. `raw_content` is the assistant turn as the provider sent it, in the
    Messages API's block shape (`text`, `thinking`, `redacted_thinking`, `tool_use`), kept to
    replay it unchanged (plan 1.3)."""

    stop: Stop
    request_id: str | None
    raw_content: list[dict[str, Any]]


@dataclass(frozen=True)
class ModelFailed:
    """The call failed after the client's retries (AC-24), or the chat is too long (AC-23)."""

    kind: Literal["unavailable", "too_long"]
    request_id: str | None


ModelEvent = CallStarted | TextDelta | ThinkingDone | ToolUse | Usage | TurnEnd | ModelFailed


@dataclass(frozen=True)
class ModelRequest:
    """`system` is the instructions alone (AC-31). `tools` are `{name, description,
    input_schema}`; `messages` are `{role: "user" | "assistant", content: [block]}` in the
    Messages API's shape, roles alternating, starting and ending with `user`. A provider of
    another shape translates them."""

    system: str
    tools: list[dict[str, Any]]
    messages: list[dict[str, Any]]
    purpose: Purpose
    trader_user_profile_id: str | None  # sent as a header, never in the prompt (AC-37)


class Model(Protocol):
    provider: str  # `anthropic`, `openrouter`: the ledger's provider (AC-26)
    model: str  # the ledger's model and the key of its price (AC-28)

    def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        """An async generator: closing it ends the call (AC-19). Ends with one `TurnEnd` or
        `ModelFailed`; raises nothing for a provider failure."""
        ...
