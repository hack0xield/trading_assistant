"""Traders, their login sessions (`A0-runtime` AC-1–AC-8, AC-36), profiles and model choices
(`A1-settings` AC-1, AC-2)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

TRADER_ID = re.compile(r"^[a-z0-9_-]{1,64}$")  # match with `fullmatch`: `$` lets a newline by
MIN_PASSWORD = 12  # characters (AC-2)
# The test trader the evals chat as (`A1-evals` AC-5): its calls have purpose `eval`
EVAL_TRADER = "eval-a"
# The evals' second trader, whose data must reach nothing of `eval-a` (`A1-evals` AC-6)
OTHER_EVAL_TRADER = "eval-b"
ISOLATION_TRADERS = ("isolation-a", "isolation-b")  # of `asst isolation check`
# They get no scheduled morning brief (`A3-morning-brief` constraint: briefs are paid turns)
TEST_TRADERS = frozenset({EVAL_TRADER, OTHER_EVAL_TRADER, *ISOLATION_TRADERS})

LANGUAGES = ("en", "ru")
TONES = ("soft", "strict")
DETAILS = ("short", "detailed")
MAX_INSTRUCTIONS = 1500  # characters (`A1-settings` AC-1)
BRIEF_OFF = "off"
# `HH:MM` from 00:00 to 23:59 (`A3-morning-brief` AC-2), with `fullmatch`
BRIEF_TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
MARKET_DATES = ("on", "off")  # `A3-reminders` AC-1, and the news values below
NEWS_OFF = "off"
MIN_LEAD, MAX_LEAD = 5, 240  # whole minutes before the news
MAX_CURRENCIES = 10
CURRENCY = re.compile(r"[A-Z]{3}")  # with `fullmatch`


@dataclass(frozen=True)
class Trader:
    id: str
    user_profile_id: str | None = None  # Anthropic's, `uprof_…` (AC-36)


@dataclass(frozen=True)
class Session:
    trader_id: str
    created_at: datetime


@dataclass(frozen=True)
class Profile:
    """How one trader wants to be answered (`A1-settings` AC-1)."""

    language: str  # one of `LANGUAGES`
    tone: str  # one of `TONES`
    detail: str  # one of `DETAILS`
    time_zone: str  # an IANA name
    instructions: str | None  # the trader's own text, at most `MAX_INSTRUCTIONS`
    brief_time: str = "08:00"  # `HH:MM` in `time_zone`, or `BRIEF_OFF` (`A3-morning-brief` AC-1)
    market_dates: str = "on"  # one of `MARKET_DATES` (`A3-reminders` AC-1)
    news_lead: int | str = 30  # `MIN_LEAD` to `MAX_LEAD` minutes, or `NEWS_OFF`
    news_currencies: tuple[str, ...] = ("USD", "EUR", "GBP")


# Until a trader saves one (`A1-settings` AC-2)
DEFAULT_PROFILE = Profile("en", "soft", "short", "UTC", None)


@dataclass(frozen=True)
class ModelChoice:
    """The model and effort of a trader's replies (`A1-settings` AC-22)."""

    model: str
    effort: str | None  # None where the provider takes none (AC-27)
