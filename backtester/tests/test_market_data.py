"""M1 months as a run reads them (B1-market-data AC-9, AC-16, AC-17, AC-49)."""

from datetime import UTC, datetime, timedelta

from fakes import FakeCache, FakeTerminal

from backtester.app.market_data import MonthRead, current_month, ended_month
from backtester.domain.market.broker import Bar, bars_sha256
from backtester.domain.market.timeframe import Timeframe

M1 = Timeframe.M1
P, S = "metaquotes-demo", "EURUSD"
JAN = [
    Bar(datetime(2025, 1, 2, tzinfo=UTC) + timedelta(minutes=i), 1, 1, 1, 1, 1, 1) for i in range(3)
]


class Env:
    def __init__(self, bars: list[Bar]) -> None:
        self.terminal = FakeTerminal(series={(S, M1): bars})
        self.cache = FakeCache()
        self.progress: list[str] = []
        self.built = 0

    def checked(self) -> FakeTerminal:
        self.built += 1
        return self.terminal

    def ended(self, month: str = "2025-01") -> MonthRead:
        return ended_month(P, S, month, self.cache, self.checked, self.progress.append)


def test_a_month_with_no_version_is_fetched_and_stored_as_v1() -> None:
    env = Env(JAN)
    read = env.ended()
    assert read == MonthRead("2025-01", 1, JAN, True)
    assert env.cache.months[(P, S, "2025-01")] == [JAN]
    assert env.progress == ["fetched EURUSD M1 2025-01: 3 bars"]


def test_a_stored_month_reads_its_latest_version_with_no_terminal() -> None:
    env = Env(JAN)
    env.cache.add(P, S, "2025-01", JAN)
    env.cache.add(P, S, "2025-01", JAN[:2])
    assert env.ended() == MonthRead("2025-01", 2, JAN[:2], True)
    assert env.built == 0 and env.terminal.calls == []


def test_an_empty_answer_stores_nothing_and_reads_as_no_version() -> None:
    env = Env([])
    read = env.ended()
    assert read == MonthRead("2025-01", None, [], False)
    assert env.cache.months == {}
    assert read.entry() == {
        "month": "2025-01",
        "version": None,
        "sha256": bars_sha256([]),
        "stored": False,
    }


def test_the_current_month_is_fetched_and_never_stored() -> None:
    env = Env(JAN)
    read = current_month(S, "2025-01", env.terminal, env.progress.append)
    assert read == MonthRead("2025-01", None, JAN, False)
    assert env.cache.months == {}
    assert read.entry()["sha256"] == bars_sha256(JAN)


def test_entry_names_the_version_and_hash() -> None:
    assert MonthRead("2025-01", 3, JAN, True).entry() == {
        "month": "2025-01",
        "version": 3,
        "sha256": bars_sha256(JAN),
        "stored": True,
    }
