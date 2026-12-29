"""The market dates of `A3-reminders` AC-5 and AC-6: period ends and expirations by the fixed
rules of its tables 5.1 and 5.2, and the holidays of the stored calendar."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from assistant.domain.calendar import CalendarEvent

Kind = Literal["holiday", "quarter_end", "half_year_end", "year_end", "expiration"]

MONDAY, WEDNESDAY, THURSDAY, FRIDAY = 0, 2, 3, 4
_PERIOD_ENDS: dict[int, tuple[Kind, str]] = {
    3: ("quarter_end", "quarter end"),
    6: ("half_year_end", "half-year end"),
    9: ("quarter_end", "quarter end"),
    12: ("year_end", "year end"),
}
FX_FUTURES_MONTHS = (3, 6, 9, 12)
GOLD_FUTURES_MONTHS = (2, 4, 6, 8, 10, 12)


@dataclass(frozen=True)
class MarketDate:
    """`currency` is a holiday's; `contract` and `contract_month` (`YYYY-MM`) an
    expiration's."""

    day: date
    kind: Kind
    label: str
    currency: str | None = None
    contract: str | None = None
    contract_month: str | None = None


def _nth(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _good_friday(year: int) -> date:
    """2 days before Easter Sunday of the Gregorian calendar."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    h = (19 * a + b - d - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    i, k = divmod(c, 4)
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    month, day = divmod(h + el - 7 * m + 114, 31)
    return date(year, month, day + 1) - timedelta(days=2)


def us_holidays(year: int) -> set[date]:
    """Table 5.2."""
    memorial = date(year, 5, 31)
    days = {
        _nth(year, 1, MONDAY, 3),
        _nth(year, 2, MONDAY, 3),
        _good_friday(year),
        memorial - timedelta(days=memorial.weekday()),
        _nth(year, 9, MONDAY, 1),
        _nth(year, 11, THURSDAY, 4),
    }
    # New Year's Day on a Saturday is held on no other day
    new_year = date(year, 1, 1)
    days.add(new_year + timedelta(days=new_year.weekday() == 6))
    for fixed in (date(year, 6, 19), date(year, 7, 4), date(year, 12, 25)):
        days.add(fixed + timedelta(days={5: -1, 6: 1}.get(fixed.weekday(), 0)))
    return days


def business_day(day: date) -> bool:
    """AC-6."""
    return day.weekday() <= FRIDAY and day not in us_holidays(day.year)


def next_weekday(day: date) -> date:
    """The next Monday-to-Friday date after `day`."""
    day += timedelta(days=1)
    while day.weekday() > FRIDAY:
        day += timedelta(days=1)
    return day


def _before(day: date) -> date:
    """The business day before `day`."""
    day -= timedelta(days=1)
    while not business_day(day):
        day -= timedelta(days=1)
    return day


def _last_business_day(year: int, month: int, nth: int = 1) -> date:
    """The `nth` last business day of the month."""
    day = date(year, month, monthrange(year, month)[1])
    if not business_day(day):
        day = _before(day)
    for _ in range(nth - 1):
        day = _before(day)
    return day


def _fx_future(year: int, month: int) -> date:
    return _before(_before(_nth(year, month, WEDNESDAY, 3)))


def _fx_option(year: int, month: int) -> date:
    day = _nth(year, month, WEDNESDAY, 3) - timedelta(days=12)  # the second Friday before it
    if day == _good_friday(year) or business_day(day):
        return day
    return _before(day)


def _gold_option(year: int, month: int) -> date:
    """Of the contract month `year`-`month`: it expires in the month before."""
    year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    day = _last_business_day(year, month, 4)
    if day.weekday() == FRIDAY or next_weekday(day) in us_holidays(next_weekday(day).year):
        return _before(day)
    return day


def _expirations(year: int, month: int) -> Iterator[tuple[str, date]]:
    """Table 5.1, of one contract month."""
    if month in FX_FUTURES_MONTHS:
        for currency in ("EUR", "GBP"):
            yield f"{currency} futures", _fx_future(year, month)
    for currency in ("EUR", "GBP"):
        yield f"{currency} options", _fx_option(year, month)
    if (year, month) > (date.min.year, 1):
        yield "Gold options", _gold_option(year, month)
    if month in GOLD_FUTURES_MONTHS:
        yield "Gold futures", _last_business_day(year, month, 3)


def rule_dates(first: date, last: date) -> list[MarketDate]:
    """The period ends and expirations dated from `first` to `last`, both included, by date
    then kind."""
    found: list[MarketDate] = []
    start = first.year * 12 + first.month - 1
    # One contract month more: a gold option expires in the month before its own
    end = min(last.year * 12 + last.month, date.max.year * 12 + 11)
    for index in range(start, end + 1):
        year, month = index // 12, index % 12 + 1
        if month in _PERIOD_ENDS:
            found.append(MarketDate(_last_business_day(year, month), *_PERIOD_ENDS[month]))
        found += [
            MarketDate(
                day,
                "expiration",
                f"{contract} expiry",
                contract=contract,
                contract_month=f"{year:04}-{month:02}",
            )
            for contract, day in _expirations(year, month)
        ]
    return sorted((d for d in found if first <= d.day <= last), key=lambda d: (d.day, d.kind))


def holiday_dates(events: Sequence[CalendarEvent]) -> list[MarketDate]:
    """The stored holidays, each on its stored date (spec 6.3)."""
    return [
        MarketDate(e.day, "holiday", e.title, currency=e.currency)
        for e in events
        if e.impact == "holiday"
    ]


def market_date_fields(d: MarketDate) -> dict[str, Any]:
    """A market date as the model gets it (AC-7, AC-9)."""
    fields: dict[str, Any] = {"date": d.day.isoformat(), "kind": d.kind, "label": d.label}
    if d.kind == "holiday":
        fields["currency"] = d.currency
    if d.kind == "expiration":
        fields["contract"] = d.contract
        fields["contract_month"] = d.contract_month
    return fields
