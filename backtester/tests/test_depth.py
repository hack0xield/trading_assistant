from datetime import UTC, datetime, timedelta

from backtester.domain.market.broker import format_kyiv
from backtester.domain.market.depth import GAP_THRESHOLD, SeriesDepth, measure

M1 = timedelta(minutes=1)
H1 = timedelta(hours=1)
H4 = timedelta(hours=4)
MON = datetime(2026, 6, 1, tzinfo=UTC)  # a Monday


def hourly(start: datetime, hours: int) -> list[datetime]:
    return [start + i * H1 for i in range(hours)]


def test_threshold_is_three_hours() -> None:
    assert GAP_THRESHOLD == timedelta(hours=3)


def test_weekend_shared_by_all_symbols_is_a_closure() -> None:
    fri = MON - timedelta(days=3)
    week = hourly(fri, 21) + hourly(MON, 24)  # Fri 00:00–20:00, then Monday
    result = measure({"EURUSD": week, "XAUUSD": list(week)}, H1)
    for depth in result.values():
        assert depth == SeriesDepth(fri, MON + 23 * H1, 45, 0, None)


def test_gold_missing_on_a_day_fx_trades_is_a_gap() -> None:
    fx = hourly(MON, 72)
    gold = hourly(MON, 24) + hourly(MON + timedelta(days=2), 24)
    result = measure({"EURUSD": fx, "XAUUSD": gold}, H1)
    # Last gold bar opens Mon 23:00, next Wed 00:00: 25 h between opens, minus the bar.
    assert result["XAUUSD"] == SeriesDepth(MON, gold[-1], 48, 1, timedelta(hours=24))
    assert result["EURUSD"] == SeriesDepth(MON, fx[-1], 72, 0, None)


def test_two_hour_gold_break_is_not_a_gap() -> None:
    fx = [MON + i * M1 for i in range(600)]
    gold = [t for t in fx if not (MON + H1 <= t < MON + 3 * H1)]  # 2 h without bars
    result = measure({"EURUSD": fx, "XAUUSD": gold}, M1)
    assert result["XAUUSD"].gaps == 0
    assert result["XAUUSD"].longest_gap is None


def test_break_before_another_symbols_first_bar_is_a_closure() -> None:
    fx = [MON, MON + 10 * H1, MON + 11 * H1]
    gold = hourly(MON + 20 * H1, 3)
    result = measure({"EURUSD": fx, "XAUUSD": gold}, H1)
    assert result["EURUSD"].gaps == 0


def test_h4_break_of_exactly_three_hours_is_not_a_gap() -> None:
    other = [MON + i * H1 for i in range(12)]
    exact = measure({"A": [MON, MON + 7 * H1], "B": other}, H4)
    assert exact["A"].gaps == 0
    over = measure({"A": [MON, MON + 7 * H1 + M1], "B": other}, H4)
    assert over["A"].gaps == 1
    assert over["A"].longest_gap == timedelta(hours=3, minutes=1)


def test_other_bar_on_the_edge_does_not_count() -> None:
    # B's bars open exactly at A's two opens, so nothing is strictly between them.
    result = measure({"A": [MON, MON + 10 * H1], "B": [MON, MON + 10 * H1]}, H1)
    assert result["A"].gaps == 0


def test_longest_of_several_gaps() -> None:
    other = hourly(MON, 60)
    a = [MON, MON + 6 * H1, MON + 7 * H1, MON + 20 * H1]
    result = measure({"A": a, "B": other}, H1)
    assert result["A"].gaps == 2
    assert result["A"].longest_gap == timedelta(hours=12)


def test_unsorted_times_are_sorted() -> None:
    result = measure({"A": [MON + H1, MON], "B": [MON]}, H1)
    assert result["A"].oldest == MON
    assert result["A"].newest == MON + H1


def test_no_bars_is_none() -> None:
    result = measure({"A": [], "B": [MON]}, H1)
    assert result["A"] is None
    assert result["B"] == SeriesDepth(MON, MON, 1, 0, None)


def test_format_kyiv_without_seconds() -> None:
    utc = datetime(2026, 7, 1, 9, 5, 42, tzinfo=UTC)  # EEST, UTC+3
    assert format_kyiv(utc, seconds=False) == "2026-07-01 12:05 Kyiv"
    assert format_kyiv(utc) == "2026-07-01 12:05:42 Kyiv"
