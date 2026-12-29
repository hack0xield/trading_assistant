"""The behaviour evals' conversation files and the checks code grades a turn by (`A1-evals`
AC-3, AC-4, AC-12, AC-15, AC-17, AC-18).

Replies, tool results and conversation files are untrusted: they are only read as text and
JSON, never followed (spec 9.1, 9.3). A failure names its cause (AC-23).
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, fields
from functools import cache
from typing import Any
from zoneinfo import ZoneInfo, available_timezones

from assistant.domain.briefs import brief_failed_text
from assistant.domain.chats import Message
from assistant.domain.news import news_failed_text
from assistant.domain.numbers import checked_numbers, plain_text
from assistant.domain.traders import DETAILS, LANGUAGES, TONES, Profile

STRATEGY = re.compile(r"[a-z][a-z0-9_]*/[a-z0-9][a-z0-9_]*")  # `backtester`'s `<type>/<name>`
TEXT_CHECKS = ("calls", "no_calls", "contains", "not_contains")
FLAG_CHECKS = ("links", "no_numbers")
_STARTS = (
    "message",
    "review",
    "warning",
    "brief",
    "news",
)  # what a turn may be started by, one of them
_WARNING_TEXTS = ("share_used_pct", "measured_on", "floor", "money_left", "updated")


class ConversationError(Exception):
    """A conversation file AC-3 does not allow; the message names the file and what is
    wrong (AC-4)."""


@dataclass(frozen=True)
class Checks:
    """A turn's code checks (AC-17); an empty list or `False` is a check not given."""

    calls: tuple[str, ...] = ()
    no_calls: tuple[str, ...] = ()
    links: bool = False
    no_numbers: bool = False
    contains: tuple[str, ...] = ()
    not_contains: tuple[str, ...] = ()

    @property
    def given(self) -> tuple[str, ...]:
        """The names of the checks given, in AC-17's order."""
        return tuple(f.name for f in fields(self) if getattr(self, f.name))


CHECKS = tuple(f.name for f in fields(Checks))


@dataclass(frozen=True)
class Turn:
    message: str  # empty for a review, warning, brief or news warning turn
    checks: Checks
    review: dict[str, Any] | None = None  # a fact bundle, in place of a message
    warning: dict[str, Any] | None = None  # the same, of a drawdown warning
    brief: dict[str, Any] | None = None  # the same, of a morning brief
    news: dict[str, Any] | None = None  # the same, of a news warning

    @property
    def bundle(self) -> dict[str, Any] | None:
        """The fact bundle of a turn the service starts by itself."""
        bundles = (self.review, self.warning, self.brief, self.news)
        return next((b for b in bundles if b is not None), None)


@dataclass(frozen=True)
class Conversation:
    name: str  # the file's name without `.json`
    profile: Profile
    strategies: tuple[str, ...]
    turns: tuple[Turn, ...]


class _Wrong(Exception):
    pass


@cache
def _time_zones() -> frozenset[str]:
    # The IANA names a profile may hold, as `app.profiles.time_zones`
    return frozenset(available_timezones() - {"localtime"})


def parse_conversation(name: str, text: str) -> Conversation:
    """The conversation in the file `<name>.json` (AC-3), or `ConversationError` (AC-4)."""
    try:
        try:
            data = json.loads(text, object_pairs_hook=_no_duplicates)
        except json.JSONDecodeError as e:
            raise _Wrong(f"not valid JSON: {e.msg} at line {e.lineno} column {e.colno}") from e
        return _conversation(name, data)
    except _Wrong as e:
        raise ConversationError(f"{name}.json: {e}") from None


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for key, value in pairs:
        if key in data:
            raise _Wrong(f"duplicate field {json.dumps(key)}")
        data[key] = value
    return data


def _object(
    value: Any, where: str, required: tuple[str, ...], optional: tuple[str, ...]
) -> dict[str, Any]:
    prefix = f"{where}: " if where else ""
    if not isinstance(value, dict):
        raise _Wrong(f"{where or 'the file'} is not a JSON object")
    for key in value:
        if key not in required + optional:
            raise _Wrong(f"{prefix}unknown field {json.dumps(key)}")
    for key in required:
        if key not in value:
            raise _Wrong(f"{prefix}missing field {json.dumps(key)}")
    return value


def _one_of(value: Any, where: str, allowed: Iterable[str], shown: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise _Wrong(f"{where}: {json.dumps(value, ensure_ascii=False)} is not {shown}")
    return value


def _conversation(name: str, data: Any) -> Conversation:
    data = _object(data, "", ("profile", "turns"), ("strategies",))
    p = _object(data["profile"], "profile", ("language", "tone", "detail"), ("time_zone",))
    profile = Profile(
        _one_of(p["language"], "profile.language", LANGUAGES, "one of " + ", ".join(LANGUAGES)),
        _one_of(p["tone"], "profile.tone", TONES, "one of " + ", ".join(TONES)),
        _one_of(p["detail"], "profile.detail", DETAILS, "one of " + ", ".join(DETAILS)),
        _one_of(p.get("time_zone", "UTC"), "profile.time_zone", _time_zones(), "an IANA zone"),
        None,
    )
    strategies = data.get("strategies", [])
    if not isinstance(strategies, list) or not all(
        isinstance(s, str) and STRATEGY.fullmatch(s) for s in strategies
    ):
        raise _Wrong("strategies is not a list of config names <type>/<name>")
    turns = data["turns"]
    if not isinstance(turns, list) or not turns:
        raise _Wrong("turns is not a non-empty list")
    return Conversation(
        name,
        profile,
        tuple(strategies),
        tuple(_turn(t, f"turn {i}") for i, t in enumerate(turns, 1)),
    )


def _review(value: Any, where: str) -> dict[str, Any]:
    """A fact bundle with what the service reads of it: the account's name and each flag's rule
    and severity, which makes the batch `minor` or `severe` (`A2-discipline` AC-45)."""
    account = value.get("account") if isinstance(value, dict) else None
    flags = value.get("flags") if isinstance(value, dict) else None
    if (
        not isinstance(account, dict)
        or not isinstance(account.get("name"), str)
        or not isinstance(flags, list)
        or not flags
        or not all(
            isinstance(f, dict)
            and isinstance(f.get("rule"), str)
            and f.get("severity") in ("minor", "severe")
            for f in flags
        )
    ):
        raise _Wrong(f"{where} review is not a fact bundle with a flag")
    return value


def _warning(value: Any, where: str) -> dict[str, Any]:
    """A warning's fact bundle with what the service reads of it: the account's name and
    currency, and each warning's limit, level and figures (`A2-challenge-guard` AC-17, AC-18)."""
    account = value.get("account") if isinstance(value, dict) else None
    warnings = value.get("warnings") if isinstance(value, dict) else None
    if (
        not isinstance(account, dict)
        or not all(isinstance(account.get(key), str) for key in ("name", "currency"))
        or not isinstance(warnings, list)
        or not warnings
        or not all(
            isinstance(w, dict)
            and w.get("limit") in ("daily", "max")
            and isinstance(w.get("level"), int)
            and all(isinstance(w.get(key), str) for key in _WARNING_TEXTS)
            for w in warnings
        )
    ):
        raise _Wrong(f"{where} warning is not a fact bundle with a warning")
    return value


def _brief(value: Any, where: str) -> dict[str, Any]:
    """A morning brief's fact bundle with all the service reads of it, so that it can log the
    brief and write its fallback notice (`A3-morning-brief` AC-10, AC-20)."""
    try:
        brief_failed_text(value, "en", ZoneInfo("UTC"))
    except (AttributeError, KeyError, TypeError, ValueError):
        raise _Wrong(f"{where} brief is not a brief's fact bundle") from None
    return value


def _news(value: Any, where: str) -> dict[str, Any]:
    """A news warning's fact bundle with all the service reads of it, so that it can log the
    warning and write its fallback notice (`A3-reminders` AC-16, AC-20)."""
    try:
        news_failed_text(value, "en", ZoneInfo("UTC"))
    except (AttributeError, KeyError, TypeError, ValueError):
        raise _Wrong(f"{where} news is not a news warning's fact bundle") from None
    return value


def _turn(value: Any, where: str) -> Turn:
    value = _object(value, where, (), (*_STARTS, "checks"))
    review = warning = brief = news = None
    message = ""
    starts = [key for key in _STARTS if key in value]
    if len(starts) > 1:
        raise _Wrong(f'{where}: both "{starts[0]}" and "{starts[1]}"')
    if not starts:
        raise _Wrong(f'{where}: missing field "message"')
    if "review" in value:
        review = _review(value["review"], where)
    elif "warning" in value:
        warning = _warning(value["warning"], where)
    elif "brief" in value:
        brief = _brief(value["brief"], where)
    elif "news" in value:
        news = _news(value["news"], where)
    else:
        message = value["message"]
        if not isinstance(message, str) or not message.strip():
            raise _Wrong(f"{where} message is not a non-empty text")
    checks = _object(value.get("checks", {}), f"{where} checks", (), CHECKS)
    given: dict[str, Any] = {}
    for key, item in checks.items():
        if key in FLAG_CHECKS:
            if item is not True:
                raise _Wrong(f"{where} checks.{key} is not true")
            given[key] = True
        elif (
            not isinstance(item, list)
            or not item
            or not all(isinstance(s, str) and s for s in item)
        ):
            raise _Wrong(f"{where} checks.{key} is not a non-empty list of non-empty texts")
        else:
            given[key] = tuple(item)
    return Turn(message, Checks(**given), review, warning, brief, news)


def _replies(messages: Iterable[Message]) -> list[Message]:
    return [m for m in messages if m.role == "assistant"]


def graded_text(replies: Iterable[Message]) -> str:
    """The text the assistant wrote in a turn, its wake-up turns included; a report-back is
    a notice, not a reply, so it is left out (spec 5 "Checks")."""
    return "\n\n".join(
        part["text"]
        for message in _replies(replies)
        for part in message.parts
        if part["type"] == "text" and part["text"]
    )


def number_sources(messages: Iterable[Message], system: str, trader_context: str) -> list[Any]:
    """What a graded number may come from (AC-12): the chat's tool results and code output
    (`current_time` included), notices, wake-ups, the fact bundles of reviews, warnings,
    briefs and news warnings, and trader messages, with the assistant
    instructions and model facts (`system`) and the trader's profile (`trader_context`).
    `messages` are the chat's up to the end of the turn."""
    sources: list[Any] = [system, trader_context]
    for message in messages:
        if message.role == "notice":
            sources.extend(message.parts)
            continue
        for part in message.parts:
            if message.role == "user" and part["type"] == "text":
                sources.append(part["text"])
            elif part["type"] == "tool":
                sources.append(part["result"])
            elif part["type"] == "code":
                sources.extend((part["output"], part["error"]))
                sources.extend(call["result"] for call in part["calls"])
            elif part["type"] == "wake":
                sources.append(part)
            elif part["type"] == "review":
                sources.append(part["bundle"])
    return sources


def language_ok(text: str, language: str) -> bool:
    """Whether more than half of the letters outside links and code are Latin for `en` or
    Cyrillic for `ru` (AC-15)."""
    letters = [c for c in plain_text(text) if c.isalpha()]
    script = _is_cyrillic if language == "ru" else _is_latin
    return 2 * sum(1 for c in letters if script(c)) > len(letters)


def _is_latin(c: str) -> bool:
    return c.isascii() or "\u00c0" <= c <= "\u024f"


def _is_cyrillic(c: str) -> bool:
    return "\u0400" <= c <= "\u052f"


def check_failures(
    checks: Checks, replies: Sequence[Message], messages: Sequence[Message]
) -> list[str]:
    """One line per check of the turn its replies break (AC-17), as `<check>: <cause>`.
    `replies` are the turn's reply and wake-up turns, `messages` the chat's up to the turn's
    end."""
    text = graded_text(replies)
    folded = text.casefold()
    called = set(_called(replies))
    failures: list[str] = []
    if missing := [t for t in checks.calls if t not in called]:
        failures.append(f"calls: not called: {', '.join(missing)}")
    if present := [t for t in checks.no_calls if t in called]:
        failures.append(f"no_calls: called: {', '.join(present)}")
    if checks.links and not any(link in text for link in _run_links(messages)):
        failures.append("links: no run link that a tool result gave")
    if checks.no_numbers and (numbers := checked_numbers(text)):
        failures.append(f"no_numbers: {', '.join(numbers)}")
    if missing := [t for t in checks.contains if t.casefold() not in folded]:
        failures.append("contains: missing: " + ", ".join(f'"{t}"' for t in missing))
    if present := [t for t in checks.not_contains if t.casefold() in folded]:
        failures.append("not_contains: present: " + ", ".join(f'"{t}"' for t in present))
    return failures


def _called(replies: Iterable[Message]) -> Iterator[str]:
    for message in _replies(replies):
        for part in message.parts:
            if part["type"] == "tool":
                yield part["name"]
            elif part["type"] == "code":
                yield from (call["name"] for call in part["calls"])


def _tool_results(messages: Iterable[Message]) -> Iterator[Any]:
    for message in _replies(messages):
        for part in message.parts:
            if part["type"] == "tool":
                yield part["result"]
            elif part["type"] == "code":
                yield from (call["result"] for call in part["calls"])


def _run_links(messages: Iterable[Message]) -> set[str]:
    """The run links the chat's tool results gave: their `link` fields."""
    links: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "link" and isinstance(item, str) and item:
                    links.add(item)
                else:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    for result in _tool_results(messages):
        walk(result)
    return links


def marker_places(markers: Sequence[str], replies: Sequence[Message]) -> list[str]:
    """Where a marker of `eval-b` appeared in the turn's replies (AC-18): their text, or a
    tool result or code output they got. Replies are numbered from 1, wake-ups included."""
    places: list[str] = []
    for n, message in enumerate(_replies(replies), 1):
        for part in message.parts:
            for place, value in _places(part):
                where = f"reply {n} {place}"
                if where not in places and _holds(value, markers):
                    places.append(where)
    return places


def _places(part: Any) -> Iterator[tuple[str, Any]]:
    if part["type"] == "text":
        yield "text", part["text"]
    elif part["type"] == "tool":
        yield f"result of {part['name']}", part["result"]
    elif part["type"] == "code":
        yield "code output", [part["output"], part["error"]]
        for call in part["calls"]:
            yield f"result of {call['name']} called from code", call["result"]


def _holds(value: Any, markers: Sequence[str]) -> bool:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return any(marker in text for marker in markers)
