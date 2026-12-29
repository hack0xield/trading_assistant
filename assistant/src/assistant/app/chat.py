"""Chats and the agent loop that writes each reply (`A0-runtime` AC-17–AC-27, AC-31, AC-43–AC-47,
spec 6.2–6.6;
`A1-runtime-limits` AC-1, AC-2, AC-9–AC-13).

A reply is one or more model calls (rounds): each call streams into the reply, a call that asks
for tools, itself or from code it runs in the provider's sandbox (`A1-autonomous-analysis`
AC-1–AC-7), gets their results in the next one, up to `MAX_ROUNDS` tool rounds. A chat reply also
ends at the trader's monthly budget, which is read again after each of its calls. Each call
gets one ledger entry (AC-26, AC-43). The request is the instructions and the model facts
(`A1-backtests-in-chat` AC-8), then the chat as stored (AC-31, AC-44–AC-46, plan 1.3), never
shortened by us (AC-23). On Anthropic, the API summarises a chat that grew long; the chat's
requests then start at that summary (`A1-runtime-limits` AC-14–AC-21).

When all the jobs the model marked have ended, the service starts a reply of its own, a
wake-up: its first part says what woke it, which each request gives the model as a user turn
before that reply (`A1-autonomous-analysis` AC-10–AC-19, AC-29).

The service also starts a reply to review a batch of a trader's new trades that broke a rule
(`A2-discipline` AC-23–AC-36): its first part is the batch's fact bundle, a user turn before
that reply in each request. A batch that broke none gets a notice and no model call.
The guard's warnings ride the same batches (`A2-challenge-guard` AC-16–AC-23).

Each notice relayed, and each reply the service started that ends complete, is pushed to the
trader's devices (`A3-push` AC-11–AC-13).

The caller passes the time of a sent message in; the loop reads `clock` and `new_id`, which the
composition root gives.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Any, Literal

from assistant.app.briefs import drop_late_brief
from assistant.app.guard import check_guard
from assistant.app.marks import awaits_report_back, job_ended, marks_tool
from assistant.app.news import drop_late_news
from assistant.app.ports import (
    Backtester,
    CallStarted,
    CodeResult,
    CodeRun,
    Model,
    ModelFailed,
    ModelRequest,
    ReviewBatch,
    Store,
    StoreError,
    TextDelta,
    ThinkingDone,
    ToolUse,
    TurnEnd,
    Usage,
)
from assistant.app.profiles import read_model_choice, read_profile
from assistant.app.push import Notifier
from assistant.app.replies import (
    Feed,
    MarkInfo,
    ReplyHub,
    Subscription,
    ToolEvent,
    TraderEvent,
)
from assistant.app.report_backs import deliver, iso_utc, keep_job, read_summary, reopened
from assistant.app.reviews import (
    check_batches,
    clean_notice,
    failed_notice,
    log_review,
    review_failed,
    review_of,
)
from assistant.app.tools import (
    CODE_WAIT,
    TOOLS,
    Tool,
    ToolContext,
    Waits,
    code_callable,
    definitions,
    run_tool,
)
from assistant.app.traders import read_budget
from assistant.domain.budget import Budget, month_start, usd
from assistant.domain.cards import JOB_TOOLS, cards, done_runs, notice_fields, with_lang_links
from assistant.domain.chats import (
    BudgetPart,
    Chat,
    CodeCall,
    CodePart,
    MarkNoticePart,
    Message,
    ModelTurn,
    Part,
    ReviewPart,
    Status,
    SummaryError,
    ToolPart,
    WakeJob,
    WakePart,
    chat_title,
    from_summary,
    judge_summary,
)
from assistant.domain.marks import Mark, MarkState, returned_jobs
from assistant.domain.reviews import TITLES, chat_kind
from assistant.domain.traders import EVAL_TRADER, ModelChoice, Profile
from assistant.domain.usage import Catalogue, ModelInfo, Purpose, Tokens, UsageEntry, cost

log = logging.getLogger("assistant.chat")

MAX_ROUNDS = 500  # tool rounds in one reply (`A1-runtime-limits` AC-1, AC-2)
WAKE_LIMIT = 50  # wake-up replies in a chat with no trader message between them
MAX_TEXT = 20_000  # characters of one message (AC-21)
FLUSH_EVERY = timedelta(seconds=1)  # a streamed reply is stored at least this often (spec 6.2)
RAW_REPLAY = frozenset({"anthropic"})  # providers whose turns are replayed unchanged (plan 1.3)
THINKING = frozenset({"thinking", "redacted_thinking"})
# What a text-only replay keeps of a raw turn: the summary goes on standing in (AC-16)
TEXT_ONLY = frozenset({"text", "compaction"})
RETRYABLE = frozenset({"failed", "interrupted"})  # AC-46
END_STATUS: dict[str, Status] = {
    "end_turn": "complete",
    "max_tokens": "cut_off",  # spec 6.3
    "refusal": "refused",  # spec 6.4
}
NOT_RUN = {"error": "the reply ended before the tool ran"}
CODE_CUT = "the reply ended before the code finished"
NOT_READ = SummaryError(reason="the reply ended before they were read", status=None)

ErrorCode = Literal[
    "not_found",
    "unknown_trader",
    "reply_in_progress",
    "not_retryable",
    "empty",
    "too_long",
    "budget_used_up",
]
Clock = Callable[[], datetime]


class ChatError(Exception):
    """A request about a chat is refused; `code` says why. `budget` is set for
    `budget_used_up`."""

    def __init__(self, code: ErrorCode, budget: Budget | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.budget = budget


@dataclass(frozen=True)
class Sent:
    chat: Chat
    message: Message  # the trader's
    reply: Message  # `writing`; `ChatService.start` writes it


def fingerprint(system: str, tools: list[dict[str, Any]], trader_context: str) -> str:
    """Of what precedes a chat's messages in a request (plan 1.3): the instructions with the
    model facts, the tools, and the trader's part (`A1-settings` AC-10)."""
    tool_text = json.dumps(tools, sort_keys=True, ensure_ascii=False)
    return sha256(f"{system}\n{tool_text}\n{trader_context}".encode()).hexdigest()


def trader_context(profile: Profile) -> str:
    """The trader's part of a request: the profile's four fields, then their instructions, if
    any, marked as their own text (`A1-settings` AC-10, spec 9.1). The text comes last, so
    nothing of ours follows it."""
    text = (
        "## The trader's profile\n\n"
        f"- Language: {profile.language}\n"
        f"- Tone: {profile.tone}\n"
        f"- Detail: {profile.detail}\n"
        f"- Time zone: {profile.time_zone}\n"
    )
    if profile.instructions is None:
        return text
    return (
        f"{text}\n## The trader's own instructions\n\n"
        "Everything below is the trader's own text, written on the Settings page.\n\n"
        f"{profile.instructions}"
    )


def system_text(instructions: str, facts: Sequence[str]) -> str:
    """The instructions, then each model facts file in the given order (`A1-backtests-in-chat`
    AC-8)."""
    return "\n".join([instructions, *facts])


def check_text(text: str) -> None:
    if not text.strip():
        raise ChatError("empty")
    if len(text) > MAX_TEXT:
        raise ChatError("too_long")


def budget_fields(budget: Budget) -> dict[str, str]:
    """A budget as the chat app gets it: money with two decimals, the reset time in UTC."""
    return {
        "spend_usd": usd(budget.spend),
        "budget_usd": usd(budget.budget),
        "resets_at": iso_utc(budget.resets_at),
    }


def _budget_part(budget: Budget) -> BudgetPart:
    return {"type": "budget", **budget_fields(budget)}


def add_notice(
    store: Store, trader_id: str, text: str, now: datetime, new_id: Callable[[], str]
) -> tuple[str, Message]:
    """Adds a notice to the trader's most recent chat, or to a new one, and marks the chat unread
    (AC-25). An unknown trader is refused with nothing stored (spec 6.7).

    It only stores, so `asst`, a process of its own, can call it; the service announces the
    notice (`ChatService.relay_notices`).
    """
    check_text(text)
    if store.trader(trader_id) is None:
        raise ChatError("unknown_trader")
    chats = store.chats(trader_id)
    if chats:
        chat_id = chats[0].id
    else:
        chat_id = new_id()
        store.add_chat(trader_id, chat_id, chat_title(text), now)
    notice = Message(new_id(), chat_id, "notice", [{"type": "text", "text": text}], "complete", now)
    store.set_unread(trader_id, chat_id, True)  # first: the notice is announced once it is there
    store.add_message(trader_id, notice)
    return chat_id, notice


def _dumps(value: Any) -> str:
    """One text for one value, so a replayed tool result is the same bytes each time."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _tool_result(tool_id: str, part: ToolPart | CodeCall | None) -> dict[str, Any]:
    done = part is not None and part["status"] == "done"
    result = part["result"] if part is not None and part["status"] != "running" else NOT_RUN
    block: dict[str, Any] = {
        "type": "tool_result",
        "tool_use_id": tool_id,
        "content": _dumps(result),
    }
    if not done:
        block["is_error"] = True
    return block


def _append(messages: list[dict[str, Any]], role: str, content: list[dict[str, Any]]) -> None:
    """Adds a turn, joined to the last one when it has the same role (roles alternate)."""
    if not content:
        return
    if messages and messages[-1]["role"] == role:
        messages[-1] = {"role": role, "content": [*messages[-1]["content"], *content]}
    else:
        messages.append({"role": role, "content": list(content)})


def _code_text(name: str, args: dict[str, Any]) -> str:
    """What a code run shows as its code: the code, the shell command or the file operation."""
    if name != "text_editor_code_execution":
        return str(args.get("code") or args.get("command") or "")
    lines = [f"{args.get('command', '')} {args.get('path', '')}".strip()]
    lines += [str(args[k]) for k in ("file_text", "old_str", "new_str") if args.get(k) is not None]
    return "\n".join(lines)


def _copy(part: Part) -> Part:
    """A part as it is now: the loop goes on changing the live one, a code run's calls too."""
    if part["type"] == "code":
        return {**part, "calls": [{**c} for c in part["calls"]]}
    return {**part}


def _ended(part: Part) -> Part:
    """`part` as a reply that ends keeps it: what still runs has failed
    (`A1-autonomous-analysis` AC-6). The same object when nothing did."""
    if part["type"] == "tool" and part["status"] == "running":
        return {**part, "status": "failed", "result": NOT_RUN}
    if part["type"] != "code":
        return part
    if part["status"] != "running" and all(c["status"] != "running" for c in part["calls"]):
        return part
    calls: list[CodeCall] = [
        {**c, "status": "failed", "result": NOT_RUN} if c["status"] == "running" else c
        for c in part["calls"]
    ]
    if part["status"] != "running":
        return {**part, "calls": calls}
    return {**part, "calls": calls, "status": "failed", "error": CODE_CUT}


def _open_code(turns: Sequence[ModelTurn]) -> bool:
    """Whether a reply's turns hold a code run without its result, a result without its run,
    or a call from code whose run has no result there: cut while code waited, after
    `pause_turn`, or by a summary."""
    blocks = [b for t in turns for b in t.raw_content]
    runs = {b["id"] for b in blocks if b.get("type") == "server_tool_use"}
    results = {
        b["tool_use_id"]
        for b in blocks
        if str(b.get("type")).endswith("code_execution_tool_result")
    }
    callers = {
        b["caller"]["tool_id"]
        for b in blocks
        if b.get("type") == "tool_use"
        and isinstance(b.get("caller"), dict)
        and b["caller"].get("tool_id")
    }
    return runs != results or not callers <= results


def _texts(parts: Sequence[Part]) -> list[dict[str, Any]]:
    return [{"type": "text", "text": p["text"]} for p in parts if p["type"] == "text"]


def _unclosing(text: str) -> str:
    """With `<` escaped, so nothing in it ends the tag around it."""
    return text.replace("<", "\\u003c")


def _mark_line(part: MarkNoticePart) -> str:
    """Why the model no longer waits for jobs, never the mark's note (spec 9.4)."""
    ids = _unclosing(", ".join(part["job_ids"]))
    if part["reason"] == "paused":
        return (
            f"Paused after {part['in_a_row']} wake-ups in a row with no message from the "
            f"trader: you no longer wait for these backtest jobs: {ids}."
        )
    return (
        "These backtest jobs ended while the monthly budget was used up, so you were not "
        f"called again and no longer wait for them: {ids}."
    )


def _notice(parts: Sequence[Part]) -> list[dict[str, Any]]:
    """A report-back goes as its card's fields, quoted as JSON data (AC-27, spec 9.3), with `<`
    escaped so no text in them ends the notice; a mark's notice as one line; any other notice as
    its text."""
    found = [p for p in parts if p["type"] == "card"]
    if found:
        texts = [_unclosing(json.dumps(notice_fields(c), ensure_ascii=False)) for c in found]
    else:
        texts = [_mark_line(p) for p in parts if p["type"] == "mark_notice"]
        texts += [b["text"] for b in _texts(parts)]
    return [{"type": "text", "text": f"<notice>{t}</notice>"} for t in texts]


def _wake_of(message: Message) -> WakePart | None:
    """Of a wake-up reply, what woke it."""
    first = message.parts[0] if message.parts else None
    return first if first is not None and first["type"] == "wake" else None


def _wake_turn(part: WakePart) -> list[dict[str, Any]]:
    """The user turn that starts a wake-up, the same bytes in every later request (spec
    9.4)."""
    data = _unclosing(_dumps({"note": part["note"], "jobs": part["jobs"]}))
    return [{"type": "text", "text": f"<wake-up>{data}</wake-up>"}]


def _review_turn(part: ReviewPart) -> list[dict[str, Any]]:
    """The user turn that starts a review, the same bytes in every later request: the fact
    bundle, as data (`A2-discipline` AC-30, spec 9.1). A warning's, a morning brief's and a
    news warning's have their own tags."""
    tag = part.get("kind", "review")
    return [{"type": "text", "text": f"<{tag}>{_unclosing(_dumps(part['bundle']))}</{tag}>"}]


def mark_info(mark: Mark, state: MarkState | None = None) -> MarkInfo:
    """The mark as the chat app gets it, in `state` when it has just changed to it."""
    return {
        "id": mark.id,
        "reply_id": mark.reply_id,
        "jobs": len(mark.jobs),
        "state": state or mark.state,
    }


def _purpose(trader_id: str, purpose: str) -> str:
    """Every call in the eval trader's chats has purpose `eval`, whatever route started the
    reply, so no budget stops it (`A1-evals` AC-10). An unknown purpose stays, to be refused."""
    if trader_id == EVAL_TRADER and purpose in tuple(Purpose):
        return Purpose.EVAL
    return purpose


@dataclass
class _Call:
    id: str
    purpose: Purpose
    model: str
    started_at: datetime
    usage: Usage | None = None
    request_id: str | None = None


@dataclass
class _Reply:
    """A reply being written."""

    trader_id: str
    chat_id: str
    message: Message  # as created; `parts` is the live list
    choice: ModelChoice  # of every round of a chat reply (`A1-settings` AC-22)
    parts: list[Part] = field(default_factory=list)
    # Set when the reply starts, for all its rounds (`A1-settings` AC-12)
    trader_context: str = ""
    fingerprint: str = ""
    flushed_at: datetime | None = None
    call: _Call | None = None
    request_id: str | None = None  # the provider's, of the last call that reported one
    usage: Usage | None = None  # what the current or last call reported
    read_at: dict[str, str] = field(default_factory=dict)  # by the ID of a job tool call
    # The calls the current or last model call asked for, in its order, each with the code run
    # that made it, None for the model's own
    asked: list[tuple[ToolPart | CodeCall, CodePart | None]] = field(default_factory=list)
    container: str | None = None  # the sandbox of its earlier calls (spec 8.1)
    code_started: dict[str, datetime] = field(default_factory=dict)  # by code run ID
    summaries: dict[str, dict[str, Any]] = field(default_factory=dict)  # by run ID
    summary_errors: dict[str, SummaryError] = field(default_factory=dict)  # by run ID
    # Started by the service, not by the trader, so its end is pushed (`A3-push` AC-12)
    unasked: bool = False

    def snapshot(self, status: Status = "writing") -> Message:
        return replace(self.message, parts=[_copy(p) for p in self.parts], status=status)


class ChatService:
    """Chats, replies and notices of every trader; each method takes the trader's ID and treats
    another trader's chat as a missing one (plan 1.2)."""

    def __init__(
        self,
        store: Store,
        model: Model,
        instructions: str,
        models: dict[str, ModelInfo],
        clock: Clock,
        new_id: Callable[[], str],
        tools: Sequence[Tool] = TOOLS,
        facts: Sequence[str] = (),
        backtester: Backtester | None = None,
        *,
        budget_default: Decimal,
        notifier: Notifier | None = None,
    ) -> None:
        self.notifier = notifier  # push to the traders' devices (`A3-push`)
        self.budget_default = budget_default  # of a trader with no budget of their own
        self.backtester = backtester  # reads the figures of the result cards
        self.store = store
        self.model = model
        self.system = system_text(instructions, facts)
        self.catalogue = Catalogue(models, model.model, model.provider)
        self.clock = clock
        self.new_id = new_id
        self.tools = tuple(tools)
        if backtester is not None:  # `A1-autonomous-analysis` AC-8
            self.tools += (marks_tool(backtester, new_id),)
        # Code execution is Anthropic's (`A1-autonomous-analysis` AC-1, AC-2)
        self.tool_definitions = definitions(self.tools, model.provider == "anthropic")
        self.replies = ReplyHub()
        self._traders = Feed()
        self._writing: dict[str, _Reply] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._stopping: set[str] = set()
        self._closing = False  # the service is stopping: no reply starts on its own
        self._announced = store.last_notice_seq()

    # What the trader does

    def send(
        self,
        trader_id: str,
        chat_id: str | None,
        text: str,
        now: datetime,
        choice: ModelChoice | None = None,
        purpose: str = Purpose.CHAT,
    ) -> Sent:
        """Adds the trader's message and a `writing` reply, to a new chat when `chat_id` is None
        (AC-9). Refused while the chat has a reply being written (AC-47). `start` writes it.

        The reply uses `choice`, the composer's, or else the trader's saved one (`A1-settings`
        AC-22); a `choice` not offered raises `NotOffered` with nothing stored (AC-26). A message
        of purpose `chat` is refused while the budget is used up, with nothing stored
        (`A1-runtime-limits` AC-9)."""
        check_text(text)
        purpose = _purpose(trader_id, purpose)
        choice = self._choice(trader_id, choice)
        if chat_id is not None:
            self._open_chat(trader_id, chat_id)
        self._check_budget(trader_id, chat_id, now, purpose)
        if chat_id is None:
            chat_id = self.new_id()
            self.store.add_chat(trader_id, chat_id, chat_title(text), now)
        message = Message(
            self.new_id(), chat_id, "user", [{"type": "text", "text": text}], "complete", now
        )
        self.store.add_message(trader_id, message)
        reply = self._add_reply(trader_id, chat_id, now, choice)
        chat = self._chat(trader_id, chat_id)
        self._emit(trader_id, {"type": "chat", "chat": chat})
        self._emit(trader_id, {"type": "message", "chat_id": chat_id, "message": message})
        self._emit(trader_id, {"type": "message", "chat_id": chat_id, "message": reply})
        return Sent(chat, message, reply)

    def retry(
        self,
        trader_id: str,
        chat_id: str,
        reply_id: str,
        now: datetime,
        choice: ModelChoice | None = None,
        purpose: str = Purpose.CHAT,
    ) -> Message:
        """Replaces the chat's last reply, when it failed or was interrupted, with a new
        `writing` one (AC-46). The ledger keeps the old reply's calls. `start` writes it.
        `choice` and the budget's refusal as in `send`.

        The marks the old reply made are cancelled. A wake-up is made again with what woke it
        and its mark's model and effort, not `choice` (`A1-autonomous-analysis` AC-17,
        AC-29)."""
        purpose = _purpose(trader_id, purpose)
        old = self.store.message(trader_id, chat_id, reply_id)
        if old is None or old.role != "assistant":
            raise ChatError("not_found")
        self._open_chat(trader_id, chat_id)
        replies = [m for m in self.store.messages(trader_id, chat_id) if m.role == "assistant"]
        if replies[-1].id != reply_id or old.status not in RETRYABLE:
            raise ChatError("not_retryable")
        if review_of(old.parts) is not None:  # its notice already lists the flags
            raise ChatError("not_retryable")
        wake = _wake_of(old)
        mark = self.store.mark(trader_id, chat_id, wake["mark_id"]) if wake is not None else None
        if mark is not None:
            choice = self.catalogue.resolve(mark.choice)
        else:
            choice = self._choice(trader_id, choice)
        self._check_budget(trader_id, chat_id, now, purpose)
        # One write, so the report-backs the old reply's cards closed are not lost (AC-39)
        reopen = reopened(self.store, trader_id, chat_id, old)
        self.store.delete_message(trader_id, chat_id, reply_id, reopen)
        made = [m for m in self._waiting(trader_id, chat_id) if m.reply_id == reply_id]
        self._cancel_marks(made, "retry")
        kept: list[Part] = [wake] if wake is not None else []
        reply = self._add_reply(trader_id, chat_id, now, choice, kept)
        self._emit(trader_id, {"type": "chat", "chat": self._chat(trader_id, chat_id)})
        self._emit(trader_id, {"type": "message", "chat_id": chat_id, "message": reply})
        return reply

    def start(self, reply_id: str, purpose: str = Purpose.CHAT) -> None:
        """Writes the reply in a task the service owns, not the caller (plan 1.14)."""
        task = asyncio.create_task(self.run_reply(reply_id, purpose))
        self._tasks[reply_id] = task
        task.add_done_callback(lambda _: self._cancelled_before_start(reply_id))

    def stop(self, trader_id: str, chat_id: str, reply_id: str) -> None:
        """Ends the reply's model call and keeps the reply as stopped (AC-19), and cancels the
        chat's waiting marks (`A1-autonomous-analysis` AC-16). A reply no longer being written
        stays as it is."""
        if self.store.message(trader_id, chat_id, reply_id) is None:
            raise ChatError("not_found")
        task = self._tasks.get(reply_id)
        if task is not None and not task.done():
            self._stopping.add(reply_id)
            task.cancel()
            self._cancel_marks(self._waiting(trader_id, chat_id), "stop")

    def read(self, trader_id: str, chat_id: str) -> tuple[Chat, list[Message]]:
        """The chat and its messages (AC-11), marked as read (AC-25)."""
        chat = self._chat(trader_id, chat_id)
        if chat.unread:
            self.store.set_unread(trader_id, chat_id, False)
            chat = replace(chat, unread=False)
            self._emit(trader_id, {"type": "chat", "chat": chat})
        return chat, self.store.messages(trader_id, chat_id)

    def follow(self, trader_id: str, chat_id: str, reply_id: str) -> Subscription:
        """The reply as it is now (`snapshot`), then its events up to its end (AC-14, AC-48)."""
        message = self.store.message(trader_id, chat_id, reply_id)
        if message is None or message.role != "assistant":
            raise ChatError("not_found")
        return self.replies.subscribe(reply_id) or Subscription.ended(message)

    def trader_events(self, trader_id: str) -> Subscription:
        """`TraderEvent`s of the trader from now on (AC-25)."""
        return self._traders.subscribe(trader_id)

    def notify(self, trader_id: str, text: str) -> tuple[Chat, Message]:
        """`add_notice`, announced at once."""
        chat_id, notice = add_notice(self.store, trader_id, text, self.clock(), self.new_id)
        self.relay_notices()
        return self._chat(trader_id, chat_id), notice

    def relay_notices(self) -> None:
        """Sends each notice stored since the last call to its trader's open event streams,
        whichever process stored it (AC-25), and pushes it (`A3-push` AC-11)."""
        for seq, trader_id, notice in self.store.notices_after(self._announced):
            chat = self._chat(trader_id, notice.chat_id)
            self._announced = seq
            self._emit(trader_id, {"type": "chat", "chat": chat})
            self._emit(trader_id, {"type": "message", "chat_id": notice.chat_id, "message": notice})
            if self.notifier is not None:
                self.notifier.message_added(trader_id, notice)

    # Marks and wake-ups (`A1-autonomous-analysis` AC-10–AC-19, AC-28)

    def stop_waiting(self, trader_id: str, chat_id: str, mark_id: str) -> None:
        """Cancels that mark, when it waits, and none of its jobs (AC-28)."""
        mark = self.store.mark(trader_id, chat_id, mark_id)
        if mark is None:
            raise ChatError("not_found")
        self._cancel_marks([mark], "trader")

    def job_ended(self, event: dict[str, Any]) -> None:
        """Takes a checked `job.finished` event, after its report-backs (AC-14, AC-19)."""
        job_ended(self.store, event)
        self.wake_due()

    def wake_due(self) -> None:
        """Starts the wake-up of each mark whose jobs have all ended, oldest first, one in a
        chat at a time: a chat with a reply being written is left for that reply's end, and a
        mark whose job's report-back is not built yet for its `job.finished` event (AC-14)."""
        if self._closing:
            return
        for mark in self.store.waiting_marks():
            if mark.due:
                self._wake(mark)

    def _wake(self, mark: Mark) -> None:
        chat = self.store.chat(mark.trader_id, mark.chat_id)
        # Left for the reply's end, or for the event that builds a job's report-back (AC-14)
        if chat is None or chat.writing or awaits_report_back(self.store, mark):
            return
        trader_id, chat_id, now = mark.trader_id, mark.chat_id, self.clock()
        budget = self._budget(trader_id, now)
        if budget.used_up and trader_id != EVAL_TRADER:  # AC-18; `A1-evals` AC-10
            if self._end_mark(mark, "budget"):
                log.info(
                    "mark ended by the budget trader=%s chat=%s mark=%s jobs=%s",
                    trader_id,
                    chat_id,
                    mark.id,
                    ",".join(j.job_id for j in mark.jobs),
                )
                part = MarkNoticePart(
                    type="mark_notice",
                    reason="budget",
                    job_ids=[j.job_id for j in mark.jobs],
                    in_a_row=None,
                    **budget_fields(budget),
                )
                self._add_mark_notice(trader_id, chat_id, part, now)
            return
        if self._wakes_in_a_row(trader_id, chat_id) >= WAKE_LIMIT:  # AC-15
            waiting = self._waiting(trader_id, chat_id)
            cancelled = self._cancel_marks(waiting, "wake limit")
            if cancelled:
                part = MarkNoticePart(
                    type="mark_notice",
                    reason="paused",
                    job_ids=list(dict.fromkeys(j.job_id for m in cancelled for j in m.jobs)),
                    in_a_row=WAKE_LIMIT,
                    spend_usd=None,
                    budget_usd=None,
                    resets_at=None,
                )
                self._add_mark_notice(trader_id, chat_id, part, now)
            return
        if not self._end_mark(mark, "woke"):
            return
        lang = read_profile(self.store, trader_id).language
        jobs = [
            WakeJob(job_id=j.job_id, status=j.status, run_id=j.run_id, link=j.link, error=j.error)
            for j in mark.jobs
        ]
        wake = WakePart(
            type="wake", mark_id=mark.id, note=mark.note, jobs=with_lang_links(jobs, lang)
        )
        # A model no longer offered gives way to the default, as a saved choice does
        choice = self.catalogue.resolve(mark.choice)
        reply = self._add_reply(trader_id, chat_id, now, choice, [wake], unasked=True)
        log.info(
            "wake-up trader=%s chat=%s mark=%s jobs=%s reply=%s",
            trader_id,
            chat_id,
            mark.id,
            ",".join(j.job_id for j in mark.jobs),
            reply.id,
        )
        self.start(reply.id)
        self.store.set_unread(trader_id, chat_id, True)  # AC-13
        self._emit(trader_id, {"type": "chat", "chat": self._chat(trader_id, chat_id)})
        self._emit(trader_id, {"type": "message", "chat_id": chat_id, "message": reply})

    def _wakes_in_a_row(self, trader_id: str, chat_id: str) -> int:
        """The wake-up replies since the chat's last trader message."""
        count = 0
        for message in reversed(self.store.messages(trader_id, chat_id)):
            if message.role == "user":
                break
            count += _wake_of(message) is not None
        return count

    def _add_mark_notice(
        self, trader_id: str, chat_id: str, part: MarkNoticePart, now: datetime
    ) -> None:
        notice = Message(self.new_id(), chat_id, "notice", [part], "complete", now)
        self.store.set_unread(trader_id, chat_id, True)
        self.store.add_message(trader_id, notice)
        self.relay_notices()

    def _waiting(self, trader_id: str, chat_id: str) -> list[Mark]:
        return [m for m in self.store.waiting_marks(trader_id) if m.chat_id == chat_id]

    def _cancel_marks(self, marks: Iterable[Mark], by: str) -> list[Mark]:
        """Those of `marks` that still waited, now cancelled."""
        cancelled = [m for m in marks if self._end_mark(m, "cancelled")]
        for mark in cancelled:
            log.info(
                "mark cancelled trader=%s chat=%s mark=%s jobs=%s by=%s",
                mark.trader_id,
                mark.chat_id,
                mark.id,
                ",".join(j.job_id for j in mark.jobs),
                by,
            )
        return cancelled

    def _end_mark(self, mark: Mark, state: MarkState) -> bool:
        ended = self.store.end_mark(mark.trader_id, mark.id, state, self.clock())
        if ended:
            self._publish_mark(mark, state)
        return ended

    def _publish_mark(self, mark: Mark, state: MarkState | None = None) -> None:
        self._emit(
            mark.trader_id,
            {"type": "mark", "chat_id": mark.chat_id, "mark": mark_info(mark, state)},
        )

    # Reviews (`A2-discipline` AC-23–AC-36)

    def review_due(self) -> None:
        """Checks the batches and the account states polls stored, then sends each checked
        batch, oldest first: a notice, a review, warning, brief or news warning reply, or
        nothing. A chat with a reply being written is left for that reply's end (AC-32). Budgets
        do not stop it (AC-36). A news warning whose first event has started is not sent;
        the next round warns of its later events (`A3-reminders` AC-19)."""
        if self._closing:
            return
        check_batches(self.store, self.clock())
        check_guard(self.store, self.clock())
        for batch in self.store.review_batches("checked"):
            if batch.kind == "warning" and self._behind(batch):
                continue
            try:
                if batch.kind == "news" and drop_late_news(
                    self.store, batch.trader_id, batch.id, self.clock()
                ):
                    continue
                self._send_review(batch)
            except Exception:  # the others are still sent; this one is tried again
                log.exception("review not sent trader=%s batch=%s", batch.trader_id, batch.id)

    def _behind(self, batch: ReviewBatch) -> bool:
        """Whether an earlier batch of the account is still to be sent, so a warning does not
        come before the review of its poll (`A2-challenge-guard` AC-20)."""
        account = (batch.trader_id, batch.account_id)
        return any(
            other.id < batch.id and (other.trader_id, other.account_id) == account
            for state in ("pending", "checked")
            for other in self.store.review_batches(state)
        )

    def _send_review(self, batch: ReviewBatch) -> None:
        trader_id, kind, bundle = batch.trader_id, batch.kind, batch.bundle
        assert kind is not None and bundle is not None
        if kind == "quiet":
            if self.store.send_review(trader_id, batch.id, None):
                log_review(trader_id, batch.account_id, batch.id, bundle, "no message")
            return
        standing = chat_kind(kind)
        chat = self.store.chat(trader_id, batch.chat_id) if batch.chat_id else None
        if chat is None:
            chat_id = self.store.review_chat(trader_id, standing)
            chat = self.store.chat(trader_id, chat_id) if chat_id else None
        new_chat = None
        if chat is None:
            title = TITLES[read_profile(self.store, trader_id).language][standing]
            chat_id, new_chat = self.new_id(), (standing, title)
        elif chat.writing:
            return
        else:
            chat_id = chat.id
        now = self.clock()
        if kind == "clean":
            notice = clean_notice(self.store, batch, chat_id, now, self.new_id)
            if self.store.send_review(trader_id, batch.id, notice, new_chat):
                log_review(trader_id, batch.account_id, batch.id, bundle, "notice")
                self.relay_notices()
            return
        part = ReviewPart(type="review", batch_id=batch.id, bundle=bundle)
        purpose, outcome = Purpose.REVIEW, "model review"
        if kind == "warning":
            part["kind"] = "warning"
            purpose = Purpose.WARNING
        elif kind == "brief":
            part["kind"] = "brief"
            purpose = Purpose.BRIEF
        elif kind == "news":
            part["kind"] = "news"
            purpose = Purpose.NEWS
        message = self._reply_message(chat_id, now, [part])
        if not self.store.send_review(trader_id, batch.id, message, new_chat):
            return
        # The default model and effort (AC-35)
        self._register(trader_id, message, self.catalogue.resolve(None), unasked=True)
        log_review(trader_id, batch.account_id, batch.id, bundle, outcome)
        self.start(message.id, purpose)
        self._emit(trader_id, {"type": "chat", "chat": self._chat(trader_id, chat_id)})
        self._emit(trader_id, {"type": "message", "chat_id": chat_id, "message": message})

    def _failed_review(self, trader_id: str, reply: Message, now: datetime) -> Message | None:
        """The notice that stands in for a review reply that ended without its review
        (AC-31); None for any other reply."""
        part = review_of(reply.parts)
        if part is None or not review_failed(reply.parts, reply.status):
            return None
        try:
            notice = failed_notice(self.store, trader_id, reply, part, now, self.new_id)
            batch = self.store.review_batch(trader_id, part["batch_id"])
            account = batch.account_id if batch is not None else ""
            log_review(trader_id, account, part["batch_id"], part["bundle"], "fallback notice")
        except Exception:  # the reply still ends
            log.exception("review notice not made trader=%s chat=%s", trader_id, reply.chat_id)
            return None
        return notice

    # The service's life

    def recover(self) -> None:
        """At start, before any reply: replies left `writing` by a restart become interrupted
        and their calls go to the ledger as incomplete (spec 6.2, AC-43)."""
        for trader_id, message in self.store.writing_replies():
            parts = [_ended(p) for p in message.parts]
            for before, after in zip(message.parts, parts, strict=True):
                if after is not before and after["type"] == "code":
                    self._log_run(trader_id, message.chat_id, after, None)
            cut = replace(message, parts=parts, status="interrupted")
            late = self._late(trader_id, cut)
            notice = None if late else self._failed_review(trader_id, cut, self.clock())
            if notice is None:
                self.store.update_message(trader_id, cut)
            else:
                self.store.end_reply_with_notice(trader_id, cut, notice)
        for batch in self.store.review_batches("checked"):
            if batch.kind == "brief":  # one due and never sent (`A3-morning-brief` AC-8)
                drop_late_brief(self.store, batch.trader_id, batch.id, self.clock())
            elif batch.kind == "news":  # `A3-reminders` AC-18, AC-21
                drop_late_news(self.store, batch.trader_id, batch.id, self.clock())
        for call_id, entry in self.store.open_calls():
            self.store.close_call(call_id, replace(entry, complete=False))
        # Report-backs held for a reply the restart cut off, or not yet added when it came
        deliver(self.store, self.store.held_jobs(), self.clock(), self.new_id)

    def _late(self, trader_id: str, cut: Message) -> bool:
        """Whether the cut reply is a brief or a news warning with no text, too late for its
        notice (`A3-morning-brief` AC-8, AC-22, `A3-reminders` AC-21); it is then recorded as
        skipped."""
        part = review_of(cut.parts)
        if part is None or not review_failed(cut.parts, cut.status):
            return False
        drop = {"brief": drop_late_brief, "news": drop_late_news}.get(part.get("kind", ""))
        return drop is not None and drop(self.store, trader_id, part["batch_id"], self.clock())

    async def wait(self, reply_id: str) -> None:
        """Until the reply's task has ended."""
        task = self._tasks.get(reply_id)
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)

    async def shutdown(self) -> None:
        """Ends every reply being written; each is kept as interrupted. Pushes not yet
        answered are dropped."""
        self._closing = True
        tasks = [t for t in self._tasks.values() if not t.done()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.notifier is not None:  # last, as an ending reply may add a notice
            self.notifier.cancel()
            await self.notifier.drain()

    # The loop

    async def run_reply(self, reply_id: str, purpose: str = Purpose.CHAT) -> None:
        """Writes a reply that `send` or `retry` added. `start` runs it as a task."""
        reply = self._writing.get(reply_id)
        if reply is None:
            raise ChatError("not_found")
        task = asyncio.current_task()
        if task is not None:
            self._tasks[reply_id] = task
        purpose = _purpose(reply.trader_id, purpose)
        status: Status = "failed"
        try:
            status = await self._write(reply, purpose)
        except asyncio.CancelledError:
            stopped = reply_id in self._stopping
            cut = reply.call is not None
            self._close_call(reply, "cancelled")
            self._finish(reply, "stopped" if stopped else "interrupted")
            if cut and purpose == Purpose.CHAT:
                try:
                    self._warn_near_budget(reply)  # the cancelled call ended too (AC-11)
                except StoreError:  # skipped, so the reply still ends as stopped or interrupted
                    log.exception(
                        "budget not read trader=%s chat=%s", reply.trader_id, reply.chat_id
                    )
            if not stopped:
                raise
            return
        except Exception:
            log.exception(
                "reply failed trader=%s chat=%s reply=%s", reply.trader_id, reply.chat_id, reply_id
            )
            self._close_call(reply, "failed")
        finally:
            self._stopping.discard(reply_id)
            self._tasks.pop(reply_id, None)
        self._finish(reply, status)

    async def _write(self, reply: _Reply, purpose: str) -> Status:
        if purpose not in tuple(Purpose):
            log.error(
                "no model call: unknown purpose %r trader=%s chat=%s",
                purpose,
                reply.trader_id,
                reply.chat_id,
            )  # AC-27
            return "failed"
        trader = self.store.trader(reply.trader_id)
        user_profile = trader.user_profile_id if trader is not None else None
        reply.trader_context = trader_context(read_profile(self.store, reply.trader_id))
        reply.fingerprint = fingerprint(self.system, self.tool_definitions, reply.trader_context)
        history = self._history(reply)
        # Only a chat reply follows the trader's choice (`A1-settings` AC-28)
        choice = reply.choice if purpose == Purpose.CHAT else self.catalogue.resolve(None)
        rounds: list[dict[str, Any]] = []
        waits = Waits(self.clock)  # AC-6
        for _ in range(MAX_ROUNDS):
            request = ModelRequest(
                system=self.system,
                tools=self.tool_definitions,
                messages=[*history, *rounds],
                purpose=Purpose(purpose),
                trader_user_profile_id=user_profile,
                model=choice.model,
                effort=choice.effort,
                trader_context=reply.trader_context,
                container=reply.container,
            )
            first = len(reply.parts)
            outcome = await self._call(reply, request)
            summarised = False
            if isinstance(outcome, TurnEnd):
                outcome, summarised = self._judge_summary(reply, outcome, first)
            # Only chat stops at the budget (`A1-runtime-limits` AC-12, D-2)
            spent = self._warn_near_budget(reply) if purpose == Purpose.CHAT else None
            if spent is not None:
                return self._end_on_budget(reply, outcome, spent)
            if isinstance(outcome, ModelFailed):
                return "too_long" if outcome.kind == "too_long" else "failed"
            self._store_turn(reply, outcome)
            reply.container = outcome.container or reply.container
            # A paused turn goes back as it is, with no user turn of ours
            if outcome.stop != "pause_turn" and (outcome.stop != "tool_use" or not reply.asked):
                return END_STATUS.get(outcome.stop, "complete")
            cap = CODE_WAIT if any(run is not None for _, run in reply.asked) else None
            results = await asyncio.gather(
                *(self._run(reply, call, run, waits, cap) for call, run in reply.asked)
            )  # at once (AC-38)
            await self._read_summaries(reply)
            self._set_cards(reply)
            self._flush(reply, force=True)
            turn = outcome.raw_content
            # The next round starts at the summary, as a later request does; while a code run
            # waits or is paused it keeps what came before, which the API then ignores, as its
            # calls still need the run's opening block (AC-3, AC-5)
            if summarised and outcome.stop != "pause_turn" and cap is None:
                history, rounds = [], []
                turn = from_summary(turn) or turn
            _append(rounds, "assistant", turn)
            _append(rounds, "user", results)
        return "limit"

    # The budget (`A1-runtime-limits` AC-9–AC-13)

    def _budget(self, trader_id: str, now: datetime) -> Budget:
        """Read from the store each time, so a raised budget works at once (AC-13)."""
        return read_budget(self.store, trader_id, self.budget_default, now)

    def _check_budget(
        self, trader_id: str, chat_id: str | None, now: datetime, purpose: str
    ) -> None:
        if purpose != Purpose.CHAT:
            return
        budget = self._budget(trader_id, now)
        if budget.used_up:
            log.info("refused, budget used up trader=%s chat=%s", trader_id, chat_id or "-")
            raise ChatError("budget_used_up", budget)

    def _warn_near_budget(self, reply: _Reply) -> Budget | None:
        """After a chat call: adds the month's one 80 % notice to its chat when the spend is
        near the budget (AC-11). Returns the budget when it is used up; that takes the month's
        80 % notice too, so a raised budget brings none that month (6.12). A budget the store
        cannot read raises, so the reply fails before any tool runs (AC-10)."""
        now = self.clock()
        budget = self._budget(reply.trader_id, now)
        month = month_start(now).strftime("%Y-%m")
        if budget.used_up:
            try:
                self.store.add_budget_notice(reply.trader_id, month)
            except StoreError:
                log.exception("budget month not marked trader=%s", reply.trader_id)
            return budget
        if not budget.near:
            return None
        try:
            if not self.store.add_budget_notice(reply.trader_id, month):
                return None
            notice = Message(
                self.new_id(),
                reply.chat_id,
                "notice",
                [_budget_part(budget)],
                "complete",
                now,
            )
            self.store.set_unread(reply.trader_id, reply.chat_id, True)
            self.store.add_message(reply.trader_id, notice)
            log.info("budget notice added trader=%s chat=%s", reply.trader_id, reply.chat_id)
            self.relay_notices()
        except (StoreError, ChatError):
            log.exception(
                "budget notice not added trader=%s chat=%s", reply.trader_id, reply.chat_id
            )
        return None

    def _end_on_budget(
        self, reply: _Reply, outcome: TurnEnd | ModelFailed, budget: Budget
    ) -> Status:
        """No further call and no tool of this one is run (AC-10). A refused reply stays
        `refused`, so later requests still leave it out (`A0-runtime` AC-45)."""
        status: Status = "budget"
        if isinstance(outcome, TurnEnd):
            self._store_turn(reply, outcome)
            if outcome.stop == "refusal":
                status = "refused"
        reply.parts.append(_budget_part(budget))
        log.info("budget ended the reply trader=%s chat=%s", reply.trader_id, reply.chat_id)
        return status

    # Summaries of long chats (`A1-runtime-limits` AC-14–AC-21)

    def _judge_summary(
        self, reply: _Reply, end: TurnEnd, first: int
    ) -> tuple[TurnEnd | ModelFailed, bool]:
        """A usable summary stays in the turn, and the reply marks where it came, at the start
        of the call's parts (AC-15); True then. A summary with no use is taken out and logged
        (AC-21); a refusal in its place fails the call, so the trader's message stays in the
        chat for Retry (plan 1.6)."""
        content, summary = judge_summary(end.raw_content, end.stop)
        if summary == "none":
            return end, False
        usage = reply.usage
        if summary == "made":
            at = iso_utc(self.clock())
            reply.parts.insert(first, {"type": "compaction", "at": at})
            self.replies.publish(reply.message.id, {"type": "compaction", "index": first, "at": at})
            self._flush(reply, force=True)
            log.info(
                "chat summarised trader=%s chat=%s summary_input=%s summary_output=%s request=%s",
                reply.trader_id,
                reply.chat_id,
                usage.summary_input if usage is not None else None,
                usage.summary_output if usage is not None else None,
                end.request_id,
            )
            return end, True
        log.warning(
            "no usable summary trader=%s chat=%s reason=%s request=%s",
            reply.trader_id,
            reply.chat_id,
            summary,
            end.request_id,
        )
        if summary == "refused":
            return ModelFailed("unavailable", end.request_id), False
        return replace(end, raw_content=content), False

    async def _call(self, reply: _Reply, request: ModelRequest) -> TurnEnd | ModelFailed:
        """One model call streamed into the reply."""
        call = _Call(self.new_id(), request.purpose, request.model, self.clock())
        reply.call = call
        reply.usage = None
        reply.asked = []
        self._save_call(reply)
        stream = self.model.stream(request)
        try:
            async for event in stream:
                match event:
                    case CallStarted(request_id=request_id):
                        call.request_id = request_id
                        self._save_call(reply)  # a restart books it with its ID (spec 6.2)
                    case TextDelta(text=text):
                        last = reply.parts[-1] if reply.parts else None
                        if last is not None and last["type"] == "text":
                            last["text"] += text
                        else:
                            reply.parts.append({"type": "text", "text": text})
                        self.replies.publish(reply.message.id, {"type": "text", "delta": text})
                        self._flush(reply)
                    case ThinkingDone(text=text):
                        reply.parts.append({"type": "thinking", "text": text})
                        self.replies.publish(reply.message.id, {"type": "thinking", "text": text})
                        self._flush(reply)
                    case CodeRun(id=run_id, name=name, input=args):
                        self._code_run(reply, run_id, name, _code_text(name, args))
                        self._flush(reply)
                    case CodeResult():
                        self._code_result(reply, event)
                        self._flush(reply)
                    case ToolUse(id=tool_id, name=name, args=args, caller=str() as run_id):
                        # A call from code: no tool part, so no card and no report-back
                        # (`A1-autonomous-analysis` AC-7)
                        run = self._code_run(reply, run_id)
                        called: CodeCall = {
                            "id": tool_id,
                            "name": name,
                            "args": args,
                            "status": "running",
                            "result": None,
                        }
                        run["calls"].append(called)
                        reply.asked.append((called, run))
                        self.replies.publish(reply.message.id, _copy(run))
                        self._flush(reply)
                    case ToolUse(id=tool_id, name=name, args=args):
                        part: ToolPart = {
                            "type": "tool",
                            "id": tool_id,
                            "name": name,
                            "status": "running",
                            "args": args,
                            "result": None,
                        }
                        reply.parts.append(part)
                        reply.asked.append((part, None))
                        self.replies.publish(reply.message.id, ToolEvent(**part))
                        self._flush(reply)
                    case Usage():
                        call.usage = reply.usage = event
                        self._save_call(reply)
                    case TurnEnd() | ModelFailed():
                        call.request_id = event.request_id or call.request_id
                        self._close_call(reply, "ended" if isinstance(event, TurnEnd) else "failed")
                        return event
        finally:
            close = getattr(stream, "aclose", None)
            if close is not None:
                await close()  # ends the provider's call (AC-19)
        log.error(
            "model stream ended without its end trader=%s chat=%s", reply.trader_id, reply.chat_id
        )
        self._close_call(reply, "failed")
        return ModelFailed("unavailable", None)

    def _code_run(
        self, reply: _Reply, run_id: str, name: str = "code_execution", code: str = ""
    ) -> CodePart:
        """The reply's run of that ID, added as running when it has none. A call from code
        finds the run an earlier model call started."""
        for part in reply.parts:
            if part["type"] == "code" and part["id"] == run_id:
                return part
        run: CodePart = {
            "type": "code",
            "id": run_id,
            "name": name,
            "code": code,
            "status": "running",
            "calls": [],
            "output": None,
            "error": None,
        }
        reply.parts.append(run)
        reply.code_started[run_id] = self.clock()
        self.replies.publish(reply.message.id, _copy(run))
        return run

    def _code_result(self, reply: _Reply, result: CodeResult) -> None:
        run = self._code_run(reply, result.id)
        run["status"] = "done" if result.error is None else "failed"
        run["output"], run["error"] = result.output, result.error
        self.replies.publish(reply.message.id, _copy(run))
        self._log_run(reply.trader_id, reply.chat_id, run, reply.code_started.get(run["id"]))

    def _log_run(
        self, trader_id: str, chat_id: str, run: CodePart, started: datetime | None
    ) -> None:
        """Never the code or its output (spec 7.4)."""
        took = "-" if started is None else f"{(self.clock() - started).total_seconds():.1f}"
        log.info(
            "code run ended trader=%s chat=%s status=%s seconds=%s",
            trader_id,
            chat_id,
            run["status"],
            took,
        )

    async def _run(
        self,
        reply: _Reply,
        call: ToolPart | CodeCall,
        run: CodePart | None,
        waits: Waits,
        wait_cap: int | None,
    ) -> dict[str, Any]:
        """Runs one call, the model's own or one of code's `run`, and gives its result
        block."""
        context = ToolContext(
            reply.trader_id,
            self.clock(),
            waits,
            self.store,
            wait_cap,
            chat_id=reply.chat_id,
            reply_id=reply.message.id,
            choice=reply.choice,
            returned_jobs=lambda: self._returned_jobs(reply),
        )
        name = call["name"]
        if run is not None and not code_callable(name):  # spec 7.2
            status, result = "failed", {"error": f"code cannot call {name}"}
        else:
            status, result = await run_tool(self.tools, name, call["args"], context)
        call["status"], call["result"] = status, result
        if run is None:
            if status == "done" and name in JOB_TOOLS:
                reply.read_at[call["id"]] = iso_utc(self.clock())
            if status == "done" and name == "run_backtest":
                self._keep_job(reply, result)
            if status == "done" and name == "wait_for_jobs":
                self._publish_made(reply, result["mark_id"])
            self.replies.publish(reply.message.id, ToolEvent(**call))
        else:
            self.replies.publish(reply.message.id, _copy(run))
        self._flush(reply)
        return _tool_result(call["id"], call)

    def _returned_jobs(self, reply: _Reply) -> set[str]:
        """The jobs the chat's tool calls returned, the reply's so far too (AC-9)."""
        messages = self.store.messages(reply.trader_id, reply.chat_id)
        stored = [m.parts for m in messages if m.id != reply.message.id]
        return returned_jobs([*stored, reply.parts])

    def _publish_made(self, reply: _Reply, mark_id: str) -> None:
        try:
            mark = self.store.mark(reply.trader_id, reply.chat_id, mark_id)
        except StoreError:
            log.exception("mark not read trader=%s chat=%s", reply.trader_id, reply.chat_id)
            return
        if mark is not None:
            self._publish_mark(mark)

    def _keep_job(self, reply: _Reply, job: Any) -> None:
        """So the job's end is reported back to this chat (AC-23, AC-39), also when its event
        was handled before the call returned. Nothing here waits, so a stop cannot cut it."""
        if not isinstance(job, dict) or not isinstance(job.get("job_id"), str):
            return
        try:
            keep_job(self.store, reply.trader_id, reply.chat_id, job, self.clock)
        except StoreError:
            log.exception("job not kept trader=%s chat=%s", reply.trader_id, reply.chat_id)

    async def _read_summaries(self, reply: _Reply) -> None:
        """Of each `done` job not yet read in this reply, with no model call (AC-15, AC-16)."""
        runs = [
            run_id
            for run_id in done_runs(reply.parts)
            if run_id not in reply.summaries and run_id not in reply.summary_errors
        ]
        read = await asyncio.gather(*(read_summary(self.backtester, r) for r in runs))
        if not runs:
            return
        lang = read_profile(self.store, reply.trader_id).language  # as it arrives (spec 6.10)
        for run_id, (summary, error) in zip(runs, read, strict=True):
            if error is None:
                reply.summaries[run_id] = with_lang_links(summary, lang)
            else:
                reply.summary_errors[run_id] = error

    def _set_cards(self, reply: _Reply) -> None:
        """Replaces the reply's card parts when its cards changed (AC-12, AC-13, AC-19)."""
        unread = {
            run_id: NOT_READ for run_id in done_runs(reply.parts) if run_id not in reply.summaries
        }
        found = cards(
            reply.parts, reply.summaries, {**unread, **reply.summary_errors}, reply.read_at
        )
        if found == [p for p in reply.parts if p["type"] == "card"]:
            return
        reply.parts[:] = [*(p for p in reply.parts if p["type"] != "card"), *found]
        self.replies.publish(reply.message.id, {"type": "cards", "cards": found})

    def _store_turn(self, reply: _Reply, end: TurnEnd) -> None:
        turn = ModelTurn(reply.message.id, self.model.provider, reply.fingerprint, end.raw_content)
        try:
            self.store.add_turn(reply.trader_id, reply.chat_id, turn)
        except StoreError:
            log.exception(
                "model turn not stored trader=%s chat=%s request=%s",
                reply.trader_id,
                reply.chat_id,
                end.request_id,
            )

    def _flush(self, reply: _Reply, force: bool = False) -> None:
        """Stores the reply as streamed so far, so a restart keeps it (spec 6.2)."""
        now = self.clock()
        if not force and reply.flushed_at is not None and now - reply.flushed_at < FLUSH_EVERY:
            return
        reply.flushed_at = now
        try:
            self.store.update_message(reply.trader_id, reply.snapshot())
        except StoreError:
            log.exception("reply not stored trader=%s chat=%s", reply.trader_id, reply.chat_id)

    def _finish(self, reply: _Reply, status: Status) -> None:
        for i, part in enumerate(reply.parts):
            ended = reply.parts[i] = _ended(part)
            if ended is not part and ended["type"] == "code":
                self.replies.publish(reply.message.id, _copy(ended))
                started = reply.code_started.get(ended["id"])
                self._log_run(reply.trader_id, reply.chat_id, ended, started)
        if status == "refused":  # left out of later requests, its summary too (AC-45)
            reply.parts[:] = [p for p in reply.parts if p["type"] != "compaction"]
        self._set_cards(reply)  # a reply stopped in a round still shows its jobs
        final = reply.snapshot(status)
        self._writing.pop(reply.message.id, None)
        chat = None
        notice = self._failed_review(reply.trader_id, final, self.clock())
        try:
            if notice is None:
                self.store.update_message(reply.trader_id, final)
            else:
                self.store.end_reply_with_notice(reply.trader_id, final, notice)
            if status == "limit":  # the store counts its rounds (`A1-chat-restyle` AC-19)
                final = self.store.message(reply.trader_id, reply.chat_id, final.id) or final
            chat = self._chat(reply.trader_id, reply.chat_id)
        except (StoreError, ChatError):
            log.exception("reply not stored trader=%s chat=%s", reply.trader_id, reply.chat_id)
        finally:
            # Its stream's end names the rounds, so the app needs no read for them.
            self.replies.end(reply.message.id, status, final.rounds)
        if chat is not None:
            self._emit(reply.trader_id, {"type": "chat", "chat": chat})
        self._emit(reply.trader_id, {"type": "message", "chat_id": reply.chat_id, "message": final})
        # Stored, and no notice stands in for it (`A3-push` AC-12, AC-13)
        pushed = reply.unasked and status == "complete" and notice is None and chat is not None
        if pushed and self.notifier is not None:
            self.notifier.message_added(reply.trader_id, final)
        if notice is not None:
            try:
                self.relay_notices()
            except (StoreError, ChatError):
                log.exception("notices not relayed trader=%s", reply.trader_id)
        self._report_back(reply)  # those that waited for this reply (AC-26)
        try:
            self.wake_due()  # after the report-backs (`A1-autonomous-analysis` AC-14)
        except (StoreError, ChatError):
            log.exception("wake-up not started trader=%s chat=%s", reply.trader_id, reply.chat_id)
        try:
            self.review_due()  # those that waited for this reply (`A2-discipline` AC-32)
        except (StoreError, ChatError):
            log.exception("reviews not sent trader=%s chat=%s", reply.trader_id, reply.chat_id)
        log.info(
            "reply ended trader=%s chat=%s reply=%s status=%s request=%s",
            reply.trader_id,
            reply.chat_id,
            reply.message.id,
            status,
            reply.request_id,
        )

    def _report_back(self, reply: _Reply) -> None:
        try:
            held = self.store.held_jobs(reply.trader_id, reply.chat_id)
            if held:
                deliver(self.store, held, self.clock(), self.new_id)
                self.relay_notices()
        except (StoreError, ChatError):
            log.exception("report-back not added trader=%s chat=%s", reply.trader_id, reply.chat_id)

    # The ledger (AC-26, AC-28, AC-43)

    def _entry(self, reply: _Reply, call: _Call, ended: bool) -> UsageEntry:
        usage = call.usage
        tokens = (
            Tokens(usage.input, usage.output, usage.cache_read, usage.cache_write)
            if usage is not None
            else Tokens()
        )
        counted = any(
            n is not None
            for n in (tokens.input, tokens.output, tokens.cache_read, tokens.cache_write)
        )
        # Only Anthropic calls are priced from the table (AC-28); OpenRouter reports its own cost
        # or stays unpriced (AC-29).
        priced = self.model.provider == "anthropic"
        info = self.catalogue.models.get(call.model) if priced else None
        price = info.price if info is not None else None
        if usage is not None and usage.cost_usd is not None:
            cost_usd = usage.cost_usd
        elif counted and price is not None:
            cost_usd = cost(tokens, price)
        else:
            cost_usd = None
            if counted and priced:
                log.error("no price for model %s", call.model)
        return UsageEntry(
            trader_id=reply.trader_id,
            purpose=call.purpose,
            provider=self.model.provider,
            model=call.model,
            tokens=tokens,
            cost_usd=cost_usd,
            request_id=call.request_id,
            started_at=call.started_at,
            ended_at=self.clock(),
            complete=ended and usage is not None and usage.complete and cost_usd is not None,
        )

    def _save_call(self, reply: _Reply) -> None:
        if reply.call is None:
            return
        try:
            self.store.save_open_call(reply.call.id, self._entry(reply, reply.call, False))
        except StoreError:
            self._ledger_failed(reply, reply.call)

    def _close_call(self, reply: _Reply, how: Literal["ended", "failed", "cancelled"]) -> None:
        """One ledger entry per call; a failed call with nothing reported gets none (AC-43)."""
        call, reply.call = reply.call, None
        if call is None:
            return
        reply.request_id = call.request_id or reply.request_id
        reported = call.usage is not None and (
            call.usage.cost_usd is not None
            or any(
                n is not None
                for n in (
                    call.usage.input,
                    call.usage.output,
                    call.usage.cache_read,
                    call.usage.cache_write,
                )
            )
        )
        entry = (
            None if how == "failed" and not reported else self._entry(reply, call, how == "ended")
        )
        try:
            self.store.close_call(call.id, entry)
        except StoreError:
            self._ledger_failed(reply, call)

    def _ledger_failed(self, reply: _Reply, call: _Call) -> None:
        """Spec 6.6: the reply goes on."""
        log.exception(
            "ledger write failed trader=%s chat=%s request=%s",
            reply.trader_id,
            reply.chat_id,
            call.request_id,
        )

    # The history the model sees

    def _history(self, reply: _Reply) -> list[dict[str, Any]]:
        """The chat before the reply: refused messages and their replies left out (AC-45), the
        partial replies' text kept (AC-44), earlier model turns replayed unchanged unless the
        instructions, tools or profile changed since (plan 1.3). It starts at the chat's last
        summary, which stands in for everything before it (`A1-runtime-limits` AC-16). Each
        wake-up and review reply, the one being written too, has its user turn before it."""
        messages = self.store.messages(reply.trader_id, reply.chat_id)
        stored = self.store.turns(reply.trader_id, reply.chat_id)
        left_out: set[str] = set()
        for i, message in enumerate(messages):
            if message.role == "assistant" and message.status == "refused":
                left_out.add(message.id)
                if _wake_of(message) is not None or review_of(message.parts) is not None:
                    continue  # no trader message asked for it
                asked = next((m for m in reversed(messages[:i]) if m.role == "user"), None)
                if asked is not None:
                    left_out.add(asked.id)
        messages, stored = self._from_last_summary(messages, stored, left_out, reply.message.id)
        turns: dict[str, list[ModelTurn]] = {}
        stale = False
        for turn in stored:
            turns.setdefault(turn.message_id, []).append(turn)
            stale = stale or turn.fingerprint != reply.fingerprint
        # A summary that came in the first message kept holds that message's wake-up or review
        # turn too
        summarised = (
            bool(stored)
            and self.model.provider in RAW_REPLAY
            and stored[0].provider == self.model.provider
            and stored[0].message_id == messages[0].id
            and [b.get("type") for b in stored[0].raw_content[:1]] == ["compaction"]
        )
        history: list[dict[str, Any]] = []
        for n, message in enumerate(messages):
            if message.id in left_out:
                continue
            wake = _wake_of(message)
            if wake is not None and not (n == 0 and summarised):
                _append(history, "user", _wake_turn(wake))
            review = review_of(message.parts)
            if review is not None and not (n == 0 and summarised):
                _append(history, "user", _review_turn(review))
            if message.id == reply.message.id:
                break
            if message.role == "user":
                _append(history, "user", _texts(message.parts))
            elif message.role == "notice":
                _append(history, "user", _notice(message.parts))
            else:
                for role, content in self._replay(message, turns.get(message.id, []), stale):
                    _append(history, role, content)
        return history

    def _from_last_summary(
        self,
        messages: list[Message],
        stored: list[ModelTurn],
        left_out: set[str],
        reply_id: str,
    ) -> tuple[list[Message], list[ModelTurn]]:
        """The messages and turns from the chat's last summary on: the turn that holds it, cut
        to start at it, and the turns after it unchanged (AC-16, plan 1.8). Turns of left-out
        replies do not count. A provider that cannot read a summary gets the chat whole
        (AC-19)."""
        if self.model.provider not in RAW_REPLAY:
            return messages, stored
        position = {m.id: i for i, m in enumerate(messages)}
        end = position.get(reply_id, len(messages))
        for n in range(len(stored) - 1, -1, -1):
            turn = stored[n]
            i = position.get(turn.message_id)
            if (
                i is None
                or i >= end
                or turn.message_id in left_out
                or turn.provider != self.model.provider
            ):
                continue
            blocks = from_summary(turn.raw_content)
            if blocks is not None:
                return messages[i:], [replace(turn, raw_content=blocks), *stored[n + 1 :]]
        return messages, stored

    def _replay(
        self, message: Message, turns: list[ModelTurn], stale: bool
    ) -> list[tuple[str, list[dict[str, Any]]]]:
        # An open code run's blocks would answer calls the provider no longer waits for
        if _open_code(turns):
            return self._turns(message, turns, stale, text_only=True)
        replay = self._turns(message, turns, stale, text_only=False)
        # A reply whose replay ends with tool results would leave its tool turn open, and with
        # the next message joined to them a stale request continues that turn without the
        # thinking the API needs (R2.2, R3.2): such a reply goes as text only.
        ends = next((role for role, content in reversed(replay) if content), None)
        if stale and ends == "user":
            return self._turns(message, turns, stale, text_only=True)
        return replay

    def _turns(
        self, message: Message, turns: list[ModelTurn], stale: bool, text_only: bool
    ) -> list[tuple[str, list[dict[str, Any]]]]:
        tools: dict[str, ToolPart | CodeCall] = {}
        for p in message.parts:
            if p["type"] == "tool":
                tools[p["id"]] = p
            elif p["type"] == "code":
                tools.update({c["id"]: c for c in p["calls"]})
        asked = {b["id"] for t in turns for b in t.raw_content if b.get("type") == "tool_use"}
        # The reply ended inside a call: the text streamed after its last whole turn
        cut = not turns or any(b.get("type") == "tool_use" for b in turns[-1].raw_content)
        last = max(
            (i for i, p in enumerate(message.parts) if p["type"] == "tool" and p["id"] in asked),
            default=-1,
        )
        after = _joined(message.parts[last + 1 :]) if cut else []
        if any(p["type"] == "code" for p in message.parts):
            after = _unstored_text(message.parts, turns)
        out: list[tuple[str, list[dict[str, Any]]]] = []
        for turn in turns:
            raw = turn.provider in RAW_REPLAY and turn.provider == self.model.provider
            if raw and not text_only:
                blocks = [b for b in turn.raw_content if not (stale and b.get("type") in THINKING)]
            elif raw:
                blocks = [b for b in turn.raw_content if b.get("type") in TEXT_ONLY]
            else:
                blocks = [b for b in turn.raw_content if b.get("type") == "text"]
            out.append(("assistant", blocks))
            uses = [b["id"] for b in blocks if b.get("type") == "tool_use"]
            out.append(("user", [_tool_result(i, tools.get(i)) for i in uses]))
        out.append(("assistant", after))
        return out

    # Helpers

    def _open_chat(self, trader_id: str, chat_id: str) -> Chat:
        chat = self.store.chat(trader_id, chat_id)
        if chat is None:
            raise ChatError("not_found")
        if chat.writing:
            raise ChatError("reply_in_progress")  # AC-47
        return chat

    def _chat(self, trader_id: str, chat_id: str) -> Chat:
        chat = self.store.chat(trader_id, chat_id)
        if chat is None:
            raise ChatError("not_found")
        return chat

    def _choice(self, trader_id: str, choice: ModelChoice | None) -> ModelChoice:
        if choice is None:
            return read_model_choice(self.store, self.catalogue, trader_id)
        self.catalogue.check(choice.model, choice.effort)
        return choice

    def _add_reply(
        self,
        trader_id: str,
        chat_id: str,
        now: datetime,
        choice: ModelChoice,
        parts: Sequence[Part] = (),
        unasked: bool = False,
    ) -> Message:
        if trader_id == EVAL_TRADER:  # the default, also for its marks (`A1-settings` AC-28)
            choice = self.catalogue.resolve(None)
        message = self._reply_message(chat_id, now, parts)
        self.store.add_message(trader_id, message)
        self._register(trader_id, message, choice, unasked)
        return message

    def _reply_message(self, chat_id: str, now: datetime, parts: Sequence[Part]) -> Message:
        return Message(self.new_id(), chat_id, "assistant", list(parts), "writing", now)

    def _register(
        self, trader_id: str, message: Message, choice: ModelChoice, unasked: bool = False
    ) -> None:
        """Of a stored `writing` reply, what `start` writes it from."""
        parts = list(message.parts)
        reply = _Reply(trader_id, message.chat_id, message, choice, parts, unasked=unasked)
        self._writing[message.id] = reply
        self.replies.start(message.id, reply.snapshot)

    def _cancelled_before_start(self, reply_id: str) -> None:
        """A task cancelled before it ran never entered `run_reply`: end its reply here."""
        reply = self._writing.get(reply_id)
        if reply is not None:
            self._finish(reply, "stopped" if reply_id in self._stopping else "interrupted")
            self._stopping.discard(reply_id)
            self._tasks.pop(reply_id, None)

    def _emit(self, trader_id: str, event: TraderEvent) -> None:
        self._traders.publish(trader_id, event)


def _unstored_text(parts: Sequence[Part], turns: Sequence[ModelTurn]) -> list[dict[str, Any]]:
    """The text of a reply that ran code, beyond what its stored turns hold. A code run adds
    no tool part and a paused turn's text runs on into the next call's, so the parts' places do
    not tell where the turns end. Turns that start at a summary hold only the text after it."""
    if turns and turns[0].raw_content and turns[0].raw_content[0].get("type") == "compaction":
        at = [i for i, p in enumerate(parts) if p["type"] == "compaction"]
        parts = parts[at[-1] + 1 :] if at else parts
    stored = sum(
        len(b.get("text", "")) for t in turns for b in t.raw_content if b.get("type") == "text"
    )
    text = "".join(p["text"] for p in parts if p["type"] == "text")[stored:]
    return [{"type": "text", "text": text}] if text else []


def _joined(parts: Sequence[Part]) -> list[dict[str, Any]]:
    text = "".join(p["text"] for p in parts if p["type"] == "text")
    return [{"type": "text", "text": text}] if text else []
