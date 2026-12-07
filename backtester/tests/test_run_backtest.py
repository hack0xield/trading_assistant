"""`run_backtest` with in-memory fakes at its ports (B1-walking-skeleton AC-5–AC-22, AC-31–35)."""

import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import pytest
from fakes import FakeCache, FakeCatalog, FakeRunStore, FakeTerminal
from pydantic import BaseModel

from backtester.app.backtest import ProfileFile, RunError, RunRequest, run_backtest
from backtester.app.engine import ENGINE_VERSION, StrategyFailed
from backtester.domain.market.broker import Bar, BrokerProfile, bars_sha256
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy import registry
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.config import RunConfig, parse_config

H1 = Timeframe.H1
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
EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
EURGBP = Instrument("EURGBP", 5, 100_000.0, "GBP")


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def hourly(first: datetime, last: datetime) -> list[Bar]:
    """H1 bars from `first` to `last` inclusive, with closes that cross often."""
    out, t, i = [], first, 0
    while t <= last:
        c = round(1.1 + 0.001 * ((i * 7) % 13), 5)
        out.append(Bar(t, c, c + 0.0005, c - 0.0005, c, 10, 1))
        t += timedelta(hours=1)
        i += 1
    return out


SERIES = hourly(utc(2024, 12, 30), utc(2026, 1, 2))


@dataclass
class Env:
    terminal: FakeTerminal = field(
        default_factory=lambda: FakeTerminal(
            instruments={"EURUSD": EURUSD, "EURGBP": EURGBP},
            series={("EURUSD", H1): SERIES},
        )
    )
    catalog: FakeCatalog = field(default_factory=FakeCatalog)
    cache: FakeCache = field(default_factory=FakeCache)
    runs: FakeRunStore = field(default_factory=FakeRunStore)
    built: list[str] = field(default_factory=list)
    progress: list[str] = field(default_factory=list)
    seeds: list[int] = field(default_factory=list)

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
        to_day: date = date(2025, 12, 31),
        *,
        seed: int = 0,
        login: int = LOGIN,
        server: str = SERVER,
        now: datetime = NOW,
        run_id: str = RUN_ID,
        config: dict | None = None,
        profiles: list[ProfileFile] = PROFILES,
    ):
        data = {
            "type": "sample_ma_cross",
            "symbol": symbol,
            "timeframe": "H1",
            "spread_points": 10,
            "params": {"fast": 2, "slow": 3},
        } | (config or {})
        cfg, params = parse_config(data)
        request = RunRequest(cfg, params, from_day, to_day, seed, login, server)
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
        )


@pytest.fixture
def env() -> Env:
    return Env()


def error(env: Env, **kwargs: object) -> str:
    with pytest.raises(RunError) as e:
        env.run(**kwargs)
    return str(e.value)


# AC-1, AC-42: bars from <from> 00:00 to <to>+1 day 00:00 server time


def test_runs_on_the_bars_of_the_broker_days(env: Env) -> None:
    result = env.run()
    # 2025-01-01 00:00 EET = 2024-12-31 22:00 UTC; 2026-01-01 00:00 EET = 2025-12-31 22:00 UTC.
    assert (result.start_utc, result.end_utc) == (utc(2024, 12, 31, 22), utc(2025, 12, 31, 22))
    assert result.first_bar_utc == utc(2024, 12, 31, 22)
    assert result.last_bar_utc == utc(2025, 12, 31, 21)
    assert result.bar_count == 365 * 24
    assert result.folder == f"runs/{RUN_ID}"
    assert result.metrics.trades > 10
    assert (result.strategy_type, result.strategy_version) == ("sample_ma_cross", "1")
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
    assert env.cache.files == {} and env.catalog.instruments == {}


def test_terminal_on_another_server_with_the_same_login(env: Env) -> None:
    env.terminal.server = "MetaQuotes-Demo2"
    assert "logged in to 5012345 on MetaQuotes-Demo2" in error(env)


def test_account_is_checked_once_per_run(env: Env) -> None:
    env.run()
    assert env.terminal.ops().count("account") == 1
    assert env.terminal.ops()[0] == "account"


# AC-5


def test_symbol_not_in_the_profile(env: Env) -> None:
    assert error(env, symbol="GBPUSD") == "GBPUSD is not in broker profile metaquotes-demo"
    assert env.built == []


# AC-14, AC-15


def test_instrument_is_read_once_and_stored(env: Env) -> None:
    env.run()
    assert env.terminal.ops().count("instrument") == 1
    assert env.catalog.instruments == {("metaquotes-demo", "EURUSD"): (EURUSD, NOW)}
    env.run(run_id="01JFZ0000000000000000000CD")
    assert env.terminal.ops().count("instrument") == 1


def test_profit_in_another_currency(env: Env) -> None:
    text = error(env, symbol="EURGBP")
    assert text == "EURGBP pays profit in GBP; only USD is supported yet"
    assert "bars" not in env.terminal.ops()
    assert env.runs.runs == {}


# AC-17, AC-20, AC-22


def test_ended_periods_are_fetched_once_and_cached(env: Env) -> None:
    env.run()
    bars_calls = [c for c in env.terminal.calls if c[0] == "bars"]
    # The run starts 2024-12-31 22:00 UTC, so it touches 2024 too (plan 1.4).
    assert [(c[3], c[4]) for c in bars_calls] == [
        (utc(2024, 1, 1), utc(2025, 1, 1)),
        (utc(2025, 1, 1), utc(2026, 1, 1)),
    ]
    assert set(env.cache.files) == {
        ("metaquotes-demo", "EURUSD", H1, "2024"),
        ("metaquotes-demo", "EURUSD", H1, "2025"),
    }
    # The bridge includes the range's end; a cache period holds only its own bars.
    cached_2025 = env.cache.files[("metaquotes-demo", "EURUSD", H1, "2025")]
    assert cached_2025[-1].time_utc == utc(2025, 12, 31, 23)
    assert env.progress == [
        f"fetched EURUSD H1 2024: {2 * 24} bars",
        f"fetched EURUSD H1 2025: {365 * 24} bars",
    ]


def test_fully_stored_run_makes_no_terminal_request(env: Env) -> None:
    env.run()
    calls = len(env.terminal.calls)
    env.progress.clear()
    env.run(run_id="01JFZ0000000000000000000CD")
    assert len(env.terminal.calls) == calls
    assert env.built == ["metaquotes-demo"]  # built for the first run only
    assert env.progress == []


def test_new_account_on_a_stored_profile_reuses_the_cache(env: Env) -> None:
    # 6.8: the cache is kept per profile.
    env.run()
    env.terminal.login = 777
    before = env.terminal.ops().count("bars")
    env.run(login=777, run_id="01JFZ0000000000000000000CD")
    assert env.terminal.ops().count("bars") == before
    assert env.catalog.account_profile(777, SERVER) == "metaquotes-demo"


# AC-18, 6.1


def test_unfinished_period_is_fetched_every_run_and_not_stored(env: Env) -> None:
    now = utc(2025, 6, 1, 12)
    env.run(now=now)
    env.run(now=now, run_id="01JFZ0000000000000000000CD")
    keys = [c[3].year for c in env.terminal.calls if c[0] == "bars"]
    assert keys == [2024, 2025, 2025]
    assert set(env.cache.files) == {("metaquotes-demo", "EURUSD", H1, "2024")}


def test_period_ends_one_bar_after_its_end(env: Env) -> None:
    # 2025's last H1 bar opens 2025-12-31 23:00 and is complete at 2026-01-01 01:00.
    env.run(now=utc(2026, 1, 1, 0, 59))
    assert ("metaquotes-demo", "EURUSD", H1, "2025") not in env.cache.files
    env.run(now=utc(2026, 1, 1, 1), run_id="01JFZ0000000000000000000CD")
    assert ("metaquotes-demo", "EURUSD", H1, "2025") in env.cache.files


def test_periods_not_started_are_not_requested(env: Env) -> None:
    result = env.run(from_day=date(2025, 12, 1), to_day=date(2027, 3, 1))
    years = [c[3].year for c in env.terminal.calls if c[0] == "bars"]
    assert years == [2025, 2026]  # 2027 starts after NOW
    assert result.last_bar_utc == SERIES[-1].time_utc  # the run ends at the newest bar


# AC-19, AC-7


def test_empty_answer_stores_nothing(env: Env) -> None:
    text = error(env, from_day=date(2023, 3, 1), to_day=date(2023, 3, 31))
    assert text == "no bars for EURUSD H1 from 2023-03-01 to 2023-03-31"
    assert env.cache.files == {}
    assert env.runs.runs == {}
    assert env.progress == ["fetched EURUSD H1 2023: 0 bars"]


def test_history_starting_after_from_uses_what_exists(env: Env) -> None:
    # 6.2
    result = env.run(from_day=date(2024, 6, 1), to_day=date(2025, 1, 5))
    assert result.first_bar_utc == SERIES[0].time_utc


# AC-8


class NoParams(BaseModel):
    pass


class Broken(Strategy):
    type_id = "broken"
    version = "3"
    Params = NoParams

    def on_bar(self, ctx: Context) -> None:
        if len(ctx.bars) == 5:
            raise RuntimeError("bad state")


def test_strategy_error_fails_the_run_and_writes_nothing(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(registry.STRATEGY_TYPES, "broken", Broken)
    cfg = RunConfig(type="broken", symbol="EURUSD", timeframe=H1, spread_points=0)
    request = RunRequest(cfg, NoParams(), date(2025, 1, 1), date(2025, 1, 2), 0, LOGIN, SERVER)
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
        )
    assert (e.value.type_id, e.value.bar_time_utc) == ("broken", utc(2025, 1, 1, 2))
    assert env.runs.runs == {}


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
    assert [e.time_utc for e in sma2] == [b.time_utc for b in stored.bars[1:]]
    assert [e.time_utc for e in sma3] == [b.time_utc for b in stored.bars[2:]]
    closes = [b.close for b in stored.bars]
    assert sma3[0].value == pytest.approx(sum(closes[0:3]) / 3)
    assert sma2[-1].value == pytest.approx(sum(closes[-2:]) / 2)


class BadRecord(Broken):
    def on_bar(self, ctx: Context) -> None:
        if len(ctx.bars) == 4:
            ctx.record("line", float("nan"))


def test_failing_record_fails_the_run_and_writes_nothing(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B1-minimal-chart AC-3."""
    monkeypatch.setitem(registry.STRATEGY_TYPES, "broken", BadRecord)
    cfg = RunConfig(type="broken", symbol="EURUSD", timeframe=H1, spread_points=0)
    request = RunRequest(cfg, NoParams(), date(2025, 1, 1), date(2025, 1, 2), 0, LOGIN, SERVER)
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
        )
    assert (e.value.bar_time_utc, e.value.error) == (
        utc(2025, 1, 1, 1),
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
    bars = [b for b in SERIES if utc(2024, 12, 31, 22) <= b.time_utc < utc(2025, 12, 31, 22)]
    config = {
        "type": "sample_ma_cross",
        "symbol": "EURUSD",
        "timeframe": "H1",
        "volume": 1.0,
        "spread_points": 10,
        "params": {"fast": 2, "slow": 3},
    }
    expected = {
        "run_id": RUN_ID,
        "created_utc": "2026-12-07T10:00:00Z",
        "strategy": {"type": "sample_ma_cross", "version": "1"},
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
            "to": "2025-12-31",
            "start_utc": "2024-12-31T22:00:00Z",
            "end_utc": "2025-12-31T22:00:00Z",
        },
        "config": config,
        "seed": 0,
        "bars": {
            "count": result.bar_count,
            "first_utc": "2024-12-31T22:00:00Z",
            "last_utc": "2025-12-31T21:00:00Z",
            "sha256": bars_sha256(bars),
        },
    }
    sha = record.pop("config_sha256")
    assert record == expected
    assert len(sha) == 64


def test_config_sha256_follows_the_config(env: Env) -> None:
    env.run()
    env.run(run_id="01JFZ0000000000000000000CD", config={"spread_points": 11})
    env.run(run_id="01JFZ0000000000000000000EF", config={"volume": 1.0})
    a, b, c = (env.runs.runs[k].record["config_sha256"] for k in sorted(env.runs.runs))
    assert a != b
    assert a == c  # the default filled in
