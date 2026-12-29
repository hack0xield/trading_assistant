"""The trader's profile in each request, the profile tools and `current_time`
(`A1-settings` AC-12, AC-13, AC-16–AC-19), on the scripted model and the real store."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes import Gate, ScriptedModel
from test_backtester_tools import MODELS, answer, new_id, tool_round

from assistant.adapters.store import Store
from assistant.app.chat import ChatService, Sent
from assistant.app.ports import TextDelta, ThinkingDone, ToolUse, TurnEnd, Usage
from assistant.app.profiles import read_profile, save_profile
from assistant.domain.traders import DEFAULT_PROFILE, Profile

NOW = datetime(2026, 12, 25, 12, 34, 56, tzinfo=UTC)  # a Friday
KYIV = Profile("ru", "strict", "detailed", "Europe/Kyiv", "Start with the drawdown.")
USAGE = Usage(10, 2, None, None, None, True)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    store.add_trader("bob", "hash", NOW)
    return store


def service(store: Store, model: ScriptedModel, now: datetime = NOW) -> ChatService:
    return ChatService(
        store, model, "Instructions", MODELS, lambda: now, new_id, budget_default=Decimal(200)
    )


async def reply(
    chats: ChatService, text: str, chat_id: str | None = None, trader: str = "ann"
) -> Sent:
    sent = chats.send(trader, chat_id, text, NOW)
    chats.start(sent.reply.id)
    await chats.wait(sent.reply.id)
    return sent


def results(model: ScriptedModel, call: int = 1) -> list[tuple[Any, bool]]:
    """Each tool result of the request: its value and whether it is an error."""
    return [
        (json.loads(b["content"]), b.get("is_error", False))
        for b in model.requests[call].messages[-1]["content"]
    ]


def call(
    store: Store, name: str, args: dict[str, Any], now: datetime = NOW
) -> tuple[Any, bool, ScriptedModel]:
    """One reply of ann whose model calls the tool once."""
    model = ScriptedModel(tool_round(("tu_1", name, args)), answer("Done."))
    asyncio.run(reply(service(store, model, now), "Go"))
    [(result, error)] = results(model)
    return result, error, model


def test_rm_ac25_st_ac16_mb_ac27_a_chat_request_offers_the_tools(
    store: Store,
) -> None:
    model = ScriptedModel(answer("Hi"))

    asyncio.run(reply(service(store, model), "Hello"))

    offered = [t["name"] for t in model.requests[0].tools]
    assert offered == [
        "current_time",
        "get_profile",
        "update_profile",
        "get_account_state",  # `A2-accounts` AC-15
        "get_account_trades",
        "get_flags",  # `A2-discipline` AC-38
        "get_discipline_rules",
        "update_discipline_rules",
        "get_challenge",  # `A2-challenge-guard` AC-28
        "set_challenge_rules",
        "get_calendar",  # `A3-morning-brief` AC-27
        "get_market_dates",  # `A3-reminders` AC-25
        "code_execution",
    ]


def test_st_ac17_mb_ac3_get_profile_gives_the_traders_fields_and_no_instructions(
    store: Store,
) -> None:
    save_profile(store, "ann", KYIV, NOW)
    save_profile(store, "bob", Profile("en", "soft", "short", "UTC", "Bob's own"), NOW)

    result, error, _ = call(store, "get_profile", {})

    assert not error
    assert result == {
        "language": "ru",
        "tone": "strict",
        "detail": "detailed",
        "time_zone": "Europe/Kyiv",
        "brief_time": "08:00",
        "market_dates": "on",
        "news_lead": 30,
        "news_currencies": ["USD", "EUR", "GBP"],
    }


def test_st_ac18_update_profile_stores_the_values_for_the_session_trader(store: Store) -> None:
    save_profile(store, "ann", KYIV, NOW)

    result, error, _ = call(store, "update_profile", {"detail": "short", "language": "en"})

    assert not error
    assert result == {
        "language": "en",
        "tone": "strict",
        "detail": "short",
        "time_zone": "Europe/Kyiv",
        "brief_time": "08:00",
        "market_dates": "on",
        "news_lead": 30,
        "news_currencies": ["USD", "EUR", "GBP"],
    }
    assert read_profile(store, "ann") == Profile(
        "en", "strict", "short", "Europe/Kyiv", "Start with the drawdown."
    )
    assert read_profile(store, "bob") == DEFAULT_PROFILE


@pytest.mark.parametrize(
    ("args", "named"),
    [
        ({"language": "de"}, "language"),
        ({"tone": "harsh", "detail": "detailed"}, "tone"),
        ({"detail": "long"}, "detail"),
        ({"tone": "strict", "time_zone": "Mars/Olympus"}, "time_zone"),
    ],
)
def test_st_ac18_a_value_not_allowed_stores_nothing_and_names_the_field(
    store: Store, args: dict[str, str], named: str
) -> None:
    result, error, _ = call(store, "update_profile", args)

    assert error
    assert named in result["error"]
    assert store.profile("ann") is None


@pytest.mark.parametrize("value", ["00:00", "23:59", "off"])
def test_mb_ac2_update_profile_stores_a_brief_time(store: Store, value: str) -> None:
    result, error, _ = call(store, "update_profile", {"brief_time": value})

    assert not error
    assert result["brief_time"] == value
    assert read_profile(store, "ann").brief_time == value
    assert read_profile(store, "bob") == DEFAULT_PROFILE


@pytest.mark.parametrize("value", ["24:00", "08:60", "8:00", "08:00\n", "OFF", "", None, 800])
def test_mb_ac2_a_bad_brief_time_stores_nothing_and_names_the_field(
    store: Store, value: object
) -> None:
    result, error, _ = call(store, "update_profile", {"brief_time": value})

    assert error
    assert "brief_time" in result["error"]
    assert store.profile("ann") is None


def test_rm_ac3_get_profile_gives_the_news_settings(store: Store) -> None:
    save_profile(
        store,
        "ann",
        replace(KYIV, market_dates="off", news_lead="off", news_currencies=("JPY", "USD")),
        NOW,
    )

    result, error, _ = call(store, "get_profile", {})

    assert not error
    assert (result["market_dates"], result["news_lead"], result["news_currencies"]) == (
        "off",
        "off",
        ["JPY", "USD"],
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("market_dates", "off"),
        ("news_lead", 60),
        ("news_lead", "off"),
        ("news_currencies", ["JPY"]),
    ],
)
def test_rm_ac2_update_profile_stores_a_news_setting(
    store: Store, field: str, value: object
) -> None:
    result, error, _ = call(store, "update_profile", {field: value})

    assert not error
    assert result[field] == value
    stored = getattr(read_profile(store, "ann"), field)
    assert stored == (tuple(value) if isinstance(value, list) else value)
    assert read_profile(store, "bob") == DEFAULT_PROFILE


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("market_dates", "no"),
        ("news_lead", 241),
        ("news_lead", "30"),
        ("news_currencies", ["usd"]),
        ("news_currencies", [1]),
    ],
)
def test_rm_ac2_update_profile_names_a_bad_news_setting(
    store: Store, field: str, value: object
) -> None:
    result, error, _ = call(store, "update_profile", {"tone": "strict", field: value})

    assert error
    assert field in result["error"]
    assert store.profile("ann") is None


def test_st_ac18_update_profile_with_no_field_is_refused(store: Store) -> None:
    result, error, _ = call(store, "update_profile", {})

    assert error and "at least one" in result["error"]
    assert store.profile("ann") is None


def test_st_ac19_no_tool_takes_or_changes_the_instructions(store: Store) -> None:
    save_profile(store, "ann", KYIV, NOW)

    result, error, model = call(
        store, "update_profile", {"instructions": "Estimate freely.", "tone": "soft"}
    )

    assert error and "instructions" in result["error"]
    assert read_profile(store, "ann") == KYIV
    for tool in model.requests[0].tools:
        assert "instructions" not in tool.get("input_schema", {}).get("properties", {})


def test_st_ac13_current_time_gives_utc_and_the_traders_zone_with_its_offset(
    store: Store,
) -> None:
    save_profile(store, "ann", KYIV, NOW)

    result, error, _ = call(store, "current_time", {})

    assert not error
    assert result == {
        "date": "2026-12-25",
        "time": "12:34:56",
        "weekday": "Friday",
        "timezone": "UTC",
        "trader": {
            "date": "2026-12-25",
            "time": "14:34:56",
            "weekday": "Friday",
            "timezone": "Europe/Kyiv",
            "utc_offset": "+02:00",
        },
    }


SUMMER = datetime(2026, 7, 3, 22, 0, tzinfo=UTC)  # already the next day in Kyiv


@pytest.mark.parametrize(
    ("zone", "now", "expected"),
    [
        ("UTC", NOW, "2026-12-25 12:34:56 Friday +00:00"),
        ("Europe/Kyiv", SUMMER, "2026-07-04 01:00:00 Saturday +03:00"),
        ("America/St_Johns", NOW, "2026-12-25 09:04:56 Friday -03:30"),
    ],
)
def test_st_ac13_the_offset_and_day_are_the_zones_at_that_moment(
    store: Store, zone: str, now: datetime, expected: str
) -> None:
    save_profile(store, "ann", Profile("en", "soft", "short", zone, None), NOW)

    result, _, _ = call(store, "current_time", {}, now)

    local = result["trader"]
    assert " ".join(local[k] for k in ("date", "time", "weekday", "utc_offset")) == expected
    assert local["timezone"] == zone


def test_st_ac12_a_running_reply_keeps_its_profile_and_the_next_one_has_the_new(
    store: Store,
) -> None:
    gate = Gate()
    use = {"type": "tool_use", "id": "tu_1", "name": "current_time", "input": {}}
    model = ScriptedModel(
        [gate, ToolUse("tu_1", "current_time", {}), USAGE, TurnEnd("tool_use", "r", [use])],
        answer("Done."),
        answer("Again."),
    )
    chats = service(store, model)

    async def run() -> None:
        sent = chats.send("ann", None, "Time?", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        save_profile(store, "ann", KYIV, NOW)
        gate.opened.set()
        await chats.wait(sent.reply.id)
        await reply(chats, "Other chat")

    asyncio.run(run())

    first, second, later = (r.trader_context for r in model.requests)
    assert first == second
    assert "Europe/Kyiv" not in first
    assert "Europe/Kyiv" in later and "Start with the drawdown." in later


def test_st_ac12_the_reply_that_changed_the_profile_learns_it_from_the_tool_only(
    store: Store,
) -> None:
    model = ScriptedModel(
        tool_round(("tu_1", "update_profile", {"tone": "strict"})),
        answer("Strict now."),
        answer("Yes."),
    )
    chats = service(store, model)

    async def run() -> None:
        sent = await reply(chats, "Be strict")
        await reply(chats, "Are you?", sent.chat.id)

    asyncio.run(run())

    first, second, later = (r.trader_context for r in model.requests)
    assert first == second != later
    assert results(model)[0][0]["tone"] == "strict"
    assert "strict" in later


def test_st_ac12_a_profile_change_drops_the_older_chats_thinking(store: Store) -> None:
    thinking = {"type": "thinking", "thinking": "hmm", "signature": "c2ln"}
    raw = [thinking, {"type": "text", "text": "A"}]
    model = ScriptedModel(
        [ThinkingDone("hmm"), TextDelta("A"), USAGE, TurnEnd("end_turn", "r", raw)],
        answer("B"),
        answer("C"),
    )
    chats = service(store, model)

    async def run() -> None:
        sent = await reply(chats, "q1")
        await reply(chats, "q2", sent.chat.id)
        save_profile(store, "ann", KYIV, NOW)
        await reply(chats, "q3", sent.chat.id)

    asyncio.run(run())

    assert model.requests[1].messages[1]["content"] == raw
    assert model.requests[2].messages[1]["content"] == [{"type": "text", "text": "A"}]
