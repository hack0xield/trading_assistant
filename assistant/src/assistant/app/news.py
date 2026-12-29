"""The news warnings: the round that adds the due ones, read from our store only and only for
their trader (`A3-reminders` AC-11 to AC-16, AC-18, AC-19, spec 7.2). `ChatService.review_due` sends
them."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from assistant.app.ports import Store
from assistant.app.profiles import read_profile
from assistant.app.reviews import log_review
from assistant.domain.accounts import source_time
from assistant.domain.news import (
    NewsAccount,
    due_time,
    event_key,
    missed_events,
    news_bundle,
    next_group,
    qualifies,
    started,
)
from assistant.domain.traders import NEWS_OFF

log = logging.getLogger("assistant.news")

# An uncovered event older than this is neither warned of nor skipped, as `LOOK_BACK` of briefs,
# and no skip of one is logged (AC-18)
LOOK_BACK = timedelta(hours=24)
AHEAD = timedelta(hours=24)  # beyond the longest lead and window with the group's span


def _accounts(store: Store, trader_id: str) -> list[NewsAccount]:
    found = []
    for account in store.trader_accounts(trader_id):
        state = store.latest_account_state(trader_id, account.id)
        zone = ZoneInfo(account.zone) if account.zone else None
        positions = [
            p if p.opened is None else replace(p, opened=source_time(p.opened, zone))
            for p in (state.positions if state else ())
        ]
        rules = store.challenge_rules(trader_id, account.id)
        found.append(
            NewsAccount(
                account.id,
                account.name,
                state.updated if state else None,
                tuple(positions),
                account.currency,
                rules.news_restriction if rules else None,
            )
        )
    return found


def _warn_trader(store: Store, trader_id: str, now: datetime) -> int:
    profile = read_profile(store, trader_id)
    lead = profile.news_lead
    if lead == NEWS_OFF:
        return 0
    assert isinstance(lead, int)
    accounts = _accounts(store, trader_id)
    symbols = [p.symbol for a in accounts for p in a.positions if p.symbol]
    since = now - LOOK_BACK
    created = store.trader_created(trader_id)
    if created is not None:
        since = max(since, created)
    events = [
        e
        for e in store.calendar_events(since, now + AHEAD)
        if qualifies(e, profile.news_currencies, symbols)
    ]
    covered = store.news_covered(trader_id)
    restrictions = [a.restriction for a in accounts]
    calendar = store.calendar_state()
    if missed := missed_events(events, covered, now):  # AC-18
        store.skip_news(trader_id, missed, now)
        bundle = news_bundle(now, profile.time_zone, missed, calendar, accounts)
        log_review(trader_id, "", 0, bundle, "skipped")
    added = 0
    # Each group it takes is then covered, so the loop ends
    while group := next_group(events, covered, now):
        if due_time(group, lead, restrictions) > now:
            break
        bundle = news_bundle(now, profile.time_zone, group, calendar, accounts)
        added += store.add_news(trader_id, group, now, bundle) is not None
        covered.update(map(event_key, group))
    return added


def run_news(store: Store, now: datetime) -> int:
    """Adds each warning due at `now` (in UTC) and records as skipped each event that started
    with none (AC-18); returns how many it added. A trader whose warning fails is logged and
    tried again in the next round."""
    added = 0
    for trader_id in store.brief_traders():  # no test trader (AC-26)
        try:
            added += _warn_trader(store, trader_id, now)
        except Exception:  # the others still get theirs
            log.exception("news warning not made trader=%s", trader_id)
    return added


def drop_late_news(store: Store, trader_id: str, batch_id: int, now: datetime) -> bool:
    """For a warning not yet delivered: once its first event has started it is not sent, its
    started events are skipped, and the next round warns of its others (AC-19, AC-21). False for
    one still to deliver, and for a batch that carries no scheduled warning."""
    first = store.news_of(trader_id, batch_id)
    if first is None or not started(first, now):
        return False
    store.drop_news(trader_id, batch_id, now)
    batch = store.review_batch(trader_id, batch_id)
    if batch is not None and batch.bundle is not None:
        skipped = []
        for event in batch.bundle["events"]:
            at = datetime.fromisoformat(event["time"])
            if started(at, now) and at >= now - LOOK_BACK:
                skipped.append(event)
        if skipped:
            log_review(trader_id, "", batch_id, batch.bundle | {"events": skipped}, "skipped")
    return True
