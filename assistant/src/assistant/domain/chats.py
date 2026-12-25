"""Chats, their messages and the model turns behind the replies (`A0-runtime` AC-9–AC-25)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, TypedDict

TITLE_LIMIT = 60  # characters (AC-9)

Role = Literal["user", "assistant", "notice"]

# A reply is `writing` until it ends in one of the others; other messages are `complete`.
Status = Literal[
    "writing",
    "complete",
    "stopped",
    "cut_off",
    "failed",
    "interrupted",
    "refused",
    "limit",
    "too_long",
]


class TextPart(TypedDict):
    type: Literal["text"]
    text: str


class ThinkingPart(TypedDict):
    type: Literal["thinking"]
    text: str


class ToolPart(TypedDict):
    type: Literal["tool"]
    id: str
    name: str
    status: Literal["running", "done", "failed"]
    args: Any  # as the model sent them, which need not fit the tool's schema (spec 6.5)
    result: Any  # None while the tool runs


Part = TextPart | ThinkingPart | ToolPart


@dataclass(frozen=True)
class Message:
    id: str
    chat_id: str
    role: Role
    parts: list[Part]
    status: Status
    created_at: datetime


@dataclass(frozen=True)
class Chat:
    id: str
    title: str
    updated_at: datetime  # the last activity, which orders the list (AC-10)
    unread: bool
    writing: bool  # a reply is being written in it


@dataclass(frozen=True)
class ModelTurn:
    """One assistant turn of a reply as the provider sent it, kept to replay it unchanged."""

    message_id: str
    provider: str
    fingerprint: str  # over the instructions and the tool definitions of its request
    raw_content: list[dict[str, Any]]


def chat_title(text: str) -> str:
    return text[:TITLE_LIMIT]
