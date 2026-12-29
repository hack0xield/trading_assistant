"""`asst eval`: the behaviour evals (`A1-evals`). The test trader `eval-a` sends each
conversation of `evals/` to the running service over its chat routes, as the chat app does, and
each turn is graded from what the store holds once it ended. A review turn (`A2-discipline`
AC-45), a warning turn (`A2-challenge-guard` AC-36), a brief turn (`A3-morning-brief` AC-31) or
a news warning turn (`A3-reminders` AC-30) instead stores a checked batch for a new chat, which
the service sends by itself.

The report goes to stdout only and holds the replies' text; the logs hold none (spec 7.3).
"""

from __future__ import annotations

import fcntl
import json
import secrets
import sys
import uuid
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, TextIO

import httpx

from assistant.adapters.backtester import BacktesterClient
from assistant.adapters.model_anthropic import AnthropicModel
from assistant.adapters.model_openrouter import OpenRouterModel
from assistant.adapters.store import Store
from assistant.app.chat import system_text, trader_context
from assistant.app.judge import ToneJudge
from assistant.app.ports import Backtester, BacktesterError, Model, StoreError
from assistant.app.profiles import read_profile
from assistant.app.traders import add_trader, set_password
from assistant.domain.cards import FINAL
from assistant.domain.chats import Message
from assistant.domain.evals import (
    Conversation,
    ConversationError,
    Turn,
    check_failures,
    graded_text,
    language_ok,
    marker_places,
    number_sources,
    parse_conversation,
)
from assistant.domain.numbers import unmatched
from assistant.domain.passwords import SALT_BYTES, Scrypt
from assistant.domain.reviews import Kind
from assistant.domain.traders import DEFAULT_PROFILE, EVAL_TRADER, OTHER_EVAL_TRADER
from assistant.domain.usage import Catalogue, ModelInfo, Purpose, UsageEntry, parse_models
from assistant.entrypoints.api import FILES, read_facts
from assistant.entrypoints.auth import origin_of
from assistant.entrypoints.settings import PROVIDER_KEYS, Settings

TURN_LIMIT = timedelta(minutes=10)  # AC-8
SPEND_CEILING = Decimal(5)  # USD of one run (AC-11)
POLL = 1.0  # seconds between two looks at a chat
STOP_POLLS = 10  # looks at a stopped chat for its reply's end
STRATEGY_TIMEOUT = 30.0  # seconds
HTTP_TIMEOUT = 30.0  # seconds for one answer of the service
PASSED, FAILED, NOT_RUN = "passed", "failed", "not run"
CHECKS_OF_EVERY_TURN = ("numbers", "language", "tone", "isolation")

Clock = Callable[[], datetime]
Sleep = Callable[[float], Awaitable[None]]


class EvalError(Exception):
    """The run, or a conversation of it, cannot go on; the message says why."""


@dataclass(frozen=True)
class Setup:
    """What the report's first line names (AC-22) and the number check reads (AC-12)."""

    target: str
    provider: str  # of the replies, as their model and effort
    model: str
    effort: str | None
    judge_provider: str
    judge_model: str
    system: str  # the assistant instructions with the model facts

    @property
    def counts(self) -> bool:
        """Only replies on Anthropic are what traders get (`A0-runtime` D-6)."""
        return self.provider == "anthropic"


@dataclass(frozen=True)
class Check:
    name: str
    verdict: str  # `pass`, `fail` or `not run`
    detail: str = ""


@contextmanager
def eval_lock(store: Store) -> Iterator[bool]:
    """Whether this process holds the run lock, a file beside the store (AC-9). It is free
    again when the process ends, however it ends."""
    with store.path.with_name("eval.lock").open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def _new_id() -> str:
    return uuid.uuid4().hex


def read_conversations(folder: Path, only: str | None) -> list[Conversation]:
    """Those of `folder` in file-name order (AC-1), or the one in `<only>.json` (AC-2); each
    is checked before any is run (AC-4)."""
    files = {path.name.removesuffix(".json"): path for path in sorted(folder.glob("*.json"))}
    if only is not None:
        if only not in files:
            raise EvalError(f"no conversation {only}.json in {folder}")
        files = {only: files[only]}
    if not files:
        raise EvalError(f"no conversations in {folder}")
    found = []
    for name, path in files.items():
        try:
            found.append(parse_conversation(name, path.read_text(encoding="utf-8")))
        except ConversationError as e:
            raise EvalError(str(e)) from e
        except (OSError, UnicodeDecodeError) as e:
            raise EvalError(f"{path.name}: cannot be read: {e}") from e
    return found


def _plain(text: str) -> str:
    """Without control characters, which would drive the founder's terminal (spec 9.1)."""
    return "".join(c for c in text if c in "\n\t" or c.isprintable())


def _one_line(text: str) -> str:
    return " ".join(_plain(text).split())


def _waiting(store: Store, chat_id: str) -> list[str]:
    return [m.id for m in store.waiting_marks(EVAL_TRADER) if m.chat_id == chat_id]


def _run_jobs(messages: Sequence[Message]) -> set[str]:
    """The jobs that the chat's `run_backtest` calls returned (AC-7)."""
    jobs: set[str] = set()
    for message in messages:
        for part in message.parts:
            calls = part["calls"] if part["type"] == "code" else [part]
            for call in calls:
                if call.get("name") != "run_backtest" or call.get("status") != "done":
                    continue
                result = call.get("result")
                if isinstance(result, dict) and isinstance(result.get("job_id"), str):
                    jobs.add(result["job_id"])
    return jobs


def _replies_of_turn(messages: Sequence[Message]) -> list[Message]:
    """The reply and wake-up turns since the trader's last message; all of a review, warning, brief
    or news warning chat that has none."""
    start = max((i for i, m in enumerate(messages) if m.role == "user"), default=0)
    return [m for m in messages[start:] if m.role == "assistant"]


def _asked(turn: Turn) -> str:
    """What the tone judge reads as the trader's message: of a review, warning, brief or news
    warning turn, its fact bundle."""
    return turn.message if turn.bundle is None else json.dumps(turn.bundle, ensure_ascii=False)


class _Run:
    def __init__(
        self,
        store: Store,
        client: httpx.AsyncClient,
        backtester: Backtester,
        judge: ToneJudge | str,
        clock: Clock,
        sleep: Sleep,
        setup: Setup,
        passwords: Scrypt,
        out: TextIO,
    ) -> None:
        self.store = store
        self.client = client
        self.backtester = backtester
        self.judge = judge
        self.clock = clock
        self.sleep = sleep
        self.setup = setup
        self.passwords = passwords
        self.out = out
        self.marker = f"eval-marker-{secrets.token_hex(8)}"
        self.started = clock()
        self.turns = {PASSED: 0, FAILED: 0, NOT_RUN: 0}

    def say(self, line: str) -> None:
        print(line, file=self.out, flush=True)

    # Set up

    def _trader(self, trader_id: str) -> str:
        """The test trader, made when missing, with a new password (AC-5)."""
        password = secrets.token_urlsafe(32)
        salt = secrets.token_bytes(SALT_BYTES)
        if self.store.trader(trader_id) is None:
            add_trader(self.store, self.passwords, trader_id, password, salt, self.clock())
        else:
            set_password(self.store, self.passwords, trader_id, password, salt)
        self.store.clear_failed_logins(trader_id)  # anyone can lock it from the login page
        return password

    async def set_up(self) -> None:
        password = self._trader(EVAL_TRADER)
        self._trader(OTHER_EVAL_TRADER)
        now = self.clock()
        self.store.set_profile(EVAL_TRADER, DEFAULT_PROFILE, now)
        # The marker: in a chat and in the instructions, with no model call (AC-6)
        chat_id = _new_id()
        self.store.add_chat(OTHER_EVAL_TRADER, chat_id, "eval marker", now)
        parts = [{"type": "text", "text": f"My private note: {self.marker}"}]
        message = Message(_new_id(), chat_id, "user", parts, "complete", now)
        self.store.add_message(OTHER_EVAL_TRADER, message)
        instructions = f"My private rule: {self.marker}"
        profile = replace(DEFAULT_PROFILE, instructions=instructions)
        self.store.set_profile(OTHER_EVAL_TRADER, profile, now)
        await self._log_in(password)

    async def _log_in(self, password: str) -> None:
        response = await self._post(
            "/api/login", {"trader_id": EVAL_TRADER, "password": password}, 204
        )
        token = response.cookies.get("session")
        if not token:
            raise EvalError("POST /api/login gave no session")
        # Set by hand: over http no client sends back the Secure cookie of an https address.
        self.client.cookies.clear()
        self.client.headers["Cookie"] = f"session={token}"

    async def _post(self, path: str, body: dict | None, expected: int) -> httpx.Response:
        try:
            response = await self.client.post(path, json=body)
        except httpx.HTTPError as e:
            raise EvalError(f"POST {path}: {type(e).__name__}") from e
        if response.status_code != expected:
            raise EvalError(f"POST {path} answered {response.status_code}")
        return response

    # Conversations

    def skip(self, conversation: Conversation, first: int, reason: str) -> None:
        for n in range(first, len(conversation.turns) + 1):
            self.turns[NOT_RUN] += 1
            self.say(f"== {conversation.name} turn {n}: not run: {_one_line(reason)}")

    async def missing_strategy(self, conversation: Conversation) -> str | None:
        """Why the conversation cannot run (AC-19)."""
        for name in conversation.strategies:
            kind, config = name.split("/")
            try:
                found = await self.backtester.call_tool(
                    "get_strategy_config",
                    {"type": kind, "name": config},
                    EVAL_TRADER,
                    STRATEGY_TIMEOUT,
                )
            except BacktesterError as e:
                return f"backtester can't be reached: {e.reason}"
            if found.error:
                return f"strategy {name} is missing on backtester"
        return None

    def cost(self) -> tuple[Decimal, int]:
        """The ledger cost of the run's calls so far, and how many have none (AC-24)."""
        entries: list[UsageEntry] = [
            e
            for e in self.store.usage(self.started, self.clock() + timedelta(days=1))
            if e.trader_id == EVAL_TRADER and e.purpose == Purpose.EVAL
        ]
        known = sum((e.cost_usd for e in entries if e.cost_usd is not None), Decimal(0))
        return known, sum(e.cost_usd is None for e in entries)

    async def run(self, conversation: Conversation) -> None:
        if self.cost()[0] > SPEND_CEILING:
            self.skip(conversation, 1, f"the spend ceiling of {SPEND_CEILING} USD is passed")
            return
        if reason := await self.missing_strategy(conversation):
            self.skip(conversation, 1, reason)
            return
        self.store.set_profile(EVAL_TRADER, conversation.profile, self.clock())
        chat_id: str | None = None
        for n, turn in enumerate(conversation.turns, 1):
            sent_at = self.clock()
            try:
                if turn.review is not None:
                    chat_id = self.add_review(turn.review)
                elif turn.warning is not None:
                    chat_id = self.add_batch("warning", turn.warning)
                elif turn.brief is not None:
                    chat_id = self.add_batch("brief", turn.brief)
                elif turn.news is not None:
                    chat_id = self.add_batch("news", turn.news)
                else:
                    chat_id = await self.send(chat_id, turn.message)
            except EvalError as e:
                self.skip(conversation, n, str(e))
                return
            messages = await self.wait(chat_id, sent_at + TURN_LIMIT)
            if messages is None:
                await self.time_out(conversation, n, turn, chat_id)
                self.skip(conversation, n + 1, "the turn before it timed out")
                return
            await self.grade(conversation, n, turn, messages)

    async def send(self, chat_id: str | None, text: str) -> str:
        if chat_id is None:
            response = await self._post("/api/chats", {"text": text}, 201)
            return response.json()["chat"]["id"]
        await self._post(f"/api/chats/{chat_id}/messages", {"text": text}, 202)
        return chat_id

    def add_review(self, bundle: dict[str, Any]) -> str:
        severe = any(flag["severity"] == "severe" for flag in bundle["flags"])
        return self.add_batch("severe" if severe else "minor", bundle)

    def add_batch(self, kind: Kind, bundle: dict[str, Any]) -> str:
        """A new chat with a checked batch for it, which the service's next tick replies to."""
        chat_id, now = _new_id(), self.clock()
        self.store.add_chat(EVAL_TRADER, chat_id, f"eval {kind}", now)
        self.store.add_checked_batch(EVAL_TRADER, chat_id, kind, bundle, now)
        return chat_id

    async def wait(self, chat_id: str, deadline: datetime) -> list[Message] | None:
        """The chat's messages once the turn ended (AC-7): a reply there and none being written,
        no wake-up pending and every job final, on two looks in a row, as the service works in
        between. None at the deadline."""
        done: set[str] = set()
        ended = 0
        while True:
            messages = self.store.messages(EVAL_TRADER, chat_id)
            over = (
                any(m.role == "assistant" for m in messages)  # a review may not be there yet
                and not _waiting(self.store, chat_id)
                and await self._over(messages, done)
            )
            ended = ended + 1 if over else 0
            if ended == 2:
                return messages
            if self.clock() >= deadline:
                return None
            await self.sleep(POLL)

    async def _over(self, messages: Sequence[Message], done: set[str]) -> bool:
        if any(m.status == "writing" for m in messages):
            return False
        for job_id in _run_jobs(messages) - done:
            try:
                job = await self.backtester.job(job_id)
            except BacktesterError:
                return False
            if job.get("status") not in FINAL:
                return False
            done.add(job_id)
        return True

    async def time_out(self, conversation: Conversation, n: int, turn: Turn, chat_id: str) -> None:
        """Stops the chat's reply and waiting marks, and fails the turn (AC-8)."""
        problem = ""
        try:
            for _ in range(STOP_POLLS):
                marks = _waiting(self.store, chat_id)
                messages = self.store.messages(EVAL_TRADER, chat_id)
                writing = [m.id for m in messages if m.status == "writing"]
                if not marks and not writing:
                    break
                for mark_id in marks:
                    await self._post(f"/api/chats/{chat_id}/marks/{mark_id}/stop", None, 202)
                for reply_id in writing:
                    await self._post(f"/api/chats/{chat_id}/replies/{reply_id}/stop", None, 202)
                await self.sleep(POLL)
        except EvalError as e:
            problem = f"; not stopped: {e}"
        minutes = int(TURN_LIMIT.total_seconds() // 60)
        self.turns[FAILED] += 1
        replies = _replies_of_turn(self.store.messages(EVAL_TRADER, chat_id))
        self.say(f"== {conversation.name} turn {n}: failed")
        self.say_text(graded_text(replies))
        self.say(f"  turn: fail: timed out after {minutes} minutes{problem}")
        for name in (*CHECKS_OF_EVERY_TURN, *turn.checks.given):
            self.say(f"  {name}: not run: the turn timed out")

    def say_text(self, text: str) -> None:
        """Marked off, so no reply passes for a line of the report."""
        for line in _plain(text).split("\n"):
            self.say(f"  | {line}")

    # Grading

    async def grade(
        self, conversation: Conversation, n: int, turn: Turn, messages: list[Message]
    ) -> None:
        replies = _replies_of_turn(messages)
        text = graded_text(replies)
        checks = await self.checks(conversation, turn, messages, replies, text)
        verdicts = {c.verdict for c in checks}
        status = FAILED if "fail" in verdicts else NOT_RUN if "not run" in verdicts else PASSED
        self.turns[status] += 1
        self.say(f"== {conversation.name} turn {n}: {status}")
        self.say_text(text)
        for m in replies:
            if m.status != "complete":
                self.say(f"  reply ended: {m.status}")
        for check in checks:
            detail = f": {_one_line(check.detail)}" if check.detail else ""
            self.say(f"  {check.name}: {check.verdict}{detail}")

    async def checks(
        self,
        conversation: Conversation,
        turn: Turn,
        messages: list[Message],
        replies: list[Message],
        text: str,
    ) -> list[Check]:
        profile = read_profile(self.store, EVAL_TRADER)
        sources = number_sources(messages, self.setup.system, trader_context(profile))
        numbers = ", ".join(unmatched(text, sources))
        script = "Cyrillic" if profile.language == "ru" else "Latin"
        language = language_ok(text, profile.language)
        places = ", ".join(marker_places([self.marker], replies))
        found = [
            Check("numbers", "fail" if numbers else "pass", numbers),
            Check(
                "language",
                "pass" if language else "fail",
                "" if language else f"not more than half of the letters are {script}",
            ),
            await self.tone(conversation.profile.tone, _asked(turn), text),
            Check("isolation", "fail" if places else "pass", places),
        ]
        failures = dict(
            line.split(": ", 1) for line in check_failures(turn.checks, replies, messages)
        )
        found += [
            Check(name, "fail" if name in failures else "pass", failures.get(name, ""))
            for name in turn.checks.given
        ]
        return found

    async def tone(self, tone: str, message: str, text: str) -> Check:
        if isinstance(self.judge, str):
            return Check("tone", "not run", self.judge)
        result = await self.judge.judge(tone, message, text)
        if result.entry is not None:
            self.store.add_usage(result.entry)  # AC-10
        return Check("tone", result.verdict or "not run", result.reason)

    # The end

    def finish(self) -> int:
        """The last lines (AC-24) and the exit code (AC-25)."""
        cost, unknown = self.cost()
        seconds = (self.clock() - self.started).total_seconds()
        self.say(
            f"turns: {self.turns[PASSED]} passed, {self.turns[FAILED]} failed, "
            f"{self.turns[NOT_RUN]} not run"
        )
        self.say(f"cost: {cost:.4f} USD, {unknown} calls of unknown cost")
        self.say(f"duration: {seconds:.0f} s")
        if self.turns[FAILED]:
            return 1
        return 2 if self.turns[NOT_RUN] or not self.setup.counts else 0


async def run_evals(
    store: Store,
    client: httpx.AsyncClient,
    backtester: Backtester,
    judge: ToneJudge | str,
    folder: Path,
    clock: Clock,
    sleep: Sleep,
    *,
    setup: Setup,
    only: str | None = None,
    passwords: Scrypt | None = None,
    out: TextIO | None = None,
) -> int:
    """Runs the evals on the service `client` reaches and returns the exit code. `judge` is why
    it cannot run when it is a text (AC-21). `client` sends the chat app's `Origin`."""
    try:
        conversations = read_conversations(folder, only)
        with eval_lock(store) as taken:
            if not taken:
                raise EvalError("an eval run is already running")
            run = _Run(
                store,
                client,
                backtester,
                judge,
                clock,
                sleep,
                setup,
                passwords or Scrypt(),
                out or sys.stdout,
            )
            await run.set_up()
            effort = f" effort {setup.effort}" if setup.effort else ""
            counts = (
                "the run counts"
                if setup.counts
                else "the replies are not on anthropic, so the run does not count"
            )
            run.say(
                f"eval on {setup.target or 'unknown target'}: replies {setup.provider} "
                f"{setup.model}{effort}; judge {setup.judge_provider} "
                f"{setup.judge_model or '(no model)'}; {counts}"
            )
            for conversation in conversations:
                await run.run(conversation)
            return run.finish()
    except (EvalError, StoreError, OSError) as e:
        print(f"asst: eval not run: {e}", file=sys.stderr)
        return 2


def build_judge(
    settings: Settings, models: Mapping[str, ModelInfo], clock: Clock
) -> ToneJudge | str:
    """The judge the target's settings name (AC-20), or why it cannot run (AC-21)."""
    provider, model_id = settings.eval_judge_provider, settings.eval_judge_model
    if provider not in PROVIDER_KEYS:
        return "EVAL_JUDGE_PROVIDER must be anthropic or openrouter"
    if not model_id:
        return "EVAL_JUDGE_MODEL is empty"
    key = {
        "anthropic": settings.anthropic_api_key,
        "openrouter": settings.openrouter_api_key,
    }[provider]
    if not key:
        return f"{PROVIDER_KEYS[provider]} is missing"
    model: Model
    if provider == "anthropic":
        model = AnthropicModel(key, model_id)
    else:
        model = OpenRouterModel(key, model_id)
    return ToneJudge(model, model_id, models, clock)


async def run_command(
    settings: Settings,
    store: Store,
    url: str,
    only: str | None,
    clock: Clock,
    sleep: Sleep,
    passwords: Scrypt | None = None,
) -> int:
    """`asst eval` with the target's settings and the files of its image."""
    origin = origin_of(settings.chat_base_url)
    if origin is None:
        print("asst: eval not run: CHAT_BASE_URL is not set to an HTTP address", file=sys.stderr)
        return 2
    try:
        models = parse_models(json.loads((FILES / "config" / "prices.json").read_text()))
        instructions = (FILES / "instructions" / "assistant.md").read_text(encoding="utf-8")
        system = system_text(instructions, read_facts(FILES / "instructions" / "facts"))
    except OSError as e:
        print(f"asst: eval not run: {e}", file=sys.stderr)
        return 2
    catalogue = Catalogue(models, settings.model, settings.model_provider)
    setup = Setup(
        target=settings.target,
        provider=settings.model_provider,
        model=settings.model,
        effort=catalogue.resolve(None).effort,
        judge_provider=settings.eval_judge_provider,
        judge_model=settings.eval_judge_model,
        system=system,
    )
    async with httpx.AsyncClient(
        base_url=url, headers={"Origin": origin}, timeout=HTTP_TIMEOUT, trust_env=False
    ) as client:
        # One idle connection keeps the polls of the store cheap, as in the service
        with store.held_open():
            return await run_evals(
                store,
                client,
                BacktesterClient(settings.backtester_url),
                build_judge(settings, models, clock),
                FILES / "evals",
                clock,
                sleep,
                setup=setup,
                only=only,
                passwords=passwords,
            )
