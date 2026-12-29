"""The tools the model may call (`A0-runtime` AC-17, spec 6.5, 9.2).

A tool takes no trader ID from the model: the loop passes the trader in the context (plan 1.2).
The `backtester` tools come from its MCP contract, a copy in `config/` (D-9).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from assistant.app.account_tools import account_state, account_trades
from assistant.app.accounts import AccountError
from assistant.app.calendar_tools import MAX_SPAN, CalendarArgsError, calendar
from assistant.app.challenge_tools import challenge, set_rules
from assistant.app.discipline_tools import RulesError, flags, rules, update_rules
from assistant.app.market_date_tools import MAX_SPAN as MARKET_DATES_SPAN
from assistant.app.market_date_tools import MarketDateArgsError, market_dates
from assistant.app.ports import Backtester, BacktesterError, Store, ToolAnswer
from assistant.app.profiles import UPDATABLE, ProfileError, read_profile, update_profile
from assistant.domain.calendar import IMPACT_LEVELS
from assistant.domain.cards import with_lang_links
from assistant.domain.challenge import RulesRefused
from assistant.domain.discipline import RULES
from assistant.domain.traders import (
    DETAILS,
    LANGUAGES,
    MARKET_DATES,
    MAX_CURRENCIES,
    MAX_LEAD,
    MIN_LEAD,
    NEWS_OFF,
    TONES,
    ModelChoice,
    Profile,
)

log = logging.getLogger("assistant.tools")

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
CALL_TIMEOUT = 30  # seconds for a `backtester` tool call, beyond its wait (AC-5)
WAIT_BUDGET = 600  # seconds of `get_job` waiting in one reply (AC-6)
# Of one `get_job` wait in a round that answers a call from code: the sandbox gives up on a call
# after about 4 minutes (`A1-autonomous-analysis` spec 6.5)
CODE_WAIT = 180
CODE_TOOL: dict[str, Any] = {"type": "code_execution_20260521", "name": "code_execution"}
CODE_CALLERS = ["direct", "code_execution_20260521"]  # of a tool that code may call
# What code may call (`A1-autonomous-analysis` AC-1): `current_time` and the `backtester` tools
# of `A1-backtests-in-chat` AC-1
CODE_CALLABLE = frozenset(
    {
        "current_time",
        "list_strategy_types",
        "get_strategy_schema",
        "list_strategies",
        "get_strategy_config",
        "list_datasets",
        "get_dataset_versions",
        "run_backtest",
        "get_job",
        "list_jobs",
        "find_runs",
        "get_run_summary",
        "get_trades",
        "get_run_breakdown",
        "compare_runs",
        "list_live_runs",
        "cancel_job",
    }
)
JSON_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "null": (type(None),),
}


class Waits:
    """A reply's budget of `get_job` waiting (AC-6), shared by the calls of all its rounds.

    A call's wait is taken off when it is granted, so calls of one round that run together never
    get more than is left; what the call did not use is given back when it ends.
    """

    def __init__(self, clock: Callable[[], datetime], seconds: float = WAIT_BUDGET) -> None:
        self.clock = clock
        self.left = float(seconds)

    def grant(self, asked: int) -> int:
        granted = max(0, min(asked, int(self.left)))
        self.left -= granted
        return granted

    def done(self, granted: int, started: datetime) -> None:
        took = (self.clock() - started).total_seconds()
        self.left += max(0.0, granted - took)


@dataclass(frozen=True)
class ToolContext:
    trader_id: str
    now: datetime
    waits: Waits
    store: Store  # the trader's profile (`A1-settings` AC-13, AC-15, AC-17, AC-18)
    wait_cap: int | None = None  # of one `get_job` wait, beyond what is left of `waits`
    # What a mark keeps of its reply (`A1-autonomous-analysis` AC-8, AC-12), and the jobs the
    # chat's tool calls returned (AC-9)
    chat_id: str = ""
    reply_id: str = ""
    choice: ModelChoice | None = None
    returned_jobs: Callable[[], set[str]] = set


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]  # the JSON Schema subset `schema_error` checks
    run: Callable[[dict[str, Any], ToolContext], Awaitable[Any]]  # a JSON value


class ToolError(Exception):
    """A tool that answered with an error; `message` is its text, which the model gets."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _moment(t: datetime) -> dict[str, str]:
    return {
        "date": t.date().isoformat(),
        "time": t.strftime("%H:%M:%S"),
        "weekday": WEEKDAYS[t.weekday()],
    }


async def current_time(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """AC-17, and the same moment in the trader's zone (`A1-settings` AC-13)."""
    t = context.now.astimezone(UTC)
    zone = read_profile(context.store, context.trader_id).time_zone
    local = t.astimezone(ZoneInfo(zone))
    return {
        **_moment(t),
        "timezone": "UTC",
        "trader": {**_moment(local), "timezone": zone, "utc_offset": local.isoformat()[-6:]},
    }


def _fields(profile: Profile) -> dict[str, Any]:
    """What the model sees of a profile: never the instructions (`A1-settings` AC-17)."""
    fields = {name: getattr(profile, name) for name in UPDATABLE}
    return {**fields, "news_currencies": list(profile.news_currencies)}


async def get_profile(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    return _fields(read_profile(context.store, context.trader_id))


async def change_profile(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """`A1-settings` AC-18."""
    if not args:
        raise ToolError(f"give at least one of {', '.join(UPDATABLE)}")
    try:
        profile = update_profile(context.store, context.trader_id, args, context.now)
    except ProfileError as e:
        raise ToolError(f"invalid {e.field}: nothing was changed") from e
    return _fields(profile)


async def get_account_state(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """`A2-accounts` AC-15, AC-16, AC-21."""
    try:
        return account_state(context.store, context.trader_id, args.get("account_id"))
    except AccountError as e:
        raise ToolError(e.message) from e


async def get_account_trades(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """`A2-accounts` AC-17 to AC-21."""
    try:
        return account_trades(
            context.store,
            context.trader_id,
            args.get("account_id"),
            args.get("from"),
            args.get("to"),
            context.now.astimezone(UTC).date(),
        )
    except AccountError as e:
        raise ToolError(e.message) from e


async def get_flags(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """`A2-discipline` AC-37."""
    try:
        return flags(
            context.store,
            context.trader_id,
            args.get("account_id"),
            args.get("from"),
            args.get("to"),
            context.now.astimezone(UTC).date(),
        )
    except AccountError as e:
        raise ToolError(e.message) from e


async def get_discipline_rules(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """`A2-discipline` AC-19."""
    return rules(context.store, context.trader_id)


async def update_discipline_rules(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """`A2-discipline` AC-20."""
    try:
        return update_rules(context.store, context.trader_id, args["rules"])
    except RulesError as e:
        raise ToolError(e.message) from e


async def get_challenge(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """`A2-challenge-guard` AC-25 to AC-27."""
    try:
        return challenge(context.store, context.trader_id, args.get("account_id"))
    except AccountError as e:
        raise ToolError(e.message) from e


async def set_challenge_rules(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """`A2-challenge-guard` AC-2 to AC-4."""
    fields = {k: v for k, v in args.items() if k not in ("account_id", "clear")}
    try:
        return set_rules(
            context.store,
            context.trader_id,
            args["account_id"],
            fields,
            args.get("clear", False),
            context.now,
        )
    except AccountError as e:
        raise ToolError(e.message) from e
    except RulesRefused as e:
        raise ToolError(f"{'; '.join(e.problems)}: nothing was changed") from e


async def get_calendar(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """`A3-morning-brief` AC-25, AC-26."""
    try:
        return calendar(context.store, args, context.now)
    except CalendarArgsError as e:
        raise ToolError(e.message) from e


async def get_market_dates(args: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """`A3-reminders` AC-9, AC-10."""
    zone = ZoneInfo(read_profile(context.store, context.trader_id).time_zone)
    try:
        return market_dates(context.store, args, context.now, zone)
    except MarketDateArgsError as e:
        raise ToolError(e.message) from e


NO_ARGUMENTS: dict[str, Any] = {"type": "object", "properties": {}, "additionalProperties": False}

CURRENT_TIME = Tool(
    name="current_time",
    description="The current date, time and weekday, in UTC and in the trader's time zone.",
    input_schema=NO_ARGUMENTS,
    run=current_time,
)

GET_PROFILE = Tool(
    name="get_profile",
    description=(
        "The trader's profile: language, tone, detail level, time zone, the time of their "
        "morning brief, and their settings for market dates and news warnings: market_dates "
        "(on or off, default on: market dates in the morning brief), news_lead (minutes from "
        f"{MIN_LEAD} to {MAX_LEAD} before high-impact news that a warning is sent, or off, "
        f"default 30) and news_currencies (1 to {MAX_CURRENCIES} 3-letter codes the warnings "
        "cover, default USD, EUR, GBP)."
    ),
    input_schema=NO_ARGUMENTS,
    run=get_profile,
)

UPDATE_PROFILE = Tool(
    name="update_profile",
    description=(
        "Changes the trader's profile when they ask you to. Give only the fields to change, at "
        "least one. Their own instructions can be changed only by them, on the Settings page."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "language": {"type": "string", "enum": list(LANGUAGES)},
            "tone": {"type": "string", "enum": list(TONES)},
            "detail": {"type": "string", "enum": list(DETAILS)},
            "time_zone": {
                "type": "string",
                "description": "An IANA name, such as Europe/Kyiv.",
            },
            "brief_time": {
                "type": "string",
                "description": (
                    "When the morning brief is sent: HH:MM, from 00:00 to 23:59, in the "
                    "profile's time zone, or off."
                ),
            },
            "market_dates": {
                "type": "string",
                "enum": list(MARKET_DATES),
                "description": "Market dates in the morning brief: on (the default) or off.",
            },
            "news_lead": {
                "anyOf": [
                    {"type": "integer", "minimum": MIN_LEAD, "maximum": MAX_LEAD},
                    {"type": "string", "enum": [NEWS_OFF]},
                ],
                "description": (
                    f"How many minutes before high-impact news to warn: a whole number from "
                    f"{MIN_LEAD} to {MAX_LEAD}, default 30, or off for no news warnings."
                ),
            },
            "news_currencies": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    f"The currencies whose news to warn of: 1 to {MAX_CURRENCIES} different "
                    "3-letter upper-case codes, default USD, EUR, GBP. Gives the whole new list."
                ),
            },
        },
        "additionalProperties": False,
    },
    run=change_profile,
)

ACCOUNT_ID: dict[str, Any] = {"type": "string", "description": "The account's ID."}

GET_ACCOUNT_STATE = Tool(
    name="get_account_state",
    description=(
        "The trader's connected trading accounts as Myfxbook last read them: balance, equity, "
        "open positions, and when Myfxbook last updated each. Without account_id, every account."
    ),
    input_schema={
        "type": "object",
        "properties": {"account_id": ACCOUNT_ID},
        "additionalProperties": False,
    },
    run=get_account_state,
)

GET_ACCOUNT_TRADES = Tool(
    name="get_account_trades",
    description=(
        "Closed trades, deposits and withdrawals of one of the trader's connected accounts, "
        "oldest first, by close day. A closed trade's profit already includes its swap and "
        "commission. Without a range, the 30 days ending today. account_id is needed when the "
        "trader has more than one account."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "account_id": ACCOUNT_ID,
            "from": {"type": "string", "description": "First day, YYYY-MM-DD."},
            "to": {"type": "string", "description": "Last day, YYYY-MM-DD."},
        },
        "additionalProperties": False,
    },
    run=get_account_trades,
)

GET_FLAGS = Tool(
    name="get_flags",
    description=(
        "The discipline rules one of the trader's connected accounts broke, oldest first, by "
        "the UTC day each was flagged. Without a range, the 30 days ending today. account_id is "
        "needed when the trader has more than one account."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "account_id": ACCOUNT_ID,
            "from": {"type": "string", "description": "First day, YYYY-MM-DD."},
            "to": {"type": "string", "description": "Last day, YYYY-MM-DD."},
        },
        "additionalProperties": False,
    },
    run=get_flags,
)

GET_DISCIPLINE_RULES = Tool(
    name="get_discipline_rules",
    description=(
        "The trader's discipline rules: what each checks, its severity, whether it is on, its "
        "threshold, default and allowed range."
    ),
    input_schema=NO_ARGUMENTS,
    run=get_discipline_rules,
)

UPDATE_DISCIPLINE_RULES = Tool(
    name="update_discipline_rules",
    description=(
        "Changes the trader's discipline rules when they ask you to, for trades checked from "
        "now on. A number sets the threshold and turns the rule on; default restores on with "
        f"the default threshold. The rules: {', '.join(RULES)}. Nothing is changed when one "
        "item is wrong."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "rules": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "rule": {"type": "string"},
                        "value": {
                            "anyOf": [
                                {"type": "number"},
                                {"type": "string", "enum": ["off", "on", "default"]},
                            ]
                        },
                    },
                    "required": ["rule", "value"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["rules"],
        "additionalProperties": False,
    },
    run=update_discipline_rules,
)

GET_CHALLENGE = Tool(
    name="get_challenge",
    description=(
        "The challenge rules of the trader's connected accounts and, on the account as Myfxbook "
        "last updated it, each drawdown limit's floor, equity, share used, money left and "
        "warning level, and the profit against the target. Without account_id, every account."
    ),
    input_schema={
        "type": "object",
        "properties": {"account_id": ACCOUNT_ID},
        "additionalProperties": False,
    },
    run=get_challenge,
)

# The rule fields take no `type`, so a wrong value is refused with every other problem of the
# call, each field named (`A2-challenge-guard` AC-3)
SET_CHALLENGE_RULES = Tool(
    name="set_challenge_rules",
    description=(
        "Stores the prop firm challenge rules the trader states for one account. Give only the "
        "fields to set or change, the others are kept. Only values the trader stated: never fill "
        "one from what you know of a firm. The fields: "
        "prop_firm (text, at most 60 characters; optional, no default). "
        "starting_balance (number, account currency, above 0 to 10000000; required). "
        "daily_drawdown_pct (number, %, 0.5 to 50; optional, no default). "
        "daily_base (initial: the daily % is of the starting balance, or day_start: of the "
        "day's starting balance; optional, default initial). "
        "reset_zone (IANA zone name whose midnight starts the trading day; optional, default "
        "the account's broker zone). "
        "max_drawdown_pct (number, %, 0.5 to 50; optional, no default). "
        "profit_target_pct (number, %, 0.5 to 100; optional, no default). "
        "news_restriction (none, or an object with minutes_before and minutes_after around "
        "high-impact news, whole minutes 0 to 240 each; optional, default none). "
        "warning_levels (array of 1 to 5 distinct whole percentages of a limit used, 10 to 99; "
        "optional, default 50, 75, 90). "
        "At least one of daily_drawdown_pct and max_drawdown_pct is required. "
        "clear (true or false) deletes all the account's rules; give it without fields."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "account_id": ACCOUNT_ID,
            "clear": {"type": "boolean"},
            "prop_firm": {"description": "Text."},
            "starting_balance": {"description": "A number."},
            "daily_drawdown_pct": {"description": "A number, %."},
            "daily_base": {"description": "initial or day_start."},
            "reset_zone": {"description": "An IANA zone name, such as Europe/Prague."},
            "max_drawdown_pct": {"description": "A number, %."},
            "profit_target_pct": {"description": "A number, %."},
            "news_restriction": {
                "description": 'none, or {"minutes_before": 2, "minutes_after": 2}.'
            },
            "warning_levels": {"description": "An array of whole numbers."},
        },
        "required": ["account_id"],
    },
    run=set_challenge_rules,
)

GET_CALENDAR = Tool(
    name="get_calendar",
    description=(
        "Events of the stored economic calendar (Forex Factory), oldest first, with the time of "
        "the last successful fetch and the range it covered; outside that range events may be "
        "missing or out of date. from and to are UTC times YYYY-MM-DDTHH:MM:SSZ; from is included, "
        "to is not. Without from, now; without to, 24 hours after from; the span is at most "
        f"{MAX_SPAN.days} days. impacts keeps only those levels ({', '.join(IMPACT_LEVELS)}) "
        "and currencies only those 3-letter codes; without them, all. An event without a time "
        "(all day or tentative) has only its date, and is listed when the range touches that "
        "UTC date."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "from": {"type": "string", "description": "UTC, YYYY-MM-DDTHH:MM:SSZ."},
            "to": {"type": "string", "description": "UTC, YYYY-MM-DDTHH:MM:SSZ."},
            "impacts": {"type": "array", "items": {"type": "string"}},
            "currencies": {"type": "array", "items": {"type": "string"}},
        },
        "additionalProperties": False,
    },
    run=get_calendar,
)

GET_MARKET_DATES = Tool(
    name="get_market_dates",
    description=(
        "Market dates, oldest first: quarter, half-year and year ends, the expirations of "
        "EUR, GBP and gold options and futures, and market holidays. from and to are dates "
        "YYYY-MM-DD, both included. Without from, today in the trader's time zone; without "
        f"to, 30 days after from; the span is at most {MARKET_DATES_SPAN.days} days. Holidays "
        "come only from the stored calendar, so there may be more after covered_until, the end "
        "of its range; period ends and expirations are complete for any range."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "from": {"type": "string", "description": "First day, YYYY-MM-DD."},
            "to": {"type": "string", "description": "Last day, YYYY-MM-DD."},
        },
        "additionalProperties": False,
    },
    run=get_market_dates,
)

TOOLS: tuple[Tool, ...] = (
    CURRENT_TIME,
    GET_PROFILE,
    UPDATE_PROFILE,
    GET_ACCOUNT_STATE,
    GET_ACCOUNT_TRADES,
    GET_FLAGS,
    GET_DISCIPLINE_RULES,
    UPDATE_DISCIPLINE_RULES,
    GET_CHALLENGE,
    SET_CHALLENGE_RULES,
    GET_CALENDAR,
    GET_MARKET_DATES,
)


def backtester_tools(definitions: Sequence[dict[str, Any]], port: Backtester) -> tuple[Tool, ...]:
    """One tool per entry of `mcp-v1.json`'s `tools`, with its name, description and input
    schema (AC-1), calling `backtester` as the context's trader (AC-3)."""
    return tuple(_backtester_tool(d, port) for d in definitions)


def _backtester_tool(definition: dict[str, Any], port: Backtester) -> Tool:
    name = definition["name"]

    async def run(args: dict[str, Any], context: ToolContext) -> Any:
        result = await call(args, context)
        # The links as the trader opens them, in the language of this moment
        # (`A1-settings` AC-15, spec 6.10)
        lang = read_profile(context.store, context.trader_id).language
        return with_lang_links(result, lang)

    async def call(args: dict[str, Any], context: ToolContext) -> Any:
        if name == "cancel_job":
            await _own_job(port, args["job_id"], context.trader_id)  # AC-36
        if name != "get_job":
            return _answer(await port.call_tool(name, args, context.trader_id, CALL_TIMEOUT))
        asked = args.get("wait_seconds", 0)
        cap = context.wait_cap
        granted = context.waits.grant(asked if cap is None else min(asked, cap))
        if granted != asked:
            args = {**args, "wait_seconds": granted}
        started = context.waits.clock()
        try:
            answer = await port.call_tool(name, args, context.trader_id, CALL_TIMEOUT + granted)
        finally:
            context.waits.done(granted, started)
        return _answer(answer)

    return Tool(name, definition["description"], definition["inputSchema"], run)


async def _own_job(port: Backtester, job_id: str, trader_id: str) -> None:
    """Refuses, calling nothing more, a job another trader started (AC-36)."""
    try:
        job = await port.job(job_id)
    except BacktesterError as e:
        if e.status == 404:
            raise ToolError(f"there is no job {job_id}") from e
        raise
    if job.get("requester") != trader_id:
        raise ToolError(f"job {job_id} is not yours: you can cancel only jobs you started")


def _answer(answer: ToolAnswer) -> Any:
    if answer.error:
        raise ToolError(str(answer.result))
    return answer.result


def code_callable(name: str) -> bool:
    return name in CODE_CALLABLE


def definitions(tools: Sequence[Tool], code_execution: bool = False) -> list[dict[str, Any]]:
    """The tools as a model request offers them; with `code_execution`, the code execution tool
    too, and on each tool code may call, who may call it."""
    offered = []
    for t in tools:
        entry = {"name": t.name, "description": t.description, "input_schema": t.input_schema}
        if code_execution and code_callable(t.name):
            entry["allowed_callers"] = list(CODE_CALLERS)
        offered.append(entry)
    return [*offered, dict(CODE_TOOL)] if code_execution else offered


def schema_error(value: Any, schema: dict[str, Any], at: str = "arguments") -> str | None:
    """Why `value` does not fit `schema`, or None. Checks `type`, `enum`, `anyOf`, `minimum`,
    `maximum`, `properties`, `required`, `additionalProperties: false` and `items`: what the
    contract's input schemas use (spec 9.4)."""
    options = schema.get("anyOf")
    if options is not None and all(schema_error(value, o, at) for o in options):
        return f"{at} must fit one of its {len(options)} schemas"
    kind = schema.get("type")
    if kind is not None:
        fits = isinstance(value, JSON_TYPES[kind]) and not (
            isinstance(value, bool) and kind in ("integer", "number")
        )
        if not fits:
            return f"{at} must be of type {kind}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{at} must be one of {schema['enum']}"
    if isinstance(value, int | float) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            return f"{at} must be >= {schema['minimum']}"
        if "maximum" in schema and value > schema["maximum"]:
            return f"{at} must be <= {schema['maximum']}"
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in value:
                return f"{at} lack {name}"
        for name, item in value.items():
            if name in properties:
                error = schema_error(item, properties[name], f"{at}.{name}")
                if error:
                    return error
            elif schema.get("additionalProperties") is False:
                return f"{at} has no field {name}"
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            error = schema_error(item, schema["items"], f"{at}[{i}]")
            if error:
                return error
    return None


async def run_tool(
    tools: Sequence[Tool], name: str, args: Any, context: ToolContext
) -> tuple[Literal["done", "failed"], Any]:
    """The tool's result, or the error the model gets for an unknown tool, arguments that do not
    fit its schema (spec 6.5), a tool error (AC-4), `backtester` unavailable (AC-5) or a tool
    that failed."""
    tool = next((t for t in tools if t.name == name), None)
    if tool is None:
        return "failed", {"error": f"there is no tool {name}"}
    error = schema_error(args, tool.input_schema)
    if error:
        return "failed", {"error": f"invalid arguments: {error}"}
    try:
        return "done", await tool.run(args, context)
    except ToolError as e:
        return "failed", {"error": e.message}
    except BacktesterError as e:
        log.warning("backtester unavailable tool=%s trader=%s: %s", name, context.trader_id, e)
        return "failed", {"error": f"backtester is unavailable ({e.reason}); try again later"}
    except Exception:
        log.exception("tool %s failed trader=%s", name, context.trader_id)
        return "failed", {"error": "the tool failed"}
