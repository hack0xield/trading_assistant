"""Checking the batches polls stored (`A2-discipline` AC-15–AC-17, AC-21, AC-22): each gets
its flags, kind and fact bundle, from the store only and only for its trader (spec 7.2). And
what the review messages hold; `ChatService.review_due` sends them."""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from assistant.app.ports import PositionRow, ReviewBatch, Store, StoreError
from assistant.app.profiles import read_profile
from assistant.domain.accounts import Position, Transfer
from assistant.domain.briefs import brief_failed_text
from assistant.domain.challenge import warning_failed_text
from assistant.domain.chats import Message, Part, ReviewPart, Status
from assistant.domain.discipline import (
    AccountHistory,
    DayClock,
    Flag,
    Key,
    StoredPosition,
    StoredTrade,
    evaluate,
    last_stops,
    with_seen_stops,
)
from assistant.domain.news import news_failed_text
from assistant.domain.reviews import (
    Kind,
    batch_kind,
    clean_text,
    fact_bundle,
    failed_text,
    reviewed_trades,
)

log = logging.getLogger("assistant.reviews")


def _later(row_batch: int | None, batch_id: int | None) -> bool:
    """Stored by a batch after this one, so still pending, as batches are checked oldest
    first (`check_batches`); never without a batch."""
    return row_batch is not None and batch_id is not None and row_batch > batch_id


def account_positions(
    rows: Sequence[PositionRow], batch_id: int | None = None
) -> tuple[StoredPosition, ...]:
    """One position per match key (AC-11) and place among equal ones in a state, out of the
    rows of every stored state: the n-th position of a key in one state is the n-th in the
    others, `last` as the last state that shows it gave it, with the stop loss and take profit
    `last_stops` gives its key, since a place does not tell equal positions apart once one
    has closed (A2-closed-trade-values AC-2, AC-4); reviewed when batch `batch_id` newly saw
    it, later when a later batch first saw it."""
    by_key: dict[tuple[Key, int], list[PositionRow]] = {}
    states: list[tuple[datetime, list[Position]]] = []
    in_state: Counter[Key] = Counter()
    for row in rows:  # in stored order, a state's rows together; states in a row differ in time
        if not states or row.updated != states[-1][0]:
            states.append((row.updated, []))
            in_state = Counter()
        states[-1][1].append(row.position)
        key = StoredPosition(row.position, row.updated, row.updated).key
        by_key.setdefault((key, in_state[key]), []).append(row)
        in_state[key] += 1
    stops = last_stops([shown for _, shown in sorted(states, key=lambda s: s[0])])
    found = []
    for (key, nth), shown in by_key.items():
        new = None if batch_id is None else next((r for r in shown if r.batch == batch_id), None)
        times = [r.updated for r in shown]
        first = min(shown, key=lambda r: r.updated)
        last = max(shown, key=lambda r: r.updated)
        found.append(
            StoredPosition(
                (new or shown[-1]).position,
                min(times),
                max(times),
                reviewed=new is not None,
                later=_later(first.batch, batch_id),
                nth=nth,
                last=replace(last.position, **stops[key]),
            )
        )
    return tuple(found)


def _check(store: Store, batch: ReviewBatch, now: datetime) -> bool:
    trader_id, account_id = batch.trader_id, batch.account_id
    account = next((a for a in store.trader_accounts(trader_id) if a.id == account_id), None)
    if account is None:
        return False  # removed since the read, and its batches with it (spec 6.11)
    state = store.latest_account_state(trader_id, account_id)
    balance = state.balance if state else None
    updated = batch.updated or (state.updated if state else None)
    # the flags, the fact bundle and the stored flag subjects see the closed trades' stop loss
    # and take profit as the rules take them (A2-closed-trade-values AC-1–AC-6)
    history = with_seen_stops(
        AccountHistory(
            trades=tuple(
                StoredTrade(
                    row.trade, reviewed=row.batch == batch.id, later=_later(row.batch, batch.id)
                )
                for row in store.stored_trades(trader_id, account_id)
            ),
            positions=account_positions(store.stored_positions(trader_id, account_id), batch.id),
            transfers=tuple(
                e for e in store.account_history(trader_id, account_id) if isinstance(e, Transfer)
            ),
            balance=balance,
        )
    )
    days = DayClock(
        ZoneInfo(read_profile(store, trader_id).time_zone),
        ZoneInfo(account.zone) if account.zone else None,
    )
    due = store.overtrading_due(trader_id, account_id)
    result = evaluate(history, store.discipline_rules(trader_id), days, due)
    trades = [t for t in history.trades if t.reviewed]
    positions = [p for p in history.positions if p.reviewed]

    def describe(added: list[Flag]) -> tuple[Kind, dict[str, Any]]:
        bundle = fact_bundle(
            account, balance, updated, trades, positions, added, result.unchecked, now
        )
        return batch_kind(added, len(trades)), bundle

    return store.save_checked_batch(
        trader_id, batch.id, result.flags, now, describe, due=result.due
    )


def check_batches(store: Store, now: datetime) -> int:
    """Checks each `pending` batch, oldest first; returns how many it checked. One that fails
    is logged and stays pending, and the others are still checked."""
    checked = 0
    for batch in store.review_batches("pending"):
        try:
            checked += _check(store, batch, now)
        except StoreError:
            raise
        except Exception:
            log.exception("batch not checked trader=%s batch=%s", batch.trader_id, batch.id)
    return checked


def review_of(parts: Sequence[Part]) -> ReviewPart | None:
    """Of a review reply, what it is about."""
    first = parts[0] if parts else None
    return first if first is not None and first["type"] == "review" else None


def review_failed(parts: Sequence[Part], status: Status) -> bool:
    """A provider error, a refusal or a reply with no text (AC-31)."""
    if status in ("failed", "refused", "too_long"):
        return True
    return not any(p["type"] == "text" and p["text"].strip() for p in parts)


def _notice(chat_id: str, text: str, now: datetime, new_id: Callable[[], str]) -> Message:
    return Message(new_id(), chat_id, "notice", [{"type": "text", "text": text}], "complete", now)


def clean_notice(
    store: Store,
    batch: ReviewBatch,
    chat_id: str,
    now: datetime,
    new_id: Callable[[], str],
) -> Message:
    assert batch.bundle is not None
    profile = read_profile(store, batch.trader_id)
    text = clean_text(batch.bundle, profile.language, ZoneInfo(profile.time_zone))
    return _notice(chat_id, text, now, new_id)


def failed_notice(
    store: Store,
    trader_id: str,
    reply: Message,
    part: ReviewPart,
    now: datetime,
    new_id: Callable[[], str],
) -> Message:
    profile = read_profile(store, trader_id)
    writers = {
        "warning": warning_failed_text,
        "brief": brief_failed_text,
        "news": news_failed_text,
    }
    write = writers.get(part.get("kind", ""), failed_text)
    text = write(part["bundle"], profile.language, ZoneInfo(profile.time_zone))
    return _notice(reply.chat_id, text, now, new_id)


def log_review(
    trader_id: str, account_id: str, batch_id: int, bundle: dict[str, Any], outcome: str
) -> None:
    """Spec 7.3, `A2-challenge-guard` 7.3, `A3-morning-brief` 7.3, `A3-reminders` 7.3: never
    the text of a message."""
    if "accounts" in bundle:  # a news warning's
        log.info(
            "news trader=%s events=%s positions=%s outcome=%s",
            trader_id,
            ",".join(f"{e['currency']} {e['title']} {e['time']}" for e in bundle["events"]),
            "yes" if any(a["positions"] for a in bundle["accounts"]) else "no",
            "model message" if outcome == "model review" else outcome,
        )
        return
    if calendar := bundle.get("calendar"):
        runs = bundle["runs"]
        log.info(
            "brief trader=%s date=%s events=%s runs=%s outcome=%s",
            trader_id,
            bundle["date"],
            len(calendar["events"]) + len(calendar["holidays"]),
            len(runs["runs"]) if runs["available"] else "unavailable",
            "model message" if outcome == "model review" else outcome,
        )
        return
    if warnings := bundle.get("warnings"):
        log.info(
            "warning trader=%s account=%s batch=%s warnings=%s outcome=%s",
            trader_id,
            account_id or "-",
            batch_id,
            ",".join(f"{w['limit']}:{w['level']}" for w in warnings),
            "model message" if outcome == "model review" else outcome,
        )
        return
    rules = Counter(f["rule"] for f in bundle.get("flags", []))
    log.info(
        "review trader=%s account=%s batch=%s trades=%s flags=%s outcome=%s",
        trader_id,
        account_id or "-",
        batch_id,
        reviewed_trades(bundle),
        ",".join(f"{rule}:{n}" for rule, n in sorted(rules.items())) or "-",
        outcome,
    )
