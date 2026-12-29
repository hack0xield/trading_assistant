"""The `backtester` tools in the reply loop, on the scripted model, the fake `backtester` and the
real store (`A1-backtests-in-chat` AC-1–AC-6, AC-36, AC-38)."""

from __future__ import annotations

import asyncio
import itertools
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeBacktester, ScriptedModel

from assistant.adapters.store import Store
from assistant.app.chat import ChatService, Sent
from assistant.app.ports import BacktesterError, TextDelta, ToolAnswer, ToolUse, TurnEnd, Usage
from assistant.app.tools import (
    CODE_TOOL,
    TOOLS,
    ToolContext,
    Waits,
    backtester_tools,
    definitions,
    run_tool,
)
from assistant.domain.usage import parse_models
from assistant.entrypoints.api import create_app

PROJECT = Path(__file__).resolve().parent.parent
CONTRACT = json.loads((PROJECT.parent / "backtester" / "contract" / "mcp-v1.json").read_text())
DEFINITIONS = json.loads((PROJECT / "config" / "backtester-mcp-v1.json").read_text())["tools"]
MODELS = parse_models(json.loads((PROJECT / "config" / "prices.json").read_text()))
NOW = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
USAGE = Usage(100, 20, None, None, None, True)
AC1_TOOLS = [
    "list_strategy_types",
    "get_strategy_schema",
    "list_strategies",
    "get_strategy_config",
    "list_datasets",
    "get_dataset_versions",
    "run_backtest",
    "get_job",
    "list_jobs",
    "find_runs",
    "get_run_summary",
    "get_trades",
    "get_run_breakdown",
    "compare_runs",
    "list_live_runs",
    "cancel_job",
]
JOB = "01JF0000000000000000000000"
_ids = itertools.count(1)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def new_id() -> str:
    return f"id{next(_ids)}"


def tool_round(*uses: tuple[str, str, dict[str, Any]]) -> list:
    raw = [{"type": "tool_use", "id": i, "name": n, "input": a} for i, n, a in uses]
    return [*(ToolUse(i, n, a) for i, n, a in uses), USAGE, TurnEnd("tool_use", "r", raw)]


def answer(text: str) -> list:
    return [TextDelta(text), USAGE, TurnEnd("end_turn", "r", [{"type": "text", "text": text}])]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    store.add_trader("bob", "hash", NOW)
    return store


def service(
    store: Store, model: ScriptedModel, fake: FakeBacktester, clock: Clock | None = None
) -> ChatService:
    tools = (*TOOLS, *backtester_tools(DEFINITIONS, fake))
    return ChatService(
        store,
        model,
        "Instructions",
        MODELS,
        clock or Clock(),
        new_id,
        tools,
        budget_default=Decimal(200),
    )


async def reply(chats: ChatService, text: str, trader: str = "ann") -> Sent:
    sent = chats.send(trader, None, text, NOW)
    chats.start(sent.reply.id)
    await chats.wait(sent.reply.id)
    return sent


def parts(store: Store, sent: Sent, trader: str = "ann") -> list[dict[str, Any]]:
    return store.message(trader, sent.chat.id, sent.reply.id).parts


def result_of(model: ScriptedModel, call: int, i: int = 0) -> dict[str, Any]:
    return model.requests[call].messages[-1]["content"][i]


def test_bc_ac1_bc_ac2_a_request_offers_current_time_and_the_contracts_backtester_tools(
    tmp_path: Path,
) -> None:
    model = ScriptedModel(answer("Hi"))
    app = create_app(
        db_path=tmp_path / "assistant.sqlite3",
        web_dist=tmp_path / "no-dist",
        chat_base_url="https://chat.example",
        model=model,
        instructions="Instructions",
        backtester=FakeBacktester(),
        now=lambda: NOW,
        new_id=new_id,
    )
    chats: ChatService = app.state.chats
    chats.store.add_trader("ann", "hash", NOW)

    asyncio.run(reply(chats, "Hello"))

    *offered, code = model.requests[0].tools
    assert code == CODE_TOOL
    assert offered[0]["name"] == "current_time"
    assert [t["name"] for t in offered[1:12]] == [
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
    ]
    assert offered[-1]["name"] == "wait_for_jobs"  # `A1-autonomous-analysis` AC-8
    assert sorted(t["name"] for t in offered[12:-1]) == sorted(AC1_TOOLS)
    contract = {t["name"]: t for t in CONTRACT["tools"]}
    for tool in offered[12:-1]:
        frozen = contract[tool["name"]]
        assert (tool["description"], tool["input_schema"]) == (
            frozen["description"],
            frozen["inputSchema"],
        ), tool["name"]
    # AC-2: nothing destructive but `cancel_job`, nothing that starts, stops or deletes
    destructive = [n for n, t in contract.items() if t["annotations"]["destructiveHint"]]
    assert [n for n in destructive if n in {t["name"] for t in offered}] == ["cancel_job"]
    assert not [t for t in offered if t["name"].startswith(("start_", "stop_", "delete_"))]


def test_aa_ac1_code_may_call_current_time_and_the_backtester_tools_and_no_other() -> None:
    tools = (*TOOLS, *backtester_tools(DEFINITIONS, FakeBacktester()))

    *offered, code = definitions(tools, code_execution=True)

    assert code == CODE_TOOL == {"type": "code_execution_20260521", "name": "code_execution"}
    callable_from_code = {t["name"] for t in offered if "allowed_callers" in t}
    assert callable_from_code == {"current_time", *AC1_TOOLS}
    assert all(
        t["allowed_callers"] == ["direct", "code_execution_20260521"]
        for t in offered
        if "allowed_callers" in t
    )


def test_aa_ac2_without_code_execution_no_tool_names_a_caller() -> None:
    offered = definitions((*TOOLS, *backtester_tools(DEFINITIONS, FakeBacktester())))

    assert not [t for t in offered if "allowed_callers" in t or "type" in t]


@pytest.mark.parametrize("trader", ["ann", "bob"])
def test_bc_ac3_a_tool_runs_as_the_logged_in_trader_and_its_result_reaches_the_model(
    store: Store, trader: str
) -> None:
    jobs = {"jobs": [{"job_id": JOB, "status": "done"}], "total": 1}
    fake = FakeBacktester(answers={"list_jobs": [ToolAnswer(False, jobs)]})
    model = ScriptedModel(tool_round(("tu_1", "list_jobs", {})), answer("One job."))

    sent = asyncio.run(reply(service(store, model, fake), "My jobs?", trader))

    assert fake.calls == [("list_jobs", {}, trader)]
    result = result_of(model, 1)
    assert json.loads(result["content"]) == jobs and "is_error" not in result
    assert parts(store, sent, trader)[0]["status"] == "done"


def test_bc_ac4_a_tool_error_fails_the_call_and_the_model_gets_its_text(store: Store) -> None:
    error = "no strategy config sample_ma_cross/nope"
    fake = FakeBacktester(answers={"get_strategy_config": [ToolAnswer(True, error)]})
    args = {"type": "sample_ma_cross", "name": "nope"}
    model = ScriptedModel(tool_round(("tu_1", "get_strategy_config", args)), answer("Not found."))

    sent = asyncio.run(reply(service(store, model, fake), "Show it"))

    result = result_of(model, 1)
    assert result["is_error"] is True
    assert json.loads(result["content"]) == {"error": error}
    tool, text = parts(store, sent)
    assert (tool["status"], tool["result"]) == ("failed", {"error": error})
    assert store.message("ann", sent.chat.id, sent.reply.id).status == "complete"


@pytest.mark.parametrize("reason", ["unreachable", "timed out"])
def test_bc_ac5_backtester_unavailable_fails_the_call_naming_it_and_the_reply_goes_on(
    store: Store, reason: str
) -> None:
    fake = FakeBacktester(answers={"list_jobs": [BacktesterError(reason)]})
    model = ScriptedModel(tool_round(("tu_1", "list_jobs", {})), answer("Try later."))

    sent = asyncio.run(reply(service(store, model, fake), "My jobs?"))

    error = json.loads(result_of(model, 1)["content"])["error"]
    assert "backtester is unavailable" in error
    assert parts(store, sent)[0]["status"] == "failed"
    message = store.message("ann", sent.chat.id, sent.reply.id)
    assert (message.status, message.parts[-1]) == (
        "complete",
        {"type": "text", "text": "Try later."},
    )


def test_bc_ac5_a_call_is_given_30_s_beyond_its_granted_wait(store: Store) -> None:
    state = {"job_id": JOB, "status": "running"}
    fake = FakeBacktester(
        answers={"get_job": [ToolAnswer(False, state)], "list_jobs": [ToolAnswer(False, {})]}
    )
    uses = [("tu_1", "get_job", {"job_id": JOB, "wait_seconds": 45}), ("tu_2", "list_jobs", {})]
    model = ScriptedModel(tool_round(*uses), answer("Running."))

    asyncio.run(reply(service(store, model, fake), "Done yet?"))

    assert sorted(fake.timeouts) == [30, 75]


def test_bc_ac6_get_job_waits_at_most_10_minutes_per_reply(store: Store) -> None:
    clock = Clock()
    took = iter([5, *[60] * 9, 55, 0, 60])  # seconds each call waits before the job answers
    running = ToolAnswer(False, {"job_id": JOB, "status": "running"})
    fake = FakeBacktester(
        answers={"get_job": [running] * 13}, took=lambda name, args: clock.advance(next(took))
    )
    wait = {"job_id": JOB, "wait_seconds": 60}
    first = [tool_round((f"tu_{i}", "get_job", wait)) for i in range(12)]
    model = ScriptedModel(*first, answer("Still running."), tool_round(("tu_x", "get_job", wait)),
                          answer("Still running."))  # fmt: skip
    chats = service(store, model, fake, clock)

    asyncio.run(reply(chats, "Wait for it"))
    asyncio.run(reply(chats, "Again"))

    # 5 s used of the first wait, then 9 full ones: 55 s left, then none; a new reply has 600
    waits = [args["wait_seconds"] for _, args, _ in fake.calls]
    assert waits == [60] * 10 + [55, 0, 60]
    assert fake.timeouts == [90] * 10 + [85, 30, 90]
    assert json.loads(result_of(model, 12)["content"]) == running.result


def test_bc_ac6_calls_of_one_round_share_what_is_left(store: Store) -> None:
    hold = asyncio.Event()
    fake = FakeBacktester(answers={"get_job": [ToolAnswer(False, {})] * 2}, hold=hold)
    tools = backtester_tools(DEFINITIONS, fake)
    context = ToolContext("ann", NOW, Waits(Clock(), 100), store)
    args = {"job_id": JOB, "wait_seconds": 60}

    async def both() -> None:
        calls = [asyncio.create_task(run_tool(tools, "get_job", args, context)) for _ in "ab"]
        async with asyncio.timeout(2):
            while len(fake.calls) < 2:
                await asyncio.sleep(0)
        hold.set()
        await asyncio.gather(*calls)

    asyncio.run(both())

    assert sorted(a["wait_seconds"] for _, a, _ in fake.calls) == [40, 60]


@pytest.mark.parametrize("owner", ["ann", "bob"])
def test_bc_ac36_cancel_job_reaches_backtester_only_for_the_traders_own_job(
    store: Store, owner: str
) -> None:
    cancelled = {"job_id": JOB, "status": "cancelled"}
    fake = FakeBacktester(
        answers={"cancel_job": [ToolAnswer(False, cancelled)]},
        jobs={JOB: {"job_id": JOB, "status": "queued", "requester": owner}},
    )
    model = ScriptedModel(tool_round(("tu_1", "cancel_job", {"job_id": JOB})), answer("OK"))

    sent = asyncio.run(reply(service(store, model, fake), "Cancel it"))

    tool = parts(store, sent)[0]
    if owner == "ann":
        assert fake.calls[1:] == [("cancel_job", {"job_id": JOB}, "ann")]
        assert (tool["status"], tool["result"]) == ("done", cancelled)
    else:
        assert [c[0] for c in fake.calls] == ["job"]
        assert tool["status"] == "failed"
        assert "is not yours" in tool["result"]["error"]


def test_bc_ac38_a_rounds_calls_run_together_while_other_chats_are_answered(
    store: Store,
) -> None:
    hold = asyncio.Event()
    fake = FakeBacktester(
        answers={"list_jobs": [ToolAnswer(False, {})], "find_runs": [ToolAnswer(False, {})]},
        hold=hold,
    )
    uses = [("tu_1", "list_jobs", {}), ("tu_2", "find_runs", {})]
    model = ScriptedModel(tool_round(*uses), answer("Bob's answer"), answer("Ann's answer"))
    chats = service(store, model, fake)

    async def run() -> tuple[Sent, Sent]:
        ann = chats.send("ann", None, "Jobs and runs?", NOW)
        chats.start(ann.reply.id)
        async with asyncio.timeout(2):
            while len(fake.calls) < 2:
                await asyncio.sleep(0)
            bob = await reply(chats, "Hello", "bob")  # while both of ann's calls wait
        hold.set()
        await chats.wait(ann.reply.id)
        return ann, bob

    ann, bob = asyncio.run(run())

    assert {c[0] for c in fake.calls} == {"list_jobs", "find_runs"}
    assert parts(store, bob, "bob") == [{"type": "text", "text": "Bob's answer"}]
    assert [p["status"] for p in parts(store, ann)[:2]] == ["done", "done"]


@pytest.mark.parametrize(
    ("name", "args", "error"),
    [
        ("get_job", {"job_id": JOB, "wait_seconds": -5}, "arguments.wait_seconds must be >= 0"),
        ("get_job", {"job_id": JOB, "wait_seconds": 61}, "arguments.wait_seconds must be <= 60"),
        ("find_runs", {"limit": 0}, "arguments.limit must be >= 1"),
        ("get_trades", {"run_id": "r", "offset": -1}, "arguments.offset must be >= 0"),
        ("find_runs", {"mode": "paper"}, "arguments.mode must fit one of its 2 schemas"),
        ("run_backtest", {"strategy": "a/b", "from": 5}, "arguments.from must fit one of"),
        ("run_backtest", {"strategy": "a/b", "overrides": []}, "arguments.overrides must fit"),
    ],
)
def test_arguments_outside_the_input_schema_fail_the_call_unsent(
    store: Store, name: str, args: dict[str, Any], error: str
) -> None:
    """Spec 9.4: `anyOf`, `minimum` and `maximum` are checked too."""
    fake = FakeBacktester()
    tools = backtester_tools(DEFINITIONS, fake)
    context = ToolContext("ann", NOW, Waits(Clock()), store)

    status, result = asyncio.run(run_tool(tools, name, args, context))

    assert status == "failed"
    assert result["error"].startswith(f"invalid arguments: {error}")
    assert fake.calls == []


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("get_job", {"job_id": JOB, "wait_seconds": 0}),
        ("get_job", {"job_id": JOB, "wait_seconds": 60}),
        ("find_runs", {"mode": None, "status": "done", "limit": 100, "to": "2026-12-01"}),
        ("run_backtest", {"strategy": "a/b", "from": None, "overrides": {"params.fast": 9}}),
    ],
)
def test_arguments_inside_the_input_schema_reach_backtester(
    store: Store, name: str, args: dict[str, Any]
) -> None:
    fake = FakeBacktester(answers={name: [ToolAnswer(False, {})]})
    tools = backtester_tools(DEFINITIONS, fake)
    context = ToolContext("ann", NOW, Waits(Clock()), store)

    status, _ = asyncio.run(run_tool(tools, name, args, context))

    assert status == "done"
    assert [(n, a) for n, a, _ in fake.calls] == [(name, args)]
