"""Challenge rules per account and the guard that judges account states against them
(`A2-challenge-guard` AC-1, AC-6–AC-14). Pure: the states, history and times are passed in."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, tzinfo
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, available_timezones

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from assistant.domain.accounts import AccountState, ClosedTrade, LinkedAccount, Transfer
from assistant.domain.discipline import DayClock, balance_at
from assistant.domain.reviews import NOT_PROVIDED, given, local_time

Limit = Literal["daily", "max"]
Basis = Literal["equity", "balance"]
DailyBase = Literal["initial", "day_start"]

NO_ZONE = "the account's broker zone is not set"  # AC-11
NO_VALUE = "the account state gives neither equity nor balance"  # AC-12
NO_DAY_START = "the day's starting balance is not known"
NO_STATE = "no account state is stored yet"
NOT_SET = "not set"

Drawdown = Annotated[Decimal, Field(ge=Decimal("0.5"), le=50)]
Level = Annotated[int, Field(ge=10, le=99)]
Minutes = Annotated[int, Field(ge=0, le=240)]


class NewsRestriction(BaseModel):
    """Minutes before and after high-impact news in which the firm forbids trading."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    minutes_before: Minutes
    minutes_after: Minutes


class ChallengeRules(BaseModel):
    """The rules of one account (AC-1), as the trader stated them: a field never stated is unset
    and has its default. `reset_zone` `None` is the account's broker zone."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    prop_firm: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    starting_balance: Annotated[Decimal, Field(gt=0, le=10_000_000)]
    daily_drawdown_pct: Drawdown | None = None
    daily_base: DailyBase = "initial"
    reset_zone: str | None = None
    max_drawdown_pct: Drawdown | None = None
    profit_target_pct: Annotated[Decimal, Field(ge=Decimal("0.5"), le=100)] | None = None
    news_restriction: NewsRestriction | None = None
    warning_levels: Annotated[tuple[Level, ...], Field(min_length=1, max_length=5)] = (50, 75, 90)

    @field_validator("reset_zone")
    @classmethod
    def _zone(cls, name: str | None) -> str | None:
        if name is not None and (name == "localtime" or name not in available_timezones()):
            raise ValueError("not an IANA zone name")
        return name

    @field_validator("warning_levels")
    @classmethod
    def _levels(cls, levels: tuple[int, ...]) -> tuple[int, ...]:
        if len(set(levels)) != len(levels):
            raise ValueError("levels must be distinct")
        return tuple(sorted(levels))

    @model_validator(mode="after")
    def _a_drawdown(self) -> ChallengeRules:
        if self.daily_drawdown_pct is None and self.max_drawdown_pct is None:
            raise ValueError("a daily or a max drawdown is required")
        return self

    def defaults_in_use(self) -> list[str]:
        """The fields with a default that the trader never stated (AC-2)."""
        return [name for name in DEFAULTED if name not in self.model_fields_set]


DEFAULTED = ("daily_base", "reset_zone", "news_restriction", "warning_levels")

# What each field needs, said when a change is refused (AC-3)
NEEDS = {
    "prop_firm": "text of 1 to 60 characters",
    "starting_balance": "a number above 0 and at most 10000000, in the account currency",
    "daily_drawdown_pct": "a number from 0.5 to 50 (%)",
    "daily_base": "initial or day_start",
    "reset_zone": "an IANA zone name, such as Europe/Prague",
    "max_drawdown_pct": "a number from 0.5 to 50 (%)",
    "profit_target_pct": "a number from 0.5 to 100 (%)",
    "news_restriction": "none, or minutes_before and minutes_after, each a whole number from "
    "0 to 240",
    "warning_levels": "1 to 5 distinct whole percentages, each from 10 to 99",
}
_NUMBERS = (
    "starting_balance",
    "daily_drawdown_pct",
    "max_drawdown_pct",
    "profit_target_pct",
    "warning_levels",
    "news_restriction",
)


class RulesRefused(Exception):
    """A change of the challenge rules that is refused whole (AC-3)."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def _has_bool(value: object) -> bool:
    """True and false are not numbers, though pydantic would read them as 1 and 0."""
    if isinstance(value, Mapping):
        return any(map(_has_bool, value.values()))
    if isinstance(value, list | tuple):
        return any(map(_has_bool, value))
    return isinstance(value, bool)


def merge(stored: ChallengeRules | None, given: Mapping[str, Any]) -> ChallengeRules:
    """The fields given over those stored (AC-2); raises `RulesRefused` naming every field that
    is unknown, out of range or missing (AC-3). `news_restriction` may be given as `none`."""
    merged = {} if stored is None else stored.model_dump(exclude_unset=True)
    problems: list[str] = []
    bad: set[str] = set()
    for name, value in given.items():
        if name not in NEEDS:
            problems.append(f"{name} is not a field of the challenge rules")
        elif value is None or (name in _NUMBERS and _has_bool(value)):
            bad.add(name)
        else:
            merged[name] = None if name == "news_restriction" and value == "none" else value
    try:
        rules = ChallengeRules.model_validate({k: v for k, v in merged.items() if k not in bad})
    except ValidationError as e:
        rules = None
        bad |= {str(error["loc"][0]) for error in e.errors() if error["loc"]}
    problems += [f"{name} needs {NEEDS[name]}" for name in NEEDS if name in bad]
    drawdowns = ("daily_drawdown_pct", "max_drawdown_pct")
    if all(merged.get(name) is None for name in drawdowns) and not bad.intersection(drawdowns):
        problems.append(
            "daily_drawdown_pct or max_drawdown_pct is needed: at least one, each a number "
            "from 0.5 to 50 (%)"
        )
    if problems or rules is None:
        raise RulesRefused(problems)
    return rules


def reset_zone_of(rules: ChallengeRules, broker_zone: ZoneInfo | None) -> ZoneInfo | None:
    return ZoneInfo(rules.reset_zone) if rules.reset_zone else broker_zone


def last_reset(updated: datetime, zone: ZoneInfo) -> datetime:
    """The latest midnight in `zone` at or before an aware `updated` (AC-6), in UTC."""
    day = updated.astimezone(zone).date()
    return datetime.combine(day, time(), zone).astimezone(UTC)


def day_start_balance(
    rules: ChallengeRules,
    balance: Decimal | None,
    history: Sequence[ClosedTrade | Transfer],
    updated: datetime,
    broker_zone: ZoneInfo | None,
) -> Decimal | None:
    """The balance at the last reset before `updated` (AC-6): `balance` is the latest stored
    state's and `history` everything stored for the account, its times as stored. A trade or
    transfer stamped exactly at the reset belongs to the new day. `None` without a broker zone,
    which places broker times against the reset, or when a needed value is not provided."""
    zone = reset_zone_of(rules, broker_zone)
    if broker_zone is None or zone is None:
        return None
    local = DayClock(profile=zone, broker=broker_zone).local
    return balance_at(
        balance,
        [e for e in history if isinstance(e, ClosedTrade)],
        [e for e in history if isinstance(e, Transfer)],
        local(last_reset(updated, zone)),
        local,
        at_too=True,
    )


@dataclass(frozen=True)
class LimitStatus:
    """One limit on one state (AC-7–AC-10); `share` in % is unrounded, `used` is the equity or
    balance it was measured on, `day_start` is the daily limit's only."""

    limit: Limit
    floor: Decimal
    basis: Basis
    used: Decimal
    share: Decimal
    level: int | None
    money_left: Decimal
    day_start: Decimal | None


@dataclass(frozen=True)
class NotChecked:
    limit: Limit
    reason: str


def _status(
    limit: Limit,
    base: Decimal,
    percent_of: Decimal,
    percent: Decimal,
    value: Decimal,
    basis: Basis,
    levels: tuple[int, ...],
    day_start: Decimal | None,
) -> LimitStatus:
    amount = percent_of * percent / 100
    floor = base - amount
    share = Decimal(0) if value >= base else (base - value) * 100 / amount
    level = max((at for at in (*levels, 100) if at <= share), default=None)
    return LimitStatus(limit, floor, basis, value, share, level, value - floor, day_start)


def limits(
    rules: ChallengeRules,
    state: AccountState,
    day_start: Decimal | None,
    broker_zone: ZoneInfo | None,
) -> list[LimitStatus | NotChecked]:
    """Each limit the rules set, the daily one first, judged on the state's equity, or on its
    balance where it gives no equity (AC-7–AC-12)."""
    basis: Basis = "balance" if state.equity is None else "equity"
    value = state.balance if state.equity is None else state.equity
    start = rules.starting_balance
    found: list[LimitStatus | NotChecked] = []
    if (percent := rules.daily_drawdown_pct) is not None:
        of = start if rules.daily_base == "initial" else day_start
        if broker_zone is None:
            found.append(NotChecked("daily", NO_ZONE))
        elif value is None:
            found.append(NotChecked("daily", NO_VALUE))
        elif day_start is None or of is None:
            found.append(NotChecked("daily", NO_DAY_START))
        elif of <= 0:
            found.append(NotChecked("daily", "the day's starting balance is not above 0"))
        else:
            levels = rules.warning_levels
            found.append(_status("daily", day_start, of, percent, value, basis, levels, day_start))
    if (percent := rules.max_drawdown_pct) is not None:
        if value is None:
            found.append(NotChecked("max", NO_VALUE))
        else:
            levels = rules.warning_levels
            found.append(_status("max", start, start, percent, value, basis, levels, None))
    return found


def since_reset(
    previous: Sequence[LimitStatus | NotChecked],
    previous_updated: datetime,
    updated: datetime,
    zone: ZoneInfo | None,
) -> list[LimitStatus | NotChecked]:
    """The previous state's limits as `new_warnings` compares them: without the daily one when
    that state is from before the last reset of the checked one, so its level counts as none
    (AC-13). `zone` is `reset_zone_of` the rules."""
    if zone is None or previous_updated >= last_reset(updated, zone):
        return list(previous)
    return [status for status in previous if status.limit != "daily"]


def new_warnings(
    current: Sequence[LimitStatus | NotChecked], previous: Sequence[LimitStatus | NotChecked]
) -> list[LimitStatus]:
    """The limits whose level is higher than on the previous state (AC-13, spec D-3), both judged
    with the rules in force; a limit `previous` lacks was at no level (AC-14)."""
    before = {s.limit: s.level or 0 for s in previous if isinstance(s, LimitStatus)}
    return [
        s
        for s in current
        if isinstance(s, LimitStatus) and s.level is not None and s.level > before.get(s.limit, 0)
    ]


def shown(value: Decimal) -> str:
    """Money and shares with 2 decimals (plan constraint 1.8)."""
    return f"{value.quantize(Decimal('0.01'), ROUND_HALF_UP):f}"


def shown_limit(
    rules: ChallengeRules, result: LimitStatus | NotChecked, broker_zone: ZoneInfo | None
) -> dict[str, Any]:
    """One limit as the tools give it (AC-25, AC-27): money in the account currency, shares in
    %, with the daily limit's base, reset zone and day's starting balance."""
    daily = result.limit == "daily"
    percent = rules.daily_drawdown_pct if daily else rules.max_drawdown_pct
    entry: dict[str, Any] = {"limit": result.limit, "drawdown_pct": f"{percent:f}"}
    if daily:
        zone = reset_zone_of(rules, broker_zone)
        entry["daily_base"] = rules.daily_base
        entry["reset_zone"] = "the account's broker zone, not set" if zone is None else zone.key
    if isinstance(result, NotChecked):
        return entry | {"not_checked": result.reason}
    entry |= {
        "floor": shown(result.floor),
        "measured_on": result.basis,
        result.basis: shown(result.used),
        "share_used_pct": shown(result.share),
        "level": "none" if result.level is None else result.level,
        "money_left": shown(result.money_left),
    }
    if result.day_start is not None:
        entry["day_start_balance"] = shown(result.day_start)
    return entry


# What the fact bundle of a state's warnings gives of each limit (AC-17)
_BUNDLE_LIMIT = (
    "limit",
    "drawdown_pct",
    "daily_base",
    "reset_zone",
    "not_checked",
    "measured_on",  # AC-10: a figure built on the balance is marked
    "floor",
    "share_used_pct",
    "level",
    "money_left",
)


def _utc(at: datetime) -> str:
    return f"{at.astimezone(UTC).replace(tzinfo=None).isoformat(timespec='seconds')}Z"


def _shown_warning(warning: LimitStatus, updated: datetime, raised_at: datetime) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "limit": warning.limit,
        "level": warning.level,
        "share_used_pct": shown(warning.share),
        "measured_on": warning.basis,
        warning.basis: shown(warning.used),
        "floor": shown(warning.floor),
        "money_left": shown(warning.money_left),
    }
    if warning.day_start is not None:
        entry["day_start_balance"] = shown(warning.day_start)
    return entry | {"updated": _utc(updated), "raised_at": _utc(raised_at)}


def warning_bundle(
    account: LinkedAccount,
    rules: ChallengeRules,
    updated: datetime,
    results: Sequence[LimitStatus | NotChecked],
    warnings: Sequence[LimitStatus],
    broker_zone: ZoneInfo | None,
    raised_at: datetime,
) -> dict[str, Any]:
    """The fact bundle of a state's warnings and nothing else (AC-17): JSON values only, money
    and shares as text with 2 decimals, times in UTC. `updated` is the state's, `results` its
    `limits` and `warnings` those of them raised, at `raised_at`."""
    return {
        "account": {
            "name": account.name or NOT_PROVIDED,
            "currency": account.currency or NOT_PROVIDED,
            "updated": _utc(updated),
        },
        "prop_firm": rules.prop_firm or NOT_SET,
        "warnings": [_shown_warning(w, updated, raised_at) for w in warnings],
        "limits": [
            {k: v for k, v in shown_limit(rules, r, broker_zone).items() if k in _BUNDLE_LIMIT}
            for r in results
        ],
        "warning_levels": list(rules.warning_levels),
    }


# The notice for a warning the model did not write (AC-18), in the profile language (spec 8.6)

_NOTICE = {
    "en": {
        "failed": "The warning for account {name} could not be written. Drawdown warnings:",
        "daily": "Daily limit",
        "max": "Max limit",
        "line": "- {limit}: level {level} %, {share} % used, floor {floor}, money left "
        "{money_left}, Myfxbook's update time: {updated}",
        "balance": ", measured on the balance",
    },
    "ru": {
        "failed": "Не удалось написать предупреждение по счёту {name}. Предупреждения о просадке:",
        "daily": "Дневной лимит",
        "max": "Общий лимит",
        "line": "- {limit}: уровень {level} %, использовано {share} %, порог {floor}, остаток "
        "{money_left}, время обновления Myfxbook: {updated}",
        "balance": ", по балансу",
    },
}


def warning_failed_text(bundle: Mapping[str, Any], language: str, zone: tzinfo) -> str:
    """Each warning of the state with its limit, level, share used, floor, money left and
    Myfxbook's update time, from its `warning_bundle`."""
    texts = _NOTICE[language]
    account = bundle["account"]
    currency = account["currency"]
    unit = "" if currency == NOT_PROVIDED else f" {given(currency, language)}"
    lines = [texts["failed"].format(name=given(account["name"], language))]
    for warning in bundle["warnings"]:
        line = texts["line"].format(
            limit=texts[warning["limit"]],
            level=warning["level"],
            share=warning["share_used_pct"],
            floor=warning["floor"] + unit,
            money_left=warning["money_left"] + unit,
            updated=local_time(warning["updated"], zone, language),
        )
        if warning["measured_on"] == "balance":
            line += texts["balance"]
        lines.append(line)
    return "\n".join(lines)
