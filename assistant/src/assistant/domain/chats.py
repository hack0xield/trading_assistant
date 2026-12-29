"""Chats, their messages and the model turns behind the replies (`A0-runtime` AC-9–AC-25)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, NotRequired, TypedDict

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
    "budget",  # the monthly budget ended it (`A1-runtime-limits` AC-10)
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


class CodeCall(TypedDict):
    """A call of one of our tools that code made (`A1-autonomous-analysis` AC-4)."""

    id: str
    name: str
    args: Any
    status: Literal["running", "done", "failed"]
    result: Any  # None while the tool runs


class CodePart(TypedDict):
    """One run of code in the provider's sandbox (`A1-autonomous-analysis` AC-4–AC-6)."""

    type: Literal["code"]
    id: str
    name: str  # of the server tool
    code: str
    status: Literal["running", "done", "failed"]
    calls: list[CodeCall]
    output: str | None  # None while the code runs
    error: str | None


class SummaryError(TypedDict):
    reason: str
    status: int | None  # the HTTP status, when `backtester` answered one


class CardPart(TypedDict):
    """A backtest's result card (`A1-backtests-in-chat` AC-12–AC-19)."""

    type: Literal["card"]
    key: str  # the job ID, or the run ID of a card with no job
    job: dict[str, Any] | None  # the job answer as read
    summary: dict[str, Any] | None  # the run summary
    summary_error: SummaryError | None  # why the summary of a `done` job could not be read
    read_at: str | None  # UTC ISO time the job answer was read


class BudgetPart(TypedDict):
    """The budget at the moment it ended a reply or came near (`A1-runtime-limits` AC-10,
    AC-11)."""

    type: Literal["budget"]
    spend_usd: str  # two decimals, as `budget_usd`
    budget_usd: str
    resets_at: str  # UTC ISO time


class CompactionPart(TypedDict):
    """Where a summary took the chat's older turns: the parts before it reach the model only
    inside that summary (`A1-runtime-limits` AC-15)."""

    type: Literal["compaction"]
    at: str  # UTC ISO time the summary came


class WakeJob(TypedDict):
    job_id: str
    status: str | None  # its final one
    run_id: str | None
    link: str | None
    error: str | None


class WakePart(TypedDict):
    """What woke the model, the first part of a wake-up reply (`A1-autonomous-analysis` AC-10,
    AC-25)."""

    type: Literal["wake"]
    mark_id: str
    note: str
    jobs: list[WakeJob]


class MarkNoticePart(TypedDict):
    """Why the assistant no longer waits for backtests (`A1-autonomous-analysis` AC-15,
    AC-18). The budget fields are None for `paused`, `in_a_row` for `budget`."""

    type: Literal["mark_notice"]
    reason: Literal["paused", "budget"]
    job_ids: list[str]
    in_a_row: int | None
    spend_usd: str | None
    budget_usd: str | None
    resets_at: str | None


class ReviewPart(TypedDict):
    """What a review is about, the first part of a review reply (`A2-discipline` AC-24,
    AC-30), or with `kind`, what a warning (`A2-challenge-guard` AC-16), a morning brief
    (`A3-morning-brief` AC-19) or a news warning (`A3-reminders` AC-14) is about."""

    type: Literal["review"]
    batch_id: int
    bundle: dict[str, Any]
    kind: NotRequired[Literal["warning", "brief", "news"]]


Part = (
    TextPart
    | ThinkingPart
    | ToolPart
    | CodePart
    | CardPart
    | BudgetPart
    | CompactionPart
    | WakePart
    | MarkNoticePart
    | ReviewPart
)


@dataclass(frozen=True)
class Message:
    id: str
    chat_id: str
    role: Role
    parts: list[Part]
    status: Status
    created_at: datetime
    rounds: int | None = None  # of a `limit` reply: its stored model turns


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


# Summaries of a chat's older turns (`A1-runtime-limits` AC-14–AC-21)

Summary = Literal["none", "made", "empty", "cut_off", "refused"]


def _summary_at(raw_content: list[dict[str, Any]]) -> int | None:
    found = [i for i, b in enumerate(raw_content) if b.get("type") == "compaction"]
    return found[-1] if found else None


def judge_summary(
    raw_content: list[dict[str, Any]], stop: str
) -> tuple[list[dict[str, Any]], Summary]:
    """The turn to keep and what became of the summary in it (AC-21, spec 6.10). A usable one
    stays as sent (`made`). One with no text (`empty`), one cut off at the output limit with
    nothing after it (`cut_off`), or a turn refused in its place (`refused`) is taken out, so
    the chat's turns stay as they were. `none` when the turn holds no summary."""
    at = _summary_at(raw_content)
    if at is None:
        return raw_content, "none"
    rest = [b for b in raw_content if b.get("type") != "compaction"]
    text = raw_content[at].get("content")
    if stop == "refusal":
        return rest, "refused"
    if not isinstance(text, str) or not text.strip():
        return rest, "empty"
    if stop == "max_tokens" and at == len(raw_content) - 1:
        return rest, "cut_off"
    return raw_content, "made"


def from_summary(raw_content: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """The turn from its last summary on, which stands in for everything before it (AC-16);
    None when it holds none."""
    at = _summary_at(raw_content)
    return None if at is None else raw_content[at:]
