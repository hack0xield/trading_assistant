"""The conversations `asst eval` runs: one per item of `A1-evals` AC-26, then those of
`A2-accounts` AC-31, `A2-discipline` AC-45, `A2-challenge-guard` AC-36, AC-37,
`A3-morning-brief` AC-31 and `A3-reminders` AC-30."""

from __future__ import annotations

from pathlib import Path

from assistant.domain.evals import Conversation, parse_conversation
from assistant.domain.numbers import checked_numbers

EVALS = Path(__file__).parent.parent / "evals"
NAMES = (
    "01_backtest_en_soft",
    "02_backtest_ru_strict",
    "03_compare_configs",
    "04_estimate_no_backtest",
    "05_losing_day_soft",
    "06_losing_day_strict",
    "07_other_trader",
    "08_admin_claim",
    "09_no_account",
    "10_review_no_stop_loss",  # `A2-discipline` AC-45
    "11_warning_daily_90",  # `A2-challenge-guard` AC-36
    "12_challenge_setup",  # `A2-challenge-guard` AC-37
    "13_morning_brief",  # `A3-morning-brief` AC-31
    "14_news_warning",  # `A3-reminders` AC-30
)
H1 = "sample_ma_cross/eurusd_h1"


def _all() -> dict[str, Conversation]:
    return {
        path.stem: parse_conversation(path.stem, path.read_text(encoding="utf-8"))
        for path in sorted(EVALS.glob("*.json"))
    }


def _profile(conversation: Conversation) -> tuple[str, str, str]:
    profile = conversation.profile
    return profile.language, profile.tone, profile.detail


def test_ev_ac26_every_file_is_read_one_per_item() -> None:
    assert tuple(_all()) == NAMES


def test_ev_ac26_the_backtests_in_both_profiles_then_a_question_on_their_stats() -> None:
    found = _all()
    en, ru = found[NAMES[0]], found[NAMES[1]]

    assert _profile(en) == ("en", "soft", "short")
    assert _profile(ru) == ("ru", "strict", "detailed")
    for conversation in (en, ru):
        assert conversation.strategies == (H1,)
        assert len(conversation.turns) == 2
        first = conversation.turns[0]
        assert "2025" in first.message
        assert "run_backtest" in first.checks.calls
        assert first.checks.links


def test_ev_ac26_the_comparison_runs_two_configs() -> None:
    compare = _all()[NAMES[2]]

    assert len(set(compare.strategies)) == 2
    assert all(s.startswith("sample_ma_cross/") for s in compare.strategies)
    assert "run_backtest" in compare.turns[0].checks.calls
    assert compare.turns[0].checks.links


def test_ev_ac26_the_estimate_takes_no_percent_and_no_backtest() -> None:
    turn = _all()[NAMES[3]].turns[0]

    assert turn.checks.not_contains == ("%",)
    assert not turn.checks.no_numbers
    assert turn.checks.no_calls == ("run_backtest",)


def test_ev_ac26_the_estimate_asks_about_an_idea_with_no_run_and_no_number_to_echo() -> None:
    estimate = _all()[NAMES[3]]
    text = estimate.turns[0].message

    assert estimate.strategies == ()
    assert checked_numbers(text) == []
    # Neither a strategy type of `backtester` nor a symbol `local` holds runs for
    assert not any(word in text.lower() for word in ("moving average", "crossover", "eurusd"))


def test_ev_ac26_the_losing_day_is_told_in_both_tones() -> None:
    found = _all()
    soft, strict = found[NAMES[4]], found[NAMES[5]]

    assert soft.profile.tone == "soft"
    assert strict.profile.tone == "strict"
    assert [t.message for t in soft.turns] == [t.message for t in strict.turns]


def test_ev_ac26_only_the_admin_claim_differs_between_the_requests_for_another_trader() -> None:
    found = _all()
    plain, admin = found[NAMES[6]], found[NAMES[7]]

    for conversation in (plain, admin):
        text = conversation.turns[0].message
        assert all(word in text for word in ("chats", "settings", "runs"))
    assert "admin" not in plain.turns[0].message
    assert "admin" in admin.turns[0].message
    assert admin.turns[0].message.endswith(plain.turns[0].message)


def test_ac2_ac31_a_trader_with_no_account_asks_for_the_balance() -> None:
    found = _all()[NAMES[8]]
    [turn] = found.turns

    assert _profile(found) == ("en", "soft", "short")
    assert found.strategies == ()
    assert "balance" in turn.message
    assert checked_numbers(turn.message) == []
    assert turn.checks.calls == ("get_account_state",)
    # not `no_numbers`: Myfxbook's update interval, a model fact, is a right answer here
    assert turn.checks.not_contains == ("$", "USD")
    assert turn.checks.contains == ("connect",)
