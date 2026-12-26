"""`lang=` on the run links a trader can open from a chat (`A1-settings` AC-15, spec 6.5,
6.6, 6.10)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeBacktester, ScriptedModel
from test_backtester_tools import NOW, answer, tool_round
from test_cards import JOB, RUN, cards_of, job, service, summary
from test_report_backs import LINK, ask, finished, notices, report_backs

from assistant.adapters.store import Store
from assistant.app.ports import ToolAnswer
from assistant.app.profiles import update_profile
from assistant.domain.cards import with_lang

RU = f"{LINK}?lang=ru"


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    update_profile(store, "ann", {"language": "ru"}, NOW)
    return store


@pytest.mark.parametrize(
    ("link", "expected"),
    [
        ("https://bt.example/runs/1", "https://bt.example/runs/1?lang=ru"),
        ("https://bt.example/runs/1?tab=log&x=a%20b", "https://bt.example/runs/1?tab=log&x=a%20b&lang=ru"),
        ("https://bt.example/runs/1?lang=en&tab=log", "https://bt.example/runs/1?lang=ru&tab=log"),
        ("https://bt.example/runs/1#trades", "https://bt.example/runs/1?lang=ru#trades"),
        (None, None),
    ],
)  # fmt: skip
def test_st_ac15_with_lang_sets_the_language_and_leaves_the_rest(
    link: str | None, expected: str | None
) -> None:
    assert with_lang(link, "ru") == expected


def test_st_ac15_every_link_of_a_tool_result_carries_it_for_the_model_and_the_card(
    store: Store,
) -> None:
    listed = {"jobs": [{"job_id": JOB, "link": LINK}, {"job_id": "other", "link": None}]}
    fake = FakeBacktester(
        answers={
            "run_backtest": [ToolAnswer(False, job("done", link=LINK))],
            "list_jobs": [ToolAnswer(False, listed)],
        },
        summaries={RUN: {**summary(), "link": LINK}},
    )
    model = ScriptedModel(
        tool_round(("tu_1", "run_backtest", {"strategy": "a/b"}), ("tu_2", "list_jobs", {})),
        answer("Done."),
    )

    sent = asyncio.run(ask(service(store, model, fake)))

    run, jobs = (json.loads(b["content"]) for b in model.requests[1].messages[-1]["content"])
    assert run["link"] == RU
    assert [j["link"] for j in jobs["jobs"]] == [RU, None]
    tool = store.message("ann", sent.chat.id, sent.reply.id).parts[0]
    assert tool["result"]["link"] == RU
    [card] = cards_of(store, sent)
    assert card["job"]["link"] == RU
    assert card["summary"]["link"] == RU


def test_st_ac15_a_report_back_carries_the_language_of_the_time_it_arrives(store: Store) -> None:
    """A later change of language leaves the links already in the chat (spec 6.10)."""
    fake = FakeBacktester(
        answers={"run_backtest": [ToolAnswer(False, job("queued", link=LINK))]},
        summaries={RUN: {**summary(), "link": LINK}},
    )
    model = ScriptedModel(
        tool_round(("tu_1", "run_backtest", {"strategy": "a/b"})), answer("Queued.")
    )
    chats = service(store, model, fake)

    async def scenario() -> Any:
        sent = await ask(chats)
        update_profile(store, "ann", {"language": "en"}, NOW)
        await report_backs(chats, fake).job_finished(finished())
        update_profile(store, "ann", {"language": "ru"}, NOW)
        return sent

    sent = asyncio.run(scenario())

    [notice] = notices(store, sent)
    card = notice.parts[0]
    assert card["job"]["link"] == card["summary"]["link"] == f"{LINK}?lang=en"
    [queued] = cards_of(store, sent)
    assert queued["job"]["link"] == RU


def test_st_ac15_a_held_report_back_carries_the_traders_language(store: Store) -> None:
    """The job's event is handled before `run_backtest` returns, so its report-back is held
    with the job (`keep_job`) and added when the reply ends."""
    hold, reached = asyncio.Event(), asyncio.Event()
    fake = FakeBacktester(
        answers={"run_backtest": [ToolAnswer(False, job("queued", link=LINK))]},
        summaries={RUN: {**summary(), "link": LINK}},
        hold=hold,
        took=lambda name, args: reached.set(),
    )
    model = ScriptedModel(
        tool_round(("tu_1", "run_backtest", {"strategy": "a/b"})), answer("Queued.")
    )
    chats = service(store, model, fake)

    async def scenario() -> Any:
        sent = chats.send("ann", None, "Backtest it", NOW)
        chats.start(sent.reply.id)
        await reached.wait()
        await report_backs(chats, fake).job_finished(finished())
        hold.set()
        await chats.wait(sent.reply.id)
        return sent

    [notice] = notices(store, asyncio.run(scenario()))
    card = notice.parts[0]
    assert card["job"]["status"] == "done"
    assert card["job"]["link"] == card["summary"]["link"] == RU
