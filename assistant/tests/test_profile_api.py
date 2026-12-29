"""The Settings and model choice routes (`A1-settings` AC-4–AC-8, AC-23, AC-26, AC-29)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fakes import ScriptedModel
from test_chat_api import Service, answer, running

from assistant.adapters.store import Store
from assistant.app.ports import ModelFailed

SONNET, OPUS = "claude-sonnet-5-6", "claude-opus-5-6"
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
DEFAULTS = {
    "language": "en",
    "tone": "soft",
    "detail": "short",
    "time_zone": "UTC",
    "instructions": "",
    "brief_time": "08:00",
    "market_dates": "on",
    "news_lead": 30,
    "news_currencies": ["USD", "EUR", "GBP"],
}
FORM = {
    "language": "ru",
    "tone": "strict",
    "detail": "detailed",
    "time_zone": "Europe/Kyiv",
    "instructions": "Answer in bullet points.",
    "brief_time": "off",
    "market_dates": "off",
    "news_lead": 60,
    "news_currencies": ["JPY", "USD"],
}


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "assistant.sqlite3"


def test_st_ac4_the_time_zones_are_listed_by_name_with_todays_offset(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")

        zones = (await anna.get("/api/time-zones")).json()

        names = [zone["name"] for zone in zones]
        assert names == sorted(names) and "localtime" not in names
        offsets = {zone["name"]: zone["offset"] for zone in zones}
        # The service's day is 10 January
        assert offsets["Europe/Kyiv"] == "+02:00"
        assert offsets["America/St_Johns"] == "-03:30"
        assert offsets["UTC"] == "+00:00"

    running(db, ScriptedModel(), scenario)


def test_st_ac5_a_save_stores_the_whole_form_for_that_trader(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        assert (await anna.get("/api/profile")).json() == DEFAULTS

        response = await anna.client.put("/api/profile", json=FORM)

        assert (response.status_code, response.json()) == (200, FORM)
        assert (await anna.get("/api/profile")).json() == FORM
        blank = {**FORM, "instructions": " \n "}
        response = await anna.client.put("/api/profile", json=blank)
        assert response.json() == {**FORM, "instructions": ""}

    running(db, ScriptedModel(), scenario)


@pytest.mark.parametrize(
    ("change", "refusal"),
    [
        ({"instructions": "x" * 1501}, {"code": "too_long"}),  # st_ac7
        ({"language": "de"}, {"code": "invalid", "field": "language"}),
        ({"brief_time": "24:00"}, {"code": "invalid", "field": "brief_time"}),
        ({"time_zone": "Mars/Olympus"}, {"code": "invalid", "field": "time_zone"}),
    ],
    ids=["st_ac7_too_long", "language", "brief_time", "time_zone"],
)
def test_st_ac7_a_refused_save_stores_nothing(db: Path, change: dict, refusal: dict) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")

        response = await anna.client.put("/api/profile", json={**FORM, **change})

        assert (response.status_code, response.json()) == (422, refusal)
        assert Store.open(db).profile("anna") is None

    running(db, ScriptedModel(), scenario)


def test_rm_ac4_the_form_saves_an_off_lead_and_refuses_a_bad_news_value(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        off = {**FORM, "news_lead": "off"}

        response = await anna.client.put("/api/profile", json=off)

        assert (response.status_code, response.json()) == (200, off)
        assert (await anna.get("/api/profile")).json() == off
        for field, value in [
            ("market_dates", "yes"),
            ("news_lead", 4),
            ("news_currencies", ["usd"]),
        ]:
            response = await anna.client.put("/api/profile", json={**off, field: value})
            refusal = {"code": "invalid", "field": field}
            assert (response.status_code, response.json()) == (422, refusal)
        assert (await anna.get("/api/profile")).json() == off

    running(db, ScriptedModel(), scenario)


def test_st_ac29_the_routes_need_a_session_and_the_chat_apps_origin(db: Path) -> None:
    async def scenario(service: Service) -> None:
        stranger = service.browser()
        for path in ["/api/profile", "/api/models", "/api/time-zones"]:
            assert (await stranger.get(path)).status_code == 401
        anna = await service.log_in("anna")
        for path, body in [
            ("/api/profile", FORM),
            ("/api/model-choice", {"model": OPUS, "effort": "high"}),
        ]:
            response = await anna.client.put(path, json=body, headers={"Origin": "https://x.test"})
            assert response.status_code == 403
        store = Store.open(db)
        assert store.profile("anna") is None and store.model_choice("anna") is None

    running(db, ScriptedModel(), scenario)


def test_st_ac29_a_request_naming_another_trader_changes_only_the_callers(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        boris = await service.log_in("boris")

        await anna.client.put("/api/profile?trader_id=boris", json={**FORM, "trader_id": "boris"})
        choice = {"model": OPUS, "effort": "high", "trader_id": "boris"}
        await anna.client.put("/api/model-choice?trader_id=boris", json=choice)

        assert (await boris.get("/api/profile?trader_id=anna")).json() == DEFAULTS
        assert (await boris.get("/api/models?trader_id=anna")).json()["choice"] == {
            "model": SONNET,
            "effort": "medium",
        }
        assert Store.open(db).profile("boris") is None

    running(db, ScriptedModel(), scenario)


def test_st_ac23_the_choice_is_kept_per_trader_on_the_server(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        menus = (await anna.get("/api/models")).json()
        assert menus["default_model"] == SONNET and menus["default_effort"] == "medium"
        assert menus["choice"] == {"model": SONNET, "effort": "medium"}
        assert menus["models"][1] == {"id": OPUS, "name": "Opus 5.6", "efforts": EFFORTS}

        chosen = {"model": OPUS, "effort": "high"}
        response = await anna.client.put("/api/model-choice", json=chosen)

        assert (response.status_code, response.json()) == (200, chosen)
        other_device = await service.log_in("anna")
        assert (await other_device.get("/api/models")).json()["choice"] == chosen
        boris = await service.log_in("boris")
        assert (await boris.get("/api/models")).json()["choice"] == menus["choice"]

    running(db, ScriptedModel(), scenario)


def test_st_ac27_openrouter_offers_only_model_and_no_effort(db: Path) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        only = {"model": "vendor/some-model", "effort": None}

        assert (await anna.get("/api/models")).json() == {
            "models": [{"id": only["model"], "name": only["model"], "efforts": []}],
            "default_model": only["model"],
            "default_effort": None,
            "choice": only,
        }
        response = await anna.client.put("/api/model-choice", json=only)
        assert (response.status_code, response.json()) == (200, only)

    running(db, ScriptedModel(provider="openrouter", model="vendor/some-model"), scenario)


@pytest.mark.parametrize(
    "choice",
    [
        {"model": "claude-haiku-9", "effort": "medium"},
        {"model": OPUS, "effort": "extreme"},
        {"model": OPUS, "effort": None},
    ],
    ids=["model", "effort", "no_effort"],
)
def test_st_ac26_a_choice_not_offered_is_not_saved(db: Path, choice: dict) -> None:
    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")

        response = await anna.client.put("/api/model-choice", json=choice)

        assert (response.status_code, response.json()) == (422, {"code": "not_offered"})
        assert Store.open(db).model_choice("anna") is None

    running(db, ScriptedModel(), scenario)


@pytest.mark.parametrize(
    "choice",
    [{"model": "claude-haiku-9", "effort": "medium"}, {"effort": "high"}],
    ids=["model", "effort_alone"],
)
def test_st_ac26_a_message_or_retry_naming_one_not_offered_stores_nothing(
    db: Path, choice: dict
) -> None:
    model = ScriptedModel(answer("ok"))

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        response = await anna.post("/api/chats", {"text": "hi", **choice})
        assert (response.status_code, response.json()) == (422, {"code": "not_offered"})
        assert (await anna.get("/api/chats")).json() == []
        chat = await anna.new_chat("hi")
        before = (await anna.get(f"/api/chats/{chat}")).json()["messages"]
        reply = before[-1]["id"]
        # A reply to retry: a failed one
        store = Store.open(db)
        stored = store.message("anna", chat, reply)
        store.update_message("anna", replace(stored, status="failed"))

        for path, body in [
            (f"/api/chats/{chat}/messages", {"text": "more", **choice}),
            (f"/api/chats/{chat}/replies/{reply}/retry", choice),
        ]:
            response = await anna.post(path, body)
            assert (response.status_code, response.json()) == (422, {"code": "not_offered"})

        assert [m.id for m in store.messages("anna", chat)] == [m["id"] for m in before]
        assert len(model.requests) == 1

    running(db, model, scenario)


def test_st_ac22_a_message_and_a_retry_use_the_choice_they_name(db: Path) -> None:
    model = ScriptedModel(answer("a"), answer("b"), [ModelFailed("unavailable", None)], answer("c"))

    async def scenario(service: Service) -> None:
        anna = await service.log_in("anna")
        sent = (await anna.post("/api/chats", {"text": "1", "model": OPUS, "effort": "low"})).json()
        chats = service.app.state.chats
        await chats.wait(sent["reply_id"])
        chat = sent["chat"]["id"]
        for body in [
            {"text": "2", "model": OPUS, "effort": "max"},
            {"text": "3"},
        ]:
            sent = (await anna.post(f"/api/chats/{chat}/messages", body)).json()
            await chats.wait(sent["reply_id"])
        retried = await anna.post(
            f"/api/chats/{chat}/replies/{sent['reply_id']}/retry",
            {"model": OPUS, "effort": "xhigh"},
        )
        await chats.wait(retried.json()["reply_id"])

        assert [(r.model, r.effort) for r in model.requests] == [
            (OPUS, "low"),
            (OPUS, "max"),
            (SONNET, "medium"),
            (OPUS, "xhigh"),
        ]
        assert Store.open(db).model_choice("anna") is None  # a send saves no choice

    running(db, model, scenario)
