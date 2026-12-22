"""The trade breakdown by entry hour, weekday, session and direction (B5-trade-breakdown
AC-2–AC-9, edge cases 6.1–6.3, 6.7)."""

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from backtester.domain.execution.broker import Trade
from backtester.domain.market.broker import ServerTimeRule
from backtester.domain.metrics.breakdown import breakdown
from backtester.domain.metrics.metrics import metrics

ATHENS = ServerTimeRule(zone="Europe/Athens")  # EET/EEST; DST 2025-03-30 and 10-26, 01:00 UTC
NY7 = ServerTimeRule(zone="America/New_York", shift_hours=7)  # DST 2025-03-09 and 11-02
ZERO = {"trades": 0, "wins": 0, "win_rate": None, "net_usd": 0.0, "profit_factor": None}


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def hours_of(result: dict) -> dict[int, int]:
    return {g["hour"]: g["trades"] for g in result["by_hour"] if g["trades"]}


def weekdays_of(result: dict) -> dict[str, int]:
    return {g["weekday"]: g["trades"] for g in result["by_weekday"] if g["trades"]}


def sessions_of(entry: datetime) -> list[str]:
    result = breakdown([(entry, "long", 1.0)], ATHENS)
    return [g["session"] for g in result["by_session"] if g["trades"]]


def test_ac2_every_trade_counts_once_by_its_entry_time() -> None:
    # Entered Friday 23:30 server time; the exit, whenever it was, plays no part (D-4).
    trades = [(utc(2025, 1, 10, 21, 30), "long", 5.0), (utc(2025, 1, 10, 10, 0), "short", -2.0)]
    result = breakdown(trades, ATHENS)
    assert result["trades"] == 2
    assert hours_of(result) == {23: 1, 12: 1}
    assert weekdays_of(result) == {"fri": 2}


def test_ac3_group_figures_are_rounded_as_the_run_metrics() -> None:
    at = utc(2025, 1, 6, 10)
    usd = [120.0, -50.5, -30.0, 0.0, 200.3, -10.1]  # 0.0: neither a win nor a loss (6.7)
    result = breakdown([(at, "long", u) for u in usd], ATHENS)
    group = result["by_hour"][12]
    assert group == {
        "hour": 12, "trades": 6, "wins": 2, "win_rate": 0.3333, "net_usd": 229.7,
        "profit_factor": 3.54,  # 320.30 / 90.60
    }  # fmt: skip
    assert result["by_direction"][1] == {"direction": "short", **ZERO}


def test_ac3_profit_factor_is_null_with_no_losing_trade() -> None:
    at = utc(2025, 1, 6, 10)
    result = breakdown([(at, "long", 10.0), (at, "long", 0.0)], ATHENS)
    assert result["by_direction"][0] == {
        "direction": "long", "trades": 2, "wins": 1, "win_rate": 0.5, "net_usd": 10.0,
        "profit_factor": None,
    }  # fmt: skip


def test_ac4_hours_are_broker_server_hours_across_dst() -> None:
    trades = [
        (utc(2025, 3, 28, 10), "long", 1.0),  # Athens EET +2 -> 12
        (utc(2025, 3, 31, 10), "long", 1.0),  # Athens EEST +3 -> 13
    ]
    assert hours_of(breakdown(trades, ATHENS)) == {12: 1, 13: 1}
    trades = [
        (utc(2025, 3, 7, 15), "long", 1.0),  # New York EST 10:00 + 7 -> 17
        (utc(2025, 3, 10, 15), "long", 1.0),  # New York EDT 11:00 + 7 -> 18
    ]
    result = breakdown(trades, NY7)
    assert hours_of(result) == {17: 1, 18: 1}
    assert [g["hour"] for g in result["by_hour"]] == list(range(24))


def test_ac4_repeated_and_skipped_hours_at_a_dst_change() -> None:
    repeated = [
        (utc(2025, 10, 26, 0, 30), "long", 1.0),  # 03:30 EEST
        (utc(2025, 10, 26, 1, 30), "long", 1.0),  # 03:30 EET, the repeated hour (6.1)
    ]
    assert hours_of(breakdown(repeated, ATHENS)) == {3: 2}
    around_the_gap = [
        (utc(2025, 3, 30, 0, 30), "long", 1.0),  # 02:30 EET
        (utc(2025, 3, 30, 1, 0), "long", 1.0),  # 04:00 EEST: 03:00-04:00 is skipped (6.1)
    ]
    assert hours_of(breakdown(around_the_gap, ATHENS)) == {2: 1, 4: 1}


def test_ac5_weekdays_are_broker_server_days_in_order() -> None:
    trades = [
        (utc(2025, 1, 5, 22, 30), "long", 1.0),  # Sunday UTC, Monday 00:30 in Athens
        (utc(2025, 1, 10, 21, 30), "long", 1.0),  # Friday 23:30 in Athens
        (utc(2025, 1, 11, 22, 30), "long", 1.0),  # Saturday UTC, Sunday 00:30 in Athens
    ]
    result = breakdown(trades, ATHENS)
    assert [g["weekday"] for g in result["by_weekday"]] == [
        "mon", "tue", "wed", "thu", "fri", "sat", "sun",
    ]  # fmt: skip
    assert weekdays_of(result) == {"mon": 1, "fri": 1, "sun": 1}
    # New York + 7 in summer: Sunday 21:30 UTC is 17:30 EDT + 7 = Monday 00:30.
    assert weekdays_of(breakdown([(utc(2025, 7, 6, 21, 30), "long", 1.0)], NY7)) == {"mon": 1}


@pytest.mark.parametrize(
    ("entry", "sessions"),
    [
        (utc(2025, 1, 6, 8, 30), ["asia", "london"]),  # Tokyo 17:30, London 08:30 (D-3)
        (utc(2025, 1, 6, 9), ["london"]),  # Tokyo 18:00: the end is excluded (6.2)
        (utc(2025, 1, 6, 13, 30), ["london", "new_york"]),  # London 13:30, New York 08:30
        (utc(2025, 1, 6, 17), ["new_york"]),  # London 17:00 excluded, New York 12:00
        (utc(2025, 1, 6, 22, 30), ["outside"]),  # New York 17:30, Tokyo 07:30
        # 6.3: New York is on summer time from 03-09, London only from 03-30.
        (utc(2025, 3, 3, 12, 30), ["london"]),  # New York EST 07:30
        (utc(2025, 3, 17, 12, 30), ["london", "new_york"]),  # New York EDT 08:30
        (utc(2025, 3, 3, 21, 30), ["new_york"]),  # New York EST 16:30
        (utc(2025, 3, 17, 21, 30), ["outside"]),  # New York EDT 17:30
        (utc(2025, 3, 17, 16, 30), ["london", "new_york"]),  # London GMT 16:30
        (utc(2025, 4, 7, 16, 30), ["new_york"]),  # London BST 17:30
    ],
)
def test_ac6_sessions_by_each_session_zone(entry: datetime, sessions: list[str]) -> None:
    assert sessions_of(entry) == sessions


def test_ac6_session_groups_in_order() -> None:
    result = breakdown([], None)
    assert [g["session"] for g in result["by_session"]] == ["asia", "london", "new_york", "outside"]


def test_ac7_direction_groups_long_then_short() -> None:
    at = utc(2025, 1, 6, 10)
    result = breakdown([(at, "short", -4.0), (at, "long", 3.0), (at, "short", 1.0)], ATHENS)
    assert [(g["direction"], g["trades"], g["net_usd"]) for g in result["by_direction"]] == [
        ("long", 1, 3.0),
        ("short", 2, -3.0),
    ]


@given(
    st.lists(
        st.tuples(
            st.integers(0, 5 * 365 * 24 * 60),
            st.sampled_from(["long", "short"]),
            st.integers(-100_000, 100_000),
        ),
        max_size=60,
    )
)
def test_ac8_hour_weekday_and_direction_groups_sum_to_the_run(rows: list) -> None:
    start = utc(2021, 1, 1)
    trades = [(start + timedelta(minutes=m), d, cents / 100) for m, d, cents in rows]
    result = breakdown(trades, NY7)
    run = metrics(
        [
            Trade(1 if d == "long" else -1, t, 1.0, t, 1.0, 1.0, 0.0, u, "signal")
            for t, d, u in trades
        ],
        100_000.0,
        0.00001,
        lambda t: t.date(),
    )
    assert result["trades"] == len(trades)
    for key in ("by_hour", "by_weekday", "by_direction"):
        assert sum(g["trades"] for g in result[key]) == len(trades)
        assert round(sum(g["net_usd"] for g in result[key]), 2) + 0.0 == run.net_usd
    assert sum(g["trades"] for g in result["by_session"]) >= len(trades)


def test_ac9_no_trades_gives_every_group_empty() -> None:
    result = breakdown([], None)
    assert result["trades"] == 0
    assert result["by_hour"] == [{"hour": h, **ZERO} for h in range(24)]
    assert [len(result[k]) for k in ("by_weekday", "by_session", "by_direction")] == [7, 4, 2]
    for key in ("by_weekday", "by_session", "by_direction"):
        assert all({k: v for k, v in g.items() if k in ZERO} == ZERO for g in result[key])


def test_trades_without_a_server_time_rule_are_refused() -> None:
    with pytest.raises(ValueError, match="server time rule"):
        breakdown([(utc(2025, 1, 6), "long", 1.0)], None)
