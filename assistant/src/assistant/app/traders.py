"""Traders, their logins and sessions, and what they used (`A0-runtime` AC-1–AC-8, AC-30, AC-36),
and their budgets (`A1-runtime-limits`).

The caller passes the time, the session token and the password salt in.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Literal

from assistant.app.ports import Store
from assistant.domain.budget import Budget, month_start, parse_usd, resets_at
from assistant.domain.passwords import Scrypt
from assistant.domain.traders import MIN_PASSWORD, TRADER_ID
from assistant.domain.usage import UsageEntry

SESSION_LIFE = timedelta(days=30)  # from login (AC-5)
LOCK_FAILURES = 5  # this many failed logins of one typed ID ... (AC-7)
LOCK_WINDOW = timedelta(minutes=15)  # ... within this long ...
LOCK_TIME = timedelta(minutes=15)  # ... refuse every login of it for this long

LoginResult = Literal["ok", "bad_login", "locked"]


class TraderError(Exception):
    """What the admin asked for is refused; the message names the problem."""


def check_new_trader(store: Store, trader_id: str) -> None:
    if not TRADER_ID.fullmatch(trader_id):
        raise TraderError("a trader ID is 1 to 64 characters of a-z, 0-9, _ and -")
    if store.trader(trader_id) is not None:
        raise TraderError(f"trader {trader_id} already exists")


def check_trader(store: Store, trader_id: str) -> None:
    if store.trader(trader_id) is None:
        raise TraderError(f"no trader {trader_id}")


def check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise TraderError(f"a password needs at least {MIN_PASSWORD} characters")


def add_trader(
    store: Store, passwords: Scrypt, trader_id: str, password: str, salt: bytes, now: datetime
) -> None:
    check_new_trader(store, trader_id)
    check_password(password)
    if not store.add_trader(trader_id, passwords.hash(password, salt), now):
        raise TraderError(f"trader {trader_id} already exists")


def set_password(
    store: Store, passwords: Scrypt, trader_id: str, password: str, salt: bytes
) -> None:
    """Also ends every session of the trader (AC-3)."""
    check_trader(store, trader_id)
    check_password(password)
    store.set_password(trader_id, passwords.hash(password, salt))
    store.delete_sessions(trader_id)


def set_user_profile(store: Store, trader_id: str, user_profile_id: str) -> None:
    if not user_profile_id.startswith("uprof_"):
        raise TraderError("a user profile ID starts with uprof_")
    check_trader(store, trader_id)
    store.set_user_profile(trader_id, user_profile_id)


def read_budget(store: Store, trader_id: str, default: Decimal, now: datetime) -> Budget:
    """The trader's spend in `now`'s month against their own budget, else `default`."""
    own = store.budget(trader_id)
    reset = resets_at(now)
    spend = store.spend(trader_id, month_start(now), reset)
    return Budget(spend, default if own is None else own, reset)


def set_budget(
    store: Store, trader_id: str, amount: str, default: Decimal, now: datetime
) -> tuple[Budget, bool]:
    """`amount` is USD, or `default` to remove the trader's own budget (AC-3, AC-4). Returns the
    budget that now applies and whether it is the trader's own."""
    check_trader(store, trader_id)
    try:
        own = None if amount == "default" else parse_usd(amount)
    except ValueError as e:
        raise TraderError(f"the budget must be `default` or an amount: {e}") from e
    store.set_budget(trader_id, own, now)
    return read_budget(store, trader_id, default, now), own is not None


def _locked(failures: list[datetime], now: datetime) -> bool:
    """`failures` is oldest first."""
    return any(
        last - first <= LOCK_WINDOW and now < last + LOCK_TIME
        for first, last in zip(failures, failures[LOCK_FAILURES - 1 :], strict=False)
    )


def login(
    store: Store,
    passwords: Scrypt,
    trader_id: str,
    password: str,
    token: str,
    now: datetime,
) -> LoginResult:
    """On "ok" `token` is the new session's. An ID that is no trader ID by its pattern is a bad
    login before any lookup, and not counted (spec 9.3). The failures are counted for any other
    typed ID whether a trader has it or not, and an attempt refused as locked is not one of them.
    The caller runs one login at a time, so that the count holds."""
    if not TRADER_ID.fullmatch(trader_id):
        return "bad_login"
    if _locked(store.failed_logins(trader_id, now - LOCK_WINDOW - LOCK_TIME), now):
        return "locked"
    if not passwords.verify(password, store.password_hash(trader_id)):
        store.add_failed_login(trader_id, now)
        return "bad_login"
    store.add_session(_token_hash(token), trader_id, now)
    return "ok"


def logout(store: Store, token: str) -> None:
    store.delete_session(_token_hash(token))


def session_trader(store: Store, token: str, now: datetime) -> str | None:
    session = store.session(_token_hash(token))
    if session is None or now - session.created_at >= SESSION_LIFE:
        return None
    return session.trader_id


def _token_hash(token: str) -> str:
    return sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


@dataclass(frozen=True)
class UsageSum:
    calls: int
    incomplete: int
    input: int
    output: int
    cache_read: int
    cache_write: int
    cost_usd: Decimal


def _sum(entries: Iterable[UsageEntry]) -> UsageSum:
    """Sums what was recorded: an empty count or cost adds nothing (AC-30)."""
    entries = list(entries)
    return UsageSum(
        calls=len(entries),
        incomplete=sum(not e.complete for e in entries),
        input=sum(e.tokens.input or 0 for e in entries),
        output=sum(e.tokens.output or 0 for e in entries),
        cache_read=sum(e.tokens.cache_read or 0 for e in entries),
        cache_write=sum(e.tokens.cache_write or 0 for e in entries),
        cost_usd=sum((e.cost_usd for e in entries if e.cost_usd is not None), Decimal(0)),
    )


def usage_report(
    store: Store, first_day: date, last_day: date
) -> tuple[list[tuple[str, str, UsageSum]], UsageSum]:
    """The calls that started on the UTC days `first_day` to `last_day`: one `(trader, purpose,
    sum)` each, sorted by trader then purpose, and their total."""
    since = datetime.combine(first_day, time(), UTC)
    until = datetime.combine(last_day, time(), UTC) + timedelta(days=1)
    entries = store.usage(since, until)
    groups: dict[tuple[str, str], list[UsageEntry]] = {}
    for entry in entries:
        groups.setdefault((entry.trader_id, str(entry.purpose)), []).append(entry)
    lines = [(trader, purpose, _sum(group)) for (trader, purpose), group in sorted(groups.items())]
    return lines, _sum(entries)
