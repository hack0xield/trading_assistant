"""The model and effort of a reply (`A1-settings` AC-20–AC-28)."""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import Gate, ScriptedModel
from test_chat_turn import NOW, SINCE, UNTIL, USAGE, answer, new_id, time_round

from assistant.adapters.store import Store
from assistant.app.chat import ChatService, Sent
from assistant.app.ports import ModelFailed
from assistant.app.profiles import read_model_choice, save_model_choice
from assistant.domain.traders import ModelChoice
from assistant.domain.usage import (
    DEFAULT_EFFORT,
    Catalogue,
    ModelInfo,
    NotOffered,
    Price,
    Purpose,
    parse_models,
)

MODELS = parse_models(
    json.loads((Path(__file__).parents[1] / "config" / "prices.json").read_text())
)
FABLE, OPUS, SONNET = "claude-fable-5-2", "claude-opus-5-6", "claude-sonnet-5-6"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
ANTHROPIC = Catalogue(MODELS, SONNET, "anthropic")
OPENROUTER = Catalogue(MODELS, "deepseek/deepseek-chat", "openrouter")


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    return store


def service(store: Store, model: ScriptedModel) -> ChatService:
    return ChatService(
        store, model, "Instructions", MODELS, lambda: NOW, new_id, budget_default=Decimal(200)
    )


async def reply(
    chats: ChatService,
    text: str,
    chat_id: str | None = None,
    choice: ModelChoice | None = None,
    purpose: str = Purpose.CHAT,
) -> Sent:
    sent = chats.send("ann", chat_id, text, NOW, choice)
    chats.start(sent.reply.id, purpose)
    await chats.wait(sent.reply.id)
    return sent


def asked(model: ScriptedModel) -> list[tuple[str, str | None]]:
    return [(r.model, r.effort) for r in model.requests]


def test_st_ac20_the_menu_lists_the_priced_models_with_the_default() -> None:
    assert [(m.id, m.name) for m in ANTHROPIC.offered()] == [
        (FABLE, "Fable 5.2"),
        (OPUS, "Opus 5.6"),
        (SONNET, "Sonnet 5.6"),
    ]
    assert ANTHROPIC.default_model == SONNET


@pytest.mark.parametrize(
    ("model", "prices"),
    [
        (FABLE, ("8", "40", "0.20", "10")),
        (OPUS, ("4", "20", "0.20", "5")),
        (SONNET, ("2", "10", "0.10", "2.50")),
    ],
)
def test_st_ac20_the_price_table_holds_the_listed_prices(model: str, prices: tuple) -> None:
    assert MODELS[model].price == Price(*(Decimal(p) for p in prices))


def test_st_ac21_each_model_offers_its_effort_levels_with_medium_the_default() -> None:
    assert [m.efforts for m in ANTHROPIC.offered()] == [EFFORTS] * 3
    assert DEFAULT_EFFORT == "medium"


def test_st_ac24_a_trader_who_never_chose_gets_model_and_medium(store: Store) -> None:
    model = ScriptedModel(answer("Hi"), model=OPUS)

    asyncio.run(reply(service(store, model), "Hello"))

    assert asked(model) == [(OPUS, "medium")]


@pytest.mark.parametrize(
    ("saved", "used"),
    [
        (ModelChoice("claude-gone-1", "high"), ModelChoice(SONNET, "high")),
        (ModelChoice(OPUS, "ultra"), ModelChoice(OPUS, "medium")),
        (ModelChoice(OPUS, None), ModelChoice(OPUS, "medium")),
        (ModelChoice("claude-gone-1", "ultra"), ModelChoice(SONNET, "medium")),
    ],
)
def test_st_ac25_a_saved_value_no_longer_offered_falls_back_to_the_default(
    store: Store, saved: ModelChoice, used: ModelChoice
) -> None:
    store.set_model_choice("ann", saved, NOW)
    model = ScriptedModel(answer("Hi"))

    asyncio.run(reply(service(store, model), "Hello"))

    assert read_model_choice(store, ANTHROPIC, "ann") == used  # what the menus show
    assert asked(model) == [(used.model, used.effort)]


@pytest.mark.parametrize(
    ("efforts", "saved", "used"),
    [
        ((), "medium", None),
        ((), None, None),
        (("low", "high"), "max", "low"),
        (("low", "high"), None, "low"),
        (("low", "high"), "high", "high"),
        (("high", "medium"), "max", "medium"),
    ],
)
def test_st_ac25_resolves_an_effort_the_model_offers_or_none_for_a_model_without_efforts(
    efforts: tuple[str, ...], saved: str | None, used: str | None
) -> None:
    models = {**MODELS, OPUS: ModelInfo(OPUS, "Opus 5.6", efforts, MODELS[OPUS].price)}
    catalogue = Catalogue(models, SONNET, "anthropic")

    resolved = catalogue.resolve(ModelChoice(OPUS, saved))

    assert resolved == ModelChoice(OPUS, used)
    catalogue.check(resolved.model, resolved.effort)  # the menus accept what a reply uses


@pytest.mark.parametrize(
    ("model", "effort"),
    [("claude-gone-1", "medium"), ("claude-haiku-5-5", "low"), (OPUS, "ultra"), (OPUS, None)],
)
def test_st_ac26_a_choice_not_offered_is_refused_and_nothing_is_stored(
    store: Store, model: str, effort: str | None
) -> None:
    fake = ScriptedModel()
    chats = service(store, fake)

    with pytest.raises(NotOffered):
        chats.send("ann", None, "Hello", NOW, ModelChoice(model, effort))
    with pytest.raises(NotOffered):
        save_model_choice(store, ANTHROPIC, "ann", model, effort, NOW)

    assert store.chats("ann") == []
    assert store.model_choice("ann") is None
    assert fake.requests == []


def test_st_ac26_a_refused_retry_keeps_the_failed_reply(store: Store) -> None:
    fake = ScriptedModel([ModelFailed("unavailable", None)])
    chats = service(store, fake)
    sent = asyncio.run(reply(chats, "Hello"))
    before = store.messages("ann", sent.chat.id)

    with pytest.raises(NotOffered):
        chats.retry("ann", sent.chat.id, sent.reply.id, NOW, ModelChoice(OPUS, "ultra"))

    assert store.messages("ann", sent.chat.id) == before
    assert len(fake.requests) == 1


def test_st_ac22_the_composers_choice_is_used_over_the_stored_one(store: Store) -> None:
    save_model_choice(store, ANTHROPIC, "ann", OPUS, "high", NOW)
    model = ScriptedModel(answer("A"), [ModelFailed("unavailable", None)], answer("C"))
    chats = service(store, model)

    async def run() -> None:
        first = await reply(chats, "One")
        second = await reply(chats, "Two", first.chat.id, ModelChoice(FABLE, "low"))
        again = chats.retry("ann", first.chat.id, second.reply.id, NOW, ModelChoice(SONNET, "max"))
        chats.start(again.id)
        await chats.wait(again.id)

    asyncio.run(run())

    assert asked(model) == [(OPUS, "high"), (FABLE, "low"), (SONNET, "max")]
    assert read_model_choice(store, ANTHROPIC, "ann") == ModelChoice(OPUS, "high")


def test_st_ac22_a_retry_without_a_choice_uses_the_stored_one(store: Store) -> None:
    model = ScriptedModel([ModelFailed("unavailable", None)], answer("B"))
    chats = service(store, model)

    async def run() -> None:
        first = await reply(chats, "One")
        save_model_choice(store, ANTHROPIC, "ann", OPUS, "xhigh", NOW)
        again = chats.retry("ann", first.chat.id, first.reply.id, NOW)
        chats.start(again.id)
        await chats.wait(again.id)

    asyncio.run(run())

    assert asked(model) == [(SONNET, "medium"), (OPUS, "xhigh")]


def test_st_ac22_a_running_reply_keeps_its_model_and_effort_for_every_round(
    store: Store,
) -> None:
    save_model_choice(store, ANTHROPIC, "ann", OPUS, "high", NOW)
    gate = Gate()
    model = ScriptedModel([gate, *time_round("tu_1")], answer("Done"))
    chats = service(store, model)

    async def run() -> None:
        sent = chats.send("ann", None, "Time?", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        save_model_choice(store, ANTHROPIC, "ann", FABLE, "low", NOW)
        gate.opened.set()
        await chats.wait(sent.reply.id)

    asyncio.run(run())

    assert asked(model) == [(OPUS, "high")] * 2
    entries = store.usage(SINCE, UNTIL)
    assert [e.model for e in entries] == [OPUS, OPUS]
    # 1000 * 4 + 200 * 20 + 3000 * 0.20 + 400 * 5 = 10600 USD per million
    assert (USAGE.input, [e.cost_usd for e in entries]) == (1000, [Decimal("0.0106")] * 2)


@pytest.mark.parametrize("purpose", [Purpose.ALERT, Purpose.BRIEF, Purpose.EVAL])
def test_st_ac28_a_reply_that_is_not_chat_uses_the_default(store: Store, purpose: Purpose) -> None:
    save_model_choice(store, ANTHROPIC, "ann", OPUS, "high", NOW)
    model = ScriptedModel(answer("Brief"))

    asyncio.run(reply(service(store, model), "Go", purpose=purpose))

    assert asked(model) == [(SONNET, "medium")]


def test_st_ac27_on_openrouter_only_model_is_offered_with_no_efforts() -> None:
    [only] = OPENROUTER.offered()
    assert (only.id, only.efforts) == ("deepseek/deepseek-chat", ())
    assert OPENROUTER.resolve(ModelChoice(OPUS, "high")) == ModelChoice(only.id, None)
    OPENROUTER.check(only.id, None)
    for model, effort in [(OPUS, None), (only.id, "medium")]:
        with pytest.raises(NotOffered):
            OPENROUTER.check(model, effort)


def test_st_ac27_on_openrouter_every_reply_uses_model(store: Store) -> None:
    store.set_model_choice("ann", ModelChoice(OPUS, "high"), NOW)
    model = ScriptedModel(answer("Hi"), provider="openrouter", model="deepseek/deepseek-chat")

    asyncio.run(reply(service(store, model), "Hello"))

    assert asked(model) == [("deepseek/deepseek-chat", None)]
    assert [e.model for e in store.usage(SINCE, UNTIL)] == ["deepseek/deepseek-chat"]
