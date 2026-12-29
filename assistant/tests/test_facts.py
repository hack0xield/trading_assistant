"""The model facts and the instructions on backtests (`A1-backtests-in-chat` AC-8–AC-11, AC-37,
D-4), those on connected accounts (`A2-accounts` AC-29, AC-30) and those on discipline checks
(`A2-discipline`)."""

from __future__ import annotations

import asyncio
import itertools
import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fakes import FakeBacktester, ScriptedModel

from assistant.adapters.store import Store
from assistant.app.chat import ChatService, fingerprint
from assistant.app.ports import ModelRequest, TextDelta, TurnEnd, Usage
from assistant.entrypoints.api import create_app, read_facts

PROJECT = Path(__file__).resolve().parent.parent
INSTRUCTIONS = (PROJECT / "instructions" / "assistant.md").read_text(encoding="utf-8")
FACTS = (PROJECT / "instructions" / "facts" / "backtester.md").read_text(encoding="utf-8")
ACCOUNT_FACTS = (PROJECT / "instructions" / "facts" / "account-source.md").read_text(
    encoding="utf-8"
)
DISCIPLINE_FACTS = (PROJECT / "instructions" / "facts" / "discipline.md").read_text(
    encoding="utf-8"
)
NOW = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
_ids = itertools.count(1)


def answer(text: str) -> list:
    usage = Usage(10, 2, None, None, None, True)
    return [TextDelta(text), usage, TurnEnd("end_turn", "r", [{"type": "text", "text": text}])]


@pytest.fixture(scope="module")
def requests(tmp_path_factory: pytest.TempPathFactory) -> list[ModelRequest]:
    """One request each of two traders, from the service as built from its files."""
    folder = tmp_path_factory.mktemp("facts")
    model = ScriptedModel(answer("Hi"), answer("Hey"))
    app = create_app(
        db_path=folder / "assistant.sqlite3",
        web_dist=folder / "no-dist",
        chat_base_url="https://chat.example",
        model=model,
        backtester=FakeBacktester(),
        now=lambda: NOW,
        new_id=lambda: f"id{next(_ids)}",
    )
    chats: ChatService = app.state.chats

    async def run() -> None:
        for trader in ("ann", "bob"):
            chats.store.add_trader(trader, "hash", NOW)
            sent = chats.send(trader, None, f"Hello from {trader}", NOW)
            chats.start(sent.reply.id)
            await chats.wait(sent.reply.id)

    asyncio.run(run())
    return model.requests


def rule(text: str, *terms: str) -> str | None:
    """The line of `text` that holds every term, ignoring case."""
    return next(
        (line for line in text.splitlines() if all(t.lower() in line.lower() for t in terms)),
        None,
    )


def test_bc_ac8_the_facts_follow_the_instructions_the_same_for_every_trader(
    requests: list[ModelRequest],
) -> None:
    ann, bob = requests
    assert (
        ann.system
        == bob.system
        == "\n".join([INSTRUCTIONS, ACCOUNT_FACTS, FACTS, DISCIPLINE_FACTS])
    )
    assert ann.tools == bob.tools


def test_bc_ac8_every_facts_file_comes_in_name_order(tmp_path: Path) -> None:
    (tmp_path / "b.md").write_text("- b fact\n")
    (tmp_path / "a.md").write_text("- a fact\n")
    (tmp_path / "notes.txt").write_text("not a facts file\n")

    assert read_facts(tmp_path) == ["- a fact\n", "- b fact\n"]


def test_bc_ac8_a_change_of_the_facts_changes_the_fingerprint(tmp_path: Path) -> None:
    store = Store.open(tmp_path / "assistant.sqlite3")

    def chats(facts: list[str]) -> ChatService:
        return ChatService(
            store,
            ScriptedModel(),
            INSTRUCTIONS,
            {},
            lambda: NOW,
            str,
            facts=facts,
            budget_default=Decimal(200),
        )

    def of(facts: list[str]) -> str:
        service = chats(facts)
        return fingerprint(service.system, service.tool_definitions, "")

    assert of([FACTS]) != of([FACTS + "- one more\n"])


@pytest.mark.parametrize(
    ("terms", "source"),
    [
        (["at once", "2"], "`JOB_WORKERS` in `backtester/deploy/targets/server.env.example`"),
        (["queue", "20", "refused"], "`MAX_QUEUED`"),
        (["6300 MiB", "too_large"], "`RUN_MEMORY_MIB` in `backtester/deploy/targets/"),
        (["900 s", "`timeout`"], "`JOB_TIMEOUT_S` in `backtester/deploy/targets/"),
        (["one instrument"], "`B1-strategy-sdk` AC-3"),
        (["price cache lacks", "single MT5 terminal", "slow"], "`B4-jobs` 8.3"),
        (["same inputs", "reuses"], "`B4-jobs` AC-29"),
        (["drawdown", "closed trades only", "100,000 USD"], "`B1-run-store` D-6"),
        (["redeploy", "once more"], "`B4-jobs` AC-15"),
    ],
)
def test_bc_ac9_each_fact_is_one_line_with_its_server_value_and_source(
    terms: list[str], source: str
) -> None:
    line = rule(FACTS, *terms)
    assert line is not None, terms
    assert source in line


def test_bc_ac9_every_fact_line_names_a_source() -> None:
    facts = [line for line in FACTS.splitlines() if line.startswith("- ")]
    assert len(facts) == 9
    assert all(re.search(r"\(.*`.*`.*\)", line) for line in facts)


def test_bc_ac10_a_job_still_running_is_told_as_started_with_its_result_to_come(
    requests: list[ModelRequest],
) -> None:
    line = rule(requests[0].system, "queued", "running", "has started", "result will come")
    assert line is not None and "this chat" in line


def test_bc_ac11_a_short_history_failure_asks_the_trader_before_a_rerun(
    requests: list[ModelRequest],
) -> None:
    line = rule(requests[0].system, "`short_history`", "`accept_short_history`")
    assert line is not None and "ask them before" in line


def test_bc_ac37_results_are_discussed_only_after_get_run_summary(
    requests: list[ModelRequest],
) -> None:
    line = rule(requests[0].system, "`get_run_summary`", "before you discuss", "report-back")
    assert line is not None


@pytest.mark.parametrize(
    ("terms", "source"),
    [
        (["no leverage"], "guide `docs/guides/account-source.md` section 1"),
        (["last 50", "before the account was connected"], "`A0-account-source` AC-23"),
        (["broker's server time", "without a zone"], "`A0-account-source` D-4"),
        (["an hour off", "DST change"], "`A2-accounts` 6.4"),
        (["no ticket", "can each carry a `no_stop_loss` flag"], "`A2-discipline` 6.7"),
    ],
)
def test_ac2_ac29_each_account_source_limit_is_one_line_with_its_source(
    terms: list[str], source: str
) -> None:
    line = rule(ACCOUNT_FACTS, *terms)
    assert line is not None, terms
    assert line.startswith("- ")
    assert source in line


def test_ac2_ac29_the_account_facts_hold_one_line_per_limit_and_no_other() -> None:
    facts = [line for line in ACCOUNT_FACTS.splitlines() if line.startswith("- ")]
    assert len(facts) == 9
    assert all(re.search(r"\(.*`.*`.*\)", line) for line in facts)


@pytest.mark.parametrize(
    ("terms", "source"),
    [
        (["usually 3.5–5.5 h apart"], "guide `docs/guides/account-source.md` 4.2, 4.3"),
        (["gives open positions", "as of its last update"], "`docs/guides/account-source.md` 4.3"),
        (
            ["closed trade", "often missing", "last seen while", "`not provided` means not known"],
            "guide `docs/guides/account-source.md` 4.3",
        ),
        (
            ["never that there was none or that it was removed"],
            "`A2-closed-trade-values` AC-2, AC-4",
        ),
        (
            ["closed trade's profit already includes", "swap", "open position's does not"],
            "guide `docs/guides/account-source.md` 4.3",
        ),
    ],
)
def test_ct_ac10_the_account_facts_say_what_myfxbook_gives(terms: list[str], source: str) -> None:
    line = rule(ACCOUNT_FACTS, *terms)
    assert line is not None, terms
    assert line.startswith("- ")
    assert source in line


@pytest.mark.parametrize("gone", ["not confirmed", "when none was set", "at its close", "4.5 h"])
def test_ct_ac10_the_account_facts_no_longer_say_what_is_untrue(gone: str) -> None:
    assert gone not in ACCOUNT_FACTS


def test_ct_ac11_the_discipline_facts_give_the_interval_between_updates() -> None:
    assert rule(DISCIPLINE_FACTS, "account states", "usually 3.5–5.5 h apart") is not None
    assert "4.5 h" not in DISCIPLINE_FACTS


def test_ct_ac11_a_trade_between_two_updates_is_not_checked_for_a_missing_stop_loss() -> None:
    line = rule(
        DISCIPLINE_FACTS,
        "opened and closed between two Myfxbook updates",
        "can't be checked for a missing stop loss",
    )
    assert line is not None
    assert line.startswith("- ")
    assert "`A2-closed-trade-values` 6.1" in line


def test_ct_ac12_the_trades_tool_says_the_profit_includes_the_swap(
    requests: list[ModelRequest],
) -> None:
    tool = next(t for t in requests[0].tools if t["name"] == "get_account_trades")
    assert "A closed trade's profit already includes its swap" in tool["description"]


@pytest.mark.parametrize(
    ("terms", "source"),
    [
        (["after the account was connected", "does not prove"], "`A2-discipline` AC-5, AC-17"),
        (["all their accounts", "cannot differ per account"], "`A2-discipline` AC-4, AC-22"),
        (["by itself", "Trade reviews", "Discipline alerts"], "`A2-discipline` AC-23 to AC-25"),
    ],
)
def test_dc_each_fact_on_the_checks_is_one_line_with_its_source(
    terms: list[str], source: str
) -> None:
    line = rule(DISCIPLINE_FACTS, *terms)
    assert line is not None, terms
    assert line.startswith("- ")
    assert source in line


def test_ac2_ac30_answers_on_account_data_name_when_myfxbook_last_updated_it(
    requests: list[ModelRequest],
) -> None:
    section = requests[0].system.split("\n## Accounts\n")[1].split("\n## ")[0]
    line = rule(section, "account data", "Myfxbook last updated", "`updated`")
    assert line is not None and "by default" in line


def test_cg_ac35_the_facts_say_a_dip_between_updates_is_not_seen() -> None:
    line = rule(DISCIPLINE_FACTS, "challenge guard", "usually 3.5–5.5 h apart", "live equity")
    assert line is not None
    assert line.startswith("- ")
    assert "dip below a floor between two updates is not seen" in line
    assert "`A2-challenge-guard` AC-35" in line
