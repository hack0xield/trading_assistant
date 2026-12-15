"""A signal run's replay over the same M1 bars records the run's trades (B3-drift-check AC-13,
AC-14; B3-live-runner AC-24).

The run is the live test rig's (`test_live_run`, `test_live_resume`): it starts at 09:00:30 on
Monday 2025-01-06, warmed up from 2025-01-03, and its first step that trades is 09:01. Its
replay runs `run_backtest` over the rig's M1 bars from the run's start to its period end."""

from __future__ import annotations

from datetime import date, datetime

from fakes import FakeTerminal, StoredRun, spec_values
from test_live_resume import Rig, calls
from test_live_run import RUN_ID, SERIES, START, utc
from test_replay import REPLAY_ID, run
from test_run_backtest import Env

from backtester.app.backtest import Replay, RunRequest
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy import registry
from backtester.domain.strategy.config import parse_config
from strategies import TEST_TYPES

M1 = Timeframe.M1
LATER = utc(2025, 1, 6, 12)  # when the replay runs, after the run


def replay_of(rig: Rig, script: dict, now: datetime = LATER) -> tuple[list, list, StoredRun]:
    """The run's stored trades and orders, and its replay's stored run, through `run_backtest`
    with `Replay` at the run's start and period end, the run's config, seed and warm-up start."""
    record = rig.runs.record(RUN_ID)
    cutoff = datetime.fromisoformat(record["period"]["end_utc"])
    env = Env(  # the run's stores: the instrument specs and calendar it read
        terminal=FakeTerminal(
            specs_by_symbol={"EURUSD": spec_values(), "EURGBP": spec_values()},
            series={("EURUSD", M1): SERIES},
        ),
        catalog=rig.catalog,
        cache=rig.cache,
        datasets=rig.datasets,
    )
    parsed = parse_config(record["config"], registry.STRATEGY_TYPES | TEST_TYPES)
    request = RunRequest(
        parsed.config,
        parsed.params,
        calls(script),
        date.fromisoformat(record["live"]["warmup_from"]),
        date.fromisoformat(record["period"]["to"]),
        record["seed"],
        record["account"]["login"],
        record["account"]["server"],
        name=record["strategy"]["name"],
        replay=Replay(RUN_ID, START, cutoff),
    )
    run(env, request, now=now)
    final = rig.runs.last(RUN_ID)
    return final.trades, final.orders, env.runs.runs[REPLAY_ID]


def test_ac_14_a_signal_run_s_replay_records_the_run_s_trades() -> None:
    script = {
        utc(2025, 1, 6, 8, 30): [lambda c: c.sell()],  # warm-up steps: nothing kept
        utc(2025, 1, 6, 9): [lambda c: c.buy_limit(1.0995)],
        utc(2025, 1, 6, 9, 2): [lambda c: c.buy()],
        utc(2025, 1, 6, 9, 4): [lambda c: c.close()],
        utc(2025, 1, 6, 9, 5): [lambda c: c.sell(sl=1.1008), lambda c: c.buy_limit(1.0995)],
        utc(2025, 1, 6, 9, 9): [lambda c: c.close()],
        utc(2025, 1, 6, 9, 11): [lambda c: c.buy(), lambda c: c.close()],
        utc(2025, 1, 6, 9, 14): [lambda c: c.sell(), lambda c: c.close()],
    }
    rig = Rig(stop_at=utc(2025, 1, 6, 9, 20))
    rig.go(calls(script), mode="signal")
    assert rig.runs.record(RUN_ID)["live"].get("untraded", []) == []
    trades, orders, replay = replay_of(rig, script)
    assert len(trades) >= 3
    assert {t.exit_reason for t in trades} >= {"signal", "stop_loss"}
    assert min(t.entry_time for t in trades) == utc(2025, 1, 6, 9, 2)
    assert replay.trades == trades
    # an order still pending at the cut-off: the run left it, the replay cancels it at its end
    assert [e for e in replay.orders if e.reason != "end_of_run"] == orders
    assert [(e.event, e.price) for e in replay.orders if e.reason == "end_of_run"] == [
        ("cancelled", 1.0995)
    ]
    assert replay.record["period"] == rig.runs.record(RUN_ID)["period"]
    assert replay.bars == rig.runs.last(RUN_ID).bars[M1]


def test_ac_13_a_resumed_run_s_replay_trades_in_the_steps_it_caught_up() -> None:
    missed = utc(2025, 1, 6, 9, 5)  # its step closes while the run is down
    script = {
        missed: [lambda c: c.buy()],
        utc(2025, 1, 6, 9, 8): [lambda c: c.close()],
        utc(2025, 1, 6, 9, 12): [lambda c: c.buy()],
        utc(2025, 1, 6, 9, 13): [lambda c: c.close()],
    }
    rig = Rig()
    rig.start(calls(script), crash_at=utc(2025, 1, 6, 9, 3, 30), mode="signal")
    rig.stop_at = utc(2025, 1, 6, 9, 16)
    rig.resume(calls(script), utc(2025, 1, 6, 9, 10, 30), mode="signal")
    untraded = [
        (datetime.fromisoformat(a), datetime.fromisoformat(b))
        for a, b in rig.runs.record(RUN_ID)["live"]["untraded"]
    ]
    assert any(a <= missed <= b for a, b in untraded)
    trades, _, replay = replay_of(rig, script)
    assert [t.entry_time for t in trades] == [utc(2025, 1, 6, 9, 12)]
    assert [(t.entry_time, t.exit_time) for t in replay.trades] == [
        (missed, utc(2025, 1, 6, 9, 8)),
        (utc(2025, 1, 6, 9, 12), utc(2025, 1, 6, 9, 13)),
    ]
    assert replay.trades[1] == trades[0]
    assert missed in {e.time for e in replay.orders if e.event == "placed"}
