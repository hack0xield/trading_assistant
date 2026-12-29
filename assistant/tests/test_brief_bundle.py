"""Gathering a brief's calendar and runs (`A3-morning-brief` AC-11 to AC-15, AC-17, AC-18), from
the real store and the fake `backtester`."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from fakes import FakeBacktester

from assistant.adapters.store import Store
from assistant.app.briefs import gather_brief
from assistant.app.ports import BacktesterError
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
