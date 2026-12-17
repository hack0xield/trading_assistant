"""`run_backtest` with in-memory fakes at its ports (B1-walking-skeleton AC-5–AC-22, AC-31–35;
B1-market-data AC-1, AC-17–AC-20, AC-41–AC-43, AC-49).

The terminal serves one M1 bar an hour, at minute 0, so the built H1 bars equal those bars."""

import hashlib
import json
import random
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import ClassVar

import pyarrow.parquet as pq
import pytest
from fakes import (
    CALENDAR_D,
    FakeCache,
    FakeCatalog,
    FakeDatasetStore,
    FakeRunStore,
    FakeTerminal,
    calendar_rows,
    spec_values,
    store_calendar,
)
from test_run_config import DEFAULT_PARAMS

from backtester.adapters.mt5.client import Mt5Error
from backtester.adapters.storage.run_files import ROW_GROUP_ROWS, RunFiles, log_table
from backtester.app.backtest import (
    ProfileFile,
    ReusedRun,
    RunCounts,
    RunError,
    RunRequest,
    RunResult,
    ShortHistory,
    run_backtest,
    run_counts,
)
from backtester.app.datasets import CALENDAR, import_rows
from backtester.app.engine import ENGINE_VERSION, StrategyFailed
from backtester.app.specs import SPECS
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar, BrokerProfile, bars_sha256
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.definition import DatasetDefinition, parse_definition
from backtester.domain.refdata.rows import rows_sha256
from backtester.domain.runs.log import run_log
from backtester.domain.runs.origin import renamed_record
from backtester.domain.runs.record import record_sha256
from backtester.domain.strategy import registry
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.config import config_dict, parse_config
from backtester.domain.strategy.elements import ChartElement
from backtester.domain.strategy.params import StrategyParams
from backtester.domain.strategy.signals import Signal
from strategies import TEST_TYPES

H1, M1 = Timeframe.H1, Timeframe.M1
LOGIN, SERVER = 5012345, "MetaQuotes-Demo"
NOW = datetime(2026, 12, 7, 10, tzinfo=UTC)
RUN_ID = "01JFZ0000000000000000000AB"


def profile(pid: str, server: str, symbols: dict[str, str]) -> BrokerProfile:
    return BrokerProfile.model_validate(
        {
            "id": pid,
            "mt5_server": server,
            "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
            "symbols": symbols,
            "demo_expiry": {"rule": "r", "source": "s"},
        }
    )


DEMO = profile("metaquotes-demo", SERVER, {"EURUSD": "EURUSD", "EURGBP": "EURGBP"})
OTHER = profile("other-broker", "Other-Server", {"EURUSD": "EURUSD.x"})
PROFILES = [ProfileFile(DEMO, "a" * 64), ProfileFile(OTHER, "b" * 64)]
SPECS_D = parse_definition(
    json.loads((Path(__file__).parents[1] / "datasets" / "instrument_specs.json").read_text()),
    "instrument_specs.json",
)


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def hourly(first: datetime, last: datetime, step_hours: int = 1) -> list[Bar]:
    """H1 bars from `first` to `last` inclusive, with closes that cross often; none in the hour
    that repeats in server time when summer time ends, as on the broker's Sunday (spec 6.3)."""
    out, t, i = [], first, 0
    rule = DEMO.server_time
    while t <= last:
        c = round(1.1 + 0.001 * ((i * 7) % 13), 5)
        if rule.to_server(t) != rule.to_server(t - timedelta(hours=1)):
            out.append(Bar(t, c, c + 0.0005, c - 0.0005, c, 10, 1))
        t += timedelta(hours=step_hours)
        i += 1
    return out


YEAR = hourly(utc(2024, 12, 30), utc(2026, 1, 2))  # a whole year: DST and whole-year tests only
MONTH_STARTS = [utc(2025 + n // 12, n % 12 + 1, 1) for n in range(13)]  # 2025-01 .. 2026-01
# One bar a day, plus one on each month's first instant (00:00 UTC): month tests, so a boundary
# assertion fails if a month takes the next month's first bar (the bridge includes the range's end).
DAILY = sorted(
    hourly(utc(2024, 12, 30, 23), utc(2026, 1, 2, 23), 24)
    + [b for first in MONTH_STARTS for b in hourly(first, first)],
    key=lambda b: b.time_utc,
)
SERIES = hourly(utc(2024, 12, 30), utc(2025, 1, 12))  # the shortest series most criteria need
CALENDAR_FIRST, CALENDAR_LAST = date(2022, 1, 1), date(2026, 11, 30)


def calendar(profile_id: str = "metaquotes-demo", symbols: tuple[str, ...] = ("EURUSD", "EURGBP")):
    rule = DEMO.server_time
    return calendar_rows(list(symbols), rule, CALENDAR_FIRST, CALENDAR_LAST)


@cache
def _calendar_template() -> FakeDatasetStore:
    store = FakeDatasetStore()
    for pid in ("metaquotes-demo", "other-broker"):
        store_calendar(store, pid, calendar(pid), NOW)
    return store


def stored_calendar() -> FakeDatasetStore:
    """A store of the calendars. The version lists are copied, the rows shared: the store never
    changes a stored row, it copies on read and on add."""
    return FakeDatasetStore(
        {key: list(found) for key, found in _calendar_template().stored.items()}
    )


_calendar_template()  # built at import, so the first test does not pay for it


@dataclass
class Env:
    terminal: FakeTerminal = field(
        default_factory=lambda: FakeTerminal(
            specs_by_symbol={
                "EURUSD": spec_values(),
                # margin in USD, so the run gets past AC-17 to the profit currency check
                "EURGBP": spec_values(currency_profit="GBP", currency_margin="USD"),
            },
            series={("EURUSD", M1): SERIES},
        )
    )
    catalog: FakeCatalog = field(default_factory=FakeCatalog)
    cache: FakeCache = field(default_factory=FakeCache)
    runs: FakeRunStore = field(default_factory=FakeRunStore)
    built: list[str] = field(default_factory=list)
    progress: list[str] = field(default_factory=list)
    seeds: list[int] = field(default_factory=list)
    definitions: dict[str, DatasetDefinition] = field(
        default_factory=lambda: {SPECS: SPECS_D, CALENDAR: CALENDAR_D}
    )
    datasets: FakeDatasetStore = field(default_factory=stored_calendar)

    def terminal_for(self, p: BrokerProfile) -> FakeTerminal:
        self.built.append(p.id)
        return self.terminal

    def make_rng(self, seed: int) -> random.Random:
        self.seeds.append(seed)
        return random.Random(seed)

    def run(
        self,
        symbol: str = "EURUSD",
        from_day: date = date(2025, 1, 1),
        to_day: date = date(2025, 1, 10),
        *,
        seed: int = 0,
        login: int = LOGIN,
        server: str = SERVER,
        now: datetime = NOW,
        run_id: str = RUN_ID,
        config: dict | None = None,
        profiles: list[ProfileFile] = PROFILES,
        accept_short_history: bool = False,
        origin: dict | None = None,
        name: str = "",
        rerun_of: str | None = None,
        **hooks: object,
    ):
        data = {
            "type": "sample_ma_cross",
            "instruments": [symbol],
            "timeframes": ["H1"],
            "costs": {"spread_points": 10},
            "params": {"fast": 2, "slow": 3},
        } | (config or {})
        parsed = parse_config(data, registry.STRATEGY_TYPES | TEST_TYPES)
        request = RunRequest(
            parsed.config,
            parsed.params,
            parsed.strategy,
            from_day,
            to_day,
            seed,
            login,
            server,
            accept_short_history,
            name=name,
            rerun_of=rerun_of,
            origin=origin,
        )
        return run_backtest(
            request,
            profiles=profiles,
            catalog=self.catalog,
            cache=self.cache,
            terminal_for=self.terminal_for,
            runs=self.runs,
            now=now,
            run_id=run_id,
            make_rng=self.make_rng,
            app_version="1a2b3c4",
            progress=self.progress.append,
            definitions=self.definitions,
            datasets=self.datasets,
            **hooks,
        )


@pytest.fixture
def env() -> Env:
    return Env()


def months_env() -> Env:
    """An env whose terminal serves one M1 bar a day, so a run over months stays small."""
    env = Env()
    env.terminal.series[("EURUSD", M1)] = DAILY
    return env


def year_env() -> Env:
    env = Env()
    env.terminal.series[("EURUSD", M1)] = YEAR
    return env


YEAR_END = date(2025, 12, 31)


def error(env: Env, **kwargs: object) -> str:
    with pytest.raises(RunError) as e:
        env.run(**kwargs)
    return str(e.value)


# AC-1, AC-42: bars from <from> 00:00 to <to>+1 day 00:00 server time


@pytest.mark.slow
def test_runs_on_the_bars_of_the_broker_days() -> None:
    env = year_env()
    result = env.run(to_day=YEAR_END)
    # 2025-01-01 00:00 EET = 2024-12-31 22:00 UTC; 2026-01-01 00:00 EET = 2025-12-31 22:00 UTC.
    assert (result.start_utc, result.end_utc) == (utc(2024, 12, 31, 22), utc(2025, 12, 31, 22))
    assert result.first_bar_utc == utc(2024, 12, 31, 22)
    assert result.last_bar_utc == utc(2025, 12, 31, 21)
    assert result.bar_count == 365 * 24 - 1  # 2025-10-26 03:00 server repeats
    assert result.folder == f"runs/{RUN_ID}"
    assert result.metrics.trades > 10
    assert (result.strategy_type, result.strategy_version) == ("sample_ma_cross", 1)
    stored = env.runs.runs[RUN_ID]
    assert stored.metrics == result.metrics.as_dict()
    assert len(stored.trades) == result.metrics.trades


# AC-10, AC-11, AC-12


def test_new_account_gets_the_profile_of_its_server_and_is_stored(env: Env) -> None:
    env.run()
    assert env.catalog.accounts == {(LOGIN, SERVER): ("metaquotes-demo", NOW)}
    assert env.built == ["metaquotes-demo"]


def test_stored_account_keeps_its_profile(env: Env) -> None:
    env.catalog.accounts[(LOGIN, SERVER)] = ("other-broker", NOW)
    env.run()
    assert env.built == ["other-broker"]
    record = env.runs.runs[RUN_ID].record
    assert record["broker_profile"] == {"id": "other-broker", "sha256": "b" * 64}


def test_no_profile_for_the_server(env: Env) -> None:
    assert error(env, server="Unknown-Server") == "no broker profile for server Unknown-Server"
    assert env.terminal.calls == []
    assert env.catalog.accounts == {}


def test_stored_profile_without_a_file(env: Env) -> None:
    env.catalog.accounts[(LOGIN, SERVER)] = ("gone", NOW)
    text = error(env)
    assert text == f"broker profile gone of account {LOGIN} on {SERVER} not found"
    assert env.built == []


# AC-13


def test_terminal_on_another_account_stops_before_any_symbol_or_bars(env: Env) -> None:
    env.terminal.login, env.terminal.server = 999, "Other-Demo"
    text = error(env)
    assert text == f"the terminal is logged in to 999 on Other-Demo, not {LOGIN} on {SERVER}"
    assert env.terminal.ops() == ["account"]
    assert env.cache.months == {} and env.datasets.versions(SPECS, "metaquotes-demo") == []


def test_terminal_on_another_server_with_the_same_login(env: Env) -> None:
    env.terminal.server = "MetaQuotes-Demo2"
    assert "logged in to 5012345 on MetaQuotes-Demo2" in error(env)


def test_account_is_checked_once_per_run(env: Env) -> None:
    env.run()
    assert env.terminal.ops().count("account") == 1
    assert env.terminal.ops()[0] == "account"


# AC-5


def test_type_needing_a_daily_close_stops_on_a_profile_without_one(env: Env) -> None:
    # B1-mz-e50-core D-10, AC-33: before any symbol or bars request
    config = {
        "type": "needs_frames",
        "timeframes": ["M1", "H4"],
        "datasets": ["trading_calendar"],
        "params": {},
    }
    assert error(env, config=config) == "broker profile metaquotes-demo has no daily_close"
    assert env.built == []


def test_symbol_not_in_the_profile(env: Env) -> None:
    assert error(env, symbol="GBPUSD") == "GBPUSD is not in broker profile metaquotes-demo"
    assert env.built == []


# AC-14, AC-15


def test_instrument_specs_are_snapshotted_once(env: Env) -> None:
    # B1-reference-data AC-36: the first run snapshots the profile's specs, later runs read them.
    env.run()
    assert env.terminal.ops()[:3] == ["account", "specs", "bars"]
    assert env.terminal.calls[1] == ("specs", ("EURGBP", "EURUSD"))
    [info] = env.datasets.versions(SPECS, "metaquotes-demo")
    assert (info.number, info.rows, info.imported_utc) == (1, 2, NOW)
    env.run(run_id="01JFZ0000000000000000000CD")
    assert env.terminal.ops().count("specs") == 1


def test_profit_in_another_currency(env: Env) -> None:
    # B1-reference-data AC-35: the currency is the specs row's as of the first bar.
    env.terminal.series[("EURGBP", M1)] = SERIES
    text = error(env, symbol="EURGBP")
    assert text == "EURGBP pays profit in GBP; only USD is supported yet"
    assert env.runs.runs == {}


# AC-17, AC-20, AC-22; B1-market-data AC-1, AC-9


def month_requests(env: Env) -> list[tuple[datetime, datetime]]:
    return [(c[3], c[4]) for c in env.terminal.calls if c[0] == "bars"]


def test_ended_months_are_fetched_once_and_cached() -> None:
    env = months_env()
    env.run(to_day=YEAR_END)
    # The run starts 2024-12-31 22:00 UTC, so it touches 2024-12 too (plan 1.4).
    requests = month_requests(env)
    assert len(requests) == 13
    assert requests[:2] == [
        (utc(2024, 12, 1), utc(2025, 1, 1)),
        (utc(2025, 1, 1), utc(2025, 2, 1)),
    ]
    assert requests[-1] == (utc(2025, 12, 1), utc(2026, 1, 1))
    assert {c[2] for c in env.terminal.calls if c[0] == "bars"} == {M1}  # AC-1
    assert set(env.cache.months) == {("metaquotes-demo", "EURUSD", m) for m in (
        ["2024-12"] + [f"2025-{n:02d}" for n in range(1, 13)]
    )}  # fmt: skip
    # The bridge includes the range's end; a cache month holds only its own bars.
    [dec] = env.cache.months[("metaquotes-demo", "EURUSD", "2025-12")]
    assert dec[-1].time_utc == utc(2025, 12, 31, 23)
    assert env.progress[:2] == [
        "fetched EURUSD M1 2024-12: 2 bars",
        "fetched EURUSD M1 2025-01: 32 bars",  # 31 days at 23:00 and the 00:00 bar of the 1st,
    ]


@pytest.mark.parametrize("tf", ["M5", "H4", "D1"])
def test_every_timeframe_requests_only_m1(env: Env, tf: str) -> None:
    # AC-1: one M1 bar an hour builds one H4 bar from 6 of them, one D1 bar from 24.
    result = env.run(
        from_day=date(2025, 1, 6), to_day=date(2025, 1, 10), config={"timeframes": [tf]}
    )
    assert {c[2] for c in env.terminal.calls if c[0] == "bars"} == {M1}
    assert result.bar_count == {"M5": 5 * 24, "H4": 5 * 6, "D1": 5}[tf]
    d1 = env.runs.runs[RUN_ID].bars
    if tf == "D1":
        assert d1[0].time_utc == utc(2025, 1, 5, 22)  # 00:00 server, EET
        assert d1[0].tick_volume == 24 * 10


def test_fully_stored_run_makes_no_terminal_request(env: Env) -> None:
    env.run()
    calls = len(env.terminal.calls)
    env.progress.clear()
    env.run(run_id="01JFZ0000000000000000000CD")
    assert len(env.terminal.calls) == calls
    assert env.built == ["metaquotes-demo"]  # built for the first run only
    assert [line for line in env.progress if not line.startswith("processed ")] == []


def test_new_account_on_a_stored_profile_reuses_the_cache(env: Env) -> None:
    # 6.8: the cache is kept per profile.
    two_days = {"to_day": date(2025, 1, 2)}
    env.run(**two_days)
    env.terminal.login = 777
    before = env.terminal.ops().count("bars")
    env.run(**two_days, login=777, run_id="01JFZ0000000000000000000CD")
    assert env.terminal.ops().count("bars") == before
    assert env.catalog.account_profile(777, SERVER) == "metaquotes-demo"


# AC-18, 6.1


def test_unfinished_month_is_fetched_every_run_and_not_stored() -> None:
    env = months_env()
    now = utc(2025, 6, 1, 12)
    env.run(to_day=YEAR_END, now=now)
    env.run(to_day=YEAR_END, now=now, run_id="01JFZ0000000000000000000CD")
    months = [f"{c[3]:%Y-%m}" for c in env.terminal.calls if c[0] == "bars"]
    assert months == ["2024-12", "2025-01", "2025-02", "2025-03", "2025-04", "2025-05"] + [
        "2025-06",
        "2025-06",
    ]
    assert ("metaquotes-demo", "EURUSD", "2025-06") not in env.cache.months


def test_month_ends_one_minute_after_its_end() -> None:
    # 2025-12's last M1 bar opens 2025-12-31 23:59 and is complete at 2026-01-01 00:00.
    env = months_env()
    december = {"from_day": date(2025, 12, 1), "to_day": YEAR_END}
    env.run(**december, now=utc(2026, 1, 1, 0, 0, 59))
    assert ("metaquotes-demo", "EURUSD", "2025-12") not in env.cache.months
    env.run(**december, now=utc(2026, 1, 1, 0, 1), run_id="01JFZ0000000000000000000CD")
    assert ("metaquotes-demo", "EURUSD", "2025-12") in env.cache.months


def test_months_not_started_are_not_requested(env: Env) -> None:
    env.terminal.series[("EURUSD", M1)] = hourly(utc(2026, 11, 30, 22), utc(2026, 12, 7))
    result = env.run(from_day=date(2026, 12, 1), to_day=date(2027, 3, 1), now=utc(2026, 12, 7))
    months = [f"{c[3]:%Y-%m}" for c in env.terminal.calls if c[0] == "bars"]
    assert months == ["2026-11", "2026-12"]  # 2027 starts after now
    # The run ends at the newest closed bar: the 00:00 bar closes at 01:00, after now, so it is
    # still forming (B1-strategy-sdk AC-17).
    assert result.last_bar_utc == utc(2026, 12, 6, 23)


# AC-19, AC-7; B1-market-data AC-49


def test_empty_answer_stores_nothing(env: Env) -> None:
    text = error(env, from_day=date(2023, 3, 1), to_day=date(2023, 3, 31))
    assert text == "no bars for EURUSD H1 from 2023-03-01 to 2023-03-31"
    assert env.cache.months == {}
    assert env.runs.runs == {}
    assert env.progress == [
        "fetched EURUSD M1 2023-02: 0 bars",
        "fetched EURUSD M1 2023-03: 0 bars",
    ]


def test_history_starting_after_from_uses_what_exists(env: Env) -> None:
    # 6.2
    result = env.run(from_day=date(2024, 6, 1), to_day=date(2025, 1, 5))
    assert result.first_bar_utc == SERIES[0].time_utc


# AC-8


class NoParams(StrategyParams):
    pass


def broken_request(strategy: type[Strategy]) -> RunRequest:
    data = {
        "type": "broken",
        "instruments": ["EURUSD"],
        "timeframes": ["H1"],
        "costs": {"spread_points": 0},
        "params": {},
    }
    parsed = parse_config(data, {"broken": strategy})
    return RunRequest(
        parsed.config, parsed.params, strategy, date(2025, 1, 1), date(2025, 1, 2), 0, LOGIN, SERVER
    )


class Broken(Strategy):
    type_id = "broken"
    version = 3
    Params = NoParams

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        if len(ctx.bars(ctx.timeframes[0])) == 5:
            raise RuntimeError("bad state")


def test_strategy_error_fails_the_run_and_writes_nothing(env: Env) -> None:
    request = broken_request(Broken)
    with pytest.raises(StrategyFailed) as e:
        run_backtest(
            request,
            profiles=PROFILES,
            catalog=env.catalog,
            cache=env.cache,
            terminal_for=env.terminal_for,
            runs=env.runs,
            now=NOW,
            run_id=RUN_ID,
            make_rng=env.make_rng,
            app_version="dev",
            progress=env.progress.append,
            definitions=env.definitions,
            datasets=env.datasets,
        )
    # B1-strategy-sdk AC-13: the step time, the close of bar 4 (02:00Z).
    assert (e.value.type_id, e.value.time_utc) == ("broken", utc(2025, 1, 1, 3))
    assert env.runs.runs == {}


class EveryOutcome(Strategy):
    """At its first step: a buy limit far below that expires 2 hours later, a sell limit it
    cancels, a market buy, and a market sell against it; a signal. At its second step a `close`
    and a signal; at its third a sell stop far below, still pending at the end."""

    type_id = "broken"
    version = 1
    Params = NoParams

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        n = len(ctx.bars(ctx.timeframes[0]))
        assert ctx.time is not None
        if n == 1:
            ctx.buy_limit(0.5, expires=ctx.time + timedelta(hours=2))
            ctx.cancel(ctx.sell_limit(5.0))
            ctx.buy()
            ctx.sell()
            ctx.signal("start", 1.1)
        elif n == 2:
            ctx.close()
            ctx.signal("closing", text="by hand")
        elif n == 3:
            ctx.sell_stop(0.5)


def test_the_run_stores_its_orders_and_signals_and_counts_them(env: Env) -> None:
    # B1-execution AC-34, AC-38, AC-57, plan 1.10. The first step is 2024-12-31 23:00Z, the
    # close of the first bar (22:00Z).
    request = broken_request(EveryOutcome)
    result = run_backtest(
        request,
        profiles=PROFILES,
        catalog=env.catalog,
        cache=env.cache,
        terminal_for=env.terminal_for,
        runs=env.runs,
        now=NOW,
        run_id=RUN_ID,
        make_rng=env.make_rng,
        app_version="dev",
        progress=env.progress.append,
        definitions=env.definitions,
        datasets=env.datasets,
    )
    stored = env.runs.runs[RUN_ID]
    first = utc(2024, 12, 31, 23)
    assert stored.signals == [
        Signal(first, "start", 1.1),
        Signal(first + H1.bar, "closing", None, "by hand"),
    ]
    # 6 placed: limit, limit, buy, sell, close, stop; filled: the buy and the close; cancelled:
    # the sell limit (by the strategy) and the sell stop (end of run); expired: the buy limit;
    # rejected: the sell (opposite position).
    events = [(e.order_id, e.event) for e in stored.orders if e.event != "placed"]
    assert sorted(events) == [
        (1, "expired"), (2, "cancelled"), (3, "filled"), (4, "rejected"), (5, "filled"),
        (6, "cancelled"),
    ]  # fmt: skip
    assert result.counts == RunCounts(
        placed=6, filled=2, cancelled=2, expired=1, rejected=1, signals=2, ambiguous=0
    )


class LateLimits(Strategy):
    """At the last step, 2025-01-02 11:00Z, two buy limits far below: one expiring 14:00Z, one
    23:00Z."""

    type_id = "broken"
    version = 1
    Params = NoParams

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        if ctx.time == utc(2025, 1, 2, 11):
            ctx.buy_limit(0.5, expires=utc(2025, 1, 2, 14))
            ctx.buy_limit(0.5, expires=utc(2025, 1, 2, 23))


def test_a_limit_expiring_after_the_last_bar_inside_the_to_day_is_expired() -> None:
    # B1-execution AC-33, 6.7, D-11. The data ends with the bar opening 2025-01-02 10:00Z, so the
    # last step is 11:00Z; `--to 2025-01-02` ends at 22:00Z (server UTC+2). 14:00Z is before it:
    # expired at 14:00Z; 23:00Z is after it: cancelled `end_of_run` at the last step.
    env = Env(
        terminal=FakeTerminal(
            specs_by_symbol=Env().terminal.specs_by_symbol,
            series={("EURUSD", M1): hourly(utc(2024, 12, 30), utc(2025, 1, 2, 10))},
        )
    )
    run_backtest(
        broken_request(LateLimits),
        profiles=PROFILES,
        catalog=env.catalog,
        cache=env.cache,
        terminal_for=env.terminal_for,
        runs=env.runs,
        now=NOW,
        run_id=RUN_ID,
        make_rng=env.make_rng,
        app_version="dev",
        progress=env.progress.append,
        definitions=env.definitions,
        datasets=env.datasets,
    )
    last = utc(2025, 1, 2, 11)
    assert [(e.order_id, e.time, e.event, e.reason) for e in env.runs.runs[RUN_ID].orders] == [
        (1, last, "placed", None),
        (2, last, "placed", None),
        (2, last, "cancelled", "end_of_run"),
        (1, utc(2025, 1, 2, 14), "expired", None),
    ]


def test_ambiguous_trades_are_counted() -> None:
    trade = Trade(1, NOW, 1.1, NOW, 1.1, 1.0, 0.0, 0.0, "stop_loss")
    orders = [
        OrderEvent(1, NOW, "placed", "market", "buy", 1.0),
        OrderEvent(1, NOW, "filled", "market", "buy", 1.0, fill_price=1.1),
        OrderEvent(None, NOW, "filled", "position", "sell", 1.0, fill_price=1.1,
                   reason="stop_loss"),  # not an order (plan 1.10)
    ]  # fmt: skip
    counts = run_counts(orders, [], [trade, replace(trade, ambiguous=True)] * 2)
    assert counts == RunCounts(1, 1, 0, 0, 0, 0, 2)


# B1-minimal-chart AC-1, AC-4, AC-5


def test_stores_the_bars_it_ran_on_and_the_recorded_values(env: Env) -> None:
    env.run(from_day=date(2025, 1, 1), to_day=date(2025, 1, 1))
    stored = env.runs.runs[RUN_ID]
    # 2025-01-01 server (Europe/Athens, UTC+2): 2024-12-31 22:00 .. 2025-01-01 21:00 UTC.
    start, end = utc(2024, 12, 31, 22), utc(2025, 1, 1, 22)
    assert stored.bars == [b for b in SERIES if start <= b.time_utc < end]
    assert len(stored.bars) == 24
    assert bars_sha256(stored.bars) == stored.record["bars"]["sha256"]
    sma2 = [e for e in stored.elements if e.name == "SMA 2"]
    sma3 = [e for e in stored.elements if e.name == "SMA 3"]
    assert {e.name for e in stored.elements} == {"SMA 2", "SMA 3"}
    assert {(e.kind, e.view) for e in stored.elements} == {("line", "used")}
    # Keyed by step time: the close of the bar each was recorded on (B1-strategy-sdk D-11).
    assert [e.time for e in sma2] == [b.time_utc + H1.bar for b in stored.bars[1:]]
    assert [e.time for e in sma3] == [b.time_utc + H1.bar for b in stored.bars[2:]]
    closes = [b.close for b in stored.bars]
    assert sma3[0].value == pytest.approx(sum(closes[0:3]) / 3)
    assert sma2[-1].value == pytest.approx(sum(closes[-2:]) / 2)


class BadRecord(Broken):
    @classmethod
    def chart_elements(cls, params: StrategyParams) -> list[ChartElement]:
        return [ChartElement("line", "line")]

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        if len(ctx.bars(ctx.timeframes[0])) == 4:
            ctx.record("line", float("nan"))


def test_failing_record_fails_the_run_and_writes_nothing(env: Env) -> None:
    """B1-minimal-chart AC-3."""
    request = broken_request(BadRecord)
    with pytest.raises(StrategyFailed) as e:
        run_backtest(
            request,
            profiles=PROFILES,
            catalog=env.catalog,
            cache=env.cache,
            terminal_for=env.terminal_for,
            runs=env.runs,
            now=NOW,
            run_id=RUN_ID,
            make_rng=env.make_rng,
            app_version="dev",
            progress=env.progress.append,
            definitions=env.definitions,
            datasets=env.datasets,
        )
    assert (e.value.time_utc, e.value.error) == (
        utc(2025, 1, 1, 2),
        "ValueError: record: line = nan is not a finite number",
    )
    assert env.runs.runs == {}


# AC-31, AC-32


def test_same_config_period_and_seed_give_the_same_trades_and_metrics(env: Env) -> None:
    env.run(seed=5)
    env.run(seed=5, run_id="01JFZ0000000000000000000CD")
    a, b = env.runs.runs[RUN_ID], env.runs.runs["01JFZ0000000000000000000CD"]
    assert a.trades == b.trades
    assert a.metrics == b.metrics


def test_seed_drives_the_rng_and_is_recorded(env: Env) -> None:
    env.run(seed=42)
    assert env.seeds == [42]
    assert env.runs.runs[RUN_ID].record["seed"] == 42


# AC-35


def test_record_holds_every_version_the_run_ran_on(env: Env) -> None:
    result = env.run()
    record = env.runs.runs[RUN_ID].record
    bars = [b for b in SERIES if utc(2024, 12, 31, 22) <= b.time_utc < utc(2025, 1, 10, 22)]
    config = {
        "type": "sample_ma_cross",
        "instruments": ["EURUSD"],
        "timeframes": ["H1"],
        "risk": {"mode": "fixed", "volume": 1.0},
        "costs": {"spread_points": 10},
        "params": {"fast": 2, "slow": 3},
        "datasets": [],
    }
    expected = {
        "run_id": RUN_ID,
        "created_utc": "2026-12-07T10:00:00Z",
        "strategy": {"type": "sample_ma_cross", "version": 1, "name": ""},  # B1-run-store AC-12
        "requester": "admin",  # B1-run-store AC-14
        "engine_version": ENGINE_VERSION,
        "app_version": "1a2b3c4",
        "account": {"login": LOGIN, "server": SERVER},
        "broker_profile": {"id": "metaquotes-demo", "sha256": "a" * 64},
        "instrument": {
            "symbol": "EURUSD",
            "digits": 5,
            "contract_size": 100_000.0,
            "currency_profit": "USD",
        },
        "timeframe": "H1",
        "period": {
            "from": "2025-01-01",
            "to": "2025-01-10",
            "start_utc": "2024-12-31T22:00:00Z",
            "end_utc": "2025-01-10T22:00:00Z",
        },
        "config": config,
        "seed": 0,
        "bars": {
            "count": result.bar_count,
            "first_utc": "2024-12-31T22:00:00Z",
            "last_utc": "2025-01-10T21:00:00Z",
            "sha256": bars_sha256(bars),
        },
    }
    expected["timeframes"] = [expected["bars"] | {"timeframe": "H1"}]  # B1-strategy-sdk AC-24
    expected["chart_elements"] = [  # B1-strategy-sdk AC-33
        {"name": "SMA 2", "kind": "line"},
        {"name": "SMA 3", "kind": "line"},
    ]
    # B1-execution AC-32
    expected["fill_model"] = {"timeframe": "M1", "same_bar": "worst_case", "version": 1}
    # B1-execution AC-42: the stored params carry the new defaults
    expected["config"] = config | {
        "params": DEFAULT_PARAMS | {"fast": 2, "slow": 3},
        # B1-costs-margin AC-1, AC-2: the stored config carries the cost and account defaults
        "costs": {
            "spread_points": 10,
            "min_spread_points": 0,
            "commission_per_lot": 0.0,
            "slippage_points": 0,
        },
        "account": {"balance": 100_000.0, "leverage": 100},
    }
    assert record.pop("record_sha256") == record_sha256(record)  # B1-run-store AC-13
    sha = record.pop("config_sha256")
    record.pop("datasets")  # B1-reference-data AC-29, tested below
    record.pop("data_snapshot")  # B1-market-data AC-17, tested below
    assert record == expected
    assert len(sha) == 64


def test_config_sha256_follows_the_config(env: Env) -> None:
    env.run()
    env.run(run_id="01JFZ0000000000000000000CD", config={"costs": {"spread_points": 11}})
    env.run(run_id="01JFZ0000000000000000000EF", config={"risk": {"volume": 1.0}})
    a, b, c = (env.runs.runs[k].record["config_sha256"] for k in sorted(env.runs.runs))
    assert a != b
    assert a == c  # the default filled in


# B1-shared-parts AC-15, AC-19, AC-44


class Sizes(Strategy):
    """Buys once, by `percent` or `money`, sized from the run's `instrument_specs` row."""

    type_id = "sizes"
    version = 1
    Params = NoParams
    sizes_by_risk = True

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        if len(ctx.bars(Timeframe.H1)) == 2:
            price = ctx.bars(Timeframe.H1)[-1].close
            got = ctx.size(price, price - 0.002)
            assert got.volume is not None
            ctx.buy(volume=got.volume)


def test_the_record_holds_risk_with_its_mode_and_the_config_reruns(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(registry.STRATEGY_TYPES, "sizes", Sizes)
    risks = [{"mode": "percent", "percent": 1.0}, {"mode": "money", "money": 1000.0}]
    for i, risk in enumerate(risks):
        run_id = f"01JFZ0000000000000000000A{i}"
        env.run(run_id=run_id, config={"type": "sizes", "params": {}, "risk": risk})
        stored = env.runs.runs[run_id].record["config"]
        assert stored["risk"] == risk  # only the mode's keys
        again = parse_config(stored, registry.STRATEGY_TYPES)
        assert config_dict(again.config) == stored
    trades = [tr for r in env.runs.runs.values() for tr in r.trades]
    assert trades and all(tr.volume > 0 for tr in trades)


def test_a_stored_sample_ma_cross_config_with_risk_reruns_with_the_same_trades(env: Env) -> None:
    # AC-19: `bt rerun` parses the stored config and runs it again through `run_backtest`.
    risk = {"mode": "percent", "percent": 1}
    config = {"risk": risk, "params": {"fast": 2, "slow": 3, "stop_points": 500}}
    env.run(run_id="01JFZ0000000000000000000B0", config=config)
    first = env.runs.runs["01JFZ0000000000000000000B0"]
    stored = first.record["config"]
    assert stored["risk"] == {"mode": "percent", "percent": 1.0}
    assert stored["params"]["stop_points"] == 500
    env.run(run_id="01JFZ0000000000000000000B1", config=stored)
    again = env.runs.runs["01JFZ0000000000000000000B1"]
    assert first.trades and again.trades == first.trades
    assert any(tr.volume != 1.0 for tr in first.trades)  # sized by the balance, not fixed
    assert again.record["config"] == stored


def test_the_default_risk_is_stored_as_fixed(env: Env) -> None:
    env.run()
    assert env.runs.runs[RUN_ID].record["config"]["risk"] == {"mode": "fixed", "volume": 1.0}


# B1-reference-data AC-21, AC-22, AC-29, AC-31


MARGINS = parse_definition(
    {
        "name": "margins",
        "kind": "effective_dated",
        "scope": "global",
        "description": "test",
        "key": ["product"],
        "columns": {"product": "text", "valid_from": "time", "initial": "number"},
        "earliest_applies_before": True,
    },
    "margins.json",
)
SESSIONS = parse_definition(
    {
        "name": "sessions",
        "kind": "effective_dated",
        "scope": "broker",
        "description": "test",
        "key": ["symbol"],
        "columns": {"symbol": "text", "valid_from": "time", "open": "bool"},
    },
    "sessions.json",
)
MARGIN_ROWS = [
    {"product": "GC", "valid_from": utc(2024, 12, 1), "initial": 1.0},
    {"product": "GC", "valid_from": utc(2025, 1, 2), "initial": 2.0},
]


class Reader(Strategy):
    """Records the `margins` value it reads on each bar."""

    type_id = "reader"
    version = 1
    Params = NoParams

    @classmethod
    def chart_elements(cls, params: StrategyParams) -> list[ChartElement]:
        return [ChartElement("initial", "line")]

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        row = ctx.dataset("margins").row("GC")
        ctx.record("initial", -1.0 if row is None else float(row["initial"]))  # type: ignore[arg-type]


def store(env: Env, d: DatasetDefinition, rows: list[dict], scope: str = "global") -> int:
    env.definitions[d.name] = d
    return import_rows(d, rows, "f.csv", "0" * 64, scope, NOW, env.datasets).info.number


def run_reader(env: Env, datasets: list[str], monkeypatch: pytest.MonkeyPatch, **kwargs):
    monkeypatch.setitem(registry.STRATEGY_TYPES, "reader", Reader)
    config = {"type": "reader", "params": {}, "datasets": datasets}
    return env.run(from_day=date(2025, 1, 1), to_day=date(2025, 1, 2), config=config, **kwargs)


def entry(env: Env, name: str, run_id: str = RUN_ID) -> dict:
    [found] = [e for e in env.runs.runs[run_id].record["datasets"] if e["name"] == name]
    return found


def recorded(env: Env) -> dict[datetime, float]:
    """Recorded values by the open time of the H1 bar of their step."""
    return {e.time - H1.bar: e.value for e in env.runs.runs[RUN_ID].elements}


def test_a_listed_dataset_is_read_as_of_each_bar(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    store(env, MARGINS, MARGIN_ROWS)
    run_reader(env, ["margins"], monkeypatch)
    values = recorded(env)
    assert values[utc(2025, 1, 1, 22)] == 1.0  # known 23:00, before 01-02 00:00
    assert values[utc(2025, 1, 1, 23)] == 2.0  # known 01-02 00:00
    [entry] = [e for e in env.runs.runs[RUN_ID].record["datasets"] if e["name"] == "margins"]
    assert entry == {
        "name": "margins",
        "profile": "global",
        "version": 1,
        "rows_sha256": rows_sha256(MARGIN_ROWS, MARGINS),
        "earliest_used": False,
    }


def test_latest_version_unless_pinned(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    store(env, MARGINS, MARGIN_ROWS)
    store(env, MARGINS, [{"product": "GC", "valid_from": utc(2024, 1, 1), "initial": 5.0}])
    run_reader(env, ["margins"], monkeypatch)
    assert set(recorded(env).values()) == {5.0}
    assert entry(env, "margins")["version"] == 2
    run_reader(env, ["margins@1"], monkeypatch, run_id="01JFZ0000000000000000000CD")
    assert entry(env, "margins", "01JFZ0000000000000000000CD")["version"] == 1


def test_earliest_used_is_recorded(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    store(env, MARGINS, [{"product": "GC", "valid_from": utc(2025, 1, 2), "initial": 2.0}])
    run_reader(env, ["margins"], monkeypatch)
    assert recorded(env)[utc(2025, 1, 1, 2)] == 2.0
    assert entry(env, "margins")["earliest_used"] is True


def test_broker_dataset_reads_the_run_profile(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    store(env, MARGINS, MARGIN_ROWS)
    rows = [{"symbol": "EURUSD", "valid_from": utc(2024, 1, 1), "open": True}]
    store(env, SESSIONS, rows, scope="other-broker")
    store(env, SESSIONS, rows, scope="metaquotes-demo")
    store(env, SESSIONS, [rows[0] | {"open": False}], scope="metaquotes-demo")
    run_reader(env, ["sessions", "margins"], monkeypatch)
    entries = env.runs.runs[RUN_ID].record["datasets"]
    assert [(e["name"], e["profile"], e["version"]) for e in entries] == [
        ("instrument_specs", "metaquotes-demo", 1),
        ("margins", "global", 1),
        ("sessions", "metaquotes-demo", 2),
        ("trading_calendar", "metaquotes-demo", 1),
    ]


@pytest.mark.parametrize(
    ("setup", "ref", "text"),
    [
        (None, "nope", "unknown dataset: nope"),
        ("none", "margins", "dataset margins has no versions; import it with bt data import"),
        (
            "other",
            "sessions",
            "dataset sessions has no version for broker profile metaquotes-demo; "
            "import it with bt data import",
        ),
        ("none", "sessions", "dataset sessions has no versions; import it with bt data import"),
        ("one", "margins@2", "dataset margins has no version 2"),
    ],
)
def test_unavailable_dataset_stops_before_any_terminal_request(
    env: Env, monkeypatch: pytest.MonkeyPatch, setup: str | None, ref: str, text: str
) -> None:
    env.definitions.update({"margins": MARGINS, "sessions": SESSIONS})
    if setup == "one":
        store(env, MARGINS, MARGIN_ROWS)
    if setup == "other":
        rows = [{"symbol": "EURUSD", "valid_from": utc(2024, 1, 1), "open": True}]
        store(env, SESSIONS, rows, scope="other-broker")
    with pytest.raises(RunError) as e:
        run_reader(env, [ref], monkeypatch)
    assert str(e.value) == text
    assert env.terminal.calls == []
    assert env.runs.runs == {}


def test_coverage_warning_and_note(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    store(env, MARGINS, [{"product": "GC", "valid_from": utc(2025, 1, 2), "initial": 2.0}])
    run_reader(env, ["margins"], monkeypatch)
    # An effective_dated set ending before the run's end gets no warning (D-14).
    assert [line for line in env.progress if "dataset" in line] == [
        "note: dataset margins v1 starts 2025-01-02T00:00:00Z; earlier bars use its earliest values"
    ]


PROBES = {
    "series": ({"time": "time", "value": "number"}, [], "time"),
    "events": ({"time": "time", "published": "time?", "value": "number"}, [], "time"),
    "effective_dated": ({"product": "text", "valid_from": "time", "value": "number"}, ["product"],
                        "valid_from"),
}  # fmt: skip


def probe(kind: str, times: list[datetime]) -> tuple[DatasetDefinition, list[dict]]:
    """A dataset of `kind` without `earliest_applies_before`, one row per time."""
    columns, key, time_column = PROBES[kind]
    d = parse_definition(
        {"name": "probe", "kind": kind, "scope": "global", "description": "test", "key": key,
         "columns": columns},
        "probe.json",
    )  # fmt: skip
    extra = {"product": "GC"} if key else {"published": None} if kind == "events" else {}
    rows = [{time_column: t, "value": 1.0} | extra for t in times]
    return d, rows


@pytest.mark.parametrize("kind", ["series", "events", "effective_dated"])
def test_coverage_by_kind(env: Env, monkeypatch: pytest.MonkeyPatch, kind: str) -> None:
    """AC-31, D-14: the early-end warning is only for series and events."""
    store(
        env,
        MARGINS,
        MARGIN_ROWS + [{"product": "GC", "valid_from": utc(2025, 2, 1), "initial": 3.0}],
    )
    store(env, *probe(kind, [utc(2024, 12, 1), utc(2025, 1, 1, 12)]))
    run_reader(env, ["margins", "probe"], monkeypatch)
    lines = [line for line in env.progress if "dataset" in line]
    warning = (
        "warning: dataset probe v1 covers 2024-12-01T00:00:00Z – 2025-01-01T12:00:00Z, "
        "not the whole run period"
    )
    assert lines == ([] if kind == "effective_dated" else [warning])


@pytest.mark.parametrize("kind", ["series", "events", "effective_dated"])
def test_coverage_late_start_warns_for_every_kind(
    env: Env, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    store(
        env,
        MARGINS,
        MARGIN_ROWS + [{"product": "GC", "valid_from": utc(2025, 2, 1), "initial": 3.0}],
    )
    store(env, *probe(kind, [utc(2025, 1, 1, 12)]))
    run_reader(env, ["margins", "probe"], monkeypatch)
    assert [line for line in env.progress if "dataset" in line] == [
        "warning: dataset probe v1 covers 2025-01-01T12:00:00Z – 2025-01-01T12:00:00Z, "
        "not the whole run period"
    ]


def test_no_note_when_the_dataset_covers_the_run(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    rows = MARGIN_ROWS + [{"product": "GC", "valid_from": utc(2025, 2, 1), "initial": 3.0}]
    store(env, MARGINS, rows)
    run_reader(env, ["margins"], monkeypatch)
    assert not [line for line in env.progress if "dataset" in line]


def test_a_dataset_starting_late_without_the_flag_warns(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    d = parse_definition(
        {
            "name": "margins",
            "kind": "effective_dated",
            "scope": "global",
            "description": "test",
            "key": ["product"],
            "columns": {"product": "text", "valid_from": "time", "initial": "number"},
        },
        "margins.json",
    )
    store(env, d, [{"product": "GC", "valid_from": utc(2025, 1, 2), "initial": 2.0},
                   {"product": "GC", "valid_from": utc(2025, 3, 1), "initial": 2.0}])  # fmt: skip
    run_reader(env, ["margins"], monkeypatch)
    assert env.progress[0].startswith("warning: dataset margins v1 covers 2025-01-02T00:00:00Z – ")
    assert recorded(env)[utc(2025, 1, 1, 2)] == -1.0


# B1-reference-data AC-29, AC-35, AC-36, AC-51


def specs_row(valid_from: datetime, symbol: str = "EURUSD", **values) -> dict:
    return {"symbol": symbol, "valid_from": valid_from} | spec_values(**values)


def test_instrument_is_the_specs_row_as_of_the_first_bar(env: Env) -> None:
    rows = [
        specs_row(utc(2024, 6, 1), digits=4),
        specs_row(utc(2024, 12, 31, 23), digits=3),  # the first bar is known at 23:00
        specs_row(utc(2025, 3, 1), digits=2),
    ]
    import_rows(SPECS_D, rows, "f.csv", "0" * 64, "metaquotes-demo", NOW, env.datasets)
    env.run()
    assert "specs" not in env.terminal.ops()
    record = env.runs.runs[RUN_ID].record
    assert record["instrument"]["digits"] == 3
    assert entry(env, SPECS) == {
        "name": SPECS,
        "profile": "metaquotes-demo",
        "version": 1,
        "rows_sha256": rows_sha256(rows, SPECS_D),
        "earliest_used": False,
    }


def test_earliest_specs_apply_before_their_date(env: Env) -> None:
    rows = [specs_row(utc(2026, 12, 1), digits=4)]
    import_rows(SPECS_D, rows, "f.csv", "0" * 64, "metaquotes-demo", NOW, env.datasets)
    env.run()
    assert env.runs.runs[RUN_ID].record["instrument"]["digits"] == 4
    assert entry(env, SPECS)["earliest_used"] is True


def test_a_profile_without_a_row_for_the_symbol_snapshots(env: Env) -> None:
    rows = [specs_row(utc(2026, 12, 1), symbol="EURGBP", currency_profit="GBP")]
    import_rows(SPECS_D, rows, "f.csv", "0" * 64, "metaquotes-demo", NOW, env.datasets)
    env.run()
    assert env.terminal.ops()[:2] == ["account", "specs"]
    assert entry(env, SPECS)["version"] == 2


def test_unknown_symbol_in_the_snapshot_stores_nothing(env: Env) -> None:
    del env.terminal.specs_by_symbol["EURGBP"]
    with pytest.raises(Mt5Error, match="unknown symbol: EURGBP"):
        env.run()
    assert env.datasets.versions(SPECS, "metaquotes-demo") == []
    assert "bars" not in env.terminal.ops()
    assert env.runs.runs == {}


def test_listed_instrument_specs_is_recorded_once(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    store(env, MARGINS, MARGIN_ROWS)
    rows = [specs_row(utc(2024, 1, 1))]
    import_rows(SPECS_D, rows, "f.csv", "0" * 64, "metaquotes-demo", NOW, env.datasets)
    run_reader(env, ["margins", "instrument_specs@1"], monkeypatch)
    names = [e["name"] for e in env.runs.runs[RUN_ID].record["datasets"]]
    assert names == ["instrument_specs", "margins", "trading_calendar"]


# B1-market-data AC-17, AC-18, AC-49


JANUARY = {"from_day": date(2025, 1, 1), "to_day": date(2025, 1, 31)}


def snapshot(env: Env, run_id: str = RUN_ID) -> dict:
    return env.runs.runs[run_id].record["data_snapshot"]


def test_the_record_holds_the_data_snapshot(env: Env) -> None:
    env.run(from_day=date(2025, 1, 1), to_day=date(2025, 1, 31))
    found = snapshot(env)
    dec = [b for b in SERIES if b.time_utc < utc(2025, 1, 1)]
    jan = [b for b in SERIES if utc(2025, 1, 1) <= b.time_utc < utc(2025, 2, 1)]
    months = [
        {"month": "2024-12", "version": 1, "sha256": bars_sha256(dec), "stored": True},
        {"month": "2025-01", "version": 1, "sha256": bars_sha256(jan), "stored": True},
    ]
    assert found == {"id": _sha256_json(months), "months": months}


def _sha256_json(obj: object) -> str:
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def test_same_months_give_the_same_id_and_a_new_version_another(env: Env) -> None:
    env.run(from_day=date(2025, 1, 1), to_day=date(2025, 1, 31))
    env.run(
        from_day=date(2025, 1, 1), to_day=date(2025, 1, 31), run_id="01JFZ0000000000000000000CD"
    )
    a, b = snapshot(env), snapshot(env, "01JFZ0000000000000000000CD")
    assert a == b
    [jan] = env.cache.months[("metaquotes-demo", "EURUSD", "2025-01")]
    env.cache.add("metaquotes-demo", "EURUSD", "2025-01", jan[:-1])
    env.run(
        from_day=date(2025, 1, 1), to_day=date(2025, 1, 31), run_id="01JFZ0000000000000000000EF"
    )
    c = snapshot(env, "01JFZ0000000000000000000EF")
    assert c["months"][1]["version"] == 2
    assert c["id"] != a["id"]


def test_same_bars_in_another_version_give_another_id(env: Env) -> None:
    env.run(from_day=date(2025, 1, 1), to_day=date(2025, 1, 31))
    [jan] = env.cache.months[("metaquotes-demo", "EURUSD", "2025-01")]
    env.cache.add("metaquotes-demo", "EURUSD", "2025-01", jan)
    env.run(
        from_day=date(2025, 1, 1), to_day=date(2025, 1, 31), run_id="01JFZ0000000000000000000CD"
    )
    a, b = snapshot(env), snapshot(env, "01JFZ0000000000000000000CD")
    assert a["months"][1]["sha256"] == b["months"][1]["sha256"]
    assert a["id"] != b["id"]


def test_the_current_month_is_recorded_as_not_stored(env: Env) -> None:
    now = utc(2025, 1, 20, 12)
    env.run(from_day=date(2025, 1, 1), to_day=date(2025, 1, 31), now=now)
    jan = [b for b in SERIES if utc(2025, 1, 1) <= b.time_utc < utc(2025, 2, 1)]
    assert snapshot(env)["months"][1] == {
        "month": "2025-01",
        "version": None,
        "sha256": bars_sha256(jan),
        "stored": False,
    }


def test_an_empty_ended_month_is_recorded_with_no_version(env: Env) -> None:
    # The run's start, 2024-11-30 22:00 UTC, touches 2024-11, which has no bars.
    env.run(from_day=date(2024, 12, 1), to_day=date(2025, 1, 5))
    assert snapshot(env)["months"][0] == {
        "month": "2024-11",
        "version": None,
        "sha256": bars_sha256([]),
        "stored": False,
    }
    assert ("metaquotes-demo", "EURUSD", "2024-11") not in env.cache.months


# B1-market-data AC-19, AC-20, AC-43


def test_the_record_names_the_calendar_it_read(env: Env) -> None:
    store_calendar(env.datasets, "metaquotes-demo", calendar(), NOW)  # unchanged: still v1
    env.run()
    assert entry(env, CALENDAR) == {
        "name": CALENDAR,
        "profile": "metaquotes-demo",
        "version": 1,
        "rows_sha256": rows_sha256(calendar(), CALENDAR_D),
        "earliest_used": False,
    }


def test_a_listed_pinned_calendar_is_the_one_read(env: Env) -> None:
    store_calendar(env.datasets, "metaquotes-demo", calendar()[1:], NOW)
    env.run(config={"datasets": ["trading_calendar@1"]})
    assert entry(env, CALENDAR)["version"] == 1
    env.run(run_id="01JFZ0000000000000000000CD")
    assert entry(env, CALENDAR, "01JFZ0000000000000000000CD")["version"] == 2


@pytest.mark.parametrize("listed", [[], ["trading_calendar"]])
def test_no_calendar_version_stops_before_any_terminal_request(env: Env, listed: list) -> None:
    env.datasets = FakeDatasetStore()
    text = error(env, config={"datasets": listed})
    assert text == (
        "dataset trading_calendar has no version for broker profile metaquotes-demo; "
        "run bt data infer-calendar"
    )
    assert env.terminal.calls == [] and env.built == []


def test_no_calendar_row_for_the_symbol_stops_before_any_terminal_request(env: Env) -> None:
    store_calendar(env.datasets, "metaquotes-demo", calendar(symbols=("EURGBP",)), NOW)
    text = error(env)
    assert text == (
        "dataset trading_calendar has no rows for EURUSD in broker profile metaquotes-demo; "
        "run bt data infer-calendar"
    )
    assert env.terminal.calls == [] and env.built == []


# B1-market-data AC-41, AC-42


class CalendarReader(Strategy):
    """Records 1 for each bar whose calendar status is `open`, 0 for `unknown`."""

    type_id = "calendar_reader"
    version = 1
    Params = NoParams

    @classmethod
    def chart_elements(cls, params: StrategyParams) -> list[ChartElement]:
        return [ChartElement("open", "line")]

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        row = ctx.dataset("trading_calendar").row("EURUSD")
        ctx.record("open", 1.0 if row is not None and row["status"] == "open" else 0.0)


def test_a_strategy_reads_unknown_after_the_calendars_last_day(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(registry.STRATEGY_TYPES, "calendar_reader", CalendarReader)
    env.terminal.series[("EURUSD", M1)] = hourly(utc(2026, 11, 29), utc(2026, 12, 4))
    config = {"type": "calendar_reader", "params": {}, "datasets": ["trading_calendar"]}
    before = list(env.datasets.stored[(CALENDAR, "metaquotes-demo")])
    for run_id in (RUN_ID, "01JFZ0000000000000000000CD"):
        env.run(from_day=date(2026, 11, 30), to_day=date(2026, 12, 2), config=config, run_id=run_id)
    values = recorded(env)
    # The last day is 2026-11-30 (server); its last H1 bar opens 23:00 and is known at 00:00.
    assert values[utc(2026, 11, 30, 20)] == 1.0
    assert values[utc(2026, 11, 30, 21)] == 0.0
    assert set(v for t, v in values.items() if t >= utc(2026, 11, 30, 21)) == {0.0}
    other = {e.time - H1.bar: e.value for e in env.runs.runs["01JFZ0000000000000000000CD"].elements}
    assert other == values  # AC-42
    assert env.datasets.stored[(CALENDAR, "metaquotes-demo")] == before


def test_an_unlisted_calendar_is_not_given_to_the_strategy(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(registry.STRATEGY_TYPES, "calendar_reader", CalendarReader)
    with pytest.raises(StrategyFailed) as e:
        env.run(config={"type": "calendar_reader", "params": {}})
    assert "dataset trading_calendar is not listed in the config" in e.value.error


# B1-market-data AC-21–AC-25, AC-32


def short_calendar(env: Env, known_from: date) -> None:
    """A new calendar version whose EURUSD days before `known_from` are `unknown`."""
    unknown = {CALENDAR_FIRST + timedelta(days=i): "unknown" for i in range(5000)}
    status = {d: s for d, s in unknown.items() if d < known_from}
    rows = calendar_rows(["EURUSD"], DEMO.server_time, CALENDAR_FIRST, CALENDAR_LAST, status)
    store_calendar(env.datasets, "metaquotes-demo", rows, NOW)


def test_a_start_before_the_history_stops_before_any_terminal_request(env: Env) -> None:
    short_calendar(env, date(2025, 1, 6))
    with pytest.raises(ShortHistory) as e:
        env.run(from_day=date(2025, 1, 1), to_day=date(2025, 1, 31))
    assert str(e.value) == (
        "short history: EURUSD H1 starts 2025-01-06, after the run's start 2025-01-01; "
        "available from 2025-01-06. Add --accept-short-history to run from 2025-01-06"
    )
    assert env.terminal.calls == [] and env.built == []
    assert env.runs.runs == {}


def test_d1_history_starts_at_the_first_calendar_day(env: Env) -> None:
    short_calendar(env, date(2025, 1, 6))
    env.run(from_day=date(2025, 1, 1), to_day=date(2025, 1, 31), config={"timeframes": ["D1"]})
    assert env.runs.runs[RUN_ID].quality["short_history"] is None


def test_accepted_short_history_runs_from_the_history_start(env: Env) -> None:
    short_calendar(env, date(2025, 1, 6))
    result = env.run(
        from_day=date(2024, 12, 1), to_day=date(2025, 1, 31), accept_short_history=True
    )
    assert (result.from_day, result.start_utc) == (date(2025, 1, 6), utc(2025, 1, 5, 22))
    assert result.first_bar_utc == utc(2025, 1, 5, 22)
    period = env.runs.runs[RUN_ID].record["period"]
    assert (period["from"], period["start_utc"]) == ("2025-01-06", "2025-01-05T22:00:00Z")
    assert "warning: short history accepted: running from 2025-01-06" in env.progress
    assert env.runs.runs[RUN_ID].quality["short_history"] == {
        "requested_start_utc": "2024-11-30T22:00:00Z",
        "history_start_utc": "2025-01-05T22:00:00Z",
        "accepted": True,
    }
    # No M1 month that ends before the history start is requested.
    assert [f"{c[3]:%Y-%m}" for c in env.terminal.calls if c[0] == "bars"] == ["2025-01"]


def test_the_flag_changes_nothing_when_the_start_is_not_before_the_history(env: Env) -> None:
    short_calendar(env, date(2025, 1, 6))
    result = env.run(from_day=date(2025, 1, 6), to_day=date(2025, 1, 31), accept_short_history=True)
    assert result.from_day == date(2025, 1, 6)
    assert env.runs.runs[RUN_ID].quality["short_history"] is None
    assert not [line for line in env.progress if "short history" in line]


def test_a_period_ending_before_the_history_start_has_no_bars(env: Env) -> None:
    # Spec 6.1.
    short_calendar(env, date(2025, 1, 6))
    text = error(
        env, from_day=date(2024, 12, 1), to_day=date(2024, 12, 31), accept_short_history=True
    )
    assert text == "no bars for EURUSD H1 from 2024-12-01 to 2024-12-31"
    assert "bars" not in env.terminal.ops()


def test_the_run_stores_its_quality_and_keeps_every_bar(env: Env) -> None:
    # AC-25, AC-30, AC-32: a bar with its low above its close is reported, never dropped.
    series = list(SERIES)
    i = next(n for n, b in enumerate(series) if b.time_utc == utc(2025, 1, 2, 10))
    b = series[i]
    series[i] = Bar(b.time_utc, b.open, b.high + 0.01, b.close + 0.001, b.close, 10, 1)
    env.terminal.series[("EURUSD", M1)] = series
    result = env.run(from_day=date(2025, 1, 2), to_day=date(2025, 1, 3))
    stored = env.runs.runs[RUN_ID]
    assert stored.quality == result.quality
    assert result.quality["outliers"] == [{"time_utc": "2025-01-02T10:00:00Z", "reason": "invalid"}]
    assert result.quality["trading_calendar"] == {"profile": "metaquotes-demo", "version": 1}
    assert result.quality["range"] == {
        "start_utc": "2025-01-01T22:00:00Z",
        "end_utc": "2025-01-03T22:00:00Z",
    }
    assert result.quality["short_history"] is None  # AC-24
    assert stored.bars == [
        x for x in series if utc(2025, 1, 1, 22) <= x.time_utc < utc(2025, 1, 3, 22)
    ]
    # One M1 bar an hour leaves a 59-minute hole after each, the one the range end cuts
    # included, since the next day is open too (AC-48).
    assert len(result.quality["gaps"]) == 48


# B1-strategy-sdk AC-14, AC-17, AC-23–AC-25: several timeframes in a run

D1, H4 = Timeframe.D1, Timeframe.H4


def multi(timeframes: list[str]) -> dict:
    return {"type": "multi_frame", "timeframes": timeframes, "params": {}}


def test_several_timeframes_make_the_requests_of_the_lowest_alone() -> None:
    days = {"from_day": date(2025, 1, 1), "to_day": date(2025, 2, 28)}
    alone, both = Env(), Env()
    alone.run(**days, config=multi(["H1"]))
    both.run(**days, config=multi(["H1", "D1"]))
    assert both.terminal.calls == alone.terminal.calls
    assert [c[2] for c in both.terminal.calls if c[0] == "bars"] == [M1, M1, M1]


def test_an_h1_run_makes_the_terminal_calls_of_an_m1_run() -> None:
    # B1-execution AC-7: fills read the M1 months the run already reads, nothing more.
    days = {"from_day": date(2025, 1, 1), "to_day": date(2025, 2, 28)}
    on_m1, on_h1 = Env(), Env()
    on_m1.run(**days, config=multi(["M1"]))
    on_h1.run(**days, config=multi(["H1"]))
    assert on_h1.terminal.calls == on_m1.terminal.calls
    # The run starts 2024-12-31 22:00Z, so it touches 2024-12 too.
    assert [f"{c[3]:%Y-%m}" for c in on_h1.terminal.calls if c[0] == "bars"] == [
        "2024-12",
        "2025-01",
        "2025-02",
    ]


def test_progress_names_each_server_month_of_the_run() -> None:
    # B1-execution AC-56: 2025-01-01 00:00 server is 2024-12-31 22:00Z, so the 2024-12 UTC month
    # holds only January bars; nothing of 2024-12 server time is in the run.
    env = months_env()
    env.run(from_day=date(2025, 1, 1), to_day=date(2025, 3, 31))
    assert [line for line in env.progress if line.startswith("processed ")] == [
        "processed 2025-01",
        "processed 2025-02",
        "processed 2025-03",
    ]


def test_the_engine_version_is_4() -> None:
    assert ENGINE_VERSION == "4"  # B1-run-store plan 1.3: the metrics change alters the golden


def test_forming_bars_of_every_timeframe_are_dropped(env: Env) -> None:
    # Now is 2025-06-04 09:30Z (12:30 server): the 09:00Z H1 bar closes at 10:00Z, the day's
    # D1 bar at 21:00Z, both after now.
    now = utc(2025, 6, 4, 9, 30)
    env.terminal.series[("EURUSD", M1)] = hourly(utc(2025, 5, 30), utc(2025, 6, 5))
    env.run(from_day=date(2025, 6, 2), to_day=date(2025, 6, 4), now=now, config=multi(["H1", "D1"]))
    stored = env.runs.runs[RUN_ID]
    assert stored.by_tf[H1][-1].time_utc == utc(2025, 6, 4, 8)
    assert [b.time_utc for b in stored.by_tf[D1]] == [utc(2025, 6, 1, 21), utc(2025, 6, 2, 21)]
    record = stored.record
    assert record["timeframes"][1]["count"] == 2


def test_short_history_follows_the_lowest_timeframe(env: Env) -> None:
    short_calendar(env, date(2025, 1, 6))
    with pytest.raises(ShortHistory) as e:
        env.run(from_day=date(2025, 1, 1), to_day=date(2025, 1, 31), config=multi(["D1", "H1"]))
    assert str(e.value).startswith("short history: EURUSD H1 starts 2025-01-06")


def test_the_record_holds_every_timeframe_lowest_first(env: Env) -> None:
    result = env.run(
        from_day=date(2025, 1, 6), to_day=date(2025, 1, 10), config=multi(["D1", "H4"])
    )
    stored = env.runs.runs[RUN_ID]
    h4, d1 = stored.by_tf[H4], stored.by_tf[D1]
    assert list(stored.by_tf) == [H4, D1]  # 6.2
    assert (len(h4), len(d1)) == (5 * 6, 5)
    assert stored.record["timeframes"] == [
        {
            "timeframe": "H4",
            "count": 30,
            "first_utc": "2025-01-05T22:00:00Z",
            "last_utc": "2025-01-10T18:00:00Z",
            "sha256": bars_sha256(h4),
        },
        {
            "timeframe": "D1",
            "count": 5,
            "first_utc": "2025-01-05T22:00:00Z",
            "last_utc": "2025-01-09T22:00:00Z",
            "sha256": bars_sha256(d1),
        },
    ]
    assert stored.record["timeframe"] == "H4"  # D-12: the lowest
    assert stored.record["bars"]["count"] == 30 and stored.bars == h4
    assert (result.timeframe, result.timeframes) == ("H4", ("H4", "D1"))


# B1-strategy-sdk AC-18, AC-33, AC-35, AC-37, AC-39, AC-46: chart elements in a run


def test_the_record_lists_the_declared_elements_in_order(env: Env) -> None:
    env.run(from_day=date(2025, 1, 1), to_day=date(2025, 1, 2))
    assert env.runs.runs[RUN_ID].record["chart_elements"] == [
        {"name": "SMA 2", "kind": "line"},
        {"name": "SMA 3", "kind": "line"},
    ]


def test_an_element_never_recorded_is_still_listed(env: Env) -> None:
    # 6.5: two days of H1 hold fewer bars than `slow`, so `SMA 60` is never recorded.
    env.run(
        from_day=date(2025, 1, 1),
        to_day=date(2025, 1, 2),
        config={"params": {"fast": 2, "slow": 60}},
    )
    stored = env.runs.runs[RUN_ID]
    assert [e["name"] for e in stored.record["chart_elements"]] == ["SMA 2", "SMA 60"]
    assert {e.name for e in stored.elements} == {"SMA 2"}


@pytest.mark.parametrize("n", [0, 41])
def test_a_broken_declaration_for_the_run_params_fails_it_in_setup(env: Env, n: int) -> None:
    with pytest.raises(StrategyFailed) as e:
        env.run(config={"type": "long_names", "params": {"n": n}})
    assert e.value.time_utc is None
    assert str(e.value).startswith("strategy long_names failed in setup: ")
    assert env.runs.runs == {}


def test_recording_an_undeclared_element_fails_the_run(env: Env) -> None:
    with pytest.raises(StrategyFailed) as e:
        env.run(config={"type": "records_undeclared", "params": {}})
    assert e.value.error == "ValueError: record: 'nope' is not a declared chart element"
    assert env.runs.runs == {}


def test_used_values_up_to_a_day_do_not_change_with_a_later_end() -> None:
    # AC-18: the `used` rows up to the end of broker day 2025-01-08 equal in both runs.
    config = {"type": "daily_close", "timeframes": ["H1", "D1"], "params": {}}
    short, longer = Env(), Env()
    short.run(from_day=date(2025, 1, 6), to_day=date(2025, 1, 8), config=config)
    longer.run(from_day=date(2025, 1, 6), to_day=date(2025, 1, 13), config=config)
    end = utc(2025, 1, 8, 22)  # 2025-01-09 00:00 server

    def used(env: Env) -> list:
        return [e for e in env.runs.runs[RUN_ID].elements if e.view == "used" and e.time <= end]

    assert used(short) == used(longer)
    # Hourly steps from the first D1 close, 2025-01-06 22:00Z, to 2025-01-08 22:00Z included.
    assert len(used(short)) == 2 * 24 + 1


# B1-costs-margin AC-12, AC-17: refused before any bars are requested, with no run folder


def refused(env: Env, text: str) -> None:
    assert error(env) == text
    assert "bars" not in env.terminal.ops()
    assert env.runs.runs == {} and env.cache.months == {}


@pytest.mark.parametrize(
    ("values", "text"),
    [
        ({"swap_mode": 2}, "EURUSD: swap mode 2 is not supported yet"),
        ({"calc_mode": 1}, "EURUSD: margin calc mode 1 is not supported yet"),
        ({"margin_initial": 1500.0}, "EURUSD: fixed margin per lot is not supported yet"),
        ({"currency_margin": "GBP"}, "EURUSD: margin in GBP is not supported yet"),
    ],
)
def test_an_unsupported_specs_row_refuses_the_run(env: Env, values: dict, text: str) -> None:
    env.terminal.specs_by_symbol["EURUSD"] = spec_values(**values)
    refused(env, text)


def test_a_row_valid_in_the_period_refuses_but_one_after_it_does_not() -> None:
    env = months_env()
    rows = [specs_row(utc(2024, 1, 1)), specs_row(utc(2025, 6, 1), swap_mode=3)]
    import_rows(SPECS_D, rows, "f.csv", "0" * 64, "metaquotes-demo", NOW, env.datasets)
    assert error(env, to_day=YEAR_END) == "EURUSD: swap mode 3 is not supported yet"
    assert "bars" not in env.terminal.ops()
    assert env.runs.runs == {} and env.cache.months == {}
    # a period that ends before the unsupported row's validity starts runs
    env.run(from_day=date(2025, 1, 1), to_day=date(2025, 5, 31))
    assert env.runs.runs


def test_a_row_replaced_before_the_period_does_not_refuse(env: Env) -> None:
    rows = [
        specs_row(utc(2024, 1, 1), swap_mode=3),
        specs_row(utc(2024, 6, 1)),
    ]
    import_rows(SPECS_D, rows, "f.csv", "0" * 64, "metaquotes-demo", NOW, env.datasets)
    env.run()
    assert env.runs.runs


# AC-5

SPREADS_ZERO = "warning: {n} of {m} M1 bars have spread 0; set costs.min_spread_points"


def with_spreads(env: Env, zero_every: int) -> int:
    """M1 series where every `zero_every`-th bar has spread 0, else 1; the count of zeros."""
    bars = [replace(b, spread=0 if i % zero_every == 0 else 1) for i, b in enumerate(SERIES)]
    env.terminal.series[("EURUSD", M1)] = bars
    inside = [b for b in bars if utc(2024, 12, 31, 22) <= b.time_utc < utc(2025, 1, 10, 22)]
    return sum(1 for b in inside if b.spread == 0), len(inside)


def test_zero_spread_bars_in_bar_mode_print_a_warning(env: Env) -> None:
    zeros, total = with_spreads(env, 10)
    env.run(config={"costs": {"spread_points": "bar"}})
    assert SPREADS_ZERO.format(n=zeros, m=total) in env.progress
    assert env.runs.runs


@pytest.mark.parametrize(
    "costs",
    [
        {"spread_points": "bar", "min_spread_points": 2},
        {"spread_points": 10},
    ],
)
def test_no_zero_spread_warning_with_a_floor_or_a_fixed_spread(env: Env, costs: dict) -> None:
    with_spreads(env, 10)
    env.run(config={"costs": costs})
    assert not [line for line in env.progress if "have spread 0" in line]


def test_no_zero_spread_warning_when_no_bar_has_spread_0(env: Env) -> None:
    env.run(config={"costs": {"spread_points": "bar"}})
    assert not [line for line in env.progress if "have spread 0" in line]


def test_the_cost_settings_of_the_config_reach_the_run(env: Env) -> None:
    # The sample series has M1 spread 1, so the bar spread equals a fixed 1 and differs from 10;
    # a floor of 10 on the bar spread equals a fixed 10.
    def trades(costs: dict) -> list:
        run_id = f"01JFZ00000000000000000{len(env.runs.runs):04d}"
        env.run(to_day=date(2025, 1, 3), run_id=run_id, config={"costs": costs})
        return env.runs.runs[run_id].trades

    fixed_1, fixed_10 = trades({"spread_points": 1}), trades({"spread_points": 10})
    assert fixed_1 != fixed_10
    assert trades({"spread_points": "bar"}) == fixed_1
    assert trades({"spread_points": "bar", "min_spread_points": 10}) == fixed_10


# B1-costs-margin AC-20, AC-14: the config's account reaches the metrics and the margin check


def test_a_non_default_balance_is_the_starting_balance(env: Env) -> None:
    result = env.run(config={"account": {"balance": 25_000.0}})
    assert result.metrics.trades > 10
    stored = env.runs.runs[RUN_ID].metrics
    assert stored["starting_balance"] == 25_000.0
    assert stored["final_balance"] == round(25_000.0 + stored["net_usd"], 2)


@pytest.mark.parametrize("account", [{"balance": 100.0}, {"leverage": 1}])
def test_the_config_account_reaches_the_margin_check(env: Env, account: dict) -> None:
    # 1 lot of EURUSD with the margin in EUR needs about 1,100 USD at leverage 100.
    if "leverage" in account:
        account = account | {"balance": 50_000.0}
    result = env.run(config={"account": account})
    stored = env.runs.runs[RUN_ID]
    assert result.metrics.trades == 0
    assert [e.reason for e in stored.orders if e.event == "rejected"] != []
    assert {e.reason for e in stored.orders if e.event == "rejected"} == {"insufficient_margin"}


# B2-run-panels AC-9–AC-15: the run log


class EnterBoth(Strategy):
    """At its first step a market buy whose stop loss and take profit both lie inside the flat
    bars' range, so its entry bar reaches both."""

    type_id = "enter_both"
    version = 1
    Params = NoParams

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        if len(ctx.bars(ctx.timeframes[0])) == 1:
            ctx.buy(sl=1.0997, tp=1.1003)


def flat_minutes(first: datetime, last: datetime, step: int = 1) -> list[Bar]:
    """Flat M1 bars (1.1, range 0.001) every `step` minutes from `first` to `last` inclusive."""
    out, t = [], first
    while t <= last:
        out.append(Bar(t, 1.1, 1.1005, 1.0995, 1.1, 10, 1))
        t += timedelta(minutes=step)
    return out


def log_request(strategy: type[Strategy], from_day: date, to_day: date, **kw) -> RunRequest:
    data = {
        "type": strategy.type_id,
        "instruments": ["EURUSD"],
        "timeframes": ["H1"],
        "costs": {"spread_points": "bar"},
        "params": {},
    }
    parsed = parse_config(data, {strategy.type_id: strategy})
    return RunRequest(
        parsed.config, parsed.params, strategy, from_day, to_day, 0, LOGIN, SERVER, True, **kw
    )


def run_request(env: Env, request: RunRequest, runs=None, run_id: str = RUN_ID):
    return run_backtest(
        request,
        profiles=PROFILES,
        catalog=env.catalog,
        cache=env.cache,
        terminal_for=env.terminal_for,
        runs=env.runs if runs is None else runs,
        now=NOW,
        run_id=run_id,
        make_rng=env.make_rng,
        app_version="dev",
        progress=env.progress.append,
        definitions=env.definitions,
        datasets=env.datasets,
    )


def log_env() -> Env:
    """History known from 2025-01-06 (Monday), Wednesday 2025-01-08 closed and without bars, an
    hour of bars missing on 2025-01-07 from 10:00 UTC, an invalid bar at 12:00 UTC that day and
    spread 0 on every bar after 2025-01-09 00:00 UTC."""
    env = Env()
    unknown = {CALENDAR_FIRST + timedelta(days=i): "unknown" for i in range(5000)}
    status = {d: s for d, s in unknown.items() if d < date(2025, 1, 6)} | {
        date(2025, 1, 8): "closed"
    }
    rows = calendar_rows(["EURUSD"], DEMO.server_time, CALENDAR_FIRST, CALENDAR_LAST, status)
    store_calendar(env.datasets, "metaquotes-demo", rows, NOW)
    closed = (utc(2025, 1, 7, 22), utc(2025, 1, 8, 22))
    hole = (utc(2025, 1, 7, 10), utc(2025, 1, 7, 11))
    bars = []
    for b in flat_minutes(utc(2025, 1, 5, 22), utc(2025, 1, 9, 21, 59)):
        if closed[0] <= b.time_utc < closed[1] or hole[0] <= b.time_utc < hole[1]:
            continue
        if b.time_utc == utc(2025, 1, 7, 12):
            b = Bar(b.time_utc, 1.1, 1.1005, 1.1001, 1.1, 10, 1)  # low above the close
        if b.time_utc >= utc(2025, 1, 9):
            b = replace(b, spread=0)
        bars.append(b)
    env.terminal.series[("EURUSD", M1)] = bars
    return env


def test_the_run_stores_its_log_sorted_by_time() -> None:
    # AC-9–AC-14. The run starts at the history start, 2025-01-05 22:00 UTC (server midnight).
    env = log_env()
    result = run_request(env, log_request(EnterBoth, date(2025, 1, 1), date(2025, 1, 9)))
    stored = env.runs.runs[RUN_ID]
    start = utc(2025, 1, 5, 22)
    assert result.start_utc == start
    zeros = sum(1 for b in env.terminal.series[("EURUSD", M1)] if b.spread == 0)
    total = len(env.terminal.series[("EURUSD", M1)])
    shown = [(r.time_utc, r.level, r.source, r.message, r.trade) for r in stored.log]
    assert shown == [
        (start, "warning", "price_data", "short history accepted: running from 2025-01-06", None),
        (
            start,
            "warning",
            "costs",
            f"{zeros} of {total} M1 bars have spread 0; set costs.min_spread_points",
            None,
        ),
        (
            utc(2025, 1, 5, 23),  # the M1 bar after the first step, 23:00, enters and exits
            "warning",
            "execution",
            "Stop loss and take profit were both inside one M1 bar; the worse outcome counts.",
            1,
        ),
        (
            utc(2025, 1, 7, 10),
            "warning",
            "price_data",
            "No EURUSD M1 bars for 1 h 00 m on an open day.",
            None,
        ),
        (
            utc(2025, 1, 7, 12),
            "warning",
            "price_data",
            "Outlier EURUSD M1 bar: invalid prices.",
            None,
        ),
        (
            utc(2025, 1, 7, 22),
            "info",
            "price_data",
            "No session: the trading calendar marks this weekday closed.",
            None,
        ),
    ]
    assert [t.ambiguous for t in stored.trades] == [True]
    assert all(r.order_id is None and r.signal is None for r in stored.log)
    # The warning lines were printed too, in that order.
    assert [line for line in env.progress if line.startswith("warning: ")] == [
        f"warning: {m}" for _, level, source, m, _ in shown[:2]
    ]


def test_request_warnings_come_first_and_change_no_other_output(env: Env) -> None:
    # AC-14, AC-15: a rerun's version lines are rows from `run`, before the run's own lines.
    request = log_request(EnterBoth, date(2025, 1, 6), date(2025, 1, 7))
    run_request(env, request)
    lines = ("warning: engine version 3, now 4", "warning: app_version x, now dev")
    run_request(env, replace(request, warnings=lines), run_id="01JFZ0000000000000000000AC")
    without, with_lines = env.runs.runs[RUN_ID], env.runs.runs["01JFZ0000000000000000000AC"]
    start = utc(2025, 1, 5, 22)
    assert [(r.time_utc, r.source, r.message) for r in with_lines.log[:2]] == [
        (start, "run", "engine version 3, now 4"),
        (start, "run", "app_version x, now dev"),
    ]
    assert with_lines.log[2:] == without.log
    record = dict(with_lines.record, run_id=RUN_ID)
    assert record == without.record
    assert record["record_sha256"] == record_sha256(record)
    for name in ("metrics", "trades", "bars", "elements", "quality", "by_tf", "orders",
                 "signals", "equity"):  # fmt: skip
        assert getattr(with_lines, name) == getattr(without, name), name


@pytest.mark.slow
def test_the_log_adds_at_most_2_percent_to_a_run_with_2000_gaps(tmp_path: Path) -> None:
    # Spec 7.2: M1 bars for 34 minutes, then a 30-minute hole, over three months: one gap every
    # 64 minutes. The share is the log's own work (`run_log` and the `log.parquet` write) over
    # the whole `run_backtest` that stores the run as files.
    bars = [
        b
        for b in flat_minutes(utc(2024, 12, 31, 22), utc(2025, 3, 31, 20, 59))
        if (b.time_utc - utc(2024, 12, 31, 22)) // timedelta(minutes=1) % 64 < 34
    ]
    env = Env()
    env.terminal.series[("EURUSD", M1)] = bars
    request = log_request(EnterBoth, date(2025, 1, 1), date(2025, 3, 31))
    started = time.perf_counter()
    result = run_request(env, request, runs=RunFiles(tmp_path))
    whole = time.perf_counter() - started
    assert len(result.quality["gaps"]) >= 2_000
    folder = Path(result.folder)
    t = utc(2025, 1, 1)
    trades = [Trade(1, t, 1.1, t, 1.1, 1.0, 0.0, 0.0, "stop_loss", ambiguous=True)]
    assert result.counts.ambiguous == len(trades)
    best = float("inf")
    for n in range(3):
        started = time.perf_counter()
        rows = run_log(
            [], result.quality, trades, "EURUSD", result.start_utc, lambda d: result.start_utc
        )
        pq.write_table(log_table(rows), tmp_path / f"log{n}.parquet", row_group_size=ROW_GROUP_ROWS)
        best = min(best, time.perf_counter() - started)
    assert len(rows) == pq.read_table(folder / "log.parquet").num_rows
    assert best <= 0.02 * whole, (best, whole)


# B4-jobs plan 1.9, AC-29: hooks and reuse before the engine


def test_admit_runs_before_the_first_bridge_request_and_loaded_after_the_last_month(
    env: Env,
) -> None:
    seen: list[tuple[str, list[str]]] = []
    admitted: list[tuple[int, int]] = []

    def admit(estimate: int, n: int) -> None:
        admitted.append((estimate, n))
        seen.append(("admit", env.terminal.ops()))

    def loaded() -> None:
        seen.append(("loaded", env.terminal.ops()))

    env.run(admit=admit, loaded=loaded)
    [(estimate, n)] = admitted
    assert n == 10 * 1440 and estimate >= 1  # 2025-01-01..10, every calendar day open
    [(_, before), (_, after)] = seen
    assert "bars" not in before
    assert "bars" in after  # the bars were requested between the two hooks
    assert env.terminal.ops() == after  # nothing is requested after `loaded`


def test_a_reuse_match_skips_the_engine_and_writes_nothing(env: Env) -> None:
    first = env.run()
    stored = dict(env.runs.runs)
    asked: list[list[str]] = []

    def reuse(candidates: list[str]) -> str | None:
        asked.append(candidates)
        return first.run_id

    result = env.run(run_id="01JFZ0000000000000000000CD", reuse=reuse)
    assert result == ReusedRun(first.run_id)
    assert env.runs.runs == stored  # no new folder
    assert stored[first.run_id].record["record_sha256"] in asked[0]


def test_no_reuse_match_runs_the_engine_as_without_the_hook(env: Env) -> None:
    result = env.run(reuse=lambda candidates: None)
    assert isinstance(result, RunResult)
    assert RUN_ID in env.runs.runs


def test_a_run_whose_earliest_flag_turned_true_is_reused_by_a_second_run(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    store(env, MARGINS, [{"product": "GC", "valid_from": utc(2025, 1, 2), "initial": 2.0}])
    run_reader(env, ["margins"], monkeypatch)
    stored = env.runs.runs[RUN_ID].record
    assert entry(env, "margins")["earliest_used"] is True
    asked: list[list[str]] = []

    def reuse(candidates: list[str]) -> str | None:
        asked.append(candidates)
        return RUN_ID if stored["record_sha256"] in candidates else None

    again = run_reader(
        env, ["margins"], monkeypatch, run_id="01JFZ0000000000000000000CD", reuse=reuse
    )
    assert again == ReusedRun(RUN_ID)
    assert set(env.runs.runs) == {RUN_ID}
    assert stored["record_sha256"] in asked[0]
    assert len(set(asked[0])) == 4  # `margins` and `specs` can set their flags: 2 x 2


# run-origin-2026-12-13 AC-1, AC-4


def test_the_record_holds_the_requests_origin(env: Env) -> None:
    origin = {
        "kind": "config",
        "name": "a",
        "found": True,
        "config": {"type": "sample_ma_cross"},
        "set": ["type"],
        "period": None,
    }
    env.run(origin=origin)
    assert env.runs.runs[RUN_ID].record["origin"] == origin


def test_a_request_without_an_origin_stores_none(env: Env) -> None:
    env.run()
    assert "origin" not in env.runs.runs[RUN_ID].record


def test_a_run_stored_without_an_origin_is_reused_by_one_with_an_origin(env: Env) -> None:
    first = env.run()
    stored = env.runs.runs[first.run_id].record
    asked: list[list[str]] = []

    def reuse(candidates: list[str]) -> str | None:
        asked.append(candidates)
        return first.run_id if stored["record_sha256"] in candidates else None

    origin = {"kind": "defaults", "name": "sample_ma_cross", "found": True, "config": {}}
    again = env.run(run_id="01JFZ0000000000000000000CD", origin=origin, reuse=reuse)
    assert again == ReusedRun(first.run_id)
    assert set(env.runs.runs) == {first.run_id}


# run-origin-2026-12-13 AC-22, 6.10


def test_a_run_of_the_saved_config_reuses_the_renamed_run_and_a_rerun_carries_its_name(
    env: Env,
) -> None:
    base_period = {"from": "2020-10-01", "to": "2026-09-30"}  # the base file's own period
    first = env.run(name="eurusd_a", config={"period": base_period})
    stored = env.runs.runs[first.run_id]
    renamed = renamed_record(stored.record, "test1")
    env.runs.runs[first.run_id] = replace(stored, record=renamed)  # as `rename_run` leaves it
    # Save as config… stores the run's config with the run's period (B4-launcher AC-29).
    saved = stored.record["config"] | {"period": {"from": "2025-01-01", "to": "2025-01-10"}}
    asked: list[list[str]] = []

    def reuse(candidates: list[str]) -> str | None:
        asked.append(candidates)
        return first.run_id if renamed["record_sha256"] in candidates else None

    again = env.run(run_id="01JFZ0000000000000000000CD", name="test1", config=saved, reuse=reuse)
    assert again == ReusedRun(first.run_id)
    assert stored.record["record_sha256"] not in asked[0]  # before the rename it never matched
    # A rerun takes the parent's config and name (B1-run-store AC-16, B4-launcher AC-22).
    rerun = env.run(
        run_id="01JFZ0000000000000000000EF",
        name=renamed["strategy"]["name"],
        config=renamed["config"],
        rerun_of=first.run_id,
    )
    record = env.runs.runs[rerun.run_id].record
    assert record["strategy"]["name"] == "test1"
    assert record["record_sha256"] == renamed["record_sha256"]  # it would reuse the run too


# B1-independent-positions AC-26, AC-27, AC-28, D-6


class TwoEntries(Strategy):
    """At its first step two market buys at once, with the stops `STOPS` gives; they stay open to
    the end of the run."""

    type_id = "broken"
    version = 1
    Params = NoParams
    supports_hedging = True
    STOPS: ClassVar[list[float | None]] = [1.0, 1.05]

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        if len(ctx.bars(ctx.timeframes[0])) == 1:
            for sl in self.STOPS:
                ctx.buy(sl=sl)


def hedging_run(env: Env, mode: str) -> tuple[RunResult, dict]:
    data = {
        "type": "broken",
        "instruments": ["EURUSD"],
        "timeframes": ["H1"],
        "costs": {"spread_points": 0},
        "account": {"mode": mode},
        "params": {},
    }
    parsed = parse_config(data, {"broken": TwoEntries})
    request = RunRequest(
        parsed.config,
        parsed.params,
        TwoEntries,
        date(2025, 1, 1),
        date(2025, 1, 2),
        0,
        LOGIN,
        SERVER,
    )
    result = run_backtest(
        request,
        profiles=PROFILES,
        catalog=env.catalog,
        cache=env.cache,
        terminal_for=env.terminal_for,
        runs=env.runs,
        now=NOW,
        run_id=RUN_ID,
        make_rng=env.make_rng,
        app_version="dev",
        progress=env.progress.append,
        definitions=env.definitions,
        datasets=env.datasets,
    )
    assert isinstance(result, RunResult)
    return result, env.runs.runs[RUN_ID].metrics


def test_ip_ac26_ip_ac27_a_hedging_run_writes_the_two_position_metrics(env: Env) -> None:
    result, metrics = hedging_run(env, "hedging")
    stored = env.runs.runs[RUN_ID]
    entry = stored.trades[0].entry_price
    assert [t.position_id for t in stored.trades] == [1, 2]
    # both stay open from the first fill through the last M1 bar; each risks entry - stop
    risk = round(((entry - 1.0) + (entry - 1.05)) * 100_000, 2)
    assert (metrics["max_open_positions"], metrics["peak_open_risk_usd"]) == (2, risk)
    assert result.positions == (2, risk)


def test_ip_ac28_a_position_without_a_stop_makes_the_peak_risk_null(env: Env) -> None:
    TwoEntries.STOPS = [1.0, None]
    try:
        result, metrics = hedging_run(env, "hedging")
    finally:
        TwoEntries.STOPS = [1.0, 1.05]
    assert (metrics["max_open_positions"], metrics["peak_open_risk_usd"]) == (2, None)
    assert result.positions == (2, None)


def test_ip_ac2_a_netting_run_writes_neither_metric(env: Env) -> None:
    result, metrics = hedging_run(env, "netting")
    assert "max_open_positions" not in metrics and "peak_open_risk_usd" not in metrics
    assert result.positions is None


class Tagged(Strategy):
    """B1-independent-positions AC-24, AC-25: at the third step a buy tagged `long`; at the
    fourth a sell tagged `short` in `hedging` mode, else a buy tagged `more`, and a far buy limit
    tagged `far`, cancelled at the end; at the fifth a stop loss on the `long` position; at the
    sixth a close of the `short` position in `hedging` mode, else of 0.1 lots. The rest closes at
    the end of the run."""

    type_id = "broken"
    version = 1
    Params = NoParams
    supports_hedging = True

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        n, hedging = len(ctx.bars(ctx.timeframes[0])), ctx.account_mode == "hedging"
        if n == 3:
            ctx.buy(volume=0.1, tag="long")
        elif n == 4:
            if hedging:
                ctx.sell(volume=0.1, tag="short")
            else:
                ctx.buy(volume=0.1, tag="more")
            ctx.buy_limit(0.5, volume=0.1, tag="far")
        elif n == 5:
            first = ctx.positions[0]
            ctx.set_stops(round(first.avg_price - 0.05, 5), None, first.id if hedging else None)
        elif n == 6:
            if hedging:
                ctx.close(position=ctx.positions[1].id)
            else:
                ctx.close(0.1)


def tagged_files(env: Env, mode: str, folder: Path) -> tuple[list[dict], list[dict]]:
    """The rows of `orders.parquet` and `trades.parquet` of a `Tagged` run in `mode`."""
    data = {
        "type": "broken",
        "instruments": ["EURUSD"],
        "timeframes": ["H1"],
        "costs": {"spread_points": 0},
        "account": {"mode": mode},
        "params": {},
    }
    parsed = parse_config(data, {"broken": Tagged})
    request = RunRequest(
        parsed.config, parsed.params, Tagged, date(2025, 1, 1), date(2025, 1, 2), 0, LOGIN, SERVER
    )
    result = run_request(env, request, runs=RunFiles(folder))
    out = Path(result.folder)
    return (
        pq.read_table(out / "orders.parquet").to_pylist(),
        pq.read_table(out / "trades.parquet").to_pylist(),
    )


ID_TAG = ("order_id", "event", "type", "reason", "position_id", "tag")


def test_ip_ac24_ip_ac25_a_hedging_run_writes_position_ids_and_tags(
    env: Env, tmp_path: Path
) -> None:
    orders, trades = tagged_files(env, "hedging", tmp_path)
    assert [tuple(row[c] for c in ID_TAG) for row in orders] == [
        (1, "placed", "market", None, None, "long"),
        (1, "filled", "market", None, 1, "long"),  # the fill opens position 1
        (2, "placed", "market", None, None, "short"),
        (3, "placed", "limit", None, None, "far"),
        (2, "filled", "market", None, 2, "short"),
        (None, "changed", "position", None, 1, "long"),  # the stop change of position 1
        (4, "placed", "close", None, 2, None),  # the close of position 2: no tag
        (4, "filled", "close", None, 2, None),
        # the end-of-run close is stamped at the last bar's open, before the last step
        (None, "filled", "position", "end_of_run", 1, "long"),
        (3, "cancelled", "limit", "end_of_run", None, "far"),
    ]
    # one row per position, in the order they closed
    assert [(t["position_id"], t["tag"], t["exit_reason"]) for t in trades] == [
        (2, "short", "signal"),
        (1, "long", "end_of_run"),
    ]


def test_ip_ac24_ip_ac25_a_netting_run_writes_tags_and_no_position_ids(
    env: Env, tmp_path: Path
) -> None:
    orders, trades = tagged_files(env, "netting", tmp_path)
    assert [tuple(row[c] for c in ID_TAG) for row in orders] == [
        (1, "placed", "market", None, None, "long"),
        (1, "filled", "market", None, None, "long"),
        (2, "placed", "market", None, None, "more"),
        (3, "placed", "limit", None, None, "far"),
        (2, "filled", "market", None, None, "more"),  # adds to the `long` position
        (None, "changed", "position", None, None, "long"),
        (4, "placed", "close", None, None, None),
        (4, "filled", "close", None, None, None),
        # the end-of-run close is stamped at the last bar's open, before the last step
        (None, "filled", "position", "end_of_run", None, "long"),
        (3, "cancelled", "limit", "end_of_run", None, "far"),
    ]
    assert [(t["position_id"], t["tag"], t["exit_reason"]) for t in trades] == [
        (None, "long", "end_of_run")
    ]
