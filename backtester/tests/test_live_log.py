"""The log of a live or signal run: order events, trades, requotes, starts and ends, outages
(B3-live-events AC-5–AC-13, D-5, spec 6.3, 6.13).

Runs as in `test_live_run` and `test_live_resume`: the run starts at 09:00:30 on a Monday and the
first step that trades is 09:01."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest
from test_live_resume import Rig, calls
from test_live_run import RUN_ID, START, scripted, utc

from backtester.adapters.storage.run_files import LiveRunFiles, RunReader
from backtester.app.live import fail_stored
from backtester.domain.runs.log import LogRow, order_row, trade_row

BUY, CLOSE = utc(2025, 1, 6, 9, 2), utc(2025, 1, 6, 9, 4)
TWO_S = timedelta(seconds=2)


@pytest.fixture
def rig() -> Rig:
    return Rig(stop_at=utc(2025, 1, 6, 9, 6))


def log(rig: Rig) -> list[LogRow]:
    return rig.runs.last(RUN_ID).log


def order_rows(rows: list[LogRow]) -> list[LogRow]:
    return [r for r in rows if r.message.startswith(("Order ", "Position "))]


def run_rows(rows: list[LogRow]) -> list[LogRow]:
    return [r for r in rows if r.source == "run"]


# AC-5: one row per order event


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_events_ac_5_each_order_event_gets_one_row(rig: Rig, mode: str) -> None:
    rig.go(scripted({BUY: ["buy"], CLOSE: ["close"]}), mode)
    final = rig.runs.last(RUN_ID)
    assert [e.event for e in final.orders] == ["placed", "filled", "placed", "filled"]
    assert order_rows(final.log) == [order_row(e) for e in final.orders]
    filled = next(r for r in final.log if r.order_id == 1 and "filled" in r.message)
    fill = final.orders[1].fill_price
    assert filled.level == "info"
    assert filled.message == f"Order filled: market buy 1.0 lots at {fill}."


def test_events_ac_5_a_rejected_order_is_a_warning_with_its_reason(rig: Rig) -> None:
    rig.orders.refuse["open"] = (10019, "No money")
    rig.go(scripted({BUY: ["buy"]}))
    [row] = [r for r in log(rig) if r.level == "warning"]
    assert (row.time_utc, row.source, row.order_id) == (BUY, "execution", 1)
    assert row.message == "Order rejected: market buy 1.0 lots; reason: MT5 10019: No money."


def test_events_ac_5_a_position_event_row_has_no_order_id(rig: Rig) -> None:
    def by_hand() -> None:
        rig.orders.close_by_hand(rig.orders.open_positions[0]["ticket"], 1.1009)

    rig.at_time.append((utc(2025, 1, 6, 9, 3, 1), by_hand))
    rig.go(scripted({BUY: ["buy"]}))
    final = rig.runs.last(RUN_ID)
    [exit_] = [e for e in final.orders if e.type == "position"]
    [row] = [r for r in final.log if r.message.startswith("Position ")]
    assert row == order_row(exit_) and row.order_id is None
    assert row.message == "Position filled: sell 1.0 lots at 1.1009; reason: external."


# AC-6: one row per trade


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_events_ac_6_each_trade_gets_one_row_with_its_net_pnl(rig: Rig, mode: str) -> None:
    script = {utc(2025, 1, 6, 9, 1): ["buy"], BUY: ["close"], utc(2025, 1, 6, 9, 3): ["sell"],
              CLOSE: ["close"]}  # fmt: skip
    rig.go(scripted(script), mode)
    final = rig.runs.last(RUN_ID)
    rows = [r for r in final.log if r.trade is not None]
    assert len(final.trades) == 2
    assert rows == [trade_row(n, t) for n, t in enumerate(final.trades, 1)]
    for n, (row, t) in enumerate(zip(rows, final.trades, strict=True), 1):
        assert (row.time_utc, row.level, row.source) == (t.exit_time, "info", "execution")
        assert row.message == f"Trade {n} closed by signal: net P&L {t.usd:.2f} USD."
    if mode == "live":  # net of MT5's commission
        assert final.trades[0].commission < 0 and rows[0].message.endswith("-26.00 USD.")


# AC-7: one row per requote


def test_events_ac_7_each_requote_gets_a_warning_row(rig: Rig) -> None:
    rig.orders.refuse_seq["open"] = [(10004, "Requote"), (10021, "Off quotes")]
    rig.go(scripted({BUY: ["buy"]}))
    final = rig.runs.last(RUN_ID)
    requotes = [r for r in final.log if r.message.startswith("MT5 requoted")]
    assert [(r.level, r.source, r.order_id, r.message) for r in requotes] == [
        ("warning", "execution", 1, "MT5 requoted try 1: 10004 Requote."),
        ("warning", "execution", 1, "MT5 requoted try 2: 10021 Off quotes."),
    ]
    assert requotes[1].time_utc - requotes[0].time_utc == timedelta(seconds=1)
    assert BUY <= requotes[0].time_utc <= BUY + TWO_S
    # AC-2: filled once, with no rejected row for the tries before
    assert [e.event for e in final.orders if e.order_id == 1] == ["placed", "filled"]
    assert not any(r.message.startswith("Order rejected") for r in final.log)
    lines = [x for x in rig.log if x["event"] == "live_order_requoted"]  # 7.3
    assert [(x["run_id"], x["retcode"], x["attempt"]) for x in lines] == [
        (RUN_ID, 10004, 1),
        (RUN_ID, 10021, 2),
    ]


# AC-8, AC-9: starts, resumes and ends


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_events_ac_8_a_start_and_a_stop_get_a_row_each(rig: Rig, mode: str) -> None:
    end = rig.go(scripted({}), mode)
    assert [(r.level, r.message) for r in run_rows(log(rig))] == [
        ("info", "Run started."),
        ("info", "Run stopped."),
    ]
    started, stopped = run_rows(log(rig))
    assert started.time_utc == START and stopped.time_utc == end.ended_utc


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_events_ac_8_a_resume_names_the_steps_that_got_no_order(rig: Rig, mode: str) -> None:
    strategy = scripted({BUY: ["buy"], CLOSE: ["close"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30), mode=mode)
    stored = log(rig)
    at = utc(2025, 1, 6, 9, 10, 30)
    rig.stop_at = utc(2025, 1, 6, 9, 12)
    rig.resume(strategy, at, mode)
    final = rig.runs.last(RUN_ID)
    assert final.log[: len(stored)] == stored  # read back; rows are only added (1.5)
    assert len(set(final.log)) == len(final.log)  # the replay makes no row twice
    assert order_rows(final.log) == [order_row(e) for e in final.orders]
    [resumed] = [r for r in final.log if r.message.startswith("Run resumed")]
    first, last = rig.runs.last(RUN_ID).record["live"]["untraded"][-1]
    assert first <= last and resumed.time_utc == at
    assert resumed.message == (
        "Run resumed after a restart of the live service; the steps from "
        f"{first[:10]} {first[11:16]} UTC to {last[:10]} {last[11:16]} UTC got no order."
    )
    assert [r.message for r in run_rows(final.log)] == [
        "Run started.",
        resumed.message,
        "Run stopped.",
    ]


def test_events_ac_8_a_resume_with_no_step_missed_says_so(rig: Rig) -> None:
    strategy = scripted({})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 3, 30))
    rig.resume(strategy, utc(2025, 1, 6, 9, 3, 40))
    [resumed] = [r for r in log(rig) if r.message.startswith("Run resumed")]
    assert resumed.message.endswith("; every step got its orders.")


def test_events_ac_8_a_resume_stopped_before_its_catch_up_still_gets_its_row(rig: Rig) -> None:
    strategy = scripted({})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 3, 30))
    rig.stop_at = utc(2025, 1, 6, 9, 3)  # asked for while it was down (B3-live-runner AC-54)
    rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert [r.message.split(";")[0] for r in run_rows(log(rig))] == [
        "Run started.",
        "Run resumed after a restart of the live service",
        "Run stopped.",
    ]
    resumed = run_rows(log(rig))[1].message  # the steps it never took got no order
    assert resumed.endswith("to 2025-01-06 09:10 UTC got no order."), resumed


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_events_ac_8_a_resume_failed_on_a_new_version_names_the_steps_that_got_no_order(
    rig: Rig, mode: str
) -> None:
    strategy = scripted({})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 3, 30), mode=mode)
    newer = type("Newer", (strategy,), {"version": 2, "made": []})
    end = rig.resume(newer, utc(2025, 1, 6, 9, 10, 30), mode)
    assert end.status == "failed" and "version 2" in (end.error or "")
    messages = [r.message for r in run_rows(log(rig))]
    assert [messages[0], messages[1].split(";")[0], messages[2]] == [
        "Run started.",
        "Run resumed after a restart of the live service",
        f"Run failed: {end.error}",
    ]
    assert len(messages) == 3
    assert messages[1].endswith(
        "; the steps from 2025-01-06 09:04 UTC to 2025-01-06 09:10 UTC got no order."
    ), messages[1]


def fails_flat(ctx: object) -> None:
    """A strategy error only when it holds no position: a live run's replay keeps no position."""
    if ctx.position is None:  # type: ignore[attr-defined]
        raise RuntimeError("no position to manage")


def test_events_ac_8_a_resume_failed_in_its_replay_names_the_steps_that_got_no_order(
    rig: Rig,
) -> None:
    flat = utc(2025, 1, 6, 9, 3)
    strategy = calls({BUY: [lambda c: c.buy()], flat: [fails_flat]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))  # at 09:03 it held the position
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "failed" and "no position to manage" in (end.error or "")
    messages = [r.message for r in run_rows(log(rig))]
    assert messages[1].startswith("Run resumed after a restart of the live service")
    assert messages[1].endswith(
        "; the steps from 2025-01-06 09:05 UTC to 2025-01-06 09:10 UTC got no order."
    ), messages[1]


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_events_ac_9_a_failed_run_gets_an_error_row(rig: Rig, mode: str) -> None:
    end = rig.go(scripted({}, fail_at=utc(2025, 1, 6, 9, 3)), mode)
    assert end.status == "failed" and end.error
    row = run_rows(log(rig))[-1]
    assert (row.time_utc, row.level) == (end.ended_utc, "error")
    assert row.message == f"Run failed: {end.error}"
    assert [r.level for r in log(rig)].count("error") == 1


def test_events_ac_9_a_run_that_cannot_resume_gets_its_error_row(rig: Rig) -> None:
    rig.start(scripted({utc(2025, 1, 6, 9, 2): ["buy"]}), crash_at=utc(2025, 1, 6, 9, 4, 30))
    stored = rig.runs.load(RUN_ID)
    error, t = "the run's config is not valid: boom", utc(2025, 1, 6, 9, 10)
    fail_stored(stored, RUN_ID, error, runs=rig.runs, index=rig.index, now=t)
    rows = rig.runs.sealed_log[RUN_ID]
    assert rows[: len(stored.log)] == stored.log
    failed = LogRow(t, "error", "run", f"Run failed: {error}", None, None, None)
    assert rows[len(stored.log) :] == [failed]


# AC-10–AC-12: outages (D-5)


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_events_ac_10_an_outage_of_60_s_gets_a_row_at_its_start_and_events_ac_11_one_at_its_end(
    rig: Rig, mode: str
) -> None:
    start, back = utc(2025, 1, 6, 9, 2, 10), utc(2025, 1, 6, 9, 4, 30)
    rig.down(start, back)
    rig.go(scripted({}), mode)
    lost, again = [r for r in run_rows(log(rig)) if r.message.startswith("MT5 ")]
    assert lost.level == "warning" and start <= lost.time_utc <= start + TWO_S
    assert lost.message == "MT5 has not answered for 60 s or more: the bridge did not answer"
    assert again.level == "info" and back <= again.time_utc <= back + TWO_S
    assert again.message == "MT5 answers again after 2 m."
    assert [x["event"] for x in rig.log].count("live_run_outage") == 1  # 7.3


def test_events_ac_10_a_stop_during_an_outage_logs_it_once(rig: Rig) -> None:
    rig.down(utc(2025, 1, 6, 9, 2, 10), utc(2025, 1, 6, 9, 30))
    rig.go(scripted({}))
    lost = [r for r in log(rig) if r.message.startswith("MT5 has not answered")]
    assert len(lost) == 1
    assert not any(r.message.startswith("MT5 answers again") for r in log(rig))


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_events_ac_12_an_outage_under_60_s_gets_no_row(rig: Rig, mode: str) -> None:
    rig.down(utc(2025, 1, 6, 9, 2, 10), utc(2025, 1, 6, 9, 3, 0))
    rig.go(scripted({}), mode)
    assert [r.message for r in run_rows(log(rig))] == ["Run started.", "Run stopped."]
    assert "live_run_unavailable" in [x["event"] for x in rig.log]  # still in the service log


def test_events_ac_12_flapping_every_30_s_gets_no_row(rig: Rig) -> None:
    for k in range(4):
        t = utc(2025, 1, 6, 9, 1) + k * timedelta(minutes=1)
        rig.down(t, t + timedelta(seconds=30))
    rig.go(scripted({}))
    assert [r.message for r in run_rows(log(rig))] == ["Run started.", "Run stopped."]


# AC-13: stored in the run folder's log and served as every other row


def test_events_ac_13_the_rows_are_in_log_parquet_and_served(tmp_path: Path) -> None:
    rig = Rig(stop_at=utc(2025, 1, 6, 9, 6), runs=LiveRunFiles(tmp_path))  # type: ignore[arg-type]
    rig.orders.refuse_seq["open"] = [(10004, "Requote")]
    strategy = calls({BUY: [lambda ctx: ctx.buy(), lambda ctx: ctx.signal("zone", 1.1)],
                      CLOSE: [lambda ctx: ctx.close()]})  # fmt: skip
    rig.go(strategy)
    served = json.loads(RunReader(tmp_path).log_json(RUN_ID, "info", 0, 100))
    assert served["counts"] == {"info": 7, "warning": 1, "error": 0}
    rows = served["log"]
    assert [r["message"] for r in rows] == [
        "Run started.",
        "Order placed: market buy 1.0 lots.",
        "MT5 requoted try 1: 10004 Requote.",
        f"Order filled: market buy 1.0 lots at {rig.orders.ask}.",
        "Order placed: close sell 1.0 lots.",
        f"Order filled: close sell 1.0 lots at {rig.orders.bid}.",
        rows[6]["message"],
        "Run stopped.",
    ]
    assert rows[6]["message"].startswith("Trade 1 closed by signal") and rows[6]["trade"] == 1
    assert [r["time"] for r in rows] == sorted(r["time"] for r in rows)
    assert not any(r["signal"] for r in rows)  # signals have their own tab (3.8)


def test_events_ac_5_a_run_stored_before_keeps_its_rows(rig: Rig) -> None:
    """6.13: rows already stored are kept as they are; nothing is backfilled."""
    strategy = scripted({BUY: ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 3, 30))
    w = rig.runs.last(RUN_ID)
    stored = len(w.orders)
    old = LogRow(START, "warning", "run", "an old row", None, None, None)
    w.log[:] = [old]  # as a folder written before this spec holds it
    rig.resume(strategy, utc(2025, 1, 6, 9, 4, 30))
    final = rig.runs.last(RUN_ID)
    assert stored and final.log[0] == old
    assert order_rows(final.log) == [order_row(e) for e in final.orders[stored:]]
