"""The guard over the account states polls marked (`A2-challenge-guard` AC-4, AC-13–AC-19):
each is judged with the rules in force against the state before it, from the store only and
only for its trader (spec 7.2). `ChatService` sends the warnings, as review batches."""

from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from assistant.app.ports import GuardState, Store, StoreError
from assistant.domain.accounts import AccountState
from assistant.domain.challenge import (
    LimitStatus,
    NotChecked,
    day_start_balance,
    limits,
    new_warnings,
    reset_zone_of,
    since_reset,
    warning_bundle,
)

log = logging.getLogger("assistant.guard")


def _check(store: Store, marked: GuardState, now: datetime) -> bool:
    trader_id, account_id = marked.trader_id, marked.account_id
    account = next((a for a in store.trader_accounts(trader_id) if a.id == account_id), None)
    states = store.state_and_previous(trader_id, account_id, marked.state_id)
    if account is None or states is None:
        return False  # removed since the read, and its states with it
    rules = store.challenge_rules(trader_id, account_id)
    if rules is None:  # cleared since the poll (AC-4)
        return store.save_checked_state(trader_id, marked.state_id, [], None, now)
    state, previous = states
    zone = ZoneInfo(account.zone) if account.zone else None
    latest = store.latest_account_state(trader_id, account_id)
    balance = latest.balance if latest else None
    history = store.account_history(trader_id, account_id)

    def judged(at: AccountState) -> list[LimitStatus | NotChecked]:
        start = day_start_balance(rules, balance, history, at.updated, zone)
        return limits(rules, at, start, zone)

    results = judged(state)
    before: list[LimitStatus | NotChecked] = []  # AC-14
    if previous is not None:
        before = since_reset(
            judged(previous), previous.updated, state.updated, reset_zone_of(rules, zone)
        )
    warnings = new_warnings(results, before)
    bundle = None
    if warnings:
        bundle = warning_bundle(account, rules, state.updated, results, warnings, zone, now)
    return store.save_checked_state(trader_id, marked.state_id, warnings, bundle, now)


def check_guard(store: Store, now: datetime) -> int:
    """Checks each marked state, oldest first; returns how many it checked. One that fails is
    logged and stays marked, and the others are still checked."""
    checked = 0
    for marked in store.pending_guard_states():
        try:
            checked += _check(store, marked, now)
        except StoreError:
            raise
        except Exception:
            log.exception(
                "state not checked trader=%s account=%s state=%s",
                marked.trader_id,
                marked.account_id,
                marked.state_id,
            )
    return checked
