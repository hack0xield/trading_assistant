"""`refetch` with fakes (B1-market-data AC-10, AC-11, D-5)."""

from datetime import UTC, datetime, timedelta

from fakes import FakeCache, FakeTerminal

from backtester.app.refetch import refetch
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe

M1 = Timeframe.M1
P, S = "metaquotes-demo", "EURUSD"


def month_bars(year: int, month: int, n: int, close: float = 1.1) -> list[Bar]:
    t = datetime(year, month, 3, tzinfo=UTC)
    return [Bar(t + timedelta(minutes=i), 1.1, 1.2, 1.0, close, 1, 1) for i in range(n)]


class Env:
    def __init__(self, bars: list[Bar]) -> None:
        self.terminal = FakeTerminal(series={(S, M1): bars})
        self.cache = FakeCache()
        self.out: list[str] = []
        self.progress: list[str] = []

    def run(self, *months: str) -> None:
        refetch(P, S, list(months), lambda: self.terminal, self.cache, self.out.append,
                self.progress.append)  # fmt: skip

    def requests(self) -> list[str]:
        return [f"{c[3]:%Y-%m}" for c in self.terminal.calls if c[0] == "bars"]


def test_a_month_with_no_version_is_stored_as_v1() -> None:
    env = Env(month_bars(2025, 11, 5))
    env.run("2025-11")
    assert env.out == ["new EURUSD M1 2025-11: v1, 5 bars"]
    assert env.cache.months[(P, S, "2025-11")] == [month_bars(2025, 11, 5)]
    assert env.progress == ["fetched EURUSD M1 2025-11: 5 bars"]


def test_the_same_bars_store_nothing() -> None:
    env = Env(month_bars(2025, 11, 5))
    env.cache.add(P, S, "2025-11", month_bars(2025, 11, 5))
    env.run("2025-11")
    assert env.out == ["unchanged EURUSD M1 2025-11: v1"]
    assert len(env.cache.months[(P, S, "2025-11")]) == 1


def test_changed_bars_store_the_next_version_and_keep_the_old() -> None:
    env = Env(month_bars(2025, 11, 7))
    env.cache.add(P, S, "2025-11", month_bars(2025, 11, 5))
    env.cache.add(P, S, "2025-11", month_bars(2025, 11, 6))
    env.run("2025-11")
    assert env.out == ["changed EURUSD M1 2025-11: v3, 6 → 7 bars"]
    versions = env.cache.months[(P, S, "2025-11")]
    assert versions == [month_bars(2025, 11, 5), month_bars(2025, 11, 6), month_bars(2025, 11, 7)]


def test_a_changed_price_with_the_same_count_is_a_change() -> None:
    env = Env(month_bars(2025, 11, 5, close=1.15))
    env.cache.add(P, S, "2025-11", month_bars(2025, 11, 5))
    env.run("2025-11")
    assert env.out == ["changed EURUSD M1 2025-11: v2, 5 → 5 bars"]


def test_months_are_requested_once_each_oldest_first() -> None:
    env = Env(month_bars(2025, 9, 2) + month_bars(2025, 10, 3) + month_bars(2025, 11, 4))
    env.cache.add(P, S, "2025-10", month_bars(2025, 10, 3))
    env.run("2025-09", "2025-10", "2025-11")
    assert env.requests() == ["2025-09", "2025-10", "2025-11"]
    assert env.out == [
        "new EURUSD M1 2025-09: v1, 2 bars",
        "unchanged EURUSD M1 2025-10: v1",
        "new EURUSD M1 2025-11: v1, 4 bars",
    ]


# AC-11


def test_an_empty_answer_keeps_the_latest_version() -> None:
    env = Env([])
    env.cache.add(P, S, "2025-11", month_bars(2025, 11, 5))
    env.cache.add(P, S, "2025-11", month_bars(2025, 11, 6))
    env.run("2025-11")
    assert env.out == ["empty answer for EURUSD M1 2025-11; kept v2"]
    assert len(env.cache.months[(P, S, "2025-11")]) == 2


def test_an_empty_answer_for_a_month_with_no_version_stores_nothing() -> None:
    env = Env([])
    env.run("2025-11")
    assert env.out == ["empty answer for EURUSD M1 2025-11; nothing stored"]
    assert env.cache.months == {}
