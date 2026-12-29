"""The warnings before high-impact news: which events count for a trader, their groups, when a
warning is due, what the model gets of it and the notice sent when the model writes nothing
(`A3-reminders` AC-11 to AC-13, AC-16, AC-17, AC-20).

The fact bundle holds JSON values only: times UTC with `Z` (broker time for an open time whose
zone is unknown), numbers as text."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from assistant.domain.accounts import Position
from assistant.domain.calendar import CalendarEvent, CalendarState, event_fields, utc_time
from assistant.domain.challenge import NewsRestriction
from assistant.domain.reviews import NOT_PROVIDED, given, local_time, plain

GROUP_SPAN = timedelta(minutes=60)  # AC-12
BEFORE_WINDOW = timedelta(minutes=5)  # a warning comes this long before a window opens (AC-13)

EventKey = tuple[str, str, datetime]  # currency, title, UTC time (AC-15)


def event_key(event: CalendarEvent) -> EventKey:
    """Of a qualifying event, which has a currency and a time."""
    assert event.currency is not None and event.at is not None
    return event.currency, event.title, event.at


def qualifies(event: CalendarEvent, currencies: Collection[str], symbols: Collection[str]) -> bool:
    """AC-11. `symbols` are those of the trader's open positions."""
    currency = event.currency
    if event.impact != "high" or event.at is None or currency is None:
        return False
    return currency in currencies or any(currency in symbol.upper() for symbol in symbols)


def _uncovered(
    events: Sequence[CalendarEvent], covered: Collection[EventKey]
) -> list[CalendarEvent]:
    """Oldest first; an event stored twice counts once."""
    left: dict[EventKey, CalendarEvent] = {}
    for event in events:
        left.setdefault(event_key(event), event)
    return [left[k] for k in sorted(left, key=lambda k: k[2]) if k not in covered]


def started(at: datetime, now: datetime) -> bool:
    """An event has started from its time on (AC-12)."""
    return at <= now


def missed_events(
    events: Sequence[CalendarEvent], covered: Collection[EventKey], now: datetime
) -> list[CalendarEvent]:
    """Those of qualifying `events` that started with no warning (AC-18), oldest first."""
    return [e for e in _uncovered(events, covered) if started(event_key(e)[2], now)]


def next_group(
    events: Sequence[CalendarEvent], covered: Collection[EventKey], now: datetime
) -> list[CalendarEvent]:
    """The events of the next warning (AC-12), oldest first, of qualifying `events`; empty when
    each is covered or has started."""
    left = [e for e in _uncovered(events, covered) if not started(event_key(e)[2], now)]
    return [e for e in left if event_key(e)[2] - event_key(left[0])[2] <= GROUP_SPAN]


def _span(group: Sequence[CalendarEvent]) -> tuple[datetime, datetime]:
    times = [event_key(e)[2] for e in group]
    return min(times), max(times)


def due_time(
    group: Sequence[CalendarEvent], lead: int, restrictions: Sequence[NewsRestriction | None]
) -> datetime:
    """AC-13. `restrictions` are those of the trader's accounts."""
    first = _span(group)[0]
    due = first - timedelta(minutes=lead)
    for rule in restrictions:
        if rule is not None and rule.minutes_before > 0:
            due = min(due, first - timedelta(minutes=rule.minutes_before) - BEFORE_WINDOW)
    return due


def window(
    group: Sequence[CalendarEvent], restriction: NewsRestriction
) -> tuple[datetime, datetime]:
    """An account's no-trade window (AC-17)."""
    first, last = _span(group)
    return (
        first - timedelta(minutes=restriction.minutes_before),
        last + timedelta(minutes=restriction.minutes_after),
    )


@dataclass(frozen=True)
class NewsAccount:
    """What a warning reads of one of the trader's accounts. `updated` is Myfxbook's update time
    of its latest stored state, None with none; `positions` are that state's, `opened` aware
    when the broker zone is known."""

    account_id: str
    name: str | None
    updated: datetime | None
    positions: Sequence[Position]
    currency: str | None
    restriction: NewsRestriction | None


def _opened(at: datetime | None) -> str:
    if at is None:
        return NOT_PROVIDED
    if at.tzinfo is None:
        return at.isoformat(timespec="seconds")
    return f"{utc_time(at)}"


def _profit(value: Decimal | None, currency: str | None) -> str:
    if value is None:
        return NOT_PROVIDED
    shown = value.quantize(Decimal("0.01"), ROUND_HALF_UP)
    text = f"{shown if shown else abs(shown):f}"
    return f"{text} {currency}" if currency else text


def _position(position: Position, currency: str | None) -> dict[str, str]:
    return {
        "symbol": position.symbol or NOT_PROVIDED,
        "side": position.side or NOT_PROVIDED,
        "volume": NOT_PROVIDED if position.volume is None else f"{position.volume:f}",
        "opened": _opened(position.opened),
        "profit": _profit(position.profit, currency),
    }


def _account(account: NewsAccount, group: Sequence[CalendarEvent]) -> dict[str, Any]:
    shown: dict[str, Any] = {
        "account_id": account.account_id,
        "name": account.name or NOT_PROVIDED,
        "updated": utc_time(account.updated),
        "positions": [_position(p, account.currency) for p in account.positions],
        "no_trade_window": None,
    }
    if account.restriction is not None:
        start, end = window(group, account.restriction)
        shown["no_trade_window"] = {"start": utc_time(start), "end": utc_time(end)}
    return shown


def news_bundle(
    send_at: datetime,
    zone_name: str,
    group: Sequence[CalendarEvent],
    state: CalendarState,
    accounts: Sequence[NewsAccount],
) -> dict[str, Any]:
    """AC-16: these keys and nothing else."""
    return {
        "send_time": utc_time(send_at),
        "time_zone": zone_name,
        "events": [event_fields(e) for e in group],
        "last_fetch": utc_time(state.fetched),
        "accounts": [_account(a, group) for a in accounts],
    }


# The fallback notice, in the trader's profile language (spec 8.8)

_TEXTS = {
    "en": {
        "failed": "The news warning could not be written. Here are its facts.",
        "events": "High-impact events:",
        "account": "Account {name}, open positions (Myfxbook's update time: {updated}):",
        "none": "- none",
        "position": "- {symbol}: {side} {volume} lots, floating {profit}",
        "window": "No-trade window: {start} to {end}.",
        "no_restriction": "No news restriction.",
    },
    "ru": {
        "failed": "Не удалось написать предупреждение о новостях. Вот его данные.",
        "events": "События высокой важности:",
        "account": "Счёт {name}, открытые позиции (время обновления Myfxbook: {updated}):",
        "none": "- нет",
        "position": "- {symbol}: {side} {volume} лот., плавающий результат {profit}",
        "window": "Окно без торговли: с {start} по {end}.",
        "no_restriction": "Ограничения на новости нет.",
    },
}

_SIDES = {"en": {}, "ru": {"buy": "покупка", "sell": "продажа"}}


def news_failed_text(bundle: dict[str, Any], language: str, zone: ZoneInfo) -> str:
    """AC-20."""
    texts = _TEXTS[language]

    def when(shown: str | None) -> str:
        return local_time(shown or NOT_PROVIDED, zone, language)

    lines = [texts["failed"], texts["events"]]
    for event in bundle["events"]:
        named = (event["currency"], plain(event["title"]))
        lines.append(f"- {when(event['time'])}: {', '.join(n for n in named if n)}")
    for account in bundle["accounts"]:
        name = given(account["name"], language)
        lines.append(texts["account"].format(name=name, updated=when(account["updated"])))
        if not account["positions"]:
            lines.append(texts["none"])
        for position in account["positions"]:
            side = _SIDES[language].get(position["side"], given(position["side"], language))
            lines.append(
                texts["position"].format(
                    symbol=given(position["symbol"], language),
                    side=side,
                    volume=given(position["volume"], language),
                    profit=given(position["profit"], language),
                )
            )
        span = account["no_trade_window"]
        if span is None:
            lines.append(texts["no_restriction"])
        else:
            lines.append(texts["window"].format(start=when(span["start"]), end=when(span["end"])))
    return "\n".join(lines)
