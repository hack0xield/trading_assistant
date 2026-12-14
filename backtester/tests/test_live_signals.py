"""A run's trade signal, strategy signal and problem events (B3-live-events AC-16–AC-23, AC-25,
AC-26, AC-28; D-1, D-2, D-6, spec 6.3, 6.11, 6.12).

Runs as in `test_live_run` and `test_live_resume`: the run starts at 09:00:30 on a Monday, the
09:00 step is the last warm-up step and the first step that trades is 09:01."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_live_resume import Rig, calls
from test_live_run import RUN_ID, scripted, utc

from backtester.adapters.mt5.client import Mt5Unavailable
from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.live_runs import SqliteLiveRuns
from backtester.adapters.storage.run_files import LiveRunFiles, RunReader
from backtester.adapters.storage.run_index import ReadOnlyRunIndex, SqliteRunIndex
from backtester.adapters.storage.run_rename import rename_run
from backtester.app.live import EVENT_TYPE, Standing, fail_stored
from backtester.domain.runs.live_events import (
    PROBLEM,
    SIGNAL_TYPES,
    STRATEGY_SIGNAL,
    TRADE_SIGNAL,
    order_data,
    signal_data,
)
from backtester.domain.runs.log import order_row

BUY, CLOSE = utc(2025, 1, 6, 9, 2), utc(2025, 1, 6, 9, 4)
STOP = utc(2025, 1, 6, 9, 6)
TEN_S = timedelta(seconds=10)
LINK = f"https://bt.example/runs/{RUN_ID}"
BACKTEST = Standing("rare", "01JFZ0000000000000000000BT", "https://bt.example/runs/BT")


@pytest.fixture
def rig() -> Rig:
    r = Rig(stop_at=STOP)
    r.strategies.by_name[("step_script", "eurusd_m1")] = BACKTEST
    return r


def of(rig: Rig, type_: str) -> list[dict]:
    return [e for e in rig.events.stored if e["type"] == type_]


def stored_at(event: dict) -> datetime:
    return datetime.fromisoformat(event["time_utc"])


def unix(t: datetime) -> int:
    return int(t.timestamp())


def zone(ctx: object) -> None:
    ctx.signal("zone", 1.1, "entered")  # type: ignore[attr-defined]


def buy_and_zone() -> type:
    return calls({BUY: [zone, lambda c: c.buy()], CLOSE: [lambda c: c.close()]})


# AC-16: the record holds whether the run sends signals, and a resume keeps it


@pytest.mark.parametrize(
    ("mode", "signals", "sends"),
    [("live", False, False), ("live", True, True), ("signal", False, True), ("signal", True, True)],
)
def test_events_ac_16_the_record_holds_whether_the_run_sends_signals(
    rig: Rig, mode: str, signals: bool, sends: bool
) -> None:
    rig.signals = signals
    rig.go(scripted({BUY: ["buy"]}), mode)
    assert rig.runs.created[RUN_ID]["live"]["signals"] is sends
    assert rig.runs.sealed[RUN_ID]["live"]["signals"] is sends
    assert bool(of(rig, TRADE_SIGNAL)) is sends


def test_events_ac_16_a_resumed_run_keeps_sending_signals(rig: Rig) -> None:
    rig.signals = True
    strategy = scripted({BUY: ["buy"], utc(2025, 1, 6, 9, 8): ["close"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    rig.signals = False  # a request that no longer says so: the record does
    rig.stop_at = utc(2025, 1, 6, 9, 10)
    rig.resume(strategy, utc(2025, 1, 6, 9, 6, 30))
    assert rig.runs.sealed[RUN_ID]["live"]["signals"] is True
    closes = [e for e in of(rig, TRADE_SIGNAL) if e["data"]["order"]["type"] == "close"]
    assert closes and all(stored_at(e) > utc(2025, 1, 6, 9, 6, 30) for e in closes)


# AC-17: a trade signal per order event


@pytest.mark.parametrize(("mode", "signals"), [("signal", False), ("live", True)])
def test_events_ac_17_each_order_event_is_a_trade_signal_as_the_orders_table_holds_it(
    tmp_path: Path, mode: str, signals: bool
) -> None:
    rig = Rig(stop_at=STOP, runs=LiveRunFiles(tmp_path))  # type: ignore[arg-type]
    rig.signals = signals
    rig.go(buy_and_zone(), mode)
    served = json.loads(RunReader(tmp_path).orders_json(RUN_ID))["orders"]
    rows = [dict(zip(served, values, strict=True)) for values in zip(*served.values(), strict=True)]
    events = of(rig, TRADE_SIGNAL)
    assert [e["data"]["order"] for e in events] == rows
    assert [r["event"] for r in rows] == ["placed", "filled", "placed", "filled"]
    for e in events:
        assert set(e) == {"type", "time_utc", "job_id", "run_id", "requester", "data"}
        assert (e["job_id"], e["run_id"], e["requester"]) == (None, RUN_ID, "admin")


def test_events_ac_17_a_live_run_without_signals_sends_none(rig: Rig) -> None:
    rig.go(buy_and_zone())
    assert [e["type"] for e in rig.events.stored] == [EVENT_TYPE, EVENT_TYPE]
    assert rig.strategies.asked == []


def test_events_ac_17_a_simulated_stop_loss_is_a_filled_position_trade_signal(rig: Rig) -> None:
    """6.12: as the orders table holds the exit."""
    rig.go(calls({BUY: [lambda c: c.buy(sl=1.1004)]}), "signal")
    final = rig.runs.last(RUN_ID)
    (exit_,) = [e for e in final.orders if e.type == "position"]
    assert (exit_.event, exit_.reason) == ("filled", "stop_loss")
    orders = [e["data"]["order"] for e in of(rig, TRADE_SIGNAL)]
    assert orders == [order_data(e) for e in final.orders]
    assert orders[-1]["fill_price"] == exit_.fill_price


# AC-18: a strategy signal per signal


def test_events_ac_18_each_signal_is_a_strategy_signal_as_the_signals_api_answers(
    tmp_path: Path,
) -> None:
    rig = Rig(stop_at=STOP, runs=LiveRunFiles(tmp_path))  # type: ignore[arg-type]
    late = utc(2025, 1, 6, 9, 5)
    rig.go(calls({BUY: [zone], late: [lambda c: c.signal("exit", None, None), zone]}), "signal")
    served = json.loads(RunReader(tmp_path).signals_json(RUN_ID, 0, 100))["signals"]
    events = of(rig, STRATEGY_SIGNAL)
    assert [e["data"]["signal"] for e in events] == served
    assert [s["number"] for s in served] == [1, 2, 3]
    assert all((e["job_id"], e["run_id"]) == (None, RUN_ID) for e in events)


# AC-19: the common fields


def test_events_ac_19_every_signal_event_holds_the_common_fields(rig: Rig) -> None:
    rig.config = {"timeframes": ["M5", "M1"]}
    rig.go(calls({utc(2025, 1, 6, 9, 5): [zone, lambda c: c.buy()]}), "signal")
    events = of(rig, TRADE_SIGNAL) + of(rig, STRATEGY_SIGNAL)
    assert {e["type"] for e in events} == set(SIGNAL_TYPES)
    for e in events:
        data = {k: v for k, v in e["data"].items() if k not in ("order", "signal")}
        assert data == {
            "mode": "signal",
            "strategy": {"type": "step_script", "name": "eurusd_m1", "version": 1},
            "instrument": "EURUSD",
            "timeframes": ["M5", "M1"],
            "link": LINK,
            "tier": "rare",
            "backtest": {"run_id": BACKTEST.backtest_run_id, "link": BACKTEST.backtest_link},
        }


def test_events_ac_19_no_stored_backtest_gives_null_and_one_query_per_poll(rig: Rig) -> None:
    """6.7; plan 1.5: the index is read once per poll that has events."""
    rig.strategies.by_name.clear()
    rig.go(buy_and_zone(), "signal")
    events = of(rig, TRADE_SIGNAL) + of(rig, STRATEGY_SIGNAL)
    assert events and all(e["data"]["backtest"] is None for e in events)
    assert all(e["data"]["tier"] == "untested" for e in events)
    polls = {e["time_utc"] for e in events}
    assert rig.strategies.asked == [("step_script", "eurusd_m1")] * len(polls)


# AC-20: within 10 s of the bar or the deal


def test_events_ac_20_a_live_runs_signal_events_are_stored_in_the_poll_that_recorded_them(
    rig: Rig,
) -> None:
    rig.signals = True
    rig.go(buy_and_zone())
    trade_signals, strategy_signals = of(rig, TRADE_SIGNAL), of(rig, STRATEGY_SIGNAL)
    assert len(trade_signals) == 4 and len(strategy_signals) == 1
    for e in trade_signals:
        recorded = datetime.fromtimestamp(e["data"]["order"]["time"], UTC)
        assert recorded <= stored_at(e) <= recorded + TEN_S
    assert BUY <= stored_at(strategy_signals[0]) <= BUY + TEN_S


def test_events_ac_20_a_signal_runs_fill_is_sent_once_its_bar_is_shown(rig: Rig) -> None:
    rig.go(buy_and_zone(), "signal")
    (placed, filled) = of(rig, TRADE_SIGNAL)[:2]
    assert BUY <= stored_at(placed) <= BUY + TEN_S
    bar = datetime.fromtimestamp(filled["data"]["order"]["time"], UTC)  # the fill bar's open
    shown = bar + timedelta(minutes=1)  # the bar is final once the next one opens
    assert shown <= stored_at(filled) <= shown + TEN_S
    assert BUY <= stored_at(of(rig, STRATEGY_SIGNAL)[0]) <= BUY + TEN_S


# AC-21: no strategy signal at a warm-up or a catch-up step


def test_events_ac_21_no_strategy_signal_at_a_warm_up_step(rig: Rig) -> None:
    rig.go(calls({utc(2025, 1, 6, 9): [zone], BUY: [zone]}), "signal")
    assert [e["data"]["signal"]["time"] for e in of(rig, STRATEGY_SIGNAL)] == [
        "2025-01-06T09:02:00Z"
    ]


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_events_ac_21_no_strategy_signal_at_a_catch_up_step_nor_twice_after_a_resume(
    rig: Rig, mode: str
) -> None:
    rig.signals = True
    missed, after = utc(2025, 1, 6, 9, 6), utc(2025, 1, 6, 9, 9)
    strategy = calls({BUY: [zone], missed: [zone], after: [zone]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30), mode=mode)
    rig.stop_at = utc(2025, 1, 6, 9, 10)
    rig.resume(strategy, utc(2025, 1, 6, 9, 7, 30), mode=mode)
    signals = [e["data"]["signal"] for e in of(rig, STRATEGY_SIGNAL)]
    assert [(s["number"], s["time"]) for s in signals] == [
        (1, "2025-01-06T09:02:00Z"),
        (2, "2025-01-06T09:09:00Z"),
    ]
    final = rig.runs.last(RUN_ID)
    assert signals == [signal_data(n, s) for n, s in enumerate(final.signals, 1)]


# AC-22: what a resumed run records of the time it was down


def test_events_ac_22_a_resumed_signal_run_sends_the_fills_made_while_down(rig: Rig) -> None:
    script = {BUY: [lambda c: c.buy(sl=1.0999), lambda c: c.buy_limit(1.0995)]}
    strategy = calls(script)
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 3, 30), mode="signal")
    before = len(of(rig, TRADE_SIGNAL))
    stored = len(rig.runs.last(RUN_ID).orders)
    assert before == stored  # each order event the folder holds was sent once
    rig.stop_at = utc(2025, 1, 6, 9, 14)
    back = utc(2025, 1, 6, 9, 12, 30)
    rig.resume(strategy, back, mode="signal")
    final = rig.runs.last(RUN_ID)
    late = of(rig, TRADE_SIGNAL)[before:]
    assert [e["data"]["order"] for e in late] == [order_data(e) for e in final.orders[stored:]]
    down = [e for e in late if e["data"]["order"]["time"] < unix(back)]
    assert any(e["data"]["order"]["event"] == "filled" for e in down)
    assert all(stored_at(e) >= back for e in down)  # 6.10: late, with the time it happened


def test_events_ac_22_a_resumed_live_run_sends_what_mt5_did_while_down(rig: Rig) -> None:
    rig.signals = True
    strategy = scripted({BUY: ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    before = len(of(rig, TRADE_SIGNAL))
    (position,) = rig.orders.open_positions
    rig.orders.time = utc(2025, 1, 6, 9, 6)
    position["sl"] = 1.095
    rig.orders.hit(position["ticket"], "sl")
    rig.stop_at = utc(2025, 1, 6, 9, 10)
    rig.resume(strategy, utc(2025, 1, 6, 9, 8, 30))
    late = [e["data"]["order"] for e in of(rig, TRADE_SIGNAL)[before:]]
    assert [(o["event"], o["type"], o["time"]) for o in late] == [
        ("filled", "position", unix(utc(2025, 1, 6, 9, 6)))
    ]


# AC-23: a stop's cancels and closes


def test_events_ac_23_a_stop_sends_each_cancel_and_close(rig: Rig) -> None:
    rig.signals = True
    rig.go(calls({BUY: [lambda c: c.buy(), lambda c: c.buy_limit(1.09)]}))
    final = rig.runs.last(RUN_ID)
    ended = [e for e in final.orders if e.reason == "end_of_run"]
    assert sorted((e.event, e.type) for e in ended) == [
        ("cancelled", "limit"), ("filled", "position"),
    ]  # fmt: skip
    sent = [e["data"]["order"] for e in of(rig, TRADE_SIGNAL)]
    assert [o for o in sent if o["reason"] == "end_of_run"] == [order_data(e) for e in ended]


# AC-25: MT5's refusals of a live run's orders are problems


def test_events_ac_25_an_mt5_refusal_is_a_problem(rig: Rig) -> None:
    rig.orders.refuse["open"] = (10019, "No money")
    rig.go(scripted({BUY: ["buy"]}))
    (problem,) = of(rig, PROBLEM)
    assert (problem["job_id"], problem["run_id"], problem["requester"]) == (None, RUN_ID, "admin")
    assert problem["data"] == {
        "problem": "order_rejected",
        "mode": "live",
        "strategy": {"type": "step_script", "name": "eurusd_m1"},
        "link": LINK,
        "order_id": 1,
        "message": "MT5 10019: No money",
    }
    assert BUY <= stored_at(problem) <= BUY + TEN_S
    assert of(rig, TRADE_SIGNAL) == []  # a live run without signals sends only the problem


def test_events_ac_25_requotes_on_every_try_are_one_problem(rig: Rig) -> None:
    rig.orders.refuse_all["open"] = (10004, "Requote")
    rig.go(scripted({BUY: ["buy"]}))
    (problem,) = of(rig, PROBLEM)
    assert problem["data"]["message"] == "MT5 10004: Requote"


def test_events_ac_25_a_refused_close_of_a_position_has_no_order_id(rig: Rig) -> None:
    rig.at_time.append((CLOSE, lambda: rig.orders.refuse.update(close=(10006, "Rejected"))))
    rig.go(scripted({BUY: ["buy"], CLOSE: ["close"]}))
    problems = [e["data"] for e in of(rig, PROBLEM)]
    assert [(p["problem"], p["message"]) for p in problems] == [
        ("order_rejected", "MT5 10006: Rejected")
    ]


def test_events_ac_25_own_checks_and_unanswered_orders_are_not_problems(rig: Rig) -> None:
    """6.3, 6.11: a trade signal with event `rejected` each, and no problem."""
    rig.signals = True
    unsent = utc(2025, 1, 6, 9, 3)
    rig.at_time.append(
        (unsent, lambda: rig.orders.fail.update(open=Mt5Unavailable("the bridge did not answer")))
    )
    rig.go(calls({BUY: [lambda c: c.buy(sl=1.2)], unsent: [lambda c: c.buy()]}))
    rejected = [e["data"]["order"] for e in of(rig, TRADE_SIGNAL)]
    rejected = [o for o in rejected if o["event"] == "rejected"]
    assert [o["reason"] for o in rejected] == [
        "invalid_stops", "not sent: the bridge did not answer",
    ]  # fmt: skip
    assert of(rig, PROBLEM) == []


def test_events_ac_25_a_signal_run_has_no_order_problems(rig: Rig) -> None:
    rig.go(calls({BUY: [lambda c: c.buy(sl=1.2)]}), "signal")
    assert [e["data"]["order"]["event"] for e in of(rig, TRADE_SIGNAL)] == ["placed", "rejected"]
    assert of(rig, PROBLEM) == []


# AC-26: outages of 60 s or more are problems, sent as their rows are made


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_events_ac_26_an_outage_is_a_lost_and_a_back_problem_sent_at_once(
    rig: Rig, mode: str
) -> None:
    start, back = utc(2025, 1, 6, 9, 2, 10), utc(2025, 1, 6, 9, 4, 30)
    rig.down(start, back)
    rig.go(scripted({}), mode)  # no step writes the folder meanwhile
    lost, again = of(rig, PROBLEM)
    common = {"mode": mode, "strategy": {"type": "step_script", "name": "eurusd_m1"}}
    assert lost["data"] == common | {
        "problem": "terminal_lost",
        "link": LINK,
        "order_id": None,
        "message": "MT5 has not answered for 60 s or more: the bridge did not answer",
    }
    assert again["data"] == common | {
        "problem": "terminal_back",
        "link": LINK,
        "order_id": None,
        "message": "MT5 answers again after 2 m.",
    }
    minute = timedelta(seconds=60)
    assert start + minute <= stored_at(lost) <= start + minute + timedelta(seconds=4)
    assert back <= stored_at(again) <= back + timedelta(seconds=4)
    stored = [x for x in rig.log if x["event"] == "live_event_stored"]  # 7.3
    assert [x["problem"] for x in stored] == ["terminal_lost", "terminal_back"]


def test_events_ac_26_an_outage_under_60_s_is_no_problem(rig: Rig) -> None:
    rig.down(utc(2025, 1, 6, 9, 2, 10), utc(2025, 1, 6, 9, 3))
    rig.go(scripted({}))
    assert of(rig, PROBLEM) == []


# AC-28: the run folder keeps what the feed lost


def test_events_ac_28_deleted_signal_events_stay_in_the_run_folder(tmp_path: Path) -> None:
    db = tmp_path / "db.sqlite3"
    sink, feed = SqliteLiveRuns(db), SqliteJobs(db)
    try:
        rig = Rig(stop_at=STOP, events=sink)  # type: ignore[arg-type]
        rig.go(buy_and_zone(), "signal")
        sent = feed.events(0, SIGNAL_TYPES, 100)
        assert feed.delete_events_before(STOP + timedelta(days=2), SIGNAL_TYPES) == len(sent)
        assert feed.events(0, SIGNAL_TYPES, 100) == []
        assert [e["type"] for e in feed.events(0, (), 100)] == [EVENT_TYPE, EVENT_TYPE]
    finally:
        feed.close()
        sink.close()
    final = rig.runs.last(RUN_ID)
    orders = [e["data"]["order"] for e in sent if e["type"] == TRADE_SIGNAL]
    signals = [e["data"]["signal"] for e in sent if e["type"] == STRATEGY_SIGNAL]
    assert len(orders) == 4 and len(signals) == 1
    assert orders == [order_data(e) for e in final.orders]
    assert signals == [signal_data(n, s) for n, s in enumerate(final.signals, 1)]
    rows = set(final.log)
    assert all(order_row(e) in rows for e in final.orders)


# AC-19, spec 6.8: a run renamed while it runs keeps the new name


def locked(db: Path) -> bool:
    """Whether another connection is refused the index's write lock now."""
    con = sqlite3.connect(db, timeout=0.0, isolation_level=None)
    try:
        con.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        return True
    finally:
        con.close()
    return False


def renamed_rig(tmp_path: Path, runs: LiveRunFiles | None = None) -> tuple[Rig, SqliteRunIndex]:
    index = SqliteRunIndex(tmp_path / "db.sqlite3")
    rig = Rig(stop_at=STOP, runs=runs or LiveRunFiles(tmp_path / "runs"), index=index)  # type: ignore[arg-type]
    rig.strategies.by_name[("step_script", "eurusd_m1")] = BACKTEST
    return rig, index


def test_events_ac_19_a_run_renamed_while_it_runs_keeps_the_name_and_sends_it(
    tmp_path: Path,
) -> None:
    rig, index = renamed_rig(tmp_path)
    new = Standing("popular", "01JFZ0000000000000000000NB", "https://bt.example/runs/NB")
    rig.strategies.by_name[("step_script", "eurusd_new")] = new
    db, renamed = tmp_path / "db.sqlite3", utc(2025, 1, 6, 9, 3, 30)
    rig.at_time.append((renamed, lambda: rename_run(tmp_path / "runs", db, RUN_ID, "eurusd_new")))
    try:
        rig.go(calls({BUY: [zone], utc(2025, 1, 6, 9, 5): [zone]}), "signal")
    finally:
        index.close()
    record = json.loads((tmp_path / "runs" / RUN_ID / "record.json").read_text())
    assert record["status"] == "stopped" and record["strategy"]["name"] == "eurusd_new"
    assert record["config"]["period"] is not None  # what the rename set stays
    reader = ReadOnlyRunIndex(db)
    try:
        assert reader.run_ids("step_script", "eurusd_new") == [RUN_ID]
        assert reader.run_ids("step_script", "eurusd_m1") == []
    finally:
        reader.close()
    before, after = of(rig, STRATEGY_SIGNAL)
    assert stored_at(before) < renamed < stored_at(after)
    assert before["data"]["strategy"]["name"] == "eurusd_m1"
    assert before["data"]["backtest"]["run_id"] == BACKTEST.backtest_run_id
    assert after["data"]["strategy"]["name"] == "eurusd_new"
    assert (after["data"]["tier"], after["data"]["backtest"]) == (
        "popular", {"run_id": new.backtest_run_id, "link": new.backtest_link},
    )  # fmt: skip
    stopped = of(rig, EVENT_TYPE)[-1]
    assert stopped["data"]["strategy"]["name"] == "eurusd_new"


def test_events_ac_19_a_rename_during_an_outage_holds_for_the_problems_sent_before_a_write(
    tmp_path: Path,
) -> None:
    rig, index = renamed_rig(tmp_path)
    db, renamed = tmp_path / "db.sqlite3", utc(2025, 1, 6, 9, 3, 30)
    rig.down(utc(2025, 1, 6, 9, 2, 10), utc(2025, 1, 6, 9, 4, 30))
    rig.at_time.append((renamed, lambda: rename_run(tmp_path / "runs", db, RUN_ID, "eurusd_new")))
    try:
        rig.go(scripted({}), "live")  # no step writes the folder during the outage
        assert not locked(db)
    finally:
        index.close()
    lost, back = of(rig, PROBLEM)
    assert stored_at(lost) < renamed < stored_at(back)
    assert lost["data"]["strategy"]["name"] == "eurusd_m1"
    assert back["data"]["strategy"]["name"] == "eurusd_new"


def test_events_ac_19_a_rename_in_an_outages_first_60_s_holds_for_its_lost_problem(
    tmp_path: Path,
) -> None:
    rig, index = renamed_rig(tmp_path)
    db, start = tmp_path / "db.sqlite3", utc(2025, 1, 6, 9, 2, 10)
    renamed = start + timedelta(seconds=30)  # 30 s from each side of the polls that matter
    rig.down(start, utc(2025, 1, 6, 9, 4, 30))
    rig.at_time.append((renamed, lambda: rename_run(tmp_path / "runs", db, RUN_ID, "eurusd_new")))
    try:
        rig.go(scripted({}), "live")  # no step writes the folder during the outage
    finally:
        index.close()
    lost, _ = of(rig, PROBLEM)
    assert lost["data"]["problem"] == "terminal_lost"
    assert renamed < stored_at(lost) and lost["data"]["strategy"]["name"] == "eurusd_new"


def test_events_ac_19_a_rename_before_a_poll_whose_read_fails_holds_for_the_events_it_sends(
    tmp_path: Path,
) -> None:
    """The poll's step trades, then its read of MT5 fails: the poll sends its events before any
    write of the folder (AC-20), under the new name."""
    rig, index = renamed_rig(tmp_path)
    new = Standing("popular", "01JFZ0000000000000000000NB", "https://bt.example/runs/NB")
    rig.strategies.by_name[("step_script", "eurusd_new")] = new
    rig.signals = True
    db, renamed, back = tmp_path / "db.sqlite3", BUY - timedelta(seconds=1), BUY + TEN_S
    rig.at_time.append((renamed, lambda: rename_run(tmp_path / "runs", db, RUN_ID, "eurusd_new")))
    rig.at_time.append((back, lambda: setattr(rig.order_side, "error", None)))
    rig.orders.refuse["open"] = (10019, "No money")
    sent = rig.orders.open

    def open_then_lose(*args: object, **kw: object) -> dict:  # MT5 stops answering after it
        answer = sent(*args, **kw)
        rig.order_side.error = Mt5Unavailable("the bridge did not answer")
        return answer

    rig.orders.open = open_then_lose  # type: ignore[method-assign]
    try:
        rig.go(calls({BUY: [zone, lambda c: c.buy()]}), "live")
    finally:
        index.close()
    assert [x["event"] for x in rig.log].count("live_run_unavailable") == 1
    sent_events = of(rig, STRATEGY_SIGNAL) + of(rig, TRADE_SIGNAL) + of(rig, PROBLEM)
    kinds = sorted(e["data"].get("problem") or e["type"] for e in sent_events)
    assert kinds == ["order_rejected", STRATEGY_SIGNAL, TRADE_SIGNAL, TRADE_SIGNAL]
    for e in sent_events:
        assert BUY <= stored_at(e) < back  # while MT5 did not answer: before any write
        assert e["data"]["strategy"]["name"] == "eurusd_new"
    (signal,) = of(rig, STRATEGY_SIGNAL)
    assert (signal["data"]["tier"], signal["data"]["backtest"]["run_id"]) == (
        "popular", new.backtest_run_id,
    )  # fmt: skip


def test_events_ac_19_a_run_renamed_after_its_folder_was_read_is_failed_under_the_new_name(
    tmp_path: Path,
) -> None:
    rig, index = renamed_rig(tmp_path)
    db = tmp_path / "db.sqlite3"
    try:
        rig.start(scripted({BUY: ["buy"]}), crash_at=utc(2025, 1, 6, 9, 4, 30), mode="signal")
        stored = rig.runs.load(RUN_ID)  # type: ignore[attr-defined]
        assert rename_run(tmp_path / "runs", db, RUN_ID, "eurusd_new")
        error, t = "the run's config is not valid: boom", utc(2025, 1, 6, 9, 10)
        fail_stored(stored, RUN_ID, error, runs=rig.runs, index=index, now=t)
    finally:
        index.close()
    record = json.loads((tmp_path / "runs" / RUN_ID / "record.json").read_text())
    assert (record["status"], record["strategy"]["name"]) == ("failed", "eurusd_new")
    assert record["config"]["period"] is not None  # what the rename set stays
    con = sqlite3.connect(db)
    try:
        row = con.execute("SELECT name, run_status FROM runs WHERE run_id = ?", (RUN_ID,))
        assert row.fetchall() == [("eurusd_new", "failed")]
    finally:
        con.close()


class Probed(LiveRunFiles):
    """`LiveRunFiles` that notes, at each read of the record and each write, whether the index's
    write lock is held."""

    def __init__(self, root: Path, db: Path) -> None:
        super().__init__(root)
        self.db = db
        self.seen: list[tuple[str, bool]] = []

    def record(self, run_id: str) -> dict:
        self.seen.append(("record", locked(self.db)))
        return super().record(run_id)

    def update(self, run_id: str, **kw: object) -> None:
        self.seen.append(("update", locked(self.db)))
        super().update(run_id, **kw)  # type: ignore[arg-type]

    def seal(self, run_id: str, record: dict, log: object = None) -> None:
        self.seen.append(("seal", locked(self.db)))
        super().seal(run_id, record, log)  # type: ignore[arg-type]


def test_events_ac_19_the_name_is_read_and_written_under_the_index_lock(tmp_path: Path) -> None:
    db = tmp_path / "db.sqlite3"
    files = Probed(tmp_path / "runs", db)
    rig, index = renamed_rig(tmp_path, files)
    try:
        rig.go(calls({BUY: [zone]}), "signal")
        assert not locked(db)  # released after each write
    finally:
        index.close()
    kinds = [k for k, _ in files.seen]
    assert kinds.count("record") == kinds.count("update") > 1 and kinds[-1] == "seal"
    assert all(held for _, held in files.seen)
