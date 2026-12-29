"""When a morning brief is due, what the model gets of it, and the notice sent when the model
writes nothing (`A3-morning-brief` AC-5 to AC-12, AC-15, AC-16, AC-20).

The fact bundle holds JSON values only: times UTC with `Z`, money as text in USD with 2 decimals
and its sign."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from assistant.domain.calendar import CalendarEvent, CalendarState, event_fields, utc_time
from assistant.domain.market_dates import (
    holiday_dates,
    market_date_fields,
    next_weekday,
    rule_dates,
)
from assistant.domain.reviews import local_time, plain
from assistant.domain.traders import BRIEF_OFF

LATE_LIMIT = timedelta(hours=3)  # AC-7, D-6
LOOK_BACK = timedelta(days=7)  # of a trader with no brief sent or skipped yet (AC-8)
WINDOW = timedelta(hours=24)  # of the calendar part, and the first brief's runs (AC-15)
STATEMENT = (  # AC-16, D-3
    "These are the platform's live and signal runs on our demo account, not the trader's "
    "accounts or trades."
)


@dataclass(frozen=True)
class Due:
    """`day` is the brief's date in the profile's zone, `moment` its brief time in UTC."""

    day: date
    moment: datetime


@dataclass(frozen=True)
class Skip:
    """A brief too late to send (AC-8)."""

    day: date
    moment: datetime


def brief_moment(day: date, at: time, zone: ZoneInfo) -> datetime:
    """`at` on `day` in `zone`, in UTC. A time the clocks skip is the first one after it
    (spec 6.6); one that occurs twice is its first occurrence (6.7)."""
    wall = datetime.combine(day, at)
    while True:
        moment = wall.replace(tzinfo=zone).astimezone(UTC)
        if moment.astimezone(zone).replace(tzinfo=None) == wall:
            return moment
        wall += timedelta(minutes=1)


def due_brief(
    brief_time: str,
    zone: ZoneInfo,
    created: datetime | None,
    set_at: datetime | None,
    done: Collection[date],
    now: datetime,
) -> Due | Skip | None:
    """The oldest brief to send or to skip at `now`, of the zone's dates of `now` and of
    `LATE_LIMIT` before it, and of every date after the latest one in `done` (a service down
    for days skips each of them, AC-8). A brief time before `created`, when the trader was
    added, is never due or skipped, whatever `done` holds: a new trader gets nothing for a time
    before they existed. With `done` empty, the dates looked back over also start no earlier
    than `LOOK_BACK` before `now`, so a store that gains briefs skips at most `LOOK_BACK` of
    dates once. `set_at` is when the brief time was last changed, `done` the dates already sent
    or skipped."""
    if brief_time == BRIEF_OFF:
        return None
    at = time.fromisoformat(brief_time)
    today = now.astimezone(zone).date()
    days = {(now - LATE_LIMIT).astimezone(zone).date(), today}
    start = created
    if done:
        days.update(_dates_after(max(done), today))
    else:
        start = now - LOOK_BACK if created is None else max(created, now - LOOK_BACK)
        days.update(_dates_after(start.astimezone(zone).date() - timedelta(days=1), today))
    for day in sorted(days):
        if day.weekday() > 4 or day in done:  # AC-5, AC-6
            continue
        moment = brief_moment(day, at, zone)
        if moment > now or (set_at is not None and set_at > moment):  # AC-9
            continue
        if start is not None and moment < start:
            continue
        return Skip(day, moment) if now - moment > LATE_LIMIT else Due(day, moment)
    return None


def _dates_after(first: date, last: date) -> list[date]:
    """The dates after `first` up to `last`."""
    return [first + timedelta(days=n) for n in range(1, (last - first).days + 1)]


def since_time(previous_send: datetime | None, send_at: datetime) -> datetime:
    """AC-15."""
    return send_at - WINDOW if previous_send is None else previous_send


@dataclass(frozen=True)
class RunPosition:
    side: str
    volume: float
    price: float
    floating_usd: float
    as_of: str


@dataclass(frozen=True)
class OpenPositions:
    """Of a hedging run."""

    count: int
    floating_usd: float
    as_of: str


@dataclass(frozen=True)
class RunFigures:
    """A run summary's `since` (AC-14)."""

    trades: int
    net_usd: float
    signals: int
    orders_rejected: int
    outages: int
    position: RunPosition | None = None
    open_positions: OpenPositions | None = None


@dataclass(frozen=True)
class BriefRun:
    """One run of AC-13. `figures` is None when its summary could not be read (AC-18)."""

    run_id: str
    strategy: str
    symbol: str
    mode: str
    status: str
    link: str | None
    figures: RunFigures | None


@dataclass(frozen=True)
class RunsPart:
    """`available` is False when the list of runs could not be read (AC-17)."""

    since: datetime
    available: bool
    runs: Sequence[BriefRun] = ()


def _money(value: float) -> str:
    return f"{value:+.2f}" if round(value, 2) else "0.00"


def _figures(figures: RunFigures) -> dict[str, Any]:
    shown = asdict(figures)
    shown["net_usd"] = _money(figures.net_usd)
    for name in ("position", "open_positions"):
        if shown[name] is not None:
            shown[name]["floating_usd"] = _money(shown[name]["floating_usd"])
    return shown


def _run(run: BriefRun) -> dict[str, Any]:
    shown: dict[str, Any] = {
        "run_id": run.run_id,
        "strategy": run.strategy,
        "symbol": run.symbol,
        "mode": run.mode,
        "status": run.status,
        "link": run.link,
        "figures": None if run.figures is None else _figures(run.figures),
    }
    if run.figures is None:
        shown["unavailable"] = True
    return shown


def _calendar(
    day: date, send_at: datetime, events: Sequence[CalendarEvent], state: CalendarState
) -> dict[str, Any]:
    until = send_at + WINDOW
    first, last = send_at.date(), (until - timedelta.resolution).date()

    def in_window(event: CalendarEvent) -> bool:
        if event.at is None:
            return first <= event.day <= last
        return send_at <= event.at < until

    part: dict[str, Any] = {
        "events": [
            event_fields(e) for e in events if e.impact in ("high", "medium") and in_window(e)
        ],
        "holidays": [event_fields(e) for e in events if e.impact == "holiday" and e.day == day],
        "last_fetch": utc_time(state.fetched),
    }
    # A range stored before its start was kept began no later than its fetch
    start = state.covered_from or state.fetched
    if (
        start is None
        or state.covered_until is None
        or send_at < start
        or until > state.covered_until
    ):
        part["not_covered"] = {
            "last_fetch": utc_time(state.fetched),
            "covered_until": utc_time(state.covered_until),
        }
    return part


def market_dates_part(
    day: date, events: Sequence[CalendarEvent], state: CalendarState
) -> dict[str, Any]:
    """`A3-reminders` AC-7: the period ends and expirations from the brief's date `day` to the
    next weekday, and the stored holidays after `day` up to it, those of `day` being in the
    calendar part. `not_known_after` is there only when the calendar's range ends before that
    weekday is over."""
    last = next_weekday(day)
    found = rule_dates(day, last)
    found += [d for d in holiday_dates(events) if day < d.day <= last]
    part: dict[str, Any] = {
        "dates": [market_date_fields(d) for d in sorted(found, key=lambda d: (d.day, d.kind))]
    }
    end = datetime.combine(last + timedelta(days=1), time(), UTC)
    if state.covered_until is None or state.covered_until < end:
        part["not_known_after"] = utc_time(state.covered_until)
    return part


def brief_bundle(
    day: date,
    send_at: datetime,
    zone_name: str,
    events: Sequence[CalendarEvent],
    state: CalendarState,
    runs: RunsPart,
    market_dates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """AC-10 to AC-12, AC-16. `market_dates` is `market_dates_part`'s, or None while the
    trader's market dates are off (`A3-reminders` AC-8). `send_at` is in UTC. `events` are
    stored ones, of any range that holds the 24 h from `send_at` and the holidays of `day`: those
    of neither are left out."""
    bundle = {
        "date": day.isoformat(),
        "send_time": utc_time(send_at),
        "time_zone": zone_name,
        "calendar": _calendar(day, send_at, events, state),
        "runs": {
            "statement": STATEMENT,
            "since": utc_time(runs.since),
            "available": runs.available,
            "runs": [_run(r) for r in runs.runs] if runs.available else [],
        },
    }
    if market_dates is not None:
        bundle["market_dates"] = market_dates
    return bundle


# The fallback notice, in the trader's profile language (spec 8.7)

_TEXTS = {
    "en": {
        "failed": "The morning brief for {date} could not be written. Here are its facts.",
        "not_covered": "The calendar does not cover the next 24 hours. Last successful fetch: "
        "{fetched}; its range ends: {until}.",
        "never": "none",
        "no_range": "none",
        "holidays": "Holidays:",
        "events": "High- and medium-impact events of the next 24 hours:",
        "quiet": "No high- or medium-impact event is stored for the next 24 hours.",
        "event_impact": "{impact} impact",
        "market_dates": "Market dates:",
        "holidays_unknown": "Market holidays after {until} are not known.",
        "holidays_unfetched": "Market holidays are not known.",
        "quarter_end": "quarter end",
        "half_year_end": "half-year end",
        "year_end": "year end",
        "holiday": "holiday",
        "expiration": "{contract} expiry, contract month {month}",
        "runs": "The platform's live and signal runs on our demo account (not your accounts or "
        "trades) since {since}:",
        "no_list": "Run figures are unavailable.",
        "no_runs": "No run is running or has ended since then.",
        "no_figures": "figures unavailable.",
        "figures": "trades {trades}, net {net_usd} USD, signals {signals}, rejected orders "
        "{orders_rejected}, outages {outages}",
        "position": "{side} {volume} lots, floating {floating_usd} USD",
        "open_positions": "open positions {count}, floating {floating_usd} USD",
    },
    "ru": {
        "failed": "Не удалось написать утренний брифинг за {date}. Вот его данные.",
        "not_covered": "Календарь не покрывает ближайшие 24 часа. Последняя успешная загрузка: "
        "{fetched}; данные до: {until}.",
        "never": "не было",
        "no_range": "нет",
        "holidays": "Праздники:",
        "events": "События высокой и средней важности на ближайшие 24 часа:",
        "quiet": "Сохранённых событий высокой и средней важности на ближайшие 24 часа нет.",
        "event_impact": "важность: {impact}",
        "market_dates": "Рыночные даты:",
        "holidays_unknown": "Праздники после {until} неизвестны.",
        "holidays_unfetched": "Праздники неизвестны.",
        "quarter_end": "конец квартала",
        "half_year_end": "конец полугодия",
        "year_end": "конец года",
        "holiday": "праздник",
        "expiration": "экспирация: {contract}, контрактный месяц {month}",
        "runs": "Живые и сигнальные запуски платформы на нашем демо-счёте (не ваши счета и "
        "сделки) с {since}:",
        "no_list": "Данные о запусках недоступны.",
        "no_runs": "Ни один запуск не работает и не завершался с того времени.",
        "no_figures": "данные недоступны.",
        "figures": "сделок: {trades}, итог {net_usd} USD, сигналов: {signals}, отклонённых "
        "ордеров: {orders_rejected}, сбоев: {outages}",
        "position": "{side} {volume} лот., плавающий результат {floating_usd} USD",
        "open_positions": "открытых позиций: {count}, плавающий результат {floating_usd} USD",
    },
}

_WORDS_RU = {
    "high": "высокая",
    "medium": "средняя",
    "all_day": "весь день",
    "tentative": "время не подтверждено",
    "live": "живой",
    "signal": "сигнальный",
    "running": "работает",
    "stopped": "остановлен",
    "failed": "сбой",
    "long": "покупка",
    "short": "продажа",
    "EUR futures": "фьючерсы EUR",
    "GBP futures": "фьючерсы GBP",
    "EUR options": "опционы EUR",
    "GBP options": "опционы GBP",
    "Gold options": "опционы на золото",
    "Gold futures": "фьючерсы на золото",
}
_WORDS = {"en": {"all_day": "all day"}, "ru": _WORDS_RU}


def _word(word: str, language: str) -> str:
    return _WORDS[language].get(word, word)


def _event_line(event: dict[str, Any], language: str, zone: ZoneInfo) -> str:
    if event["time"] is None:
        when = f"{event['date']}, {_word(event['mark'], language)}"
    else:
        when = local_time(event["time"], zone, language)
    impact = _TEXTS[language]["event_impact"].format(impact=_word(event["impact"], language))
    named = (event["currency"], impact, plain(event["title"]))
    return f"- {when}: {', '.join(n for n in named if n)}"


def _market_date_line(d: dict[str, Any], language: str) -> str:
    texts = _TEXTS[language]
    if d["kind"] == "expiration":
        contract = _word(d["contract"], language)
        what = texts["expiration"].format(contract=contract, month=d["contract_month"])
    elif d["kind"] == "holiday":
        named = (d["currency"], texts["holiday"], plain(d["label"]))
        what = ": ".join(n for n in named if n)
    else:
        what = texts[d["kind"]]
    return f"- {d['date']}: {what}"


def _run_line(run: dict[str, Any], language: str) -> str:
    texts = _TEXTS[language]
    name = f"{plain(run['strategy']) or '-'} {plain(run['symbol'])}"
    state = f"{_word(run['mode'], language)}, {_word(run['status'], language)}"
    figures = run["figures"]
    if figures is None:
        line = f"- {name} ({state}): {texts['no_figures']}"
    else:
        shown = [texts["figures"].format(**figures)]
        position = figures["position"]
        if position is not None:
            side = _word(position["side"], language)
            shown.append(texts["position"].format(**(position | {"side": side})))
        if figures["open_positions"] is not None:
            shown.append(texts["open_positions"].format(**figures["open_positions"]))
        line = f"- {name} ({state}): {', '.join(shown)}."
    return line if run["link"] is None else f"{line} {plain(run['link'])}"


def brief_failed_text(bundle: dict[str, Any], language: str, zone: ZoneInfo) -> str:
    """AC-20, with the market dates of `A3-reminders` D-1."""
    texts = _TEXTS[language]
    calendar, runs = bundle["calendar"], bundle["runs"]
    lines = [texts["failed"].format(date=bundle["date"])]
    missing = calendar.get("not_covered")
    if missing is not None:
        fetched, until = missing["last_fetch"], missing["covered_until"]
        lines.append(
            texts["not_covered"].format(
                fetched=texts["never"] if fetched is None else local_time(fetched, zone, language),
                until=texts["no_range"] if until is None else local_time(until, zone, language),
            )
        )
    if calendar["holidays"]:
        lines.append(texts["holidays"])
        for holiday in calendar["holidays"]:
            named = (holiday["currency"], plain(holiday["title"]))
            lines.append(f"- {': '.join(n for n in named if n)}")
    market = bundle.get("market_dates")
    if market is not None:
        if market["dates"]:
            lines.append(texts["market_dates"])
            lines += [_market_date_line(d, language) for d in market["dates"]]
        # A window not covered says where the range ends already
        if "not_known_after" in market and missing is None:
            until = market["not_known_after"]
            lines.append(
                texts["holidays_unfetched"]
                if until is None
                else texts["holidays_unknown"].format(until=local_time(until, zone, language))
            )
    if calendar["events"]:
        lines.append(texts["events"])
        lines += [_event_line(e, language, zone) for e in calendar["events"]]
    else:
        lines.append(texts["quiet"])
    lines.append(texts["runs"].format(since=local_time(runs["since"], zone, language)))
    if not runs["available"]:
        lines.append(texts["no_list"])
    elif not runs["runs"]:
        lines.append(texts["no_runs"])
    else:
        lines += [_run_line(r, language) for r in runs["runs"]]
    return "\n".join(lines)
