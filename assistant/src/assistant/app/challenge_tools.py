"""What `get_challenge` and `set_challenge_rules` answer (`A2-challenge-guard` AC-2–AC-4,
AC-25–AC-27), from the store and only for the given trader."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from assistant.app.account_tools import (
    NONE_CONNECTED,
    NOT_PROVIDED,
    one_account,
    shown_time,
    zone_of,
)
from assistant.app.ports import Store
from assistant.domain.accounts import LinkedAccount, clean
from assistant.domain.challenge import (
    NO_STATE,
    ChallengeRules,
    NotChecked,
    RulesRefused,
    day_start_balance,
    limits,
    merge,
    shown,
    shown_limit,
)

NO_RULES = "the account has no challenge rules"
NOT_SET = "not set"
FIRM_LENGTH = 60  # spec 9.2


def _account(account: LinkedAccount) -> dict[str, Any]:
    return {
        "account_id": account.id,
        "name": account.name or NOT_PROVIDED,
        "currency": account.currency or NOT_PROVIDED,
    }


def _rules(rules: ChallengeRules, account: LinkedAccount) -> dict[str, Any]:
    """The rules as stored, with the fields that are on their default named (AC-2)."""

    def number(value: object) -> str:
        return NOT_SET if value is None else f"{value:f}"

    news = rules.news_restriction
    broker = account.zone or "the account's broker zone, not set"
    return {
        "prop_firm": rules.prop_firm or NOT_SET,
        "starting_balance": shown(rules.starting_balance),
        "daily_drawdown_pct": number(rules.daily_drawdown_pct),
        "daily_base": rules.daily_base,
        "reset_zone": rules.reset_zone or broker,
        "max_drawdown_pct": number(rules.max_drawdown_pct),
        "profit_target_pct": number(rules.profit_target_pct),
        "news_restriction": "none" if news is None else news.model_dump(),
        "warning_levels": list(rules.warning_levels),
        "defaults": rules.defaults_in_use(),
    }


def _status(store: Store, account: LinkedAccount) -> dict[str, Any]:
    """AC-25: the status on the latest stored state."""
    trader_id = account.trader_id
    rules = store.challenge_rules(trader_id, account.id)
    if rules is None:
        return _account(account) | {"note": NO_RULES}
    zone = zone_of(account)
    state = store.latest_account_state(trader_id, account.id)
    if state is None:
        results = [
            NotChecked(limit, NO_STATE)
            for limit, percent in (
                ("daily", rules.daily_drawdown_pct),
                ("max", rules.max_drawdown_pct),
            )
            if percent is not None
        ]
    else:
        history = store.account_history(trader_id, account.id)
        start = day_start_balance(rules, state.balance, history, state.updated, zone)
        results = limits(rules, state, start, zone)
    answer = _account(account) | {
        "rules": _rules(rules, account),
        "updated": shown_time(state.updated if state else None),
        "limits": [shown_limit(rules, result, zone) for result in results],
    }
    if (target := rules.profit_target_pct) is not None:
        if state is None or state.balance is None:
            answer["profit"] = NOT_PROVIDED
        else:
            profit = state.balance - rules.starting_balance
            amount = rules.starting_balance * target / 100
            answer["profit"] = {
                "profit": shown(profit),
                "target_amount": shown(amount),
                "share_of_target_pct": shown(profit * 100 / amount),
            }
    return answer


def challenge(store: Store, trader_id: str, account_id: str | None) -> dict[str, Any]:
    """AC-25 to AC-27: one account, or every account of the trader without an ID."""
    if account_id is None:
        accounts = store.trader_accounts(trader_id)
    else:
        account = one_account(store, trader_id, account_id)
        accounts = [] if account is None else [account]
    if not accounts:
        return NONE_CONNECTED
    return {"accounts": [_status(store, account) for account in accounts]}


def set_rules(
    store: Store,
    trader_id: str,
    account_id: str,
    fields: Mapping[str, Any],
    clear: bool,
    now: datetime,
) -> dict[str, Any]:
    """AC-2 to AC-4. Raises `AccountError` for an account that is not the trader's, and
    `RulesRefused`, storing nothing, for a change that cannot be stored."""
    account = one_account(store, trader_id, account_id)
    assert account is not None  # an ID that is not the trader's raised
    if clear:
        if fields:
            raise RulesRefused(["clear deletes all the rules: give it without other fields"])
        store.clear_challenge_rules(trader_id, account.id)
        return _account(account) | {"note": NO_RULES}
    if not fields:
        raise RulesRefused(["give at least one field of the rules, or clear"])
    given = dict(fields)
    if isinstance(firm := given.get("prop_firm"), str):
        given["prop_firm"] = clean(firm)[:FIRM_LENGTH]  # spec 9.2
    rules = merge(store.challenge_rules(trader_id, account.id), given)
    store.set_challenge_rules(trader_id, account.id, rules, now)
    return _account(account) | {"rules": _rules(rules, account)}
