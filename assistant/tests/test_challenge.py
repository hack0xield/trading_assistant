"""Challenge rules, floors, shares, levels and new warnings (`A2-challenge-guard` AC-1,
AC-6–AC-14)."""

from datetime import UTC, datetime
from decimal import Decimal as D
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from assistant.domain.accounts import AccountState, ClosedTrade, Transfer
from assistant.domain.challenge import (
    NO_DAY_START,
    NO_VALUE,
    NO_ZONE,
    ChallengeRules,
    LimitStatus,
    NotChecked,
    RulesRefused,
    day_start_balance,
    last_reset,
    limits,
    merge,
    new_warnings,
    reset_zone_of,
    since_reset,
)

KYIV = ZoneInfo("Europe/Kyiv")  # UTC+2 in early March, the broker zone of these cases
# 10000 start, daily 5 % = 500, max 10 % = 1000
BASE = {"starting_balance": 10000, "daily_drawdown_pct": 5, "max_drawdown_pct": 10}
NOW = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)


def rules(**given: Any) -> ChallengeRules:
    return merge(None, BASE | given)


def state(
    equity: str | None, balance: str | None = "10000", updated: datetime = NOW
) -> AccountState:
    return AccountState(
        updated,
        None if balance is None else D(balance),
        None if equity is None else D(equity),
        (),
    )


def checked(
    equity: str, day_start: str = "10000", updated: datetime = NOW, **given: Any
) -> list[LimitStatus | NotChecked]:
    return limits(rules(**given), state(equity, updated=updated), D(day_start), KYIV)


def status(found: list[LimitStatus | NotChecked], limit: str) -> LimitStatus:
    [one] = [s for s in found if s.limit == limit]
    assert isinstance(one, LimitStatus)
    return one


def refused(given: dict[str, Any], stored: ChallengeRules | None = None) -> str:
    with pytest.raises(RulesRefused) as e:
        merge(stored, given)
    return "\n".join(e.value.problems)


def test_cg_ac1_the_defaults_of_the_fields_not_stated() -> None:
    r = merge(None, {"starting_balance": 10000, "max_drawdown_pct": 10})

    assert (r.daily_base, r.reset_zone, r.news_restriction) == ("initial", None, None)
    assert r.warning_levels == (50, 75, 90)
    assert r.defaults_in_use() == ["daily_base", "reset_zone", "news_restriction", "warning_levels"]


def test_cg_ac1_stated_fields_are_not_defaults() -> None:
    r = rules(daily_base="initial", news_restriction="none")

    assert r.defaults_in_use() == ["reset_zone", "warning_levels"]


@pytest.mark.parametrize(
    "given",
    [
        {"starting_balance": 10_000_000},
        {"daily_drawdown_pct": 0.5, "max_drawdown_pct": 50},
        {"profit_target_pct": 100},
        {"prop_firm": "x" * 60},
        {"news_restriction": {"minutes_before": 0, "minutes_after": 240}},
        {"warning_levels": [10, 99, 50, 60, 70]},
        {"reset_zone": "Europe/Prague", "daily_base": "day_start"},
    ],
)
def test_cg_ac1_the_ends_of_the_ranges_are_accepted(given: dict[str, Any]) -> None:
    rules(**given)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("starting_balance", 0),
        ("starting_balance", 10_000_001),
        ("daily_drawdown_pct", 0.4),
        ("max_drawdown_pct", 51),
        ("profit_target_pct", 101),
        ("prop_firm", "x" * 61),
        ("daily_base", "equity"),
        ("reset_zone", "Mars/Base"),
        ("news_restriction", {"minutes_before": 241, "minutes_after": 0}),
        ("news_restriction", {"minutes_before": 2}),
        ("warning_levels", []),
        ("warning_levels", [9]),
        ("warning_levels", [100]),
        ("warning_levels", [50, 50]),
        ("warning_levels", [50.5]),
        ("warning_levels", [10, 20, 30, 40, 50, 60]),
        ("starting_balance", True),
        ("max_drawdown_pct", None),
    ],
)
def test_cg_ac1_a_value_outside_its_range_is_refused_by_name(field: str, value: object) -> None:
    assert f"{field} needs" in refused(BASE | {field: value})


def test_cg_ac1_at_least_one_drawdown_and_the_starting_balance_every_problem_named() -> None:
    problems = refused({"leverage": 100, "profit_target_pct": 0})

    assert "leverage is not a field" in problems
    assert "starting_balance needs" in problems
    assert "profit_target_pct needs" in problems
    assert "daily_drawdown_pct or max_drawdown_pct" in problems


def test_cg_ac1_given_fields_go_over_the_stored_ones() -> None:
    merged = merge(rules(prop_firm="Acme"), {"max_drawdown_pct": 8})

    assert (merged.prop_firm, merged.daily_drawdown_pct, merged.max_drawdown_pct) == (
        "Acme",
        D("5"),
        D("8"),
    )


def test_cg_ac6_the_last_reset_is_the_latest_midnight_in_the_zone() -> None:
    # 2026-03-09 23:00 UTC is 2026-03-10 01:00 in Kyiv, whose midnight was 22:00 UTC
    assert last_reset(datetime(2026, 3, 9, 23, 0, tzinfo=UTC), KYIV) == datetime(
        2026, 3, 9, 22, 0, tzinfo=UTC
    )
    at_midnight = datetime(2026, 3, 9, 22, 0, tzinfo=UTC)
    assert last_reset(at_midnight, KYIV) == at_midnight


def closed(at: datetime, profit: str) -> ClosedTrade:
    return ClosedTrade(closed=at, profit=D(profit), commission=D(0), swap=D(0))


def test_cg_ac6_the_day_starts_without_what_closed_at_or_after_the_reset() -> None:
    # Broker times are Kyiv's; the reset is in Prague, whose midnight is 01:00 in Kyiv
    history = [
        closed(datetime(2026, 3, 10, 0, 59), "40"),  # before the reset
        closed(datetime(2026, 3, 10, 1, 0), "-100"),  # exactly at it: the new day's
        Transfer("deposit", datetime(2026, 3, 10, 9, 0), D("500")),
    ]
    r = rules(reset_zone="Europe/Prague")

    # 10000 + 100 - 500
    assert day_start_balance(r, D("10000"), history, NOW, KYIV) == D("9600")
    assert day_start_balance(r, D("10000"), history, NOW, None) is None
    assert day_start_balance(r, None, history, NOW, KYIV) is None


@pytest.mark.parametrize(
    ("base", "floor", "share"),
    [
        ("initial", "9500", "60"),  # amount 500: (10000 - 9700) / 500
        ("day_start", "9500", "60"),
    ],
)
def test_cg_ac7_the_daily_limit_on_a_day_that_starts_at_the_starting_balance(
    base: str, floor: str, share: str
) -> None:
    daily = status(checked("9700", daily_base=base), "daily")

    assert (daily.floor, daily.share, daily.day_start) == (D(floor), D(share), D("10000"))


def test_cg_ac7_the_two_daily_bases_differ_on_a_later_day() -> None:
    # Day start 12000: initial takes 5 % of 10000, day_start 5 % of 12000
    initial = status(checked("11700", "12000"), "daily")
    day_start = status(checked("11700", "12000", daily_base="day_start"), "daily")

    assert (initial.floor, initial.share) == (D("11500"), D("60"))
    assert (day_start.floor, day_start.share) == (D("11400"), D("50"))


def test_cg_ac7_no_share_at_or_above_the_days_start() -> None:
    assert status(checked("10100"), "daily").share == 0
    assert status(checked("10000"), "daily").share == 0


def test_cg_ac7_a_day_start_that_is_not_known_checks_no_daily_limit() -> None:
    found = limits(rules(), state("9000"), None, KYIV)

    assert found[0] == NotChecked("daily", NO_DAY_START)
    assert status(found, "max").share == 100


def test_cg_ac8_the_max_limit_is_from_the_starting_balance() -> None:
    # amount 1000: (10000 - 9250) / 1000 = 75 %, floor 9000
    one = status(checked("9250", "9300"), "max")

    assert (one.floor, one.share, one.money_left, one.day_start) == (
        D("9000"),
        D("75"),
        D("250"),
        None,
    )
    assert status(checked("10500"), "max").share == 0


@pytest.mark.parametrize(
    ("equity", "level", "left"),
    [
        ("9500.01", None, "500.01"),  # 49.999 %
        ("9500", 50, "500"),
        ("9100", 90, "100"),
        ("9000", 100, "0"),
        ("8900", 100, "-100"),
    ],
)
def test_cg_ac9_the_level_and_the_money_left(equity: str, level: int | None, left: str) -> None:
    one = status(checked(equity), "max")

    assert (one.level, one.money_left) == (level, D(left))


def test_cg_ac10_without_equity_the_balance_is_used_and_marked() -> None:
    found = limits(rules(), state(None, "9500"), D("10000"), KYIV)

    assert [(s.basis, s.used) for s in found if isinstance(s, LimitStatus)] == [
        ("balance", D("9500"))
    ] * 2
    assert status(checked("9500"), "max").basis == "equity"


def test_cg_ac11_without_a_broker_zone_only_the_max_limit_is_checked() -> None:
    found = limits(rules(reset_zone="Europe/Prague"), state("9500"), None, None)

    assert found[0] == NotChecked("daily", NO_ZONE)
    assert status(found, "max").level == 50


def test_cg_ac12_a_state_without_equity_or_balance_checks_nothing() -> None:
    found = limits(rules(), state(None, None), D("10000"), KYIV)

    assert found == [NotChecked("daily", NO_VALUE), NotChecked("max", NO_VALUE)]
    assert new_warnings(found, []) == []


def warned(current: str, previous: str) -> list[tuple[str, int | None]]:
    return [(s.limit, s.level) for s in new_warnings(checked(current), checked(previous))]


def test_cg_ac13_a_higher_level_warns_once_at_the_new_level() -> None:
    # daily amount 500: 9800 is 40 %, 9540 is 92 %; max amount 1000: 46 %
    assert warned("9540", "9800") == [("daily", 90)]
    assert warned("9540", "9540") == []
    assert warned("9800", "9540") == []  # fallen back
    assert warned("9000", "8900") == []  # both past the floor, level 100
    # both limits at once
    assert warned("9400", "9800") == [("daily", 100), ("max", 50)]


def test_cg_ac13_a_daily_level_from_before_the_reset_counts_as_none() -> None:
    r = rules()
    zone = reset_zone_of(r, KYIV)
    before = datetime(2026, 3, 9, 21, 59, tzinfo=UTC)  # the reset of NOW is 22:00 UTC
    previous = checked("9400", updated=before)

    carried = since_reset(previous, before, NOW, zone)
    assert [(s.limit, s.level) for s in new_warnings(checked("9400"), carried)] == [("daily", 100)]
    same_day = datetime(2026, 3, 9, 22, 0, tzinfo=UTC)
    assert new_warnings(checked("9400"), since_reset(previous, same_day, NOW, zone)) == []


def test_cg_ac14_without_a_previous_state_the_level_was_none() -> None:
    assert [s.limit for s in new_warnings(checked("9400"), [])] == ["daily", "max"]
    assert new_warnings(checked("9900"), []) == []
