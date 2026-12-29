"""Reading and writing a trader's profile and model choice (`A1-settings` AC-1, AC-2, AC-9,
AC-18, AC-19, AC-23–AC-26).

Every call takes the session's trader ID (AC-29). Nothing here logs the instructions' text
(spec 7.2).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import asdict, replace
from datetime import datetime
from typing import Literal
from zoneinfo import available_timezones

from assistant.app.ports import Store
from assistant.domain.traders import (
    BRIEF_OFF,
    BRIEF_TIME,
    CURRENCY,
    DEFAULT_PROFILE,
    DETAILS,
    LANGUAGES,
    MARKET_DATES,
    MAX_CURRENCIES,
    MAX_INSTRUCTIONS,
    MAX_LEAD,
    MIN_LEAD,
    NEWS_OFF,
    TONES,
    ModelChoice,
    Profile,
)
from assistant.domain.usage import Catalogue

log = logging.getLogger("assistant.profiles")

# What `update_profile` may change: never the instructions (AC-19)
UPDATABLE = (
    "language",
    "tone",
    "detail",
    "time_zone",
    "brief_time",
    "market_dates",
    "news_lead",
    "news_currencies",
)


class ProfileError(Exception):
    """A refused write: nothing is stored."""

    def __init__(self, code: Literal["invalid", "too_long"], field: str) -> None:
        super().__init__(f"{code}: {field}")
        self.code = code
        self.field = field


def time_zones() -> frozenset[str]:
    """The IANA names a profile may hold. `localtime` is the host's own link, not one of them."""
    return frozenset(available_timezones() - {"localtime"})


def read_profile(store: Store, trader_id: str) -> Profile:
    return store.profile(trader_id) or DEFAULT_PROFILE


def save_profile(store: Store, trader_id: str, profile: Profile, now: datetime) -> Profile:
    """The Settings page's whole form."""
    text = profile.instructions
    if text is not None and len(text) > MAX_INSTRUCTIONS:
        raise ProfileError("too_long", "instructions")
    if text is not None and not text.strip():
        profile = replace(profile, instructions=None)
    _check(profile)
    return _store(store, trader_id, read_profile(store, trader_id), profile, now, "saved")


def update_profile(
    store: Store, trader_id: str, changes: Mapping[str, object], now: datetime
) -> Profile:
    """Some of the `UPDATABLE` fields, as the model wrote them (spec 9.2)."""
    for field in changes:
        if field not in UPDATABLE:
            raise ProfileError("invalid", field)
    before = read_profile(store, trader_id)
    profile = replace(before, **changes)
    _check(profile)
    return _store(store, trader_id, before, profile, now, "updated")


def read_model_choice(store: Store, catalogue: Catalogue, trader_id: str) -> ModelChoice:
    """What the trader's next message uses, and the menus show (AC-25)."""
    return catalogue.resolve(store.model_choice(trader_id))


def save_model_choice(
    store: Store,
    catalogue: Catalogue,
    trader_id: str,
    model: str,
    effort: str | None,
    now: datetime,
) -> ModelChoice:
    """Raises `NotOffered`, and stores nothing, for a choice the menus do not offer (AC-26)."""
    catalogue.check(model, effort)
    choice = ModelChoice(model, effort)
    store.set_model_choice(trader_id, choice, now)
    log.info("model choice saved trader=%s model=%s effort=%s", trader_id, model, effort)
    return choice


def _check(profile: Profile) -> None:
    for field, allowed in (
        ("language", LANGUAGES),
        ("tone", TONES),
        ("detail", DETAILS),
        ("time_zone", time_zones()),
        ("market_dates", MARKET_DATES),
    ):
        value = getattr(profile, field)
        if not isinstance(value, str) or value not in allowed:
            raise ProfileError("invalid", field)
    brief = profile.brief_time
    if not isinstance(brief, str) or (brief != BRIEF_OFF and not BRIEF_TIME.fullmatch(brief)):
        raise ProfileError("invalid", "brief_time")
    lead = profile.news_lead
    if lead != NEWS_OFF and (type(lead) is not int or not MIN_LEAD <= lead <= MAX_LEAD):
        raise ProfileError("invalid", "news_lead")
    codes = profile.news_currencies
    if (
        not isinstance(codes, list | tuple)
        or not 1 <= len(codes) <= MAX_CURRENCIES
        or not all(isinstance(code, str) and CURRENCY.fullmatch(code) for code in codes)
        or len(set(codes)) != len(codes)
    ):
        raise ProfileError("invalid", "news_currencies")


def _store(
    store: Store, trader_id: str, before: Profile, profile: Profile, now: datetime, verb: str
) -> Profile:
    profile = replace(profile, news_currencies=tuple(profile.news_currencies))  # from JSON: a list
    store.set_profile(trader_id, profile, now)
    old = asdict(before)
    changed = [field for field, value in asdict(profile).items() if old[field] != value]
    log.info("profile %s trader=%s changed=%s", verb, trader_id, ",".join(changed) or "none")
    return profile
