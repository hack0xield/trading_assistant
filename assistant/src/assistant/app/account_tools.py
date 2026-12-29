"""What `get_account_state` and `get_account_trades` answer (`A2-accounts` AC-15 to AC-25,
AC-38), from the store and only for the given trader. Broker times are converted by the account's
zone here, when read (D-4)."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from assistant.app.accounts import DEFAULT_DAYS, AccountError, closed_on, default_days
from assistant.app.ports import Store
from assistant.app.reviews import account_positions
from assistant.domain.accounts import (
    HISTORY_CAP,
    ClosedTrade,
    LinkedAccount,
    Position,
    Transfer,
    source_time,
)
from assistant.domain.discipline import seen_stops

MAX_ENTRIES = 200  # of one answer (AC-18)
NOT_PROVIDED = "not provided"  # AC-22
UNCONVERTED = "broker time, not converted to UTC"  # AC-23
NONE_CONNECTED: dict[str, Any] = {"accounts": [], "note": "no account is connected"}
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _given(value: str | None) -> str:
    return value or NOT_PROVIDED


def _number(value: Decimal | None) -> str:
    return NOT_PROVIDED if value is None else f"{value:f}"


def _stop(value: Decimal | None) -> str:
    """A stop loss or take profit: 0 is none (`A2-discipline` AC-39, AC-40), a closed trade's
    as `seen_stops` gives it (A2-closed-trade-values AC-5)."""
    return "none" if value == 0 else _number(value)


def shown_time(at: datetime | None) -> str:
    """An aware time in UTC with `Z`; a naive one is broker time, as stored."""
    if at is None:
        return NOT_PROVIDED
    if at.tzinfo is None:
        return at.isoformat(timespec="seconds")
    return f"{at.astimezone(UTC).replace(tzinfo=None).isoformat(timespec='seconds')}Z"


def converted(at: datetime | None, zone: ZoneInfo | None) -> datetime | None:
    return at if at is None or at.tzinfo is not None else source_time(at, zone)


def zone_of(account: LinkedAccount) -> ZoneInfo | None:
    return ZoneInfo(account.zone) if account.zone else None


def _own(store: Store, trader_id: str, account_id: str | None) -> list[LinkedAccount]:
    """The trader's accounts, or the one asked for. Another trader's account is answered as an
    unknown one (AC-21)."""
    accounts = store.trader_accounts(trader_id)
    if account_id is None:
        return accounts
    found = [a for a in accounts if a.id == account_id]
    if not found:
        raise AccountError(f"no account {account_id} is connected")
    return found


def one_account(store: Store, trader_id: str, account_id: str | None) -> LinkedAccount | None:
    """The one account the answer is about, `None` when the trader has none; more than one needs
    the ID (AC-20, AC-21)."""
    accounts = _own(store, trader_id, account_id)
    if len(accounts) > 1:
        listed = ", ".join(f"{a.id} ({_given(a.name)})" for a in accounts)
        raise AccountError(f"you have more than one account, give account_id: {listed}")
    return accounts[0] if accounts else None


def _position(p: Position, zone: ZoneInfo | None) -> dict[str, str]:
    return {
        "symbol": _given(p.symbol),
        "side": _given(p.side),
        "volume": _number(p.volume),
        "opened": shown_time(converted(p.opened, zone)),
        "open_price": _number(p.open_price),
        "stop_loss": _stop(p.stop_loss),
        "take_profit": _stop(p.take_profit),
        "swap": _number(p.swap),
        "profit": _number(p.profit),
    }


def _state(store: Store, account: LinkedAccount) -> dict[str, Any]:
    state = store.latest_account_state(account.trader_id, account.id)
    zone = zone_of(account)
    return {
        "account_id": account.id,
        "name": _given(account.name),
        "login": _given(account.login),
        "broker": _given(account.broker),
        "currency": _given(account.currency),
        "balance": _number(state.balance if state else None),
        "equity": _number(state.equity if state else None),
        "updated": shown_time(state.updated if state else None),
        "last_poll": shown_time(account.polled),
        "held_by_myfxbook": account.held,
        "position_times": "UTC" if zone else UNCONVERTED,
        "open_positions": (
            [_position(p, zone) for p in state.positions] if state else NOT_PROVIDED
        ),
    }


def account_state(store: Store, trader_id: str, account_id: str | None) -> dict[str, Any]:
    """AC-15, AC-16."""
    accounts = _own(store, trader_id, account_id)
    if not accounts:
        return NONE_CONNECTED
    return {"accounts": [_state(store, a) for a in accounts]}


def _day(text: str, name: str) -> date:
    if _DAY.fullmatch(text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
    raise AccountError(f"`{name}` must be a day as YYYY-MM-DD")


def asked_days(first: str | None, last: str | None, today: date) -> tuple[date, date]:
    """A missing `to` is today's UTC date, a missing `from` the start of 30 days ending at
    `to`."""
    last_day = today if last is None else _day(last, "to")
    if first is not None:
        first_day = _day(first, "from")
    else:
        try:
            first_day = default_days(last_day)[0]
        except OverflowError:
            raise AccountError(f"`to` has no {DEFAULT_DAYS} days before it") from None
    if last_day < first_day:
        raise AccountError("`to` is before `from`")
    return first_day, last_day


def _convert(entry: ClosedTrade | Transfer, zone: ZoneInfo | None) -> ClosedTrade | Transfer:
    if isinstance(entry, Transfer):
        return replace(entry, at=converted(entry.at, zone))
    return replace(
        entry, opened=converted(entry.opened, zone), closed=converted(entry.closed, zone)
    )


def _ended(entry: ClosedTrade | Transfer) -> datetime | None:
    return entry.closed if isinstance(entry, ClosedTrade) else entry.at


def _entry(entry: ClosedTrade | Transfer) -> dict[str, str]:
    if isinstance(entry, Transfer):
        return {
            "kind": _given(entry.kind),
            "time": shown_time(entry.at),
            "amount": _number(entry.amount),
        }
    return {
        "symbol": _given(entry.symbol),
        "side": _given(entry.side),
        "volume": _number(entry.volume),
        "opened": shown_time(entry.opened),
        "closed": shown_time(entry.closed),
        "open_price": _number(entry.open_price),
        "close_price": _number(entry.close_price),
        "profit": _number(entry.profit),
        "commission": _number(entry.commission),
        "swap": _number(entry.swap),
        "stop_loss": _stop(entry.stop_loss),
        "take_profit": _stop(entry.take_profit),
    }


def account_trades(
    store: Store,
    trader_id: str,
    account_id: str | None,
    first: str | None,
    last: str | None,
    today: date,
) -> dict[str, Any]:
    """AC-17 to AC-20, AC-23, AC-38."""
    account = one_account(store, trader_id, account_id)
    if account is None:
        return NONE_CONNECTED
    first_day, last_day = asked_days(first, last, today)
    zone = zone_of(account)
    stored = store.account_history(trader_id, account.id)
    # every stored closed trade, before the day filter, so it matches its open position
    # (A2-closed-trade-values AC-5, spec 7.2: only this trader's account)
    positions = account_positions(store.stored_positions(trader_id, account.id))
    seen = iter(seen_stops([e for e in stored if isinstance(e, ClosedTrade)], positions))
    stored = [next(seen) if isinstance(e, ClosedTrade) else e for e in stored]
    history = [_convert(e, zone) for e in stored]
    found = closed_on(history, first_day, last_day)
    state = store.latest_account_state(trader_id, account.id)
    answer: dict[str, Any] = {
        "account_id": account.id,
        "name": _given(account.name),
        "currency": _given(account.currency),
        "updated": shown_time(state.updated if state else None),
        "last_poll": shown_time(account.polled),
        "from": first_day.isoformat(),
        "to": last_day.isoformat(),
        "days": "UTC days" if zone else "broker days",
        "times": "UTC" if zone else UNCONVERTED,
        "entries": [_entry(e) for e in found[:MAX_ENTRIES]],
    }
    if len(found) > MAX_ENTRIES:
        answer["cut"] = (
            f"only the oldest {MAX_ENTRIES} of {len(found)} entries are listed; the last one "
            f"listed closed at {shown_time(_ended(found[MAX_ENTRIES - 1]))}"
        )
    times = [at for e in history if (at := _ended(e)) is not None]
    # Only a first read at Myfxbook's cap can have left older entries out (AC-38)
    if account.capped and times:
        oldest = min(times)
        if datetime.combine(first_day, time.min, oldest.tzinfo) < oldest:
            answer["may_be_missing"] = (
                f"entries from before {shown_time(oldest)} may be missing: the first read of the "
                f"account gave only its last {HISTORY_CAP} entries"
            )
    return answer
