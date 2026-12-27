"""Code the model runs in the provider's sandbox, and the calls it makes to our tools
(`A1-autonomous-analysis` AC-1–AC-7), on the scripted fake model and the real store."""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes import FakeBacktester, Gate, ScriptedModel

from assistant.adapters.store import Store
from assistant.app.chat import ChatService, Sent
from assistant.app.ports import (
    CodeResult,
    CodeRun,
    TextDelta,
    ToolAnswer,
    ToolUse,
    TurnEnd,
    Usage,
)
from assistant.app.tools import CODE_TOOL, TOOLS, backtester_tools
from assistant.domain.usage import parse_models

PROJECT = Path(__file__).resolve().parent.parent
DEFINITIONS = json.loads((PROJECT / "config" / "backtester-mcp-v1.json").read_text())["tools"]
MODELS = parse_models(json.loads((PROJECT / "config" / "prices.json").read_text()))
NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
JOB = "20261227T120000-abcd"
RUN = "srvtoolu_01"
CODE = "print(await list_jobs())"
USAGE = Usage(1000, 200, 0, 0, None, True)
_ids = itertools.count(1)


def new_id() -> str:
    return f"id{next(_ids)}"


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


RUN_BLOCK = {
    "type": "server_tool_use",
    "id": RUN,
    "name": "code_execution",
    "input": {"code": CODE},
}


def use_block(tool_id: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
    caller = {"type": "code_execution_20260120", "tool_id": RUN}
    return {"type": "tool_use", "id": tool_id, "name": name, "input": args, "caller": caller}


def result_block(output: str) -> dict[str, Any]:
    content = {"type": "code_execution_result", "stdout": output, "stderr": "", "return_code": 0}
    return {"type": "code_execution_tool_result", "tool_use_id": RUN, "content": content}


def code_round(
    *uses: tuple[str, str, dict[str, Any]], start: bool = True, container: str = "cont_1"
) -> list:
    """A model call that stops while code waits for `uses`; `start` when it starts the run."""
    events: list = [CodeRun(RUN, "code_execution", {"code": CODE})] if start else []
    events += [ToolUse(i, name, args, RUN) for i, name, args in uses]
    blocks = [RUN_BLOCK] if start else []
    blocks += [use_block(*u) for u in uses]
    return [*events, USAGE, TurnEnd("tool_use", "req_c", blocks, container)]


def done(output: str = "ok\n", text: str = "Done.", error: str | None = None) -> list:
    return [
        CodeResult(RUN, output, error),
        TextDelta(text),
        USAGE,
        TurnEnd("end_turn", "req_d", [result_block(output), {"type": "text", "text": text}]),
    ]


def answer(text: str) -> list:
    return [TextDelta(text), USAGE, TurnEnd("end_turn", "req_a", [{"type": "text", "text": text}])]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    store.add_trader("ann", "hash", NOW)
    return store


def service(
    store: Store,
    model: ScriptedModel,
    backtester: FakeBacktester | None = None,
    clock: Clock | None = None,
    definitions: list[dict[str, Any]] = DEFINITIONS,
) -> ChatService:
    fake = backtester or FakeBacktester()
    return ChatService(
        store,
        model,
        "Instructions",
        MODELS,
        clock or Clock(),
        new_id,
        tools=(*TOOLS, *backtester_tools(definitions, fake)),
        backtester=fake,
        budget_default=Decimal(200),
    )


async def reply(chats: ChatService, text: str, chat_id: str | None = None) -> Sent:
    sent = chats.send("ann", chat_id, text, NOW)
    chats.start(sent.reply.id)
    await chats.wait(sent.reply.id)
    return sent


def message(store: Store, sent: Sent):
    return store.message("ann", sent.chat.id, sent.reply.id)


def results(model: ScriptedModel, call: int) -> list[dict[str, Any]]:
    turn = model.requests[call].messages[-1]
    assert turn["role"] == "user"
    return turn["content"]


@pytest.mark.parametrize(
    ("criterion", "provider", "offered"),
    [("aa_ac1_", "anthropic", True), ("aa_ac2_", "openrouter", False)],
    ids=["aa_ac1_", "aa_ac2_"],
)
def test_only_anthropic_is_offered_code_execution(
    store: Store, criterion: str, provider: str, offered: bool
) -> None:
    model = ScriptedModel(answer("Hi"), provider=provider)

    asyncio.run(reply(service(store, model), "Hello"))

    tools = model.requests[0].tools
    assert (CODE_TOOL in tools) is offered
    assert any("allowed_callers" in t for t in tools) is offered


def test_aa_ac3_codes_calls_run_at_once_as_the_trader_and_their_results_go_back_to_it(
    store: Store,
) -> None:
    hold = asyncio.Event()
    fake = FakeBacktester(
        answers={
            "list_jobs": [ToolAnswer(False, {"total": 0})],
            "find_runs": [ToolAnswer(False, {"runs": []})],
        },
        hold=hold,
    )
    model = ScriptedModel(code_round(("tu_1", "list_jobs", {}), ("tu_2", "find_runs", {})), done())
    chats = service(store, model, fake)

    async def run() -> Sent:
        sent = chats.send("ann", None, "Jobs?", NOW)
        chats.start(sent.reply.id)
        async with asyncio.timeout(2):
            while len(fake.calls) < 2:
                await asyncio.sleep(0)
        hold.set()
        await chats.wait(sent.reply.id)
        return sent

    sent = asyncio.run(run())

    assert [(c[0], c[2]) for c in fake.calls] == [("list_jobs", "ann"), ("find_runs", "ann")]
    assert model.requests[1].container == "cont_1"
    assert model.requests[0].container is None
    assert results(model, 1) == [
        {"type": "tool_result", "tool_use_id": "tu_1", "content": '{"total": 0}'},
        {"type": "tool_result", "tool_use_id": "tu_2", "content": '{"runs": []}'},
    ]
    code, text = message(store, sent).parts
    assert (code["type"], code["code"], code["status"], code["output"]) == (
        "code",
        CODE,
        "done",
        "ok\n",
    )
    assert [(c["name"], c["status"]) for c in code["calls"]] == [
        ("list_jobs", "done"),
        ("find_runs", "done"),
    ]
    assert text == {"type": "text", "text": "Done."}
    assert len(store.usage(NOW - timedelta(days=1), NOW + timedelta(days=1))) == 2


def test_aa_ac3_a_wait_in_a_round_with_code_is_capped_and_drawn_from_the_replys_waits(
    store: Store,
) -> None:
    clock = Clock()

    def took(name: str, args: dict[str, Any]) -> None:
        clock.now += timedelta(seconds=args["wait_seconds"])

    fake = FakeBacktester(answers={"get_job": [ToolAnswer(False, {})] * 5}, took=took)
    args = {"job_id": JOB, "wait_seconds": 500}
    model = ScriptedModel(
        code_round(("tu_1", "get_job", args)),
        code_round(("tu_2", "get_job", args), start=False),
        code_round(("tu_3", "get_job", args), start=False),
        code_round(("tu_4", "get_job", args), start=False),
        done(),
    )
    # The contract caps one wait at 60 s today, so this copy takes the longer ones
    longer = json.loads(json.dumps(DEFINITIONS))
    for tool in longer:
        if tool["name"] == "get_job":
            del tool["inputSchema"]["properties"]["wait_seconds"]["maximum"]
    chats = service(store, model, fake, clock, longer)

    asyncio.run(reply(chats, "Wait"))

    assert [a["wait_seconds"] for _, a, _ in fake.calls] == [180, 180, 180, 60]


def test_aa_ac3_a_paused_turn_is_sent_back_with_the_sandbox_and_no_user_turn(
    store: Store,
) -> None:
    paused = [
        CodeRun(RUN, "code_execution", {"code": CODE}),
        TextDelta("One. "),
        USAGE,
        TurnEnd("pause_turn", "req_p", [{"type": "text", "text": "One. "}, RUN_BLOCK], "cont_1"),
    ]
    model = ScriptedModel(paused, done(text="Two."), answer("Sure."))
    chats = service(store, model)

    async def run() -> Sent:
        first = await reply(chats, "Go")
        await reply(chats, "Again", first.chat.id)
        return first

    sent = asyncio.run(run())

    assert model.requests[1].container == "cont_1"
    turn = {"role": "assistant", "content": [{"type": "text", "text": "One. "}, RUN_BLOCK]}
    assert model.requests[1].messages[1:] == [turn]
    assert message(store, sent).status == "complete"
    # The next reply starts with no sandbox and replays both turns as sent
    assert model.requests[2].container is None
    assert model.requests[2].messages[1] == {
        "role": "assistant",
        "content": [
            *turn["content"],
            result_block("ok\n"),
            {"type": "text", "text": "Two."},
        ],
    }


def test_aa_ac3_a_later_request_replays_codes_calls_and_their_results(store: Store) -> None:
    fake = FakeBacktester(answers={"list_jobs": [ToolAnswer(False, {"total": 0})]})
    model = ScriptedModel(code_round(("tu_1", "list_jobs", {})), done(), answer("Sure."))
    chats = service(store, model, fake)

    async def run() -> None:
        first = await reply(chats, "Jobs?")
        await reply(chats, "Again", first.chat.id)

    asyncio.run(run())

    later = model.requests[2].messages
    assert later[:3] == model.requests[1].messages
    assert later[3] == {
        "role": "assistant",
        "content": [result_block("ok\n"), {"type": "text", "text": "Done."}],
    }


@pytest.mark.parametrize("how", ["calls", "paused"])
def test_aa_ac3_a_summary_while_code_runs_keeps_the_runs_opening_block(
    store: Store, how: str
) -> None:
    summary = {"type": "compaction", "content": "<summary>The trader asked for jobs.</summary>"}
    fake = FakeBacktester(
        answers={
            "list_jobs": [ToolAnswer(False, {"total": 0})],
            "find_runs": [ToolAnswer(False, {"runs": []})],
        }
    )
    if how == "calls":  # code still waits for a call when the summary comes
        blocks = [summary, use_block("tu_2", "find_runs", {})]
        summarised = [ToolUse("tu_2", "find_runs", {}, RUN), USAGE]
        summarised.append(TurnEnd("tool_use", "req_s", blocks, "cont_1"))
    else:
        blocks = [summary, {"type": "text", "text": "Still. "}]
        summarised = [TextDelta("Still. "), USAGE, TurnEnd("pause_turn", "req_s", blocks, "cont_1")]
    model = ScriptedModel(code_round(("tu_1", "list_jobs", {})), summarised, done())

    sent = asyncio.run(reply(service(store, model, fake), "Jobs?"))

    after = model.requests[2]
    assert after.container == "cont_1"
    assert after.messages[:3] == model.requests[1].messages
    assert RUN_BLOCK in after.messages[1]["content"]
    assert after.messages[3] == {"role": "assistant", "content": blocks}
    reply_now = message(store, sent)
    assert reply_now.status == "complete"
    assert [p["type"] for p in reply_now.parts][:2] == ["code", "compaction"]
    assert reply_now.parts[0]["status"] == "done"


def test_aa_ac3_a_later_request_replays_a_reply_summarised_while_code_ran_as_text(
    store: Store,
) -> None:
    summary = {"type": "compaction", "content": "<summary>The trader asked for jobs.</summary>"}
    fake = FakeBacktester(
        answers={
            "list_jobs": [ToolAnswer(False, {"total": 0})],
            "find_runs": [ToolAnswer(False, {"runs": []})],
        }
    )
    blocks = [summary, use_block("tu_2", "find_runs", {})]
    summarised = [ToolUse("tu_2", "find_runs", {}, RUN), USAGE]
    summarised.append(TurnEnd("tool_use", "req_s", blocks, "cont_1"))
    model = ScriptedModel(
        code_round(("tu_1", "list_jobs", {})), summarised, done(), answer("Sure.")
    )
    chats = service(store, model, fake)

    async def run() -> None:
        first = await reply(chats, "Jobs?")
        await reply(chats, "Again", first.chat.id)

    asyncio.run(run())

    later = model.requests[3].messages
    sent = [b for m in later for b in m["content"] if isinstance(b, dict)]
    assert not [b for b in sent if b["type"].endswith("tool_result") or b["type"] == "tool_use"]
    assert summary in sent
    assert later[-1]["content"][-1] == {"type": "text", "text": "Again"}


@pytest.mark.parametrize("name", ["update_profile", "start_live_run"])
def test_aa_ac1_code_calls_no_tool_outside_its_set(store: Store, name: str) -> None:
    fake = FakeBacktester()
    model = ScriptedModel(code_round(("tu_1", name, {"language": "ru"})), done())

    sent = asyncio.run(reply(service(store, model, fake), "Do it"))

    [result] = results(model, 1)
    assert result["is_error"] is True
    assert json.loads(result["content"]) == {"error": f"code cannot call {name}"}
    assert message(store, sent).parts[0]["calls"][0]["status"] == "failed"
    assert fake.calls == []
    assert store.profile("ann") is None


def test_aa_ac5_a_failed_call_and_a_failed_run_show_as_failed_and_the_reply_goes_on(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    fake = FakeBacktester(answers={"list_jobs": [ToolAnswer(True, "queue full (20 jobs)")]})
    model = ScriptedModel(
        code_round(("tu_1", "list_jobs", {})), done("", "It failed.", "TimeoutError: secret")
    )
    chats = service(store, model, fake)

    async def run() -> tuple[Sent, list[dict[str, Any]]]:
        sent = chats.send("ann", None, "Jobs?", NOW)
        events = chats.follow("ann", sent.chat.id, sent.reply.id)
        chats.start(sent.reply.id)
        return sent, [e async for e in events]

    with caplog.at_level(logging.INFO, "assistant"):
        sent, events = asyncio.run(run())

    [result] = results(model, 1)
    assert result["is_error"] is True and "queue full" in result["content"]
    reply_now = message(store, sent)
    assert reply_now.status == "complete"
    code = reply_now.parts[0]
    assert (code["status"], code["error"]) == ("failed", "TimeoutError: secret")
    assert code["calls"][0]["status"] == "failed"
    # The row as it was at each change: started, the call added, answered, the run ended
    seen = [(e["status"], [c["status"] for c in e["calls"]]) for e in events if e["type"] == "code"]
    assert seen == [
        ("running", []),
        ("running", ["running"]),
        ("running", ["failed"]),
        ("failed", ["failed"]),
    ]
    assert f"code run ended trader=ann chat={sent.chat.id} status=failed seconds=0.0" in caplog.text
    assert CODE not in caplog.text and "secret" not in caplog.text


@pytest.mark.parametrize("how", ["stop", "restart"])
def test_aa_ac6_a_run_cut_by_the_replys_end_is_kept_failed_and_replayed_as_text(
    store: Store, how: str
) -> None:
    hold = asyncio.Event()
    fake = FakeBacktester(answers={"list_jobs": [ToolAnswer(False, {})]}, hold=hold)
    first = code_round(("tu_1", "list_jobs", {}))
    model = ScriptedModel([TextDelta("Looking. "), *first], answer("Sure."))
    blocks = first[-1].raw_content
    blocks.insert(0, {"type": "text", "text": "Looking. "})
    chats = service(store, model, fake)

    async def run() -> Sent:
        sent = chats.send("ann", None, "Jobs?", NOW)
        chats.start(sent.reply.id)
        async with asyncio.timeout(2):
            while not fake.calls:
                await asyncio.sleep(0)
        if how == "stop":
            chats.stop("ann", sent.chat.id, sent.reply.id)
        else:  # the reply as last stored is still `writing` when the new service starts
            stored = chats._writing[sent.reply.id].snapshot()
            store.update_message("ann", stored)
            service(store, ScriptedModel()).recover()
            assert_cut(sent)
            chats._tasks[sent.reply.id].cancel()
        await chats.wait(sent.reply.id)
        await reply(chats, "Again", sent.chat.id)
        return sent

    def assert_cut(sent: Sent) -> None:
        code = message(store, sent).parts[1]
        assert (code["status"], code["error"]) == (
            "failed",
            "the reply ended before the code finished",
        )
        assert code["calls"][0]["status"] == "failed"
        assert code["calls"][0]["result"] == {"error": "the reply ended before the tool ran"}

    sent = asyncio.run(run())

    assert_cut(sent)
    assert model.requests[1].messages[1] == {
        "role": "assistant",
        "content": [{"type": "text", "text": "Looking. "}],
    }


def test_aa_ac6_text_streamed_after_a_stored_turn_is_kept_in_the_history(store: Store) -> None:
    gate = Gate()
    fake = FakeBacktester(answers={"list_jobs": [ToolAnswer(False, {})]})
    cut = [CodeResult(RUN, "ok", None), TextDelta("Half"), gate]
    model = ScriptedModel(code_round(("tu_1", "list_jobs", {})), cut, answer("Sure."))
    chats = service(store, model, fake)

    async def run() -> None:
        sent = chats.send("ann", None, "Jobs?", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        chats.stop("ann", sent.chat.id, sent.reply.id)
        await chats.wait(sent.reply.id)
        await reply(chats, "Again", sent.chat.id)

    asyncio.run(run())

    # The run has no stored result, so the reply goes as text
    assert model.requests[2].messages[1] == {
        "role": "assistant",
        "content": [{"type": "text", "text": "Half"}],
    }


def test_aa_ac6_a_reply_cut_after_a_summary_while_code_waited_is_replayed_as_text(
    store: Store,
) -> None:
    # The kept turns start at the summary: a call from code whose run and result are not there
    gate = Gate()
    summary = {"type": "compaction", "content": "<summary>The trader asked for jobs.</summary>"}
    fake = FakeBacktester(
        answers={
            "list_jobs": [ToolAnswer(False, {"total": 0})],
            "find_runs": [ToolAnswer(False, {"runs": []})],
        }
    )
    blocks = [summary, use_block("tu_2", "find_runs", {})]
    summarised = [ToolUse("tu_2", "find_runs", {}, RUN), USAGE]
    summarised.append(TurnEnd("tool_use", "req_s", blocks, "cont_1"))
    model = ScriptedModel(
        code_round(("tu_1", "list_jobs", {})), summarised, [gate], answer("Sure.")
    )
    chats = service(store, model, fake)

    async def run() -> None:
        sent = chats.send("ann", None, "Jobs?", NOW)
        chats.start(sent.reply.id)
        await gate.reached.wait()
        chats.stop("ann", sent.chat.id, sent.reply.id)
        await chats.wait(sent.reply.id)
        await reply(chats, "Again", sent.chat.id)

    asyncio.run(run())

    sent = model.requests[3].messages
    parts = [p for m in sent for p in m["content"] if isinstance(m["content"], list)]
    assert not any(p.get("type") == "tool_use" and p.get("caller") for p in parts)
    assert not any(p.get("type") == "tool_result" for p in parts)
    assert sent[-1]["role"] == "user"
    last = sent[-1]["content"]
    assert (last if isinstance(last, str) else last[-1]["text"]) == "Again"


def test_aa_ac7_a_backtest_that_code_runs_brings_no_card_and_no_report_back(
    store: Store,
) -> None:
    job = {"job_id": JOB, "status": "done", "run_id": "r1", "link": "https://bt/r/r1"}
    fake = FakeBacktester(
        answers={
            "run_backtest": [ToolAnswer(False, job)],
            "get_job": [ToolAnswer(False, job)],
            "get_run_summary": [ToolAnswer(False, {"run_id": "r1", "mode": "backtest"})],
        }
    )
    args = {"strategy": "sample_ma_cross/eurusd_h1", "from": "2025-01-01", "to": "2025-02-01"}
    model = ScriptedModel(
        code_round(
            ("tu_1", "run_backtest", args),
            ("tu_2", "get_job", {"job_id": JOB}),
            ("tu_3", "get_run_summary", {"run_id": "r1"}),
        ),
        done(),
    )

    sent = asyncio.run(reply(service(store, model, fake), "Backtest"))

    assert [p["type"] for p in message(store, sent).parts] == ["code", "text"]
    assert [c["status"] for c in message(store, sent).parts[0]["calls"]] == ["done"] * 3
    assert store.chat_jobs(JOB) == []
    assert [c[0] for c in fake.calls] == ["run_backtest", "get_job", "get_run_summary"]
