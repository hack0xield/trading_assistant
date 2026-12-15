"""`check_start` and `run_live` with in-memory fakes and a fake clock (B3-live-runner AC-3–AC-7,
AC-10, AC-12, AC-13, AC-23, AC-40, AC-41, AC-46, AC-48; D-4–D-7, spec 6.1, 6.2).

The terminal serves one M1 bar a minute and only the bars that have opened by the clock's time.
The run starts at 09:00:30 on a Monday, so the 09:00 bar is forming and the step at 09:00 is the
last warm-up step; the first step that trades is 09:01."""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

import pytest
from fakes import (
    CALENDAR_D,
    Clock,
    FakeCache,
    FakeCatalog,
    FakeDatasetStore,
    FakeEvents,
    FakeLiveRunStore,
    FakeOrderTerminal,
    FakeRunIndex,
    FakeStrategyRuns,
    LiveTerminal,
    spec_values,
)
from test_run_backtest import LOGIN, PROFILES, SERVER, SPECS_D, profile, stored_calendar

from backtester.app.backtest import ProfileFile
from backtester.app.datasets import CALENDAR
from backtester.app.live import (
    EVENT_TYPE,
    LiveEnd,
    LiveRefused,
    LiveRequest,
    LiveRunState,
    StopRequest,
    check_start,
    run_live,
)
from backtester.app.specs import SPECS
from backtester.domain.market.bars import BarBuilder
from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy import registry
from backtester.domain.strategy.base import Context
from backtester.domain.strategy.config import parse_config
from strategies import TEST_TYPES, StepScript

M1 = Timeframe.M1
RUN_ID = "01JFZ0000000000000000000MV"
MINUTE = timedelta(minutes=1)


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


START = utc(2025, 1, 6, 9, 0, 30)  # a Monday
WARMUP_FROM = date(2025, 1, 3)


def minutes(first: datetime, last: datetime) -> list[Bar]:
    """M1 bars from `first` to `last`, both included, with closes that move every minute."""
    out, t, i = [], first, 0
    while t <= last:
        c = round(1.1 + 0.0001 * ((i * 7) % 13), 5)
        out.append(Bar(t, c, c + 0.0002, c - 0.0002, c, 1, 10))
        t += MINUTE
        i += 1
    return out


SERIES = minutes(utc(2025, 1, 6, 8), utc(2025, 1, 6, 10))


class Script(StepScript):
    """`StepScript` whose script is set per test; raises at `fail_at`."""

    script_for: dict[datetime, list[str]] = {}  # noqa: RUF012  # set by `scripted`
    fail_at: datetime | None = None
    made: list[Script] = []  # noqa: RUF012

    def __init__(self, params: object = None) -> None:
        super().__init__(None, dict(self.script_for))
        self.made.append(self)

    def on_step(self, ctx: Context, closed: object) -> None:
        if ctx.time == self.fail_at:
            raise RuntimeError("boom")
        super().on_step(ctx, closed)  # type: ignore[arg-type]


def scripted(script: dict[datetime, list[str]], fail_at: datetime | None = None) -> type[Script]:
    attrs = {"script_for": script, "fail_at": fail_at, "made": []}
    return type("Scripted", (Script,), attrs)


@dataclass
class Live:
    clock: Clock = field(default_factory=lambda: Clock(START))
    terminal: LiveTerminal = field(
        default_factory=lambda: LiveTerminal(
            specs_by_symbol={"EURUSD": spec_values(), "EURGBP": spec_values()},
            series={("EURUSD", M1): SERIES},
        )
    )
    orders: FakeOrderTerminal = field(default_factory=FakeOrderTerminal)
    catalog: FakeCatalog = field(default_factory=FakeCatalog)
    cache: FakeCache = field(default_factory=FakeCache)
    runs: FakeLiveRunStore = field(default_factory=FakeLiveRunStore)
    index: FakeRunIndex = field(default_factory=FakeRunIndex)
    events: FakeEvents = field(default_factory=FakeEvents)
    strategies: FakeStrategyRuns = field(default_factory=FakeStrategyRuns)
    datasets: FakeDatasetStore = field(default_factory=stored_calendar)
    at_time: list[tuple[datetime, Callable[[], None]]] = field(default_factory=list)
    log: list[dict] = field(default_factory=list)
    stop_at: datetime = utc(2025, 1, 6, 9, 6)
    keep_positions: bool = False
    signals: bool = False  # `bt live start --signals`

    def __post_init__(self) -> None:
        self.terminal.clock = self.clock

    def now(self) -> datetime:
        """The clock's time; the account's clock follows it, and due hooks run."""
        t = self.clock.now()
        self.orders.time = t
        for when, hook in list(self.at_time):
            if t >= when:
                self.at_time.remove((when, hook))
                hook()
        return t

    def stop(self) -> StopRequest | None:
        return StopRequest(self.keep_positions) if self.clock.t >= self.stop_at else None

    def request(
        self,
        mode: str = "live",
        strategy: type | None = None,
        config: dict | None = None,
        warmup_from: date = WARMUP_FROM,
    ) -> LiveRequest:
        data = {
            "type": "step_script",
            "instruments": ["EURUSD"],
            "timeframes": ["M1"],
            "costs": {"spread_points": 1},
            "params": {},
        } | (config or {})
        parsed = parse_config(data, registry.STRATEGY_TYPES | TEST_TYPES)
        return LiveRequest(
            parsed.config,
            parsed.params,
            strategy or scripted({}),
            mode,  # type: ignore[arg-type]
            warmup_from,
            LOGIN,
            SERVER,
            name="eurusd_m1",
            signals=self.signals,
        )

    def run(
        self,
        mode: str = "live",
        strategy: type | None = None,
        profiles: list[ProfileFile] = PROFILES,
        **kw: object,
    ) -> LiveEnd:
        state = LiveRunState(
            RUN_ID,
            7,
            self.request(mode, strategy, **kw),  # type: ignore[arg-type]
            START,
            link=f"https://bt.example/runs/{RUN_ID}",
        )
        return run_live(
            state,
            profiles=profiles,
            catalog=self.catalog,
            cache=self.cache,
            terminal_for=lambda p: self.terminal,
            orders=self.orders,
            runs=self.runs,
            index=self.index,
            events=self.events,
            strategies=self.strategies,
            definitions={SPECS: SPECS_D, CALENDAR: CALENDAR_D},
            datasets=self.datasets,
            make_rng=random.Random,
            app_version="1a2b3c4",
            now=self.now,
            sleep=self.clock.sleep,
            stop_requested=self.stop,
            log=self.log.append,
        )


@pytest.fixture
def live() -> Live:
    return Live()


def refused(live: Live, mode: str = "live", **kw: object) -> str:
    with pytest.raises(LiveRefused) as e:
        live.run(mode, **kw)  # type: ignore[arg-type]
    assert live.runs.created == {} and live.index.rows == {} and live.events.stored == []
    assert live.orders.writes() == []
    return str(e.value)


# Start checks (AC-3–AC-7)


@pytest.mark.parametrize("trade_mode", [1, 2])
def test_ac_3_a_live_run_on_an_account_that_is_not_demo_is_refused(
    live: Live, trade_mode: int
) -> None:
    live.orders.info["trade_mode"] = trade_mode
    assert "not a demo account" in refused(live)


def test_ac_4_a_terminal_on_another_account_is_refused_naming_both(live: Live) -> None:
    live.orders.info["login"] = 7000001
    for mode in ("live", "signal"):
        text = refused(live, mode)
        assert "7000001" in text and str(LOGIN) in text and SERVER in text
    live.orders.info |= {"login": LOGIN, "server": "Other-Server"}
    assert "Other-Server" in refused(live, "signal")


@pytest.mark.parametrize("margin_mode", [0, 1])
def test_ac_5_a_live_run_on_a_netting_account_is_refused(live: Live, margin_mode: int) -> None:
    live.orders.info["margin_mode"] = margin_mode
    assert "runs need a hedging account" in refused(live)


def test_ac_6_an_instrument_without_a_broker_name_is_refused_naming_it_and_the_profile(
    live: Live,
) -> None:
    bare = profile("metaquotes-demo", SERVER, {"EURGBP": "EURGBP"})
    for mode in ("live", "signal"):
        text = refused(live, mode, profiles=[ProfileFile(bare, "a" * 64)])
        assert "EURUSD" in text and "metaquotes-demo" in text


def test_ac_7_a_signal_run_starts_whatever_the_trade_and_margin_mode(live: Live) -> None:
    live.orders.info |= {"trade_mode": 2, "margin_mode": 0}
    check_start(live.request("signal"), live.orders, live.catalog, PROFILES)
    end = live.run("signal")
    assert end.status == "stopped"
    assert RUN_ID in live.runs.sealed and live.orders.writes() == []


# Warm-up and steps (AC-10, AC-12, AC-13)


def test_ac_10_warm_up_steps_come_first_and_keep_no_order(live: Live) -> None:
    warm = [utc(2025, 1, 6, 8, m) for m in range(1, 60)] + [utc(2025, 1, 6, 9)]
    strategy = scripted({t: ["buy"] for t in warm})
    live.run(strategy=strategy)
    seen = [s[0] for s in strategy.made[0].seen]
    assert seen[: len(warm)] == warm  # every step up to the start, before any after it
    assert seen[len(warm)] == utc(2025, 1, 6, 9, 1)
    final = live.runs.last(RUN_ID)
    assert final.orders == [] and final.trades == [] and final.signals == []
    assert "open" not in live.orders.ops()
    first = final.bars[M1][0]  # the stored bars begin at the start (D-5)
    assert first.time_utc == utc(2025, 1, 6, 9)


def test_ac_12_a_step_s_orders_reach_mt5_within_10_s_of_the_bar_after_it(live: Live) -> None:
    step = utc(2025, 1, 6, 9, 2)
    live.run(strategy=scripted({step: ["buy"]}))
    opens = [d for d in live.orders.history if d["entry"] == "in"]
    assert len(opens) == 1
    assert step <= opens[0]["time_utc"] <= step + timedelta(seconds=10)
    events = [(e.event, e.time) for e in live.runs.last(RUN_ID).orders if e.order_id == 1]
    assert events[:2] == [("placed", step), ("filled", opens[0]["time_utc"])]


def test_ac_13_a_run_waits_for_bars_while_the_market_is_closed(live: Live) -> None:
    """6.1: a start on a Saturday warms up on Friday's bars, then waits."""
    friday = minutes(utc(2025, 1, 3, 20), utc(2025, 1, 3, 21, 59))
    live.terminal.series[("EURUSD", M1)] = friday
    live.clock.t = utc(2025, 1, 4, 10)
    live.stop_at = utc(2025, 1, 4, 10, 30)
    strategy = scripted({})
    end = live.run(strategy=strategy, warmup_from=date(2025, 1, 2))
    assert end == LiveEnd("stopped", None, [])
    seen = [s[0] for s in strategy.made[0].seen]
    assert seen[-1] == utc(2025, 1, 3, 21, 59)  # the last bar's step waits for the next bar
    assert [e["data"]["status"] for e in live.events.stored] == ["started", "stopped"]
    assert all(w.record["status"] == "running" for w in live.runs.writes[RUN_ID][:-1])
    assert all(r.level != "error" for r in live.runs.last(RUN_ID).log)
    assert live.runs.sealed[RUN_ID]["live"]["error"] is None


# Signal mode (AC-23, D-4)


def test_ac_23_a_signal_run_sends_no_mt5_write_and_fills_on_the_simulated_broker(
    live: Live,
) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"], utc(2025, 1, 6, 9, 4): ["close"]})
    live.run("signal", strategy=strategy)
    assert live.orders.writes() == []
    final = live.runs.last(RUN_ID)
    assert len(final.trades) == 1
    assert final.trades[0].entry_time == utc(2025, 1, 6, 9, 2)
    assert final.metrics["trades"] == 1
    assert live.runs.sealed[RUN_ID]["fill_model"]["timeframe"] == "M1"


# Failures (AC-40, AC-41)


def test_ac_40_a_strategy_error_ends_failed_after_closing_out(live: Live) -> None:
    fail = utc(2025, 1, 6, 9, 4)
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]}, fail_at=fail)
    live.orders.place_by_hand("buy", 1.0, magic=7)  # a pending order of the run
    end = live.run(strategy=strategy)
    assert end.status == "failed" and end.left == []
    assert end.error is not None
    assert "step_script" in end.error and "2025-01-06T09:04" in end.error and "boom" in end.error
    assert live.orders.open_positions == [] and live.orders.pending_orders == []
    sealed = live.runs.sealed[RUN_ID]
    assert sealed["status"] == "failed"
    assert sealed["live"]["ended"] == "error" and sealed["live"]["error"] == end.error
    assert live.index.rows[RUN_ID].run_status == "failed"  # type: ignore[attr-defined]
    trades = live.runs.last(RUN_ID).trades
    assert len(trades) == 1 and trades[0].exit_time == fail


def test_ac_41_an_account_no_longer_demo_ends_the_run_failed_with_no_further_order(
    live: Live,
) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"], utc(2025, 1, 6, 9, 4): ["close"]})
    live.at_time.append((utc(2025, 1, 6, 9, 3), lambda: live.orders.info.update(trade_mode=2)))
    end = live.run(strategy=strategy)
    assert end.status == "failed" and end.error is not None
    assert "not a demo account" in end.error
    assert [w[0] for w in live.orders.writes()] == ["open"]
    assert [s[0] for s in strategy.made[0].seen][-1] < utc(2025, 1, 6, 9, 4)
    assert live.runs.sealed[RUN_ID]["live"]["error"] == end.error


def test_start_ac_15_history_steps_after_the_start_on_an_account_no_longer_demo_end_failed(
    live: Live, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-41 in the warm-up: the history read at 09:03:30 holds steps after the start (1.8 (e)),
    and the account is no longer demo by the first of them: the run ends `failed`, sends no
    order and does no close-out."""
    live.clock.t = utc(2025, 1, 6, 9, 3, 30)
    live.orders.place_by_hand("buy", 1.0, magic=7)  # a pending order of the run
    answer = live.orders.account
    calls: list[int] = []

    def account() -> dict:
        calls.append(1)
        if len(calls) > 1:  # demo at the start check only
            live.orders.info["trade_mode"] = 2
        return answer()

    monkeypatch.setattr(live.orders, "account", account)
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    end = live.run(strategy=strategy)
    assert end.status == "failed" and end.error is not None
    assert "not a demo account" in end.error
    assert live.orders.writes() == [] and len(live.orders.pending_orders) == 1
    assert len(calls) == 2
    sealed = live.runs.sealed[RUN_ID]
    assert sealed["status"] == "failed" and sealed["live"]["error"] == end.error
    assert live.runs.last(RUN_ID).orders == []


# The record and the events (AC-46, AC-48)


def test_ac_46_the_record_holds_how_the_run_was_started_and_how_it_ended(live: Live) -> None:
    live.run()
    created, sealed = live.runs.created[RUN_ID], live.runs.sealed[RUN_ID]
    for record in (created, sealed):
        assert record["mode"] == "live"
        assert record["account"] == {"login": LOGIN, "server": SERVER}
        assert record["broker_profile"]["id"] == "metaquotes-demo"
        assert record["strategy"] == {"type": "step_script", "version": 1, "name": "eurusd_m1"}
        assert record["config"]["type"] == "step_script"
        assert record["live"]["warmup_from"] == "2025-01-03"
        assert record["live"]["started_utc"] == "2025-01-06T09:00:30Z"
        assert record["live"]["magic"] == 7
        assert record["period"]["from"] == "2025-01-06"
    assert created["status"] == "running" and created["live"]["ended_utc"] is None
    assert sealed["status"] == "stopped" and sealed["live"]["ended"] == "stop"
    assert sealed["live"]["ended_utc"] == "2025-01-06T09:06:00Z"
    assert sealed["bars"]["count"] == 5  # 09:00 to 09:04, the bars of the steps that traded
    row = live.index.rows[RUN_ID]
    assert (row.run_mode, row.run_status) == ("live", "stopped")  # type: ignore[attr-defined]


def test_launcher_ac_49_a_live_run_s_record_holds_no_costs(live: Live) -> None:
    from backtester.domain.runs.record import sha256_json

    live.run()  # the request's config holds a spread of 1
    for record in (live.runs.created[RUN_ID], live.runs.sealed[RUN_ID]):
        assert "costs" not in record["config"]
        assert record["config"]["instruments"] == ["EURUSD"]
        assert record["config_sha256"] == sha256_json(record["config"])
    signal = Live()
    signal.run("signal")
    assert signal.runs.created[RUN_ID]["config"]["costs"]["spread_points"] == 1


def test_ac_48_the_run_stores_a_status_event_when_it_starts_and_ends(live: Live) -> None:
    live.run()
    started, stopped = live.events.stored
    for event, status in ((started, "started"), (stopped, "stopped")):
        assert set(event) == {"type", "time_utc", "job_id", "run_id", "requester", "data"}
        assert event["type"] == EVENT_TYPE == "live_run.status"
        assert (event["job_id"], event["run_id"], event["requester"]) == (None, RUN_ID, "admin")
        assert event["data"] == {
            "status": status,
            "mode": "live",
            "strategy": {"type": "step_script", "name": "eurusd_m1"},
            "link": f"https://bt.example/runs/{RUN_ID}",
            "error": None,
        }
    failing = Live()
    end = failing.run("signal", strategy=scripted({}, fail_at=utc(2025, 1, 6, 9, 2)))
    data = failing.events.stored[-1]["data"]
    assert (data["status"], data["mode"], data["error"]) == ("failed", "signal", end.error)


def test_a_stop_with_keep_positions_leaves_the_position_open(live: Live) -> None:
    live.keep_positions = True
    end = live.run(strategy=scripted({utc(2025, 1, 6, 9, 2): ["buy"]}))
    assert [left.kind for left in end.left] == ["position"]
    assert len(live.orders.open_positions) == 1


def test_a_live_run_reads_only_the_newest_m1_bars_while_running(live: Live) -> None:
    """7.2: after the warm-up, each poll asks for bars from the newest final one."""
    live.run()
    reads = [c for c in live.terminal.calls if c[0] == "bars"]
    month = [c for c in reads if c[3] == utc(2025, 1, 1)]
    assert len(month) == 1
    assert all(c[4] - c[3] <= timedelta(minutes=2) for c in reads if c not in month)


def test_the_folder_is_not_rewritten_by_a_poll_that_changed_nothing(live: Live) -> None:
    live.run()
    assert len(live.runs.writes[RUN_ID]) == 6  # the steps 09:01 to 09:05, then the end


def test_ac_12_an_h1_step_trades_on_the_forming_bar_and_stores_only_final_bars(
    live: Live,
) -> None:
    """The 10:00 step is taken when MT5 shows the forming 10:00 M1 bar; the H1 bar it closes is
    built from the final M1 bars, as a backtest builds it (AC-11)."""
    step = utc(2025, 1, 6, 10)
    live.stop_at = step + MINUTE
    live.run(strategy=scripted({step: ["buy"]}), config={"timeframes": ["M1", "H1"]})
    opens = [d for d in live.orders.history if d["entry"] == "in"]
    assert len(opens) == 1 and step <= opens[0]["time_utc"] <= step + timedelta(seconds=10)
    stored = live.runs.last(RUN_ID).bars
    final = [b for b in SERIES if utc(2025, 1, 6, 9) <= b.time_utc < step]
    assert stored[M1] == final
    builder = BarBuilder(Timeframe.H1, PROFILES[0].profile.server_time)
    builder.add(final)
    assert stored[Timeframe.H1] == [c.bar for c in builder.closed()]


# No trading before the start (live-start AC-15)


class EarlyHistory(LiveTerminal):
    """`LiveTerminal` whose month read, the warm-up history, ends at `history_end`, hours before
    the start (live-start 1.6); the polls read every bar."""

    history_end = utc(2025, 1, 6, 6)

    def bars(self, symbol: str, tf: Timeframe, start: datetime, end: datetime) -> list[Bar]:
        found = super().bars(symbol, tf, start, end)
        if start == utc(2025, 1, 1):
            return [b for b in found if b.time_utc < self.history_end]
        return found


def early_rig() -> Live:
    terminal = EarlyHistory(
        specs_by_symbol={"EURUSD": spec_values(), "EURGBP": spec_values()},
        series={("EURUSD", M1): minutes(utc(2025, 1, 6, 5), utc(2025, 1, 6, 10))},
    )
    return Live(terminal=terminal)


EVERY_MINUTE = minutes(utc(2025, 1, 6, 5), utc(2025, 1, 6, 10))


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_start_ac_15_no_step_at_or_before_the_start_trades_or_is_stored_whatever_the_history(
    mode: str,
) -> None:
    live = early_rig()
    strategy = scripted({b.time_utc: ["buy"] for b in EVERY_MINUTE})  # an order every step
    live.run(mode, strategy=strategy)
    reads = [c for c in live.terminal.calls if c[0] == "bars" and c[3] == utc(2025, 1, 1)]
    assert len(reads) == 1  # the history ended at 06:00, three hours before the start
    seen = [s[0] for s in strategy.made[0].seen]
    assert seen == [utc(2025, 1, 6, 5, 1) + k * MINUTE for k in range(len(seen))]  # in order
    assert seen[-1] == utc(2025, 1, 6, 9, 5)
    final = live.runs.last(RUN_ID)
    placed = sorted({e.time for e in final.orders})
    assert placed[0] == utc(2025, 1, 6, 9, 1)  # the first step after the start
    assert all(d["time_utc"] > START for d in live.orders.history)
    assert final.bars[M1][0].time_utc == utc(2025, 1, 6, 9)  # its step at 09:01 is the first
    assert [b.time_utc for b in final.bars[M1]] == [b.time_utc for b in SERIES[60:65]]
    assert "untraded" not in live.runs.sealed[RUN_ID]["live"]
    if mode == "live":  # the account is checked only for steps after the start
        assert live.orders.ops().count("account") == 1 + 5  # the start check, then each step


def test_start_ac_15_a_step_after_the_start_in_the_history_trades_and_is_stored() -> None:
    """1.8 (e): the history read at 09:03:30 holds the steps 09:01 to 09:03, after the start."""
    live = Live()
    live.clock.t = utc(2025, 1, 6, 9, 3, 30)
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    live.run(strategy=strategy)
    opens = [d for d in live.orders.history if d["entry"] == "in"]
    assert len(opens) == 1
    final = live.runs.last(RUN_ID)
    assert [(e.event, e.time) for e in final.orders][0] == ("placed", utc(2025, 1, 6, 9, 2))
    assert final.bars[M1][0].time_utc == utc(2025, 1, 6, 9)
    seen = [s[0] for s in strategy.made[0].seen]
    assert seen == sorted(set(seen)) and utc(2025, 1, 6, 9, 1) in seen


def test_start_ac_15_a_run_started_on_a_bar_close_keeps_that_step_as_warm_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec 6.4: the step at 09:00 of a run started at 09:00:00 is warm-up."""
    import sys

    monkeypatch.setattr(sys.modules[__name__], "START", utc(2025, 1, 6, 9))
    live = Live()
    strategy = scripted({utc(2025, 1, 6, 9): ["buy"], utc(2025, 1, 6, 9, 1): ["buy"]})
    live.run(strategy=strategy)
    placed = [e.time for e in live.runs.last(RUN_ID).orders if e.event == "placed"]
    assert placed == [utc(2025, 1, 6, 9, 1)]
    assert live.runs.last(RUN_ID).bars[M1][0].time_utc == utc(2025, 1, 6, 9)
