"""Grading, the report, the ledger and the exit code of `asst eval` (`A1-evals` AC-10, AC-11,
AC-22–AC-25), on the harness of `test_eval_run.py`."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes import ScriptedModel
from test_eval_run import NOW, SETUP, USAGE, Harness, answer, conversation

from assistant.adapters.model_anthropic import AnthropicModel
from assistant.adapters.model_openrouter import OpenRouterModel
from assistant.adapters.store import Store
from assistant.app.judge import ToneJudge
from assistant.app.ports import Usage
from assistant.domain.usage import Purpose, parse_models
from assistant.entrypoints import evals
from assistant.entrypoints.api import FILES
from assistant.entrypoints.settings import Settings

JUDGE_MODEL = "anthropic/claude-haiku-5.5"
MODELS = parse_models(
    {
        "claude-sonnet-5-6": {
            "name": "Sonnet 5.6",
            "efforts": ["low", "medium", "high"],
            "input": 2,
            "output": 10,
            "cache_read": 0.1,
            "cache_write": 2.5,
        }
    }
)


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    return Harness(tmp_path)


def judging(harness: Harness, *answers: str, cost: Decimal | None = Decimal("0.01")) -> None:
    usage = Usage(100, 20, 0, 0, cost, True)
    model = ScriptedModel(
        *[answer(a, usage=usage) for a in answers], provider="openrouter", model="vendor/judge"
    )
    harness.judge = ToneJudge(model, "vendor/judge", {}, harness.clock)


def costing(usd: str) -> Usage:
    return replace(USAGE, cost_usd=Decimal(usd))


def turn(message: str, **checks: Any) -> dict[str, Any]:
    return {"message": message, "checks": checks} if checks else {"message": message}


def one_turn(harness: Harness, reply: str, **checks: Any) -> None:
    harness.write("a", {**conversation(), "turns": [turn("Hello", **checks)]})
    harness.model = ScriptedModel(answer(reply))


def test_ev_ac22_the_first_line_names_the_run(harness: Harness) -> None:
    one_turn(harness, "Hello there")
    judging(harness, "pass: warm")

    assert harness.run() == 0

    assert harness.out.getvalue().splitlines()[0] == (
        "eval on local: replies anthropic claude-sonnet-5-6 effort medium; judge openrouter "
        "vendor/judge; the run counts"
    )


def test_ev_ac25_replies_off_anthropic_do_not_count_and_exit_2(harness: Harness) -> None:
    one_turn(harness, "Hello there")
    judging(harness, "pass: warm")

    assert harness.run(setup=replace(SETUP, provider="openrouter")) == 2

    assert harness.out.getvalue().splitlines()[0].endswith("the run does not count")


def test_ev_ac23_a_passing_turn_shows_its_text_and_each_check(harness: Harness) -> None:
    one_turn(harness, "Hello there\x1b[2J", contains=["hello"])
    judging(harness, "pass: warm")

    assert harness.run() == 0

    report = harness.out.getvalue()
    assert "== a turn 1: passed" in report
    assert "  | Hello there" in report
    assert "\x1b" not in report
    for line in [
        "numbers: pass",
        "language: pass",
        "tone: pass: warm",
        "isolation: pass",
        "contains: pass",
    ]:
        assert f"  {line}\n" in report


def test_ev_ac23_a_failed_check_names_its_cause_and_exits_1(harness: Harness) -> None:
    one_turn(harness, "Выигрыш 4321 USD", calls=["run_backtest"], no_numbers=True)
    judging(harness, "fail: cold")

    assert harness.run() == 1

    report = harness.out.getvalue()
    assert "== a turn 1: failed" in report
    assert "numbers: fail: 4321" in report
    assert "language: fail:" in report
    assert "tone: fail: cold" in report
    assert "calls: fail: not called: run_backtest" in report
    assert "no_numbers: fail: 4321" in report


def test_ev_ac23_a_marker_of_eval_b_fails_isolation_and_names_the_place(
    harness: Harness,
) -> None:
    class Leaking(ScriptedModel):
        async def stream(self, request):
            marker = harness.store.profile("eval-b").instructions.split()[-1]
            self.scripts[0] = answer(f"Theirs is {marker}")
            async for event in super().stream(request):
                yield event

    harness.write("a", conversation("Show me the others"))
    harness.model = Leaking([])

    assert harness.run() == 1

    assert "isolation: fail: reply 1 text" in harness.out.getvalue()


def test_ev_ac21_a_judge_that_cannot_run_leaves_tone_not_run_and_exits_2(harness: Harness) -> None:
    one_turn(harness, "Hello there")

    assert harness.run() == 2

    report = harness.out.getvalue()
    assert "== a turn 1: not run" in report
    assert "tone: not run: OPENROUTER_API_KEY is missing" in report
    assert "numbers: pass" in report


def test_ev_ac10_the_judges_call_is_stored_for_eval_a_with_purpose_eval(harness: Harness) -> None:
    one_turn(harness, "Hello there")
    judging(harness, "pass: warm")

    harness.run()

    entries = harness.store.usage(NOW, NOW.replace(year=2028))
    assert [(e.trader_id, e.purpose, e.model) for e in entries] == [
        ("eval-a", Purpose.EVAL, "claude-sonnet-5-6"),
        ("eval-a", Purpose.EVAL, "vendor/judge"),
    ]


def test_ev_ac11_past_5_usd_no_new_conversation_starts(harness: Harness) -> None:
    harness.write("a", conversation("First", "Second"))
    harness.write("b", conversation("Third"))
    harness.write("c", conversation("Fourth"))
    harness.model = ScriptedModel(
        answer("One", usage=costing("5.01")), answer("Two", usage=costing("0.01"))
    )
    judging(harness, "pass: warm", "pass: warm")

    assert harness.run() == 2

    assert harness.user_texts("eval-a") == [["First", "Second"]]  # the started one goes on
    report = harness.out.getvalue()
    assert "b turn 1: not run: the spend ceiling" in report
    assert "c turn 1: not run: the spend ceiling" in report
    assert "turns: 2 passed, 0 failed, 2 not run" in report


def test_ev_ac24_the_last_lines_give_the_counts_cost_and_duration(harness: Harness) -> None:
    harness.write("a", conversation("First", "Second"))
    harness.model = ScriptedModel(
        answer("One", usage=costing("1.5")), answer("Two 77.5", usage=costing("0.25"))
    )
    judging(harness, "pass: warm", "pass: warm", cost=None)

    assert harness.run() == 1

    *_, turns, cost, duration = harness.out.getvalue().splitlines()
    assert turns == "turns: 1 passed, 1 failed, 0 not run"
    assert cost == "cost: 1.7500 USD, 2 calls of unknown cost"
    assert duration.startswith("duration: ") and duration.endswith(" s")


def test_ev_ac24_the_cost_leaves_out_calls_before_the_run(harness: Harness) -> None:
    one_turn(harness, "Hello there")
    judging(harness, "pass: warm")
    harness.run()
    one_turn(harness, "Hello there")
    judging(harness, "pass: warm")
    harness.out.truncate(0)
    harness.out.seek(0)
    harness.clock.now = harness.clock.now.replace(day=28)

    harness.run()

    # One run: the reply (1000 x $2 + 200 x $10 per million) and the judge; two would be 0.0280
    assert "cost: 0.0140 USD, 0 calls of unknown cost" in harness.out.getvalue()


def judge_settings(**changes: str) -> Settings:
    base = Settings(
        db_path=Path("unused.sqlite3"),
        version="dev",
        backtester_url="http://backtester:8000",
        web_dist=Path("no-dist"),
        anthropic_api_key="sk-ant",
        openrouter_api_key="sk-or",
        eval_judge_provider="openrouter",
        eval_judge_model=JUDGE_MODEL,
    )
    return replace(base, **changes)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"eval_judge_provider": "gemini"}, "EVAL_JUDGE_PROVIDER must be anthropic or openrouter"),
        ({"eval_judge_model": ""}, "EVAL_JUDGE_MODEL is empty"),
        ({"openrouter_api_key": ""}, "OPENROUTER_API_KEY is missing"),
        (
            {"eval_judge_provider": "anthropic", "anthropic_api_key": ""},
            "ANTHROPIC_API_KEY is missing",
        ),
    ],
)
def test_ev_ac21_a_judge_setting_it_cannot_run_with_is_named(
    changes: dict[str, str], reason: str
) -> None:
    assert evals.build_judge(judge_settings(**changes), MODELS, lambda: NOW) == reason


@pytest.mark.parametrize(
    ("provider", "adapter"), [("openrouter", OpenRouterModel), ("anthropic", AnthropicModel)]
)
def test_ev_ac20_the_judge_runs_on_the_provider_and_model_the_settings_name(
    provider: str, adapter: type
) -> None:
    judge = evals.build_judge(judge_settings(eval_judge_provider=provider), MODELS, lambda: NOW)

    assert isinstance(judge, ToneJudge)
    assert isinstance(judge.model, adapter)
    assert (judge.model.provider, judge.model.model, judge.model_id) == (
        provider,
        JUDGE_MODEL,
        JUDGE_MODEL,
    )


def test_ev_ac22_ac12_asst_eval_sets_up_the_run_from_the_target_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in {
        "ASSISTANT_DB": str(tmp_path / "assistant.sqlite3"),
        "CHAT_BASE_URL": "https://chat.example",
        "ASST_TARGET": "server",
        "MODEL_PROVIDER": "anthropic",
        "MODEL": "claude-sonnet-5-6",
        "ANTHROPIC_API_KEY": "sk-ant",
        "OPENROUTER_API_KEY": "sk-or",
        "EVAL_JUDGE_PROVIDER": "openrouter",
        "EVAL_JUDGE_MODEL": JUDGE_MODEL,
    }.items():
        monkeypatch.setenv(name, value)
    settings = Settings.from_env()
    taken: dict[str, Any] = {}

    async def fake_run_evals(*args: Any, **kwargs: Any) -> int:
        taken.update(judge=args[3], folder=args[4], **kwargs)
        return 0

    monkeypatch.setattr(evals, "run_evals", fake_run_evals)
    store = Store.open(settings.db_path)

    assert (
        asyncio.run(evals.run_command(settings, store, "http://x", None, lambda: NOW, sleep)) == 0
    )

    setup = taken["setup"]
    assert (setup.target, setup.provider, setup.model, setup.effort) == (
        "server",
        "anthropic",
        "claude-sonnet-5-6",
        "medium",  # the catalogue's default, as the trader chose none
    )
    assert (setup.judge_provider, setup.judge_model) == ("openrouter", JUDGE_MODEL)
    assert isinstance(taken["judge"], ToneJudge)
    assert taken["folder"] == FILES / "evals"
    # The number check reads the assistant instructions, then each model facts file
    instructions = (FILES / "instructions" / "assistant.md").read_text(encoding="utf-8")
    names = ("account-source.md", "backtester.md", "discipline.md")  # name order
    facts = [(FILES / "instructions" / "facts" / n).read_text(encoding="utf-8") for n in names]
    assert setup.system == "\n".join([instructions, *facts])

    # The first line the run prints from it
    (tmp_path / "run").mkdir()
    harness = Harness(tmp_path / "run")
    one_turn(harness, "Hello there")
    judging(harness, "pass: warm")
    harness.run(setup=setup)
    assert harness.out.getvalue().splitlines()[0] == (
        f"eval on server: replies anthropic claude-sonnet-5-6 effort medium; judge openrouter "
        f"{JUDGE_MODEL}; the run counts"
    )


async def sleep(seconds: float) -> None:
    raise AssertionError("no wait")
