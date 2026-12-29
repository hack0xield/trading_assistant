"""The morning briefs: what one is about, read from the stored calendar and from `backtester`,
and the round that adds the due ones (`A3-morning-brief` AC-7, AC-8, AC-11 to AC-18).
`ChatService.review_due` sends them."""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from assistant.app.ports import Backtester, BacktesterError, Store
from assistant.app.profiles import read_profile
from assistant.domain.briefs import (
    LATE_LIMIT,
    WINDOW,
    BriefRun,
    RunFigures,
    RunsPart,
    Skip,
    brief_bundle,
    brief_moment,
    due_brief,
    market_dates_part,
    since_time,
)
from assistant.domain.cards import with_lang
from assistant.domain.market_dates import next_weekday
from assistant.domain.traders import BRIEF_OFF

log = logging.getLogger("assistant.briefs")

LIMIT = "200"  # the most rows one list read gives


class _Row(BaseModel):
    """What a brief reads of a run list row (contract v1)."""

    model_config = ConfigDict(strict=True)

    run_id: str
    strategy: str
    symbol: str
    mode: Literal["backtest", "live", "signal"]
    status: Literal["done", "running", "stopped", "failed"]
    link: str | None


class _Runs(BaseModel):
    model_config = ConfigDict(strict=True)

    runs: list[_Row]
    total: int


_FIGURES = TypeAdapter(RunFigures)


async def _list(backtester: Backtester, since: datetime) -> list[_Row] | None:
    """The live and signal runs running now, and those stopped or failed since the UTC date of
    `since` (AC-13), in up to 3 reads; None unless all of them answer in full (AC-17)."""
    first_day = since.astimezone(UTC).date().isoformat()
    reads = [({"running": "true"}, ("running",))]
    reads += [
        ({"mode": mode, "running": "false", "from": first_day}, ("stopped", "failed"))
        for mode in ("live", "signal")
    ]
    found: dict[str, _Row] = {}
    for params, statuses in reads:
        try:
            answer = _Runs.model_validate(await backtester.list_runs(params | {"limit": LIMIT}))
        except BacktesterError as e:
            log.warning("run list not read: %s", e.reason)
            return None
        except ValidationError:
            log.warning("run list not read: the answer does not parse")
            return None
        if answer.total > len(answer.runs):
            log.warning("run list not read: %s runs, %s given", answer.total, len(answer.runs))
            return None
        for row in answer.runs:
            if row.mode != "backtest" and row.status in statuses:
                found.setdefault(row.run_id, row)
    return list(found.values())


async def _figures(backtester: Backtester, run_id: str, since: datetime) -> RunFigures | None:
    """What the run did after `since` (AC-14); None when it cannot be read (AC-18)."""
    try:
        summary = await backtester.run_summary(run_id, since=since)
        # as JSON, so a strict read takes an object for a dataclass
        figures = _FIGURES.validate_json(json.dumps(summary["since"]), strict=True)
    except BacktesterError as e:
        log.warning("run figures not read run=%s: %s", run_id, e.reason)
        return None
    except (KeyError, TypeError, ValueError):  # `ValidationError` is a `ValueError`
        log.warning("run figures not read run=%s: the answer does not parse", run_id)
        return None
    if figures.position is not None and figures.position.side not in ("long", "short"):
        log.warning("run figures not read run=%s: the answer does not parse", run_id)
        return None
    return figures


async def _runs(backtester: Backtester, since: datetime, language: str) -> RunsPart:
    rows = await _list(backtester, since)
    if rows is None:
        return RunsPart(since, False)
    runs = [
        BriefRun(
            row.run_id,
            row.strategy,
            row.symbol,
            row.mode,
            row.status,
            with_lang(row.link, language),
            await _figures(backtester, row.run_id, since),
        )
        for row in rows
    ]
    return RunsPart(since, True, runs)


async def gather_brief(
    store: Store, backtester: Backtester, trader_id: str, day: date, send_at: datetime
) -> dict[str, Any]:
    """The fact bundle of the trader's brief for `day`, sent at `send_at` (in UTC)."""
    profile = read_profile(store, trader_id)
    since = since_time(store.last_brief_send(trader_id), send_at)
    # Wide enough for the window, the holidays of `day`, which a late send is past, and those
    # of the market dates up to the next weekday
    midnight = datetime.combine(day, time(), UTC)
    after = datetime.combine(next_weekday(day) + timedelta(days=1), time(), UTC)
    events = store.calendar_events(min(midnight, send_at), max(after, send_at + WINDOW))
    runs = await _runs(backtester, since, profile.language)
    state = store.calendar_state()
    market = None
    if profile.market_dates == "on":
        market = market_dates_part(day, events, state)
    return brief_bundle(day, send_at, profile.time_zone, events, state, runs, market)


def _log_skip(trader_id: str, day: date) -> None:
    log.info("brief trader=%s date=%s events=- runs=- outcome=skipped", trader_id, day)


async def _brief_trader(store: Store, backtester: Backtester, trader_id: str, now: datetime) -> int:
    added = 0
    created = store.trader_created(trader_id)
    # Each date it gives is then done, so the loop ends
    while True:
        profile = read_profile(store, trader_id)
        if profile.brief_time == BRIEF_OFF:
            return added
        due = due_brief(
            profile.brief_time,
            ZoneInfo(profile.time_zone),
            created,
            store.brief_set_at(trader_id),
            store.briefs_done(trader_id),
            now,
        )
        if due is None:
            return added
        if isinstance(due, Skip):
            if store.skip_brief(trader_id, due.day, now):
                _log_skip(trader_id, due.day)
            continue
        bundle = await gather_brief(store, backtester, trader_id, due.day, now)
        added += store.add_brief(trader_id, due.day, now, bundle) is not None


async def run_briefs(store: Store, backtester: Backtester, now: datetime) -> int:
    """Adds each brief due at `now` (in UTC) and records each one too late to send (AC-8);
    returns how many it added. A trader whose brief fails is logged and tried again in the next
    round."""
    added = 0
    for trader_id in store.brief_traders():
        try:
            added += await _brief_trader(store, backtester, trader_id, now)
        except Exception:  # the others still get theirs
            log.exception("brief not made trader=%s", trader_id)
    return added


def drop_late_brief(store: Store, trader_id: str, batch_id: int, now: datetime) -> bool:
    """For a brief not yet delivered when the service starts: more than `LATE_LIMIT` after its
    brief time it is skipped (AC-8, which wins over AC-22). False for one still to deliver, and
    for a batch that carries no scheduled brief."""
    brief = store.brief_of(trader_id, batch_id)
    if brief is None:
        return False
    day, moment = brief
    profile = read_profile(store, trader_id)
    if profile.brief_time != BRIEF_OFF:
        # the brief time of now; one moved later since is not the brief's
        at = time.fromisoformat(profile.brief_time)
        moment = min(moment, brief_moment(day, at, ZoneInfo(profile.time_zone)))
    if now - moment <= LATE_LIMIT:
        return False
    store.drop_brief(trader_id, batch_id)
    _log_skip(trader_id, day)
    return True
