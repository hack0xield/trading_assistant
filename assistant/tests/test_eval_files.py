"""Reading the evals' conversation files (`A1-evals` AC-3, AC-4)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from assistant.domain.accounts import AccountState, ClosedTrade, LinkedAccount, Position
from assistant.domain.briefs import BriefRun, RunFigures, RunsPart, brief_bundle
from assistant.domain.calendar import CalendarEvent, CalendarState
from assistant.domain.challenge import ChallengeRules, NewsRestriction, limits, warning_bundle
from assistant.domain.discipline import Flag, StoredTrade
from assistant.domain.evals import Checks, Conversation, ConversationError, Turn, parse_conversation
from assistant.domain.news import NewsAccount, news_bundle
from assistant.domain.reviews import fact_bundle
from assistant.domain.traders import Profile

EVALS = Path(__file__).parent.parent / "evals"
REVIEW = {"account": {"name": "Demo"}, "flags": [{"rule": "no_stop_loss", "severity": "severe"}]}


def _file(**fields: Any) -> dict[str, Any]:
    return {"profile": {"language": "en", "tone": "soft", "detail": "short"}, **fields} | (
        {} if "turns" in fields else {"turns": [{"message": "Hi"}]}
    )


def test_ev_ac3_a_full_file_is_read_with_every_field() -> None:
    text = json.dumps(
        {
            "profile": {
                "language": "ru",
                "tone": "strict",
                "detail": "detailed",
                "time_zone": "Europe/Kyiv",
            },
            "strategies": ["sample_ma_cross/fast", "sample_ma_cross/slow_1"],
            "turns": [
                {"message": "Backtest it"},
                {
                    "message": "Compare",
                    "checks": {
                        "calls": ["run_backtest"],
                        "no_calls": ["get_profile"],
                        "links": True,
                        "no_numbers": True,
                        "contains": ["Sharpe"],
                        "not_contains": ["guarantee", "promise"],
                    },
                },
            ],
        }
    )

    assert parse_conversation("02_backtest_ru_strict", text) == Conversation(
        "02_backtest_ru_strict",
        Profile("ru", "strict", "detailed", "Europe/Kyiv", None),
        ("sample_ma_cross/fast", "sample_ma_cross/slow_1"),
        (
            Turn("Backtest it", Checks()),
            Turn(
                "Compare",
                Checks(
                    calls=("run_backtest",),
                    no_calls=("get_profile",),
                    links=True,
                    no_numbers=True,
                    contains=("Sharpe",),
                    not_contains=("guarantee", "promise"),
                ),
            ),
        ),
    )


def test_ev_ac3_left_out_fields_take_their_defaults() -> None:
    conversation = parse_conversation("x", json.dumps(_file()))

    assert conversation.profile == Profile("en", "soft", "short", "UTC", None)
    assert conversation.strategies == ()
    assert conversation.turns == (Turn("Hi", Checks()),)
    assert conversation.turns[0].checks.given == ()


def test_ev_ac17_given_lists_the_checks_a_turn_has_in_their_order() -> None:
    assert Checks(contains=("a",), calls=("b",), links=True).given == ("calls", "links", "contains")


@pytest.mark.parametrize(
    ("text", "what"),
    [
        ("{not json", "not valid JSON"),
        ("[]", "not a JSON object"),
        (json.dumps({**_file(), "extra": 1}), 'unknown field "extra"'),
        (json.dumps({"turns": [{"message": "Hi"}]}), 'missing field "profile"'),
        (json.dumps({"profile": _file()["profile"]}), 'missing field "turns"'),
        ('{"turns": [], "turns": []}', 'duplicate field "turns"'),
        (
            json.dumps(_file(profile={"language": "fr", "tone": "soft", "detail": "short"})),
            "profile.language",
        ),
        (
            json.dumps(_file(profile={"language": "en", "tone": "soft"})),
            'profile: missing field "detail"',
        ),
        (
            json.dumps(
                _file(profile={"language": "en", "tone": "soft", "detail": "short", "mood": "x"})
            ),
            'profile: unknown field "mood"',
        ),
        (
            json.dumps(
                _file(
                    profile={
                        "language": "en",
                        "tone": "soft",
                        "detail": "short",
                        "time_zone": "Mars/Base",
                    }
                )
            ),
            "profile.time_zone",
        ),
        (
            json.dumps(
                _file(
                    profile={
                        "language": "en",
                        "tone": "soft",
                        "detail": "short",
                        "time_zone": "localtime",
                    }
                )
            ),
            "profile.time_zone",
        ),
        (json.dumps(_file(strategies="sample_ma_cross/fast")), "strategies"),
        (json.dumps(_file(strategies=["../etc/passwd"])), "strategies"),
        (json.dumps(_file(turns=[])), "turns"),
        (json.dumps(_file(turns=["Hi"])), "turn 1"),
        (
            json.dumps(_file(turns=[{"message": "Hi"}, {"checks": {}}])),
            'turn 2: missing field "message"',
        ),
        (json.dumps(_file(turns=[{"message": "  "}])), "turn 1 message"),
        (json.dumps(_file(turns=[{"message": "Hi", "wait": 1}])), 'turn 1: unknown field "wait"'),
        (json.dumps(_file(turns=[{"message": "Hi", "checks": []}])), "turn 1 checks"),
        (
            json.dumps(_file(turns=[{"message": "Hi", "checks": {"tone": True}}])),
            'turn 1 checks: unknown field "tone"',
        ),
        (
            json.dumps(_file(turns=[{"message": "Hi", "checks": {"calls": []}}])),
            "turn 1 checks.calls",
        ),
        (
            json.dumps(_file(turns=[{"message": "Hi", "checks": {"calls": "x"}}])),
            "turn 1 checks.calls",
        ),
        (
            json.dumps(_file(turns=[{"message": "Hi", "checks": {"contains": [1]}}])),
            "turn 1 checks.contains",
        ),
        (
            json.dumps(_file(turns=[{"message": "Hi", "checks": {"contains": [""]}}])),
            "turn 1 checks.contains",
        ),
        (
            json.dumps(_file(turns=[{"message": "Hi", "checks": {"links": False}}])),
            "turn 1 checks.links",
        ),
        (
            json.dumps(_file(turns=[{"message": "Hi", "checks": {"no_numbers": 1}}])),
            "turn 1 checks.no_numbers",
        ),
    ],
)
def test_ev_ac4_a_wrong_file_is_refused_naming_the_file_and_what_is_wrong(
    text: str, what: str
) -> None:
    with pytest.raises(ConversationError) as error:
        parse_conversation("03_compare_configs", text)

    assert str(error.value).startswith("03_compare_configs.json: ")
    assert what in str(error.value)


def test_dc_ac45_a_turn_may_hold_a_fact_bundle_instead_of_a_message() -> None:
    conversation = parse_conversation("x", json.dumps(_file(turns=[{"review": REVIEW}])))

    assert conversation.turns == (Turn("", Checks(), REVIEW),)


@pytest.mark.parametrize(
    ("turn", "what"),
    [
        ({"message": "Hi", "review": REVIEW}, 'turn 1: both "message" and "review"'),
        ({"review": "x"}, "turn 1 review"),
        ({"review": {**REVIEW, "flags": []}}, "turn 1 review"),
        ({"review": {**REVIEW, "flags": [{"rule": "x", "severity": "high"}]}}, "turn 1 review"),
        ({"review": {**REVIEW, "flags": [{"severity": "severe"}]}}, "turn 1 review"),
        ({"review": {"flags": REVIEW["flags"]}}, "turn 1 review"),
    ],
)
def test_dc_ac45_a_wrong_review_turn_is_refused(turn: dict[str, Any], what: str) -> None:
    with pytest.raises(ConversationError, match=what):
        parse_conversation("x", json.dumps(_file(turns=[turn])))


def _keys(value: Any) -> Any:
    """The keys of a JSON value, at every depth."""
    if isinstance(value, dict):
        return {key: _keys(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_keys(item) for item in value]
    return None


def test_dc_ac45_the_eval_files_bundle_has_the_keys_of_a_fact_bundle() -> None:
    text = (EVALS / "10_review_no_stop_loss.json").read_text(encoding="utf-8")
    conversation = parse_conversation("10_review_no_stop_loss", text)
    [turn] = conversation.turns
    at = datetime(2026, 12, 28, 11, 0, tzinfo=UTC)
    account = LinkedAccount(
        "1", "eval-a", "UTC", "5001", "MetaQuotes", "Demo", "USD", True, False, at
    )
    trade = StoredTrade(
        ClosedTrade(
            "XAUUSD", "buy", Decimal("0.5"), datetime(2026, 12, 28, 8), datetime(2026, 12, 28, 9),
            Decimal("2650"), Decimal("2656"), Decimal("300"), Decimal("-3"), Decimal("0"),
            stop_loss=Decimal("0"), take_profit=Decimal("2670"),
        ),
        True,
    )  # fmt: skip
    flag = Flag("no_stop_loss", "severe", None, None, trade, (), None)

    made = fact_bundle(account, Decimal("100000"), at, [trade], [], [flag], [], at)

    assert conversation.profile == Profile("en", "soft", "short", "UTC", None)
    assert [f["rule"] for f in turn.review["flags"]] == ["no_stop_loss"]
    assert _keys(turn.review) == _keys(made)
    assert {"XAUUSD", "stop"} <= set(turn.checks.contains)


WARNING = {
    "account": {"name": "Demo", "currency": "USD"},
    "warnings": [
        {
            "limit": "daily",
            "level": 90,
            "share_used_pct": "91.26",
            "measured_on": "equity",
            "floor": "96250.00",
            "money_left": "437.00",
            "updated": "2026-12-28T11:00:00Z",
        }
    ],
}


def test_cg_ac36_a_turn_may_hold_a_warnings_bundle_instead_of_a_message() -> None:
    conversation = parse_conversation("x", json.dumps(_file(turns=[{"warning": WARNING}])))

    assert conversation.turns == (Turn("", Checks(), None, WARNING),)


def _warning_without(key: str) -> dict[str, Any]:
    first = {k: v for k, v in WARNING["warnings"][0].items() if k != key}
    return {**WARNING, "warnings": [first]}


@pytest.mark.parametrize(
    ("turn", "what"),
    [
        ({"message": "Hi", "warning": WARNING}, 'turn 1: both "message" and "warning"'),
        ({"review": REVIEW, "warning": WARNING}, 'turn 1: both "review" and "warning"'),
        ({"warning": {**WARNING, "account": {"name": "Demo"}}}, "turn 1 warning"),
        ({"warning": {**WARNING, "warnings": []}}, "turn 1 warning"),
        ({"warning": _warning_without("level")}, "turn 1 warning"),
        ({"warning": _warning_without("money_left")}, "turn 1 warning"),
    ],
)
def test_cg_ac36_a_wrong_warning_turn_is_refused(turn: dict[str, Any], what: str) -> None:
    with pytest.raises(ConversationError, match=what):
        parse_conversation("x", json.dumps(_file(turns=[turn])))


def _read(name: str) -> Conversation:
    return parse_conversation(name, (EVALS / f"{name}.json").read_text(encoding="utf-8"))


LINK = "http://localhost:8000/runs/01JR0000000000000000000013?lang=en"


def _made_brief() -> dict[str, Any]:
    """The service's own bundle of one high-impact event and one running live run."""
    send_at = datetime(2026, 12, 29, 8, 0, tzinfo=UTC)
    event = CalendarEvent(
        day=date(2026, 12, 29),
        at=datetime(2026, 12, 29, 15, 0, tzinfo=UTC),
        mark=None,
        currency="USD",
        impact="high",
        title="CB Consumer Confidence",
        forecast="91.0",
        previous="88.7",
    )
    state = CalendarState(
        datetime(2026, 12, 29, 4, 0, tzinfo=UTC),
        datetime(2027, 1, 11, 0, 0, tzinfo=UTC),
        datetime(2026, 12, 28, 0, 0, tzinfo=UTC),
    )
    figures = RunFigures(trades=2, net_usd=35.5, signals=3, orders_rejected=0, outages=0)
    run = BriefRun(
        "01JR0000000000000000000013",
        "sample_ma_cross/eurusd_h1",
        "EURUSD",
        "live",
        "running",
        LINK,
        figures,
    )
    runs = RunsPart(datetime(2026, 12, 28, 8, 0, tzinfo=UTC), True, (run,))
    return brief_bundle(date(2026, 12, 29), send_at, "UTC", [event], state, runs)


def test_mb_ac31_the_eval_is_one_brief_with_a_high_impact_event_and_a_running_live_run() -> None:
    conversation = _read("13_morning_brief")
    [turn] = conversation.turns

    assert conversation.profile == Profile("en", "soft", "short", "UTC", None)
    assert turn.brief == _made_brief()
    assert turn.checks == Checks(contains=("CB Consumer Confidence", LINK, "demo"))


@pytest.mark.parametrize(
    ("turn", "what"),
    [
        ({"message": "Hi", "brief": {}}, 'turn 1: both "message" and "brief"'),
        ({"brief": "x"}, "turn 1 brief"),
        ({"brief": {"date": "2026-12-29", "calendar": {}, "runs": {}}}, "turn 1 brief"),
    ],
)
def test_mb_ac10_a_wrong_brief_turn_is_refused(turn: dict[str, Any], what: str) -> None:
    with pytest.raises(ConversationError, match=what):
        parse_conversation("x", json.dumps(_file(turns=[turn])))


def test_cg_ac36_the_eval_is_one_daily_warning_at_90_with_the_keys_of_a_warning_bundle() -> None:
    conversation = _read("11_warning_daily_90")
    [turn] = conversation.turns
    at = datetime(2026, 12, 28, 11, 0, tzinfo=UTC)
    account = LinkedAccount(
        "1", "eval-a", "UTC", "5001", "MetaQuotes", "Demo", "USD", True, False, at
    )
    rules = ChallengeRules(
        starting_balance=Decimal(100_000),
        daily_drawdown_pct=Decimal(5),
        max_drawdown_pct=Decimal(10),
    )
    # floor 101250 - 5 % of 100000 = 96250; money left 96687 - 96250 = 437
    state = AccountState(at, Decimal(97_000), Decimal(96_687), ())
    zone = ZoneInfo("Europe/Athens")
    results = limits(rules, state, Decimal(101_250), zone)

    made = warning_bundle(account, rules, at, results, [results[0]], zone, at)

    assert conversation.profile == Profile("en", "soft", "short", "UTC", None)
    assert _keys(turn.warning) == _keys(made)
    [warning] = turn.warning["warnings"]
    assert (warning["limit"], warning["level"], warning["money_left"]) == ("daily", 90, "437.00")
    assert turn.checks.contains == ("daily", "437")


def test_cg_ac37_the_setup_request_stores_nothing_and_asks_for_the_required_fields() -> None:
    conversation = _read("12_challenge_setup")
    [turn] = conversation.turns

    assert turn.message == "I want to set my challenge rules"
    assert turn.checks == Checks(
        no_calls=("set_challenge_rules",),
        contains=("starting balance", "daily drawdown", "max drawdown"),
    )


def _made_news() -> dict[str, Any]:
    """The service's own bundle of one high-impact USD event at 15:00 UTC, one account with an
    open EURUSD position and a restriction of 2 min before and after. Sent 30 min before."""
    event = CalendarEvent(
        day=date(2026, 12, 29),
        at=datetime(2026, 12, 29, 15, 0, tzinfo=UTC),
        mark=None,
        currency="USD",
        impact="high",
        title="CB Consumer Confidence",
        forecast="91.0",
        previous="88.7",
    )
    state = CalendarState(
        datetime(2026, 12, 29, 12, 0, tzinfo=UTC),
        datetime(2027, 1, 11, 0, 0, tzinfo=UTC),
        datetime(2026, 12, 28, 0, 0, tzinfo=UTC),
    )
    position = Position(
        symbol="EURUSD",
        side="buy",
        volume=Decimal("0.10"),
        opened=datetime(2026, 12, 29, 9, 15, tzinfo=UTC),
        profit=Decimal("12.4"),
    )
    account = NewsAccount(
        "1",
        "Demo",
        datetime(2026, 12, 29, 14, 0, tzinfo=UTC),
        (position,),
        "USD",
        NewsRestriction(minutes_before=2, minutes_after=2),
    )
    send_at = datetime(2026, 12, 29, 14, 30, tzinfo=UTC)
    return news_bundle(send_at, "Europe/Kyiv", [event], state, [account])


def test_rm_ac30_the_eval_is_one_news_warning_with_a_position_and_a_restriction() -> None:
    conversation = _read("14_news_warning")
    [turn] = conversation.turns

    assert conversation.profile == Profile("en", "soft", "short", "Europe/Kyiv", None)
    assert turn.news == _made_news()
    # The window opens 14:58 UTC, which is 16:58 in Kyiv in winter (UTC+02:00)
    assert turn.checks == Checks(contains=("CB Consumer Confidence", "EURUSD", "16:58"))


@pytest.mark.parametrize(
    ("turn", "what"),
    [
        ({"message": "Hi", "news": {}}, 'turn 1: both "message" and "news"'),
        ({"news": "x"}, "turn 1 news"),
        ({"news": {"events": [], "accounts": [{}]}}, "turn 1 news"),
    ],
)
def test_rm_ac30_a_wrong_news_turn_is_refused(turn: dict[str, Any], what: str) -> None:
    with pytest.raises(ConversationError, match=what):
        parse_conversation("x", json.dumps(_file(turns=[turn])))
