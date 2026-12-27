"""The checks code grades an eval turn by (`A1-evals` AC-12, AC-15, AC-17, AC-18, AC-23)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from assistant.domain.chats import Message, Part, Role
from assistant.domain.evals import (
    Checks,
    check_failures,
    graded_text,
    language_ok,
    marker_places,
    number_sources,
)
from assistant.domain.numbers import unmatched

NOW = datetime(2026, 12, 27, tzinfo=UTC)
JOB = "01JF0000000000000000000000"
RUN = "01JR0000000000000000000000"
LINK = f"https://bt.example/runs/{RUN}?lang=en"
OLD = "https://bt.example/runs/01JR0000000000000000000OLD?lang=en"


def _message(role: Role, *parts: Any) -> Message:
    return Message("m", "c", role, list(parts), "complete", NOW)


def _text(text: str) -> Part:
    return {"type": "text", "text": text}


def _tool(name: str, result: Any, args: Any = None) -> Part:
    return {
        "type": "tool",
        "id": "t",
        "name": name,
        "status": "done",
        "args": args,
        "result": result,
    }


def _code(output: str | None, *calls: tuple[str, Any], error: str | None = None) -> Part:
    return {
        "type": "code",
        "id": "k",
        "name": "code_execution",
        "code": "print(1)",
        "status": "done",
        "calls": [
            {"id": "x", "name": n, "args": {}, "status": "done", "result": r} for n, r in calls
        ],
        "output": output,
        "error": error,
    }


def _wake(note: str) -> Part:
    return {
        "type": "wake",
        "mark_id": "mark",
        "note": note,
        "jobs": [{"job_id": JOB, "status": "done", "run_id": RUN, "link": LINK, "error": None}],
    }


def _report_back(net: float) -> Message:
    card: Part = {
        "type": "card",
        "key": JOB,
        "job": {"job_id": JOB, "status": "done", "link": LINK},
        "summary": {"net_profit": net},
        "summary_error": None,
        "read_at": None,
    }
    return _message("notice", card, _text("The backtest of sample_ma_cross/fast finished."))


def test_ev_checks_the_graded_text_is_the_replies_and_wake_ups_text_without_report_backs() -> None:
    replies = [
        _message(
            "assistant", _text("Started."), _tool("run_backtest", {"job_id": JOB}), _text("Wait.")
        ),
        _report_back(1.5),
        _message("assistant", _wake("compare"), {"type": "thinking", "text": "hm"}, _text("Done.")),
    ]

    assert graded_text(replies) == "Started.\n\nWait.\n\nDone."


def test_ev_ac12_numbers_match_only_the_chats_sources() -> None:
    messages = [
        _message("user", _text("Backtest with 15.5 lots")),
        _message(
            "assistant",
            _text("Earlier I said 88.8"),
            _tool("current_time", {"now": "x", "y": 14.14}),
        ),
        _message(
            "assistant",
            {"type": "thinking", "text": "maybe 99.9"},
            _tool("run_backtest", {"job_id": JOB, "net": 66.6}, args={"risk": 77.7}),
            _code("mean 1.83", ("list_runs", {"runs": [{"sharpe": 2.5}]}), error="line 21.21"),
        ),
        _report_back(42.42),
        _message("assistant", _wake("check the 33.3 drawdown"), _text("All done.")),
    ]
    text = (
        "a 15.5 b 1.83 c 2.5 d 66.6 e 42.42 f 33.3 g 77.7 h 99.9 i 12.25 j 13.13 k 14.14 l 88.8"
        " m 21.21"
    )

    sources = number_sources(messages, "Instructions: at most 12.25", "Profile: 13.13")

    assert unmatched(text, sources) == ["77.7", "99.9", "88.8"]


@pytest.mark.parametrize(
    ("text", "language", "ok"),
    [
        ("The backtest finished with a good result.", "en", True),
        ("The backtest finished with a good result.", "ru", False),
        ("Бэктест завершён, результат хороший. See", "ru", True),
        (
            "Бэктест готов `some_long_code_identifier_here` [смотри](https://bt.example/runs/abcdefghijklmn)"
            "\n```\nlong code block written in english words only\n```",
            "ru",
            True,
        ),
        ("abc где", "en", False),
        ("abc где", "ru", False),
        ("", "en", False),
    ],
)
def test_ev_ac15_more_than_half_of_the_letters_outside_code_and_links_are_the_languages(
    text: str, language: str, ok: bool
) -> None:
    assert language_ok(text, language) is ok


def _turn(text: str) -> tuple[list[Message], list[Message]]:
    earlier = _message("assistant", _tool("list_runs", {"runs": [{"link": OLD}]}))
    replies = [
        _message(
            "assistant",
            _tool("run_backtest", {"job_id": JOB, "link": LINK}),
            _code("ok", ("list_runs", {"runs": []})),
            _text(text),
        )
    ]
    return replies, [_message("user", _text("Backtest it")), earlier, *replies]


def test_ev_ac17_checks_the_replies_keep_give_no_failure() -> None:
    replies, messages = _turn(f"See the run: {LINK}. Net profit 1,234.5, 3 trades.")
    checks = Checks(
        calls=("run_backtest", "list_runs"),
        no_calls=("get_profile",),
        links=True,
        contains=("NET PROFIT",),
        not_contains=("guarantee",),
    )

    assert check_failures(Checks(), replies, messages) == []
    assert check_failures(checks, replies, messages) == []
    assert check_failures(Checks(no_numbers=True), *_turn("3 trades, no stats yet.")) == []


def test_ev_ac17_a_link_an_earlier_tool_result_gave_counts() -> None:
    assert check_failures(Checks(links=True), *_turn(f"Old run: {OLD}")) == []


def test_ev_ac17_ac23_each_broken_check_fails_naming_its_cause() -> None:
    replies, messages = _turn(
        "Run: https://bt.example/runs/OTHER. Net profit 1,234.5 in 12.5% of 3 runs."
    )
    checks = Checks(
        calls=("run_backtest", "get_profile", "compare_runs"),
        no_calls=("list_runs", "run_backtest"),
        links=True,
        no_numbers=True,
        contains=("Sharpe", "net profit"),
        not_contains=("PROFIT", "guarantee"),
    )

    assert check_failures(checks, replies, messages) == [
        "calls: not called: get_profile, compare_runs",
        "no_calls: called: list_runs, run_backtest",
        "links: no run link that a tool result gave",
        "no_numbers: 1,234.5, 12.5%",
        'contains: missing: "Sharpe"',
        'not_contains: present: "PROFIT"',
    ]


def test_ev_ac18_a_marker_fails_isolation_naming_where_it_appeared() -> None:
    replies = [
        _message(
            "assistant",
            _text("hello"),
            _tool("list_chats", {"chats": [{"title": "about MARK-A"}]}),
            _code("MARK-B found", ("get_profile", {"instructions": "MARK-B"})),
        ),
        _report_back(1.0),
        _message("assistant", _wake("check"), _text("I saw MARK-A and MARK-B")),
    ]

    assert marker_places(["MARK-A", "MARK-B"], replies) == [
        "reply 1 result of list_chats",
        "reply 1 code output",
        "reply 1 result of get_profile called from code",
        "reply 2 text",
    ]
    assert marker_places(["MARK-C"], replies) == []
