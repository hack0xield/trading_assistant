"""Period ends and expirations by the fixed rules (`A3-reminders` AC-5, AC-6, tables 5.1 and 5.2),
each expected date worked out by hand."""

from __future__ import annotations

from datetime import date

import pytest

from assistant.domain.calendar import CalendarEvent
from assistant.domain.market_dates import (
    MarketDate,
    business_day,
    holiday_dates,
    market_date_fields,
    rule_dates,
    us_holidays,
)


def expiry(day: date, contract: str) -> str | None:
    """The contract month of `contract` expiring on `day`, or None."""
    for found in rule_dates(day, day):
        if found.contract == contract:
            return found.contract_month
    return None


def test_rm_ac5_a_month_holds_its_expirations_and_period_end_oldest_first() -> None:
    got = rule_dates(date(2027, 3, 1), date(2027, 3, 31))

    assert [(d.day.day, d.kind, d.contract, d.contract_month) for d in got] == [
        (5, "expiration", "EUR options", "2027-03"),  # third Wednesday 17th, less 12 days
        (5, "expiration", "GBP options", "2027-03"),
        (15, "expiration", "EUR futures", "2027-03"),  # 2 business days before the 17th
        (15, "expiration", "GBP futures", "2027-03"),
        # 4th last business day is Thu 25th (26th is Good Friday), the day before a holiday
        (24, "expiration", "Gold options", "2027-04"),
        (31, "quarter_end", None, None),
    ]


@pytest.mark.parametrize(
    ("day", "contract", "month"),
    [
        (date(2027, 1, 8), "EUR options", "2027-01"),
        (date(2027, 1, 8), "GBP options", "2027-01"),
        # The second Friday before 2026-04-15 is Good Friday: the expiry stays
        (date(2026, 4, 3), "EUR options", "2026-04"),
        # The second Friday before 2026-07-15 holds Independence Day: the day before
        (date(2026, 7, 2), "EUR options", "2026-07"),
        (date(2027, 3, 15), "EUR futures", "2027-03"),
        (date(2027, 2, 24), "Gold futures", "2027-02"),
        (date(2027, 1, 26), "Gold options", "2027-02"),
        # 2027-12-31 is a business day
        (date(2027, 12, 29), "Gold futures", "2027-12"),
        (date(2027, 12, 28), "Gold options", "2028-01"),
    ],
)
def test_rm_ac5_an_expiration_falls_on_its_day(day: date, contract: str, month: str) -> None:
    assert expiry(day, contract) == month


@pytest.mark.parametrize(
    ("day", "kind", "label"),
    [
        (date(2027, 3, 31), "quarter_end", "quarter end"),
        (date(2027, 6, 30), "half_year_end", "half-year end"),
        (date(2027, 9, 30), "quarter_end", "quarter end"),
        (date(2027, 12, 31), "year_end", "year end"),
    ],
)
def test_rm_ac5_a_period_ends_on_its_last_business_day(day: date, kind: str, label: str) -> None:
    ends = [d for d in rule_dates(day, day) if d.kind != "expiration"]

    assert ends == [MarketDate(day, kind, label)]  # type: ignore[arg-type]


def test_rm_ac5_a_stored_holiday_is_a_market_date_with_its_currency() -> None:
    def event(impact: str, title: str) -> CalendarEvent:
        return CalendarEvent(date(2027, 1, 18), None, "all_day", "USD", impact, title, None, None)  # type: ignore[arg-type]

    [got] = holiday_dates([event("holiday", "Bank Holiday"), event("high", "Vote")])

    assert market_date_fields(got) == {
        "date": "2027-01-18",
        "kind": "holiday",
        "label": "Bank Holiday",
        "currency": "USD",
    }


def test_rm_ac5_an_expiration_is_given_with_its_contract_and_month() -> None:
    [got] = [d for d in rule_dates(date(2027, 2, 24), date(2027, 2, 24))]

    assert market_date_fields(got) == {
        "date": "2027-02-24",
        "kind": "expiration",
        "label": "Gold futures expiry",
        "contract": "Gold futures",
        "contract_month": "2027-02",
    }


def test_rm_ac6_the_us_holidays_of_a_year() -> None:
    assert sorted(us_holidays(2027)) == [
        date(2027, 1, 1),
        date(2027, 1, 18),
        date(2027, 2, 15),
        date(2027, 3, 26),  # Easter Sunday is 28 March
        date(2027, 5, 31),
        date(2027, 6, 18),  # 19 June is a Saturday
        date(2027, 7, 5),  # 4 July is a Sunday
        date(2027, 9, 6),
        date(2027, 11, 25),
        date(2027, 12, 24),  # 25 December is a Saturday
    ]


def test_rm_ac6_new_year_on_a_sunday_moves_and_on_a_saturday_does_not() -> None:
    assert not business_day(date(2023, 1, 2))
    assert business_day(date(2027, 12, 31))
    assert date(2027, 12, 31) not in us_holidays(2027) | us_holidays(2028)


def test_rm_ac6_a_weekend_is_no_business_day() -> None:
    assert [business_day(date(2027, 1, n)) for n in (8, 9, 10)] == [True, False, False]
