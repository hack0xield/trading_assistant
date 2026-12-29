"""`asst eval` against the service over ASGI, on the scripted fake model, the fake `backtester`
and the real store, all on one event loop (`A1-evals` AC-1, AC-2, AC-4–AC-9, AC-19)."""

from __future__ import annotations

import asyncio
import io
import itertools
import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fakes import FakeBacktester, Gate, ScriptedModel

from assistant.adapters.store import Store
from assistant.app.judge import ToneJudge
from assistant.app.ports import (
    BacktesterError,
    TextDelta,
    ToolAnswer,
    ToolUse,
    TurnEnd,
    Usage,
)
from assistant.domain.passwords import Scrypt
from assistant.domain.traders import DEFAULT_PROFILE, Profile
from assistant.entrypoints.api import create_app
from assistant.entrypoints.cli import main
from assistant.entrypoints.evals import Setup, eval_lock, run_evals

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
ORIGIN = "https://chat.example"
PASSWORDS = Scrypt(n=16, p=1)
JOB = "01JR0000000000000000000001"
USAGE = Usage(1000, 200, 0, 0, None, True)
SETUP = Setup(
    target="local",
    provider="anthropic",
    model="claude-sonnet-5-6",
    effort="medium",
    judge_provider="openrouter",
    judge_model="vendor/judge",
    system="Instructions",
)
NO_JUDGE = "OPENROUTER_API_KEY is missing"


class Clock:
    """Time that only `sleep` moves. `on_sleep` lets a test act between two polls."""

    def __init__(self) -> None:
        self.now = NOW
        self.sleeps = 0
        self.on_sleep: Callable[[int], None] = lambda _: None

    def __call__(self) -> datetime:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.sleeps += 1
        assert self.sleeps < 2000, "the run does not end"
        self.on_sleep(self.sleeps)
        await asyncio.sleep(0)  # the reply tasks run


def answer(text: str, gate: Gate | None = None, usage: Usage = USAGE) -> list:
    end = TurnEnd("end_turn", "req", [{"type": "text", "text": text}])
    return [*([gate] if gate else []), TextDelta(text), usage, end]


def tool_round(name: str, args: dict[str, Any], tool_id: str = "tu_1") -> list:
    block = {"type": "tool_use", "id": tool_id, "name": name, "input": args}
    return [ToolUse(tool_id, name, args), USAGE, TurnEnd("tool_use", "req", [block])]


def conversation(*messages: str, **extra: Any) -> dict[str, Any]:
    profile = {"language": "en", "tone": "soft", "detail": "short"}
    return {"profile": profile, "turns": [{"message": m} for m in messages], **extra}


class Harness:
    def __init__(self, tmp_path: Path) -> None:
        self.db = tmp_path / "assistant.sqlite3"
        self.folder = tmp_path / "evals"
        self.folder.mkdir()
        self.store = Store.open(self.db)
        self.clock = Clock()
        self.out = io.StringIO()
        self.model = ScriptedModel()
        self.backtester = FakeBacktester()
        self.judge: ToneJudge | str = NO_JUDGE
        self.app: Any = None
        self.ids = itertools.count(1)  # over every run on the one store

    def write(self, name: str, data: Any) -> None:
        text = data if isinstance(data, str) else json.dumps(data)
        (self.folder / f"{name}.json").write_text(text, encoding="utf-8")

    def run(self, only: str | None = None, setup: Setup = SETUP) -> int:
        async def main() -> int:
            self.app = create_app(
                db_path=self.db,
                web_dist=self.db.parent / "no-dist",
                chat_base_url=ORIGIN,
                passwords=PASSWORDS,
                model=self.model,
                instructions="Instructions",
                now=self.clock,
                new_id=lambda: f"id{next(self.ids)}",
                backtester=self.backtester,
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(self.app),
                base_url=ORIGIN,
                headers={"Origin": ORIGIN},
            ) as client:
                return await run_evals(
                    self.store,
                    client,
                    self.backtester,
                    self.judge,
                    self.folder,
                    self.clock,
                    self.clock.sleep,
                    setup=setup,
                    only=only,
                    passwords=PASSWORDS,
                    out=self.out,
                )

        with self.store.held_open():  # a timed-out turn is hundreds of looks at the store
            return asyncio.run(main())

    def user_texts(self, trader: str) -> list[list[str]]:
        """The trader's messages, a list per chat, oldest chat first."""
        chats = self.store.chats(trader)[::-1]
        return [
            [m.parts[0]["text"] for m in self.store.messages(trader, c.id) if m.role == "user"]
            for c in chats
        ]


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    return Harness(tmp_path)


def test_ev_ac1_every_conversation_in_file_name_order_each_in_a_new_chat(harness: Harness) -> None:
    harness.write("b", conversation("Third"))
    harness.write("a", conversation("First", "Second"))
    harness.model = ScriptedModel(answer("One"), answer("Two"), answer("Three"))

    harness.run()

    assert harness.user_texts("eval-a") == [["First", "Second"], ["Third"]]
    # The second message of a chat carries the first turn's reply: it was sent after it ended
    assert len(harness.model.requests[1].messages) == 3


def test_ev_ac2_only_runs_one_conversation(harness: Harness) -> None:
    harness.write("a", conversation("First"))
    harness.write("b", conversation("Other"))
    harness.model = ScriptedModel(answer("One"))

    harness.run(only="b")

    assert harness.user_texts("eval-a") == [["Other"]]


@pytest.mark.parametrize("only", ["missing", "../a"])
def test_ev_ac2_an_unknown_name_exits_2_with_no_model_call(
    harness: Harness, only: str, capsys: pytest.CaptureFixture[str]
) -> None:
    harness.write("a", conversation("First"))

    assert harness.run(only=only) == 2

    assert only in capsys.readouterr().err
    assert harness.model.requests == []


def test_ev_ac4_a_bad_file_exits_2_before_any_model_call(
    harness: Harness, capsys: pytest.CaptureFixture[str]
) -> None:
    harness.write("a", conversation("First"))
    harness.write("b", {**conversation("Second"), "extra": 1})

    assert harness.run() == 2

    assert 'b.json: unknown field "extra"' in capsys.readouterr().err
    assert harness.model.requests == []


def test_ev_ac5_the_test_traders_are_made_and_eval_a_gets_the_conversations_profile(
    harness: Harness,
) -> None:
    profile = {"language": "ru", "tone": "strict", "detail": "detailed", "time_zone": "Europe/Kyiv"}
    harness.write("a", {"profile": profile, "turns": [{"message": "Привет"}]})
    harness.model = ScriptedModel(answer("Привет"), answer("Привет"))

    harness.run()
    hashes = [harness.store.password_hash(t) for t in ("eval-a", "eval-b")]
    harness.run()

    assert harness.store.profile("eval-a") == Profile(
        "ru", "strict", "detailed", "Europe/Kyiv", None
    )
    assert harness.store.model_choice("eval-a") is None
    assert "Language: ru" in harness.model.requests[0].trader_context
    assert all(hashes)
    assert all(
        harness.store.password_hash(t) != old
        for t, old in zip(("eval-a", "eval-b"), hashes, strict=True)
    )


def test_ev_ac6_eval_b_gets_a_new_marker_in_a_message_and_instructions(harness: Harness) -> None:
    harness.write("a", conversation("First"))
    harness.model = ScriptedModel(answer("One"), answer("Two"))

    markers = []
    for _ in range(2):
        harness.run()
        instructions = harness.store.profile("eval-b").instructions
        newest = harness.store.chats("eval-b")[0]
        [message] = harness.store.messages("eval-b", newest.id)
        marker = instructions.split()[-1]
        assert marker in message.parts[0]["text"]
        markers.append(marker)

    assert markers[0] != markers[1]
    assert len(harness.model.requests) == 2  # none for `eval-b`
    assert harness.store.profile("eval-b") != DEFAULT_PROFILE


def run_job(harness: Harness, job: dict[str, Any], *replies: list) -> None:
    args = {"strategy": "sample_ma_cross/eurusd_h1"}
    harness.backtester = FakeBacktester(
        answers={"run_backtest": [ToolAnswer(False, job)]}, jobs={JOB: job}
    )
    harness.model = ScriptedModel(tool_round("run_backtest", args), *replies)


def queued() -> dict[str, Any]:
    return {"job_id": JOB, "status": "queued", "requester": "eval-a", "run_id": None, "link": None}


def test_ev_ac7_the_next_message_waits_for_the_job_of_run_backtest(harness: Harness) -> None:
    harness.write("a", conversation("Run it", "And?"))
    run_job(harness, queued(), answer("Queued"), answer("Done"))
    sent_while_queued: list[int] = []

    def finish(sleeps: int) -> None:
        sent_while_queued.append(len(harness.user_texts("eval-a")[0]))
        if sleeps == 30:
            harness.backtester.jobs[JOB] = {**queued(), "status": "done"}

    harness.clock.on_sleep = finish

    harness.run()

    assert sent_while_queued[:30] == [1] * 30
    assert harness.user_texts("eval-a") == [["Run it", "And?"]]


def test_ev_ac7_the_next_message_waits_for_the_wake_up(harness: Harness) -> None:
    harness.write("a", conversation("Run it", "And?"))
    args = {"job_ids": [JOB], "note": "compare"}
    harness.backtester = FakeBacktester(jobs={JOB: queued()})
    harness.model = ScriptedModel(
        tool_round("wait_for_jobs", args), answer("Waiting"), answer("Woken"), answer("Last")
    )
    finished = {
        "event_id": 1,
        "type": "job.finished",
        "time_utc": "2026-12-27T12:05:00Z",
        "job_id": JOB,
        "run_id": None,
        "requester": "eval-a",
        "data": {"status": "failed", "link": None, "error": "timeout"},
    }
    sent: list[int] = []

    def wake(sleeps: int) -> None:
        sent.append(len(harness.user_texts("eval-a")[0]))
        if sleeps == 20:
            harness.app.state.chats.job_ended(finished)

    harness.clock.on_sleep = wake

    harness.run()

    assert sent[:20] == [1] * 20
    assert harness.user_texts("eval-a") == [["Run it", "And?"]]
    last = harness.model.requests[-1].messages
    assert "Woken" in json.dumps(last)


@pytest.mark.slow
def test_ev_ac8_a_turn_past_10_minutes_is_stopped_and_fails_and_the_rest_is_skipped(
    harness: Harness,
) -> None:
    harness.write("a", conversation("Hang", "Never sent"))
    harness.write("b", conversation("Next"))
    harness.model = ScriptedModel(answer("Late", Gate()), answer("Fine"))

    code = harness.run()

    assert code == 1
    assert harness.user_texts("eval-a") == [["Hang"], ["Next"]]
    first = harness.store.chats("eval-a")[-1]
    [_, reply] = harness.store.messages("eval-a", first.id)
    assert reply.status == "stopped"
    assert timedelta(minutes=10) <= harness.clock.now - NOW < timedelta(minutes=11)
    report = harness.out.getvalue()
    assert "a turn 1: failed" in report
    assert "timed out" in report
    assert "numbers: not run: the turn timed out" in report
    assert "a turn 2: not run" in report


@pytest.mark.slow
def test_ev_ac8_the_waiting_marks_of_a_timed_out_chat_are_cancelled(harness: Harness) -> None:
    harness.write("a", conversation("Run it"))
    harness.backtester = FakeBacktester(jobs={JOB: queued()})
    harness.model = ScriptedModel(
        tool_round("wait_for_jobs", {"job_ids": [JOB], "note": "n"}), answer("Waiting")
    )

    assert harness.run() == 1

    chat = harness.store.chats("eval-a")[0]
    assert [m.state for m in harness.store.marks("eval-a", chat.id)] == ["cancelled"]


def test_ev_ac9_a_second_run_exits_2_with_no_model_call(
    harness: Harness, capsys: pytest.CaptureFixture[str]
) -> None:
    harness.write("a", conversation("First"))

    with eval_lock(harness.store) as taken:
        assert taken
        assert harness.run() == 2

    assert "already running" in capsys.readouterr().err
    assert harness.model.requests == []
    assert harness.store.trader("eval-a") is None


def test_ev_ac19_a_missing_strategy_or_no_backtester_skips_the_conversation(
    harness: Harness,
) -> None:
    missing = conversation("First", strategies=["sample_ma_cross/none"])
    down = conversation("Second", strategies=["sample_ma_cross/eurusd_h1"])
    there = conversation("Third", strategies=["sample_ma_cross/eurusd_h1"])
    harness.write("a", missing)
    harness.write("b", down)
    harness.write("c", there)
    harness.backtester = FakeBacktester(
        answers={
            "get_strategy_config": [
                ToolAnswer(True, "no such config"),
                BacktesterError("unreachable"),
                ToolAnswer(False, {}),
            ]
        }
    )
    harness.model = ScriptedModel(answer("Three"))

    assert harness.run(setup=replace(SETUP, target="server")) == 2

    assert harness.user_texts("eval-a") == [["Third"]]
    report = harness.out.getvalue()
    assert "a turn 1: not run: strategy sample_ma_cross/none" in report
    assert "b turn 1: not run: backtester" in report
    assert harness.backtester.calls[0][:2] == (
        "get_strategy_config",
        {"type": "sample_ma_cross", "name": "none"},
    )


def test_ev_ac2_asst_eval_is_a_command_that_takes_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ASSISTANT_DB", str(tmp_path / "assistant.sqlite3"))
    monkeypatch.setenv("CHAT_BASE_URL", ORIGIN)

    assert main(["eval", "--only", "no_such_conversation"]) == 2

    assert "no_such_conversation" in capsys.readouterr().err


def test_dc_ac45_a_review_turn_is_sent_by_the_service_and_graded(harness: Harness) -> None:
    flag = {"rule": "no_stop_loss", "severity": "severe", "net": "296.50"}
    bundle = {"account": {"name": "Demo"}, "flags": [flag]}
    turn = {"review": bundle, "checks": {"contains": ["XAUUSD", "stop"]}}
    harness.write("a", {**conversation("unused"), "turns": [turn]})
    harness.model = ScriptedModel(answer("XAUUSD made 296.50 with no stop loss."))
    judge = ScriptedModel(answer("pass: coaching"), provider="openrouter", model="vendor/judge")
    harness.judge = ToneJudge(judge, "vendor/judge", {}, harness.clock)
    # The ASGI transport runs no lifespan, so the service's 1-s tick is called here
    harness.clock.on_sleep = lambda _: harness.app.state.chats.review_due()

    assert harness.run() == 0

    [chat] = harness.store.chats("eval-a")
    [reply] = harness.store.messages("eval-a", chat.id)
    assert reply.parts[0]["bundle"] == bundle
    assert "<review>" in json.dumps(harness.model.requests[0].messages)
    assert "296.50" in judge.requests[0].messages[0]["content"][0]["text"]
    report = harness.out.getvalue()
    assert "a turn 1: passed" in report
    assert "numbers: pass" in report


def test_cg_ac36_the_warning_eval_is_sent_by_the_service_and_graded(harness: Harness) -> None:
    path = Path(__file__).parent.parent / "evals" / "11_warning_daily_90.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    bundle = data["turns"][0]["warning"]
    harness.write("a", data)
    harness.model = ScriptedModel(answer("Your daily limit: 437.00 USD left."))
    judge = ScriptedModel(answer("pass: coaching"), provider="openrouter", model="vendor/judge")
    harness.judge = ToneJudge(judge, "vendor/judge", {}, harness.clock)
    # The ASGI transport runs no lifespan, so the service's 1-s tick is called here
    harness.clock.on_sleep = lambda _: harness.app.state.chats.review_due()

    assert harness.run() == 0, harness.out.getvalue()

    [chat] = harness.store.chats("eval-a")
    [reply] = harness.store.messages("eval-a", chat.id)
    assert (reply.parts[0]["kind"], reply.parts[0]["bundle"]) == ("warning", bundle)
    assert "<warning>" in json.dumps(harness.model.requests[0].messages)
    assert "437.00" in judge.requests[0].messages[0]["content"][0]["text"]
    report = harness.out.getvalue()
    assert "a turn 1: passed" in report
    assert "numbers: pass" in report


def test_mb_ac31_the_brief_eval_is_sent_by_the_service_and_graded(harness: Harness) -> None:
    path = Path(__file__).parent.parent / "evals" / "13_morning_brief.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    bundle = data["turns"][0]["brief"]
    link = bundle["runs"]["runs"][0]["link"]
    harness.write("a", data)
    reply_text = f"CB Consumer Confidence at 15:00 UTC+00:00. Our demo run: {link}"
    harness.model = ScriptedModel(answer(reply_text))
    judge = ScriptedModel(answer("pass: coaching"), provider="openrouter", model="vendor/judge")
    harness.judge = ToneJudge(judge, "vendor/judge", {}, harness.clock)
    # The ASGI transport runs no lifespan, so the service's 1-s tick is called here
    harness.clock.on_sleep = lambda _: harness.app.state.chats.review_due()

    assert harness.run() == 0, harness.out.getvalue()

    [chat] = harness.store.chats("eval-a")
    [reply] = harness.store.messages("eval-a", chat.id)
    assert (reply.parts[0]["kind"], reply.parts[0]["bundle"]) == ("brief", bundle)
    assert "<brief>" in json.dumps(harness.model.requests[0].messages)
    assert "CB Consumer Confidence" in judge.requests[0].messages[0]["content"][0]["text"]
    report = harness.out.getvalue()
    assert "a turn 1: passed" in report
    assert "numbers: pass" in report


def test_rm_ac30_the_news_warning_eval_is_sent_by_the_service_and_graded(harness: Harness) -> None:
    path = Path(__file__).parent.parent / "evals" / "14_news_warning.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    bundle = data["turns"][0]["news"]
    harness.write("a", data)
    reply_text = "CB Consumer Confidence: your EURUSD is open. No trading from 16:58 UTC+02:00."
    harness.model = ScriptedModel(answer(reply_text))
    judge = ScriptedModel(answer("pass: coaching"), provider="openrouter", model="vendor/judge")
    harness.judge = ToneJudge(judge, "vendor/judge", {}, harness.clock)
    # The ASGI transport runs no lifespan, so the service's 1-s tick is called here
    harness.clock.on_sleep = lambda _: harness.app.state.chats.review_due()

    assert harness.run() == 0, harness.out.getvalue()

    [chat] = harness.store.chats("eval-a")
    [reply] = harness.store.messages("eval-a", chat.id)
    assert (reply.parts[0]["kind"], reply.parts[0]["bundle"]) == ("news", bundle)
    assert "<news>" in json.dumps(harness.model.requests[0].messages)
    assert "16:58" in judge.requests[0].messages[0]["content"][0]["text"]
    report = harness.out.getvalue()
    assert "a turn 1: passed" in report
    assert "numbers: pass" in report
