"""News warnings as pure rules: which events count, their groups, due times, windows and facts
(`A3-reminders` AC-11 to AC-13, AC-16, AC-17, AC-20)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from assistant.domain.accounts import Position
from assistant.domain.calendar import CalendarEvent, CalendarState, Impact
from assistant.domain.challenge import NewsRestriction
from assistant.domain.news import (
    NewsAccount,
    due_time,
    missed_events,
    news_bundle,
    news_failed_text,
    next_group,
    qualifies,
    window,
)

CURRENCIES = ("USD", "EUR", "GBP")


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, 10, hour, minute, tzinfo=UTC)


def event(
    when: datetime | None, currency: str | None = "USD", title: str = "CPI m/m", impact="high"
) -> CalendarEvent:
    level: Impact = impact
    mark = "tentative" if when is None else None
    return CalendarEvent(date(2026, 3, 10), when, mark, currency, level, title, "0.3%", "0.2%")


@pytest.mark.parametrize(
    ("given", "symbols", "counts"),
    [
        (event(at(12)), [], True),
        (event(at(12), impact="medium"), [], False),
        (event(None), [], False),  # no time
        (event(at(12), currency=None), ["USDJPY"], False),
        (event(at(12), currency="JPY"), [], False),
        (event(at(12), currency="JPY"), ["usdjpy-T"], True),  # spec 6.8
        (event(at(12), currency="JPY"), ["EURUSD"], False),
    ],
)
def test_rm_ac11_what_qualifies(given: CalendarEvent, symbols: list[str], counts: bool) -> None:
    assert qualifies(given, CURRENCIES, symbols) is counts


def test_rm_ac12_a_group_is_the_earliest_uncovered_event_and_those_within_an_hour() -> None:
    done = event(at(11), title="Done")
    first = event(at(12), title="NFP")
    same = event(at(12), title="Unemployment Rate")
    edge = event(at(13), currency="EUR", title="At 60 min")
    later = event(at(13, 1), title="At 61 min")
    covered = {("USD", "Done", at(11))}

    events = [later, edge, done, first, same]

    assert next_group(events, covered, at(11, 59)) == [first, same, edge]


def test_rm_ac12_an_event_stored_twice_counts_once_and_none_left_gives_none() -> None:
    first = event(at(12))
    assert next_group([first, event(at(12))], set(), at(11)) == [first]
    assert next_group([first], {("USD", "CPI m/m", at(12))}, at(11)) == []


def test_rm_ac12_a_group_starts_at_the_earliest_event_that_has_not_started() -> None:
    begun = event(at(12), title="Begun")
    first = event(at(12, 50), title="First")
    later = event(at(13, 45), title="More than 60 min after the begun one")
    events = [later, first, begun, begun]

    assert next_group(events, set(), at(11, 59)) == [begun, first]
    assert next_group(events, set(), at(12)) == [first, later]
    assert missed_events(events, set(), at(11, 59)) == []
    assert missed_events(events, set(), at(12)) == [begun]
    assert missed_events(events, {("USD", "Begun", at(12))}, at(12)) == []


@pytest.mark.parametrize(
    ("lead", "restrictions", "due"),
    [
        (30, [], at(11, 30)),
        (30, [None], at(11, 30)),
        (30, [(2, 2)], at(11, 30)),  # 7 min before is later than the lead
        (30, [(60, 0)], at(10, 55)),  # spec 6.9: 65 min before
        (30, [(2, 2), (45, 0)], at(11, 10)),  # the widest of the accounts
        (5, [(0, 30)], at(11, 55)),  # no minutes before: the lead alone
    ],
)
def test_rm_ac13_the_due_time_is_the_earlier_of_the_lead_and_each_window(
    lead: int, restrictions: list[tuple[int, int] | None], due: datetime
) -> None:
    rules = [
        None if r is None else NewsRestriction(minutes_before=r[0], minutes_after=r[1])
        for r in restrictions
    ]
    group = [event(at(12)), event(at(12, 45))]
    assert due_time(group, lead, rules) == due


def test_rm_ac17_the_window_runs_from_the_first_event_to_the_last() -> None:
    group = [event(at(12)), event(at(12, 45))]
    restriction = NewsRestriction(minutes_before=2, minutes_after=5)
    assert window(group, restriction) == (at(11, 58), at(12, 50))


POSITION = Position(
    symbol="EURUSD",
    side="buy",
    volume=Decimal("0.10"),
    opened=at(9, 15),
    open_price=Decimal("1.08"),
    profit=Decimal("-12.5"),
)


def bundle() -> dict[str, Any]:
    accounts = [
        NewsAccount(
            "11",
            "Demo <11>",
            at(11),
            (POSITION,),
            "USD",
            NewsRestriction(minutes_before=2, minutes_after=2),
        ),
        # An unknown broker zone leaves the open time in broker time, and there is no currency
        NewsAccount(
            "12",
            None,
            None,
            (Position("XAUUSD", "sell", Decimal("1"), datetime(2026, 3, 10, 10, 0)),),
            None,
            None,
        ),
    ]
    state = CalendarState(at(6), at(23))
    return news_bundle(at(11, 30), "Europe/Kyiv", [event(at(12))], state, accounts)


def test_rm_ac16_the_bundle_holds_exactly_these_facts() -> None:
    assert bundle() == {
        "send_time": "2026-03-10T11:30:00Z",
        "time_zone": "Europe/Kyiv",
        "events": [
            {
                "time": "2026-03-10T12:00:00Z",
                "date": "2026-03-10",
                "currency": "USD",
                "impact": "high",
                "title": "CPI m/m",
                "forecast": "0.3%",
                "previous": "0.2%",
                "mark": None,
            }
        ],
        "last_fetch": "2026-03-10T06:00:00Z",
        "accounts": [
            {
                "account_id": "11",
                "name": "Demo <11>",
                "updated": "2026-03-10T11:00:00Z",
                "positions": [
                    {
                        "symbol": "EURUSD",
                        "side": "buy",
                        "volume": "0.10",
                        "opened": "2026-03-10T09:15:00Z",
                        "profit": "-12.50 USD",
                    }
                ],
                "no_trade_window": {
                    "start": "2026-03-10T11:58:00Z",
                    "end": "2026-03-10T12:02:00Z",
                },
            },
            {
                "account_id": "12",
                "name": "not provided",
                "updated": None,
                "positions": [
                    {
                        "symbol": "XAUUSD",
                        "side": "sell",
                        "volume": "1",
                        "opened": "2026-03-10T10:00:00",
                        "profit": "not provided",
                    }
                ],
                "no_trade_window": None,
            },
        ],
    }


def test_rm_ac20_the_notice_lists_events_positions_and_windows() -> None:
    # Europe/Kyiv is UTC+02:00 on 10 March
    assert news_failed_text(bundle(), "en", ZoneInfo("Europe/Kyiv")) == (
        "The news warning could not be written. Here are its facts.\n"
        "High-impact events:\n"
        "- 2026-03-10 14:00 (UTC+02:00): USD, CPI m/m\n"
        "Account Demo \u203911\u203a, open positions (Myfxbook's update time: "
        "2026-03-10 13:00 (UTC+02:00)):\n"
        "- EURUSD: buy 0.10 lots, floating -12.50 USD\n"
        "No-trade window: 2026-03-10 13:58 (UTC+02:00) to 2026-03-10 14:02 (UTC+02:00).\n"
        "Account not provided, open positions (Myfxbook's update time: not provided):\n"
        "- XAUUSD: sell 1 lots, floating not provided\n"
        "No news restriction."
    )


def test_rm_ac20_the_notice_is_written_in_russian() -> None:
    nothing = NewsAccount("11", "Demo", at(11), (), "USD", None)
    facts = news_bundle(at(11, 30), "UTC", [event(at(12))], CalendarState(None, None), [nothing])
    assert news_failed_text(facts, "ru", ZoneInfo("UTC")) == (
        "Не удалось написать предупреждение о новостях. Вот его данные.\n"
        "События высокой важности:\n"
        "- 2026-03-10 12:00 (UTC+00:00): USD, CPI m/m\n"
        "Счёт Demo, открытые позиции (время обновления Myfxbook: 2026-03-10 11:00 "
        "(UTC+00:00)):\n"
        "- нет\n"
        "Ограничения на новости нет."
    )


def test_rm_ac16_a_trader_with_no_account_gets_the_events_alone() -> None:
    later = event(at(12) + timedelta(minutes=30), title="FOMC")
    facts = news_bundle(at(11, 30), "UTC", [event(at(12)), later], CalendarState(None, None), [])
    assert (facts["accounts"], facts["last_fetch"]) == ([], None)
    assert [e["title"] for e in facts["events"]] == ["CPI m/m", "FOMC"]
