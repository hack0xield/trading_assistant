"""Gathering a brief's calendar and runs (`A3-morning-brief` AC-11 to AC-15, AC-17, AC-18), from
the real store and the fake `backtester`."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import jsonschema
import pytest
from fakes import FakeBacktester

from assistant.adapters.store import Store
from assistant.app.briefs import gather_brief
from assistant.app.ports import BacktesterError
from assistant.domain.briefs import brief_failed_text
from assistant.domain.calendar import CalendarEvent, SourceWeek
from assistant.domain.traders import Profile

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "backtester" / "contract" / "v1.json").read_text()
)
DAY = date(2026, 3, 10)  # a Tuesday
SEND = datetime(2026, 3, 10, 6, 0, tzinfo=UTC)
PREVIOUS = datetime(2026, 3, 9, 6, 0, 30, tzinfo=UTC)  # the brief of Monday


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", SEND)
    store.set_profile("ann", Profile("ru", "soft", "short", "Europe/Kyiv", None), PREVIOUS)
    return store


def row(run_id: str, mode: str = "live", status: str = "running") -> dict[str, Any]:
    return {
        "run_id": run_id,
        "created_utc": "2026-03-01T00:00:00Z",
        "type": "sample_ma_cross",
        "strategy": "a",
        "symbol": "XAUUSD",
        "timeframe": "H1",
        "first_day": "2026-03-01",
        "last_day": "2026-03-10",
        "requester": "admin",
        "trades": 9,
        "net_usd": 40.0,
        "link": f"https://bt.example/runs/{run_id}",
        "mode": mode,
        "status": status,
        "position": None,
        "open_positions": None,
        "terminal_off_since": None,
        "stop_requested": None,
    }


def listed(*rows: dict[str, Any], total: int | None = None) -> dict[str, Any]:
    return {"runs": list(rows), "total": len(rows) if total is None else total}


def summary(run_id: str, mode: str = "live") -> dict[str, Any]:
    metrics = dict.fromkeys(
        CONTRACT["paths"]["/api/v1/runs/{run_id}/summary"]["get"]["responses"]["200"]["content"][
            "application/json"
        ]["schema"]["properties"]["metrics"]["required"]
    )
    return {
        "run_id": run_id,
        "link": None,
        "type": "sample_ma_cross",
        "strategy": "a",
        "symbol": "XAUUSD",
        "timeframes": ["H1"],
        "from": "2026-03-01",
        "to": "2026-03-10",
        "requester": "admin",
        "created_utc": "2026-03-01T00:00:00Z",
        "mode": mode,
        "status": "running",
        "tier": "untested",
        "metrics": metrics,
        "warnings": 0,
        "short_history": False,
        "params": None,
        "since": {
            "from": "2026-03-09T06:00:30Z",
            "trades": 2,
            "net_usd": -12.5,
            "position": {
                "side": "long",
                "volume": 0.1,
                "price": 2650,
                "floating_usd": 3,
                "as_of": "2026-03-10T05:00:00Z",
            },
            "open_positions": None,
            "signals": 3,
            "orders_rejected": 1,
            "outages": 0,
        },
    }


def gather(store: Store, fake: FakeBacktester) -> dict[str, Any]:
    return asyncio.run(gather_brief(store, fake, "ann", DAY, SEND))


def event(at: datetime | None, title: str, impact: str = "high", day: date = DAY) -> CalendarEvent:
    mark = None if at is not None else "all_day"
    return CalendarEvent(day, at, mark, "USD", impact, title, None, None)


def calendar(store: Store, *events: CalendarEvent, end: datetime | None = None) -> None:
    start = datetime(2026, 3, 8, tzinfo=UTC)
    week = SourceWeek(start, end or datetime(2026, 3, 15, tzinfo=UTC), list(events))
    store.replace_calendar([week], PREVIOUS)


def test_the_fake_answers_are_the_contracts() -> None:
    def check(path: str, answer: dict[str, Any]) -> None:
        responses = CONTRACT["paths"][path]["get"]["responses"]["200"]
        jsonschema.validate(answer, responses["content"]["application/json"]["schema"])

    check("/api/v1/runs", listed(row("R1"), row("R2", "signal", "failed")))
    check("/api/v1/runs/{run_id}/summary", summary("R1"))


def test_mb_ac11_the_calendar_is_read_from_the_store(store: Store) -> None:
    calendar(
        store,
        event(None, "Bank holiday", "holiday"),
        event(datetime(2026, 3, 10, 5, 59, tzinfo=UTC), "Before the send"),
        event(datetime(2026, 3, 10, 12, 30, tzinfo=UTC), "CPI"),
        event(datetime(2026, 3, 11, 5, 59, tzinfo=UTC), "Next morning", day=date(2026, 3, 11)),
        event(datetime(2026, 3, 11, 6, 0, tzinfo=UTC), "A day on", day=date(2026, 3, 11)),
    )
    part = gather(store, FakeBacktester())["calendar"]
    assert [e["title"] for e in part["events"]] == ["CPI", "Next morning"]
    assert [e["title"] for e in part["holidays"]] == ["Bank holiday"]
    assert part["last_fetch"] == "2026-03-09T06:00:30Z"
    assert "not_covered" not in part


def test_mb_ac12_a_range_short_of_the_window_is_said(store: Store) -> None:
    calendar(store, end=datetime(2026, 3, 11, tzinfo=UTC))
    part = gather(store, FakeBacktester())["calendar"]
    assert part["not_covered"] == {
        "last_fetch": "2026-03-09T06:00:30Z",
        "covered_until": "2026-03-11T00:00:00Z",
    }


def test_mb_ac13_the_runs_are_listed_in_three_reads(store: Store) -> None:
    store.add_brief("ann", date(2026, 3, 9), PREVIOUS, {})
    fake = FakeBacktester(
        lists={
            "running": listed(row("R1"), row("R2", "signal")),
            # R1 stopped between the two reads; a done backtest is never a brief's
            "live": listed(row("R1", status="stopped"), row("R3", status="failed")),
            "signal": listed(row("R4", "signal", "stopped"), row("B1", "backtest", "done")),
        },
        summaries={i: summary(i) for i in ("R1", "R2", "R3", "R4")},
    )
    runs = gather(store, fake)["runs"]["runs"]
    assert [c[1] for c in fake.calls if c[0] == "list_runs"] == [
        {"running": "true", "limit": "200"},
        {"mode": "live", "running": "false", "from": "2026-03-09", "limit": "200"},
        {"mode": "signal", "running": "false", "from": "2026-03-09", "limit": "200"},
    ]
    assert [(r["run_id"], r["mode"], r["status"]) for r in runs] == [
        ("R1", "live", "running"),
        ("R2", "signal", "running"),
        ("R3", "live", "failed"),
        ("R4", "signal", "stopped"),
    ]
    assert runs[0]["link"] == "https://bt.example/runs/R1?lang=ru"
    assert (runs[0]["strategy"], runs[0]["symbol"]) == ("a", "XAUUSD")


def test_mb_ac14_each_run_has_its_figures_since(store: Store) -> None:
    store.add_brief("ann", date(2026, 3, 9), PREVIOUS, {})
    fake = FakeBacktester(lists={"running": listed(row("R1"))}, summaries={"R1": summary("R1")})
    [run] = gather(store, fake)["runs"]["runs"]
    assert [c[1] for c in fake.calls if c[0] == "run_summary"] == [
        {"run_id": "R1", "since": PREVIOUS}
    ]
    assert run["figures"] == {
        "trades": 2,
        "net_usd": "-12.50",
        "signals": 3,
        "orders_rejected": 1,
        "outages": 0,
        "position": {
            "side": "long",
            "volume": 0.1,
            "price": 2650.0,
            "floating_usd": "+3.00",
            "as_of": "2026-03-10T05:00:00Z",
        },
        "open_positions": None,
    }


def test_mb_ac15_a_first_brief_reads_the_runs_of_the_last_day(store: Store) -> None:
    store.skip_brief("ann", date(2026, 3, 9), PREVIOUS)  # a skipped brief was not sent
    fake = FakeBacktester()
    assert gather(store, fake)["runs"]["since"] == "2026-03-09T06:00:00Z"


@pytest.mark.parametrize(
    "answer",
    [
        BacktesterError("HTTP 503", 503),
        {"runs": "none", "total": 0},
        listed(row("R9", status="stopped"), total=201),
    ],
)
def test_mb_ac17_a_failed_list_read_gives_no_runs(store: Store, answer: Any) -> None:
    calendar(store, event(datetime(2026, 3, 10, 12, 30, tzinfo=UTC), "CPI"))
    fake = FakeBacktester(lists={"running": listed(row("R1")), "signal": answer})
    bundle = gather(store, fake)
    assert (bundle["runs"]["available"], bundle["runs"]["runs"]) == (False, [])
    assert [e["title"] for e in bundle["calendar"]["events"]] == ["CPI"]
    assert [c for c in fake.calls if c[0] == "run_summary"] == []


def test_mb_ac18_a_summary_not_read_leaves_the_other_figures(store: Store) -> None:
    broken = summary("R2")
    broken["since"]["trades"] = "2"
    none = summary("R3")
    none["since"] = None
    fake = FakeBacktester(
        lists={"running": listed(*(row(i) for i in ("R1", "R2", "R3", "R4")))},
        summaries={"R2": broken, "R3": none, "R4": summary("R4")},  # none of R1: 404
    )
    runs = gather(store, fake)["runs"]["runs"]
    assert [(r["run_id"], r.get("unavailable", False)) for r in runs] == [
        ("R1", True),
        ("R2", True),
        ("R3", True),
        ("R4", False),
    ]
    assert runs[0]["figures"] is None and runs[3]["figures"]["trades"] == 2


# Market dates (`A3-reminders` AC-7, AC-8). 8 January 2027 is a Friday, the EUR and GBP options
# expiry of table 5.1; the next weekday is Monday 11 January.

THURSDAY, FRIDAY = date(2027, 1, 7), date(2027, 1, 8)


def holiday(day: date, title: str) -> CalendarEvent:
    return CalendarEvent(day, None, "all_day", "USD", "holiday", title, None, None)


def market_bundle(store: Store, day: date, until: datetime | None) -> dict[str, Any]:
    if until is not None:
        holidays = [
            holiday(date(2027, 1, 8), "Friday's holiday"),
            holiday(date(2027, 1, 11), "Monday's holiday"),
            holiday(date(2027, 1, 12), "Tuesday's holiday"),
        ]
        week = SourceWeek(datetime(2027, 1, 3, tzinfo=UTC), until, holidays)
        store.replace_calendar([week], PREVIOUS)
    send = datetime.combine(day, SEND.timetz())
    return asyncio.run(gather_brief(store, FakeBacktester(), "ann", day, send))


def expiries(day: str) -> list[dict[str, str]]:
    return [
        {
            "date": day,
            "kind": "expiration",
            "label": f"{contract} expiry",
            "contract": contract,
            "contract_month": "2027-01",
        }
        for contract in ("EUR options", "GBP options")
    ]


def test_rm_ac7_fridays_brief_holds_the_market_dates_up_to_monday(store: Store) -> None:
    got = market_bundle(store, FRIDAY, datetime(2027, 1, 17, tzinfo=UTC))

    assert got["market_dates"] == {
        "dates": [
            *expiries("2027-01-08"),
            {
                "date": "2027-01-11",
                "kind": "holiday",
                "label": "Monday's holiday",
                "currency": "USD",
            },
        ]
    }
    assert [e["title"] for e in got["calendar"]["holidays"]] == ["Friday's holiday"]


def test_rm_ac7_the_day_before_a_market_date_names_it(store: Store) -> None:
    got = market_bundle(store, THURSDAY, datetime(2027, 1, 17, tzinfo=UTC))

    dates = got["market_dates"]["dates"]
    assert [d["date"] for d in dates] == ["2027-01-08"] * 3  # the holiday and both expiries


@pytest.mark.parametrize(
    ("until", "note"),
    [
        (datetime(2027, 1, 11, 23, tzinfo=UTC), {"not_known_after": "2027-01-11T23:00:00Z"}),
        (datetime(2027, 1, 12, tzinfo=UTC), {}),
        (None, {"not_known_after": None}),
    ],
)
def test_rm_ac7_a_range_that_ends_before_the_last_date_is_over_is_said(
    store: Store, until: datetime | None, note: dict[str, Any]
) -> None:
    part = market_bundle(store, FRIDAY, until)["market_dates"]

    assert {k: v for k, v in part.items() if k != "dates"} == note


def test_rm_ac8_market_dates_off_leaves_the_part_out(store: Store) -> None:
    off = Profile("ru", "soft", "short", "Europe/Kyiv", None, market_dates="off")
    store.set_profile("ann", off, PREVIOUS)

    got = market_bundle(store, FRIDAY, None)

    assert "market_dates" not in got


@pytest.mark.parametrize(
    ("language", "lines"),
    [
        (
            "en",
            [
                "Market dates:",
                "- 2027-01-08: EUR options expiry, contract month 2027-01",
                "- 2027-01-08: GBP options expiry, contract month 2027-01",
                "- 2027-01-11: USD: holiday: Monday's holiday",
            ],
        ),
        (
            "ru",
            [
                "Рыночные даты:",
                "- 2027-01-08: экспирация: опционы EUR, контрактный месяц 2027-01",
                "- 2027-01-08: экспирация: опционы GBP, контрактный месяц 2027-01",
                "- 2027-01-11: USD: праздник: Monday's holiday",
            ],
        ),
    ],
)
def test_rm_ac7_the_notice_lists_the_market_dates(
    store: Store, language: str, lines: list[str]
) -> None:
    bundle = market_bundle(store, FRIDAY, datetime(2027, 1, 17, tzinfo=UTC))

    got = brief_failed_text(bundle, language, ZoneInfo("Europe/Kyiv")).splitlines()

    at = got.index(lines[0])
    assert got[at : at + len(lines)] == lines


def test_rm_ac7_the_notice_says_where_the_known_holidays_end(store: Store) -> None:
    # The 24 h of the calendar part are covered, Monday is not
    bundle = market_bundle(store, FRIDAY, datetime(2027, 1, 9, 12, tzinfo=UTC))

    got = brief_failed_text(bundle, "en", ZoneInfo("Europe/Kyiv"))

    assert "Market holidays after 2027-01-09 14:00 (UTC+02:00) are not known." in got
