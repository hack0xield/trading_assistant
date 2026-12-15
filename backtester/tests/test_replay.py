"""A replay of a live or signal run as a backtest (B3-drift-check AC-12, AC-13, AC-18, AC-21,
AC-22, D-1, D-7).

The terminal serves one M1 bar an hour, at minute 0, as in `test_run_backtest`; the H1 steps
close on the hour. The replayed run started at 09:30 on Monday 2025-01-06, warmed up from
2025-01-02, and had stored its bars up to 12:00 on 2025-01-08, the cut-off."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest
from test_live_resume import calls
from test_run_backtest import (
    LOGIN,
    NOW,
    PROFILES,
    SERIES,
    SERVER,
    Env,
    utc,
)

from backtester.app.backtest import Replay, RunRequest, RunResult, ShortHistory, run_backtest
from backtester.domain.market.broker import bars_sha256
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.origin import leaf_paths, replay_origin
from backtester.domain.runs.record import record_sha256
from backtester.domain.strategy import registry
from backtester.domain.strategy.config import parse_config
from strategies import TEST_TYPES

H1, M1 = Timeframe.H1, Timeframe.M1
RUN = "01JFZ0000000000000000000MV"  # the replayed run
REPLAY_ID = "01JFZ0000000000000000000RP"
START = utc(2025, 1, 6, 9, 30)
CUTOFF = utc(2025, 1, 8, 12)
WARMUP = date(2025, 1, 2)


def zone(ctx: object) -> None:
    ctx.signal("zone", 1.1, "entered")  # type: ignore[attr-defined]


def buy(ctx: object) -> None:
    ctx.buy()  # type: ignore[attr-defined]


def close(ctx: object) -> None:
    ctx.close()  # type: ignore[attr-defined]


SCRIPT = {
    utc(2025, 1, 3, 10): [zone, buy],  # warm-up: nothing kept
    utc(2025, 1, 6, 9): [zone, buy],  # the 08:00 bar's step, before the start: warm-up
    utc(2025, 1, 6, 11): [zone, buy],
    utc(2025, 1, 7, 5): [close],
    utc(2025, 1, 8, 10): [buy],  # open at the cut-off: closed at the end of the run
    utc(2025, 1, 8, 13): [close],  # after the cut-off: never reached
}


def request(
    script: dict | None = None,
    *,
    replay: Replay | None = None,
    from_day: date = WARMUP,
    to_day: date = date(2025, 1, 8),
) -> RunRequest:
    parsed = parse_config(
        {
            "type": "step_script",
            "instruments": ["EURUSD"],
            "timeframes": ["H1"],
            "costs": {"spread_points": 10},
            "params": {},
        },
        registry.STRATEGY_TYPES | TEST_TYPES,
    )
    return RunRequest(
        parsed.config,
        parsed.params,
        calls(SCRIPT if script is None else script),
        from_day,
        to_day,
        0,
        LOGIN,
        SERVER,
        name="eurusd_h1",
        replay=replay,
    )


def run(
    env: Env,
    req: RunRequest,
    *,
    now: datetime = NOW,
    run_id: str = REPLAY_ID,
) -> RunResult:
    result = run_backtest(
        req,
        profiles=PROFILES,
        catalog=env.catalog,
        cache=env.cache,
        terminal_for=env.terminal_for,
        runs=env.runs,
        now=now,
        run_id=run_id,
        make_rng=env.make_rng,
        app_version="1a2b3c4",
        progress=env.progress.append,
        definitions=env.definitions,
        datasets=env.datasets,
    )
    assert isinstance(result, RunResult)
    return result


@pytest.fixture
def env() -> Env:
    return Env()


REPLAY = Replay(RUN, START, CUTOFF)


def test_ac_12_the_replay_records_only_from_the_run_start_to_the_cut_off(env: Env) -> None:
    result = run(env, request(replay=REPLAY))
    stored = env.runs.runs[REPLAY_ID]
    assert [(t.entry_time, t.exit_time, t.exit_reason) for t in stored.trades] == [
        (utc(2025, 1, 6, 11), utc(2025, 1, 7, 5), "signal"),
        (utc(2025, 1, 8, 10), utc(2025, 1, 8, 11), "end_of_run"),
    ]
    assert all(START <= e.time <= CUTOFF for e in stored.orders)
    assert {e.time for e in stored.orders if e.event == "placed"} == {
        utc(2025, 1, 6, 11),
        utc(2025, 1, 7, 5),
        utc(2025, 1, 8, 10),
    }
    assert [s.time for s in stored.signals] == [utc(2025, 1, 6, 11)]
    # the bars of the steps from the start to the cut-off: the 09:00 bar closes at 10:00
    assert stored.bars[0].time_utc == utc(2025, 1, 6, 9)
    assert stored.bars[-1].time_utc == utc(2025, 1, 8, 11)
    assert stored.by_tf[H1] == [b for b in SERIES if START <= b.time_utc + H1.bar <= CUTOFF]
    record = stored.record
    assert record["period"] == {
        "from": "2025-01-06",
        "to": "2025-01-08",
        "start_utc": "2025-01-06T09:30:00Z",
        "end_utc": "2025-01-08T12:00:00Z",
    }
    assert record["bars"]["first_utc"] == "2025-01-06T09:00:00Z"
    assert record["bars"]["count"] == len(stored.bars)
    assert stored.quality["range"] == {
        "start_utc": "2025-01-06T09:30:00Z",
        "end_utc": "2025-01-08T12:00:00Z",
    }
    assert stored.equity[0].time_utc == START
    assert (result.start_utc, result.end_utc) == (START, CUTOFF)
    assert (result.from_day, result.to_day) == (date(2025, 1, 6), date(2025, 1, 8))


def test_ac_12_the_strategy_sees_every_step_from_the_warm_up_start(env: Env) -> None:
    strategy = calls(SCRIPT)
    run(env, replace(request(replay=REPLAY), strategy=strategy))
    seen = [t for t, _, _ in strategy.made[0].seen]
    hours = [b.time_utc + H1.bar for b in SERIES]
    assert seen == [t for t in hours if t > utc(2025, 1, 1, 22) and t <= CUTOFF]


def test_ac_12_the_replay_stops_at_the_cut_off_whatever_its_to_day(env: Env) -> None:
    run(env, request(replay=REPLAY, to_day=date(2025, 1, 10)))
    stored = env.runs.runs[REPLAY_ID]
    assert stored.bars[-1].time_utc == utc(2025, 1, 8, 11)
    assert stored.trades[-1].exit_reason == "end_of_run"


def test_ac_12_a_step_at_the_run_start_trades(env: Env) -> None:
    at_start = Replay(RUN, utc(2025, 1, 6, 10), CUTOFF)
    run(env, request({utc(2025, 1, 6, 10): [buy]}, replay=at_start))
    stored = env.runs.runs[REPLAY_ID]
    assert [e.time for e in stored.orders if e.event == "placed"] == [utc(2025, 1, 6, 10)]
    assert stored.bars[0].time_utc == utc(2025, 1, 6, 9)


def test_ac_13_the_replay_places_orders_at_every_step_from_the_start(env: Env) -> None:
    steps = [utc(2025, 1, 6, 10) + timedelta(hours=h) for h in range(0, 50, 2)]
    script = {t: [buy] for t in steps if t < CUTOFF} | {
        t + timedelta(hours=1): [close] for t in steps if t + timedelta(hours=1) < CUTOFF
    }
    run(env, request(script, replay=REPLAY))
    stored = env.runs.runs[REPLAY_ID]
    placed = sorted({e.time for e in stored.orders if e.event == "placed"})
    assert placed == sorted(script)


def test_ac_18_the_replay_is_a_backtest_naming_the_run_it_replays(env: Env) -> None:
    run(env, request(replay=REPLAY))
    record = env.runs.runs[REPLAY_ID].record
    assert "live" not in record and "mode" not in record and "status" not in record
    assert record["run_id"] == REPLAY_ID
    assert record["strategy"] == {"type": "step_script", "version": 1, "name": "eurusd_h1"}
    assert record["replay"] == {"run_id": RUN, "cutoff_utc": "2025-01-08T12:00:00Z"}
    assert record["record_sha256"] == record_sha256(record)


def test_ac_21_the_record_sha256_covers_the_replay(env: Env) -> None:
    run(env, request(replay=REPLAY))
    earlier = Replay(RUN, START, utc(2025, 1, 8, 11))
    run(env, request(replay=earlier), run_id="01JFZ00000000000000000000C")
    other = "01JFZ0000000000000000000NV"
    run(env, request(replay=Replay(other, START, CUTOFF)), run_id="01JFZ00000000000000000000D")
    shas = {r.record["record_sha256"] for r in env.runs.runs.values()}
    assert len(shas) == 3


def test_d_1_a_replay_accepts_a_warm_up_before_the_history(env: Env) -> None:
    early = date(2021, 12, 1)  # the calendar's history starts 2022-01-01
    with pytest.raises(ShortHistory):
        run(env, request(from_day=early), run_id="01JFZ00000000000000000000E")
    run(env, request(replay=REPLAY, from_day=early))
    stored = env.runs.runs[REPLAY_ID]
    assert stored.record["period"]["start_utc"] == "2025-01-06T09:30:00Z"
    assert [t.entry_time for t in stored.trades] == [utc(2025, 1, 6, 11), utc(2025, 1, 8, 10)]


def test_d_7_the_running_month_s_entry_covers_the_bars_up_to_the_cut_off(env: Env) -> None:
    shas = []
    for now, run_id in [
        (utc(2025, 1, 8, 13, 30), REPLAY_ID),
        (utc(2025, 1, 11, 5), "01JFZ00000000000000000000F"),
    ]:
        env.terminal.series[("EURUSD", M1)] = [b for b in SERIES if b.time_utc + M1.bar <= now]
        run(env, request(replay=REPLAY), now=now, run_id=run_id)
        record = env.runs.runs[run_id].record
        january = record["data_snapshot"]["months"][-1]
        assert january["month"] == "2025-01" and not january["stored"]
        inside = [b for b in SERIES if utc(2025, 1, 1) <= b.time_utc < CUTOFF]
        assert january["sha256"] == bars_sha256(inside)
        shas.append(record["record_sha256"])
    assert shas[0] == shas[1]


def test_d_7_a_month_after_the_cut_off_is_not_read(env: Env) -> None:
    env.terminal.series[("EURUSD", M1)] = [b for b in SERIES if b.time_utc < utc(2025, 1, 2)]
    end_of_year = Replay(RUN, utc(2024, 12, 31, 9, 30), utc(2024, 12, 31, 12))
    run(
        env,
        request({}, replay=end_of_year, from_day=date(2024, 12, 30), to_day=date(2025, 1, 1)),
        now=utc(2025, 1, 1, 12),
    )
    months = [m["month"] for m in env.runs.runs[REPLAY_ID].record["data_snapshot"]["months"]]
    assert months == ["2024-12"]


def test_ac_22_a_replay_s_origin_is_the_replayed_run_s_config() -> None:
    config = {
        "type": "step_script",
        "costs": {"spread_points": "bar", "commission_per_lot": 0.0},
        "params": {},
        "period": None,
    }
    origin = replay_origin(RUN, config)
    assert origin == {
        "kind": "replay",
        "name": RUN,
        "found": True,
        "config": config,
        "set": leaf_paths(config),
        "period": None,
    }
    assert origin["config"] is not config
    dated = replay_origin(RUN, config | {"period": {"from": "2025-01-01", "to": "2025-01-31"}})
    assert dated["period"] == {"from": "2025-01-01", "to": "2025-01-31"}
