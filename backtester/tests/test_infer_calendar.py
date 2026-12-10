"""`infer_calendar` with fakes (B1-reference-data AC-11, AC-41, AC-53, D-12)."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fakes import FakeCache, FakeDatasetStore, FakeTerminal

from backtester.app.infer_calendar import CALENDAR, infer_calendar
from backtester.domain.market.broker import Bar, BrokerProfile
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.definition import parse_definition

M1 = Timeframe.M1
D = parse_definition(
    json.loads((Path(__file__).parents[1] / "datasets" / "trading_calendar.json").read_text()),
    "trading_calendar.json",
)
PROFILE = BrokerProfile.model_validate(
    {
        "id": "metaquotes-demo",
        "mt5_server": "MetaQuotes-Demo",
        "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
        "symbols": {"XAUUSD": "XAUUSD"},
        "demo_expiry": {"rule": "r", "source": "s"},
    }
)
RULE = PROFILE.server_time
FIRST = datetime(2025, 1, 15, 10, 7, tzinfo=UTC)  # a Wednesday, 12:07 server time
NOW = datetime(2025, 4, 10, 12, tzinfo=UTC)  # 2025-03 is the newest ended M1 period


def gold_bars(first: datetime, last: datetime) -> list[Bar]:
    """M1 bars Monday 00:00 to Friday 23:00 server time, with a break 23:00–01:00 server on
    Monday to Thursday nights."""
    out, t = [], first
    while t < last:
        s = RULE.to_server(t)
        weekday, hour = s.weekday(), s.hour
        trading = weekday < 5 and not (weekday == 4 and hour >= 23)
        in_break = (weekday < 4 and hour == 23) or (0 < weekday < 5 and hour == 0)
        if trading and not in_break:
            out.append(Bar(t, 1.0, 1.0, 1.0, 1.0, 1, 0))
        t += timedelta(minutes=1)
    return out


SERIES = gold_bars(FIRST, datetime(2025, 5, 1, tzinfo=UTC))


class Env:
    def __init__(self) -> None:
        self.terminal = FakeTerminal(series={("XAUUSD", M1): SERIES}, history_start=FIRST)
        self.cache = FakeCache()
        self.store = FakeDatasetStore()
        self.progress: list[str] = []
        self.built = 0

    def checked(self) -> FakeTerminal:
        self.built += 1
        return self.terminal

    def run(self, now: datetime = NOW):
        return infer_calendar(
            PROFILE,
            self.checked,
            self.cache,
            self.store,
            D,
            now,
            self.progress.append,
            lambda t: t.isoformat(),
        )

    def bar_requests(self) -> list[tuple[datetime, datetime]]:
        return [(c[3], c[4]) for c in self.terminal.calls if c[0] == "bars"]


@pytest.fixture
def env() -> Env:
    return Env()


def by_day(env: Env, number: int) -> dict[date, dict]:
    [info] = [v for v in env.store.versions(CALENDAR, "metaquotes-demo") if v.number == number]
    return {RULE.to_server(r["valid_from"]).date(): r for r in env.store.rows(info)}


# AC-41, AC-53


@pytest.mark.slow
def test_first_run_finds_the_first_bar_and_stores_every_day(env: Env) -> None:
    out = env.run()
    assert out is not None and not out.unchanged
    assert (out.info.scope, out.info.number) == ("metaquotes-demo", 1)
    days = by_day(env, 1)
    assert min(days) == date(2025, 1, 15) and max(days) == date(2025, 3, 31)
    assert len(days) == 17 + 28 + 31
    assert days[date(2025, 1, 15)]["status"] == "open"
    assert days[date(2025, 1, 18)]["status"] == "closed"  # Saturday
    monday = days[date(2025, 1, 20)]
    assert (monday["break_start"], monday["break_end"]) == (
        datetime(2025, 1, 20, 21, tzinfo=UTC),
        datetime(2025, 1, 20, 23, tzinfo=UTC),
    )
    # The whole-month requests go back to the first that returns nothing; then halving.
    requests = env.bar_requests()
    assert requests[:3] == [
        (datetime(2025, 3, 1, tzinfo=UTC), datetime(2025, 4, 1, tzinfo=UTC)),
        (datetime(2025, 2, 1, tzinfo=UTC), datetime(2025, 3, 1, tzinfo=UTC)),
        (datetime(2025, 1, 1, tzinfo=UTC), datetime(2025, 2, 1, tzinfo=UTC)),
    ]
    halving = requests[3:]
    assert 10 <= len(halving) <= 17
    assert all(end == datetime(2025, 2, 1, tzinfo=UTC) for _, end in halving)
    assert env.cache.months[("metaquotes-demo", "XAUUSD", "2025-01")][0][0].time_utc == FIRST
    assert f"first XAUUSD M1 bar: {FIRST.isoformat()}" in env.progress


@pytest.mark.slow
def test_second_run_reads_only_the_cache_and_is_unchanged(env: Env) -> None:
    env.run()
    env.terminal.calls.clear()
    env.built = 0
    out = env.run()
    assert out is not None and out.unchanged and out.info.number == 1
    assert env.terminal.calls == [] and env.built == 0


@pytest.mark.slow
def test_a_new_ended_month_fetches_only_it(env: Env) -> None:
    env.run()
    env.terminal.calls.clear()
    out = env.run(now=datetime(2025, 5, 2, tzinfo=UTC))
    assert out is not None and out.info.number == 2
    assert env.bar_requests() == [
        (datetime(2025, 4, 1, tzinfo=UTC), datetime(2025, 5, 1, tzinfo=UTC))
    ]
    assert max(by_day(env, 2)) == date(2025, 4, 30)


@pytest.mark.slow
def test_no_period_before_the_first_rows_period_is_requested(env: Env) -> None:
    env.run()
    # The cache loses everything; a later run refetches from the first row's period only.
    env.cache.months = {k: v for k, v in env.cache.months.items() if k[2] != "2025-02"}
    env.terminal.calls.clear()
    env.run()
    assert env.bar_requests() == [
        (datetime(2025, 2, 1, tzinfo=UTC), datetime(2025, 3, 1, tzinfo=UTC))
    ]


@pytest.mark.slow
def test_without_a_previous_version_the_search_reads_the_cache_first(env: Env) -> None:
    env.run()
    fresh = Env()
    fresh.cache = env.cache  # 2025-01 (from its first bar) to 2025-03 are cached
    out = fresh.run()
    assert out is not None and out.info.number == 1
    # Only the month before the cached history reaches the terminal: empty, then halving.
    requests = fresh.bar_requests()
    assert requests and all(end == datetime(2025, 1, 1, tzinfo=UTC) for _, end in requests)
    assert by_day(fresh, 1) == by_day(env, 1)


def test_a_symbol_without_bars_gives_no_rows(env: Env) -> None:
    env.terminal.series = {}
    assert env.run() is None
    assert env.store.stored == {}


# B1-market-data AC-16


@pytest.mark.slow
def test_reads_a_months_latest_version(env: Env) -> None:
    env.run()
    # v2 of 2025-02 holds no bar on Wednesday 2025-02-12, so that weekday reads as closed.
    v1 = env.cache.months[("metaquotes-demo", "XAUUSD", "2025-02")][-1]
    v2 = [b for b in v1 if RULE.to_server(b.time_utc).date() != date(2025, 2, 12)]
    assert env.cache.add("metaquotes-demo", "XAUUSD", "2025-02", v2) == 2
    env.terminal.calls.clear()
    out = env.run()
    assert out is not None and out.info.number == 2
    assert by_day(env, 1)[date(2025, 2, 12)]["status"] == "open"
    assert by_day(env, 2)[date(2025, 2, 12)]["status"] == "closed"
    assert env.bar_requests() == []
