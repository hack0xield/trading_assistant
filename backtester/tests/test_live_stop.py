"""A run's stop: pending orders cancelled, positions closed or left, a 60 s deadline, and the
sealed folder (B3-live-runner AC-28–AC-30, AC-32, AC-33; D-7, spec 6.7)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from test_live_resume import Rig, calls
from test_live_run import MINUTE, RUN_ID, scripted, utc

from backtester.adapters.mt5.client import Mt5Unavailable
from backtester.adapters.storage.run_files import LiveRunFiles
from backtester.app.live import STOP_SECONDS, StopRequest
from backtester.app.live_broker import Left
from backtester.domain.runs.log import LogRow
from backtester.domain.strategy.base import Context

STOP = utc(2025, 1, 6, 9, 6)
ENTRY = utc(2025, 1, 6, 9, 2)


def ended(rig: Rig) -> datetime:
    return datetime.fromisoformat(rig.runs.sealed[RUN_ID]["live"]["ended_utc"])


@pytest.fixture
def rig() -> Rig:
    r = Rig()
    r.stop_at = STOP
    return r


def pending_of_the_run(rig: Rig) -> dict:
    """A pending order of the run on MT5, adopted at the next read (spec 6.10)."""
    held: dict = {}
    rig.at_time.append(
        (utc(2025, 1, 6, 9, 2, 30), lambda: held.update(rig.orders.place_by_hand("buy", 1.09, 7)))
    )
    return held


# AC-28: a stop cancels the pending orders and closes the positions at market


def test_ac_28_a_stop_cancels_pending_orders_and_closes_positions_at_market(rig: Rig) -> None:
    pending_of_the_run(rig)
    end = rig.go(scripted({ENTRY: ["buy"]}))
    assert end.status == "stopped" and end.error is None and end.left == []
    assert rig.orders.open_positions == [] and rig.orders.pending_orders == []
    final = rig.runs.last(RUN_ID)
    cancelled = [e for e in final.orders if e.event == "cancelled"]
    assert [(e.type, e.reason) for e in cancelled] == [("limit", "end_of_run")]
    closes = [e for e in final.orders if e.type == "position" and e.event == "filled"]
    assert [e.reason for e in closes] == ["end_of_run"]
    (trade,) = final.trades
    assert trade.exit_reason == "end_of_run" and trade.exit_price == closes[0].fill_price
    sealed = rig.runs.sealed[RUN_ID]
    assert (sealed["status"], sealed["live"]["ended"]) == ("stopped", "stop")
    assert ended(rig) == STOP


# AC-29: --keep-positions leaves the positions open with their stops, recorded as left


def test_ac_29_keep_positions_leaves_them_with_their_stops_and_records_each(rig: Rig) -> None:
    pending_of_the_run(rig)
    rig.keep_positions = True
    end = rig.go(calls({ENTRY: [lambda c: c.buy(sl=1.095, tp=1.11)]}))
    assert end.status == "stopped" and end.error is None
    assert rig.orders.pending_orders == []
    (p,) = rig.orders.open_positions
    assert (p["sl"], p["tp"]) == (1.095, 1.11)
    assert end.left == [
        Left("position", p["ticket"], "buy", p["volume"], p["price_open"], 1.095, 1.11)
    ]
    final = rig.runs.last(RUN_ID)
    assert final.trades == []
    rows = [r for r in final.log if str(p["ticket"]) in r.message]
    assert len(rows) == 1 and rows[0].level == "info"
    for part in ("buy", f"{p['volume']}", f"{p['price_open']}"):
        assert part in rows[0].message
    assert rig.runs.sealed[RUN_ID]["status"] == "stopped"


# AC-30: a signal run's stop


def test_ac_30_a_stop_ends_a_signal_run_stopped(rig: Rig) -> None:
    end = rig.go(scripted({ENTRY: ["buy"]}), mode="signal")
    assert end.status == "stopped" and end.left == []
    assert rig.runs.sealed[RUN_ID]["status"] == "stopped"
    assert rig.orders.writes() == []


# AC-32: what can't be cancelled or closed within 60 s is left and recorded


def test_ac_32_what_mt5_refuses_for_60_s_is_left_and_recorded(rig: Rig) -> None:
    """6.7: the market is closed, so closes and cancels fail; positions keep their stops."""
    held = pending_of_the_run(rig)
    closed = (10018, "Market closed")
    rig.at_time.append((STOP, lambda: rig.orders.refuse_all.update(close=closed, cancel=closed)))
    end = rig.go(calls({ENTRY: [lambda c: c.buy(sl=1.095)]}))
    assert end.status == "stopped"
    (p,) = rig.orders.open_positions
    assert p["sl"] == 1.095
    assert sorted((x.kind, x.ticket, x.error) for x in end.left) == [
        ("order", held["ticket"], "MT5 10018: Market closed"),
        ("position", p["ticket"], "MT5 10018: Market closed"),
    ]
    assert timedelta(seconds=60) <= ended(rig) - STOP < timedelta(seconds=63)
    tries = [c for c in rig.orders.calls if c[0] == "close"]
    assert len(tries) > 2  # retried until the deadline
    final = rig.runs.last(RUN_ID)
    for x in end.left:
        rows = [r for r in final.log if str(x.ticket) in r.message]
        assert len(rows) == 1 and rows[0].level == "warning" and "Market closed" in rows[0].message


def test_ac_32_a_close_that_succeeds_within_60_s_leaves_nothing(rig: Rig) -> None:
    closed = (10018, "Market closed")
    rig.at_time += [
        (STOP, lambda: rig.orders.refuse_all.update(close=closed)),
        (STOP + timedelta(seconds=20), rig.orders.refuse_all.clear),
    ]
    end = rig.go(scripted({ENTRY: ["buy"]}))
    assert end.status == "stopped" and end.left == []
    assert rig.orders.open_positions == []
    assert ended(rig) - STOP < timedelta(seconds=25)
    assert rig.runs.last(RUN_ID).trades[0].exit_reason == "end_of_run"


def test_ac_32_a_bridge_that_does_not_answer_gets_no_call_after_the_60_s(rig: Rig) -> None:
    """Each cancel and close waits 25 s for its timeout: the second pass, begun at 52 s, sends
    its cancel and then no close, so the stop ends one call after its 60 s, not a pass after."""
    held = pending_of_the_run(rig)

    def hung(op: str) -> Callable[..., dict]:
        def call(*args: object) -> dict:
            rig.orders.calls.append((op, *args))
            rig.clock.t += timedelta(seconds=25)
            raise Mt5Unavailable(f"MT5 bridge timeout: {op} after 25 s")

        return call

    def hang() -> None:
        rig.orders.cancel = hung("cancel")  # type: ignore[method-assign]
        rig.orders.close = hung("close")  # type: ignore[method-assign]

    rig.at_time.append((STOP, hang))
    end = rig.go(scripted({ENTRY: ["buy"]}))
    assert end.status == "stopped"
    (p,) = rig.orders.open_positions
    timeout = "MT5 bridge timeout: {} after 25 s"
    assert sorted((x.kind, x.ticket, x.error) for x in end.left) == [
        ("order", held["ticket"], timeout.format("cancel")),
        ("position", p["ticket"], timeout.format("close")),
    ]
    assert [c[0] for c in rig.orders.calls if c[0] in ("cancel", "close")] == [
        "cancel", "close", "cancel",
    ]  # fmt: skip
    assert ended(rig) - STOP == timedelta(seconds=77)
    assert ended(rig) - STOP <= STOP_SECONDS + timedelta(seconds=25)


def close_then(rig: Rig, after: Callable[[], None]) -> None:
    """From the stop on, each MT5 close is made, then `after` runs."""
    made = rig.orders.close

    def close(ticket: int, volume: float | None = None) -> dict:
        answer = made(ticket, volume)
        after()
        return answer

    rig.at_time.append((STOP, lambda: setattr(rig.orders, "close", close)))


def test_ac_28_a_stop_whose_read_after_the_close_fails_reads_again_and_records_it(
    rig: Rig,
) -> None:
    def unread_once() -> None:  # the read after the close fails, the next one answers
        rig.order_side.error = Mt5Unavailable("the bridge did not answer")
        rig.at_time.append((rig.clock.t, lambda: setattr(rig.order_side, "error", None)))

    close_then(rig, unread_once)
    end = rig.go(scripted({ENTRY: ["buy"]}))
    assert (end.status, end.left) == ("stopped", [])
    assert rig.orders.open_positions == []
    final = rig.runs.last(RUN_ID)
    assert [t.exit_reason for t in final.trades] == ["end_of_run"]
    closes = [e for e in final.orders if e.type == "position" and e.event == "filled"]
    assert [e.reason for e in closes] == ["end_of_run"]
    assert not any("were not read" in r.message for r in final.log)
    assert ended(rig) - STOP < timedelta(seconds=10)


def test_ac_32_a_stop_that_cannot_read_after_its_close_retries_60_s_and_says_so(
    rig: Rig,
) -> None:
    close_then(rig, lambda: setattr(rig.order_side, "error", Mt5Unavailable("bridge down")))
    end = rig.go(scripted({ENTRY: ["buy"]}))
    assert (end.status, end.left) == ("stopped", [])  # closed, so not sent again
    assert rig.orders.open_positions == []
    assert timedelta(seconds=60) <= ended(rig) - STOP < timedelta(seconds=63)
    rows = [r for r in rig.runs.last(RUN_ID).log if "were not read" in r.message]
    assert len(rows) == 1 and "not closed: bridge down" in rows[0].message


# AC-40: a strategy error never sends the orders of the step that failed


def test_ac_40_a_strategy_error_before_the_first_read_sends_none_of_its_step_orders(
    rig: Rig,
) -> None:
    """The first poll comes after the 09:01 step closed, so that step runs before the run has
    read MT5; its buy is cancelled unsent, not opened and closed."""
    first = utc(2025, 1, 6, 9, 1)
    asked = rig.stop

    def late_then_asked() -> StopRequest | None:  # the warm-up took until after 09:01
        rig.clock.t = max(rig.clock.t, first + timedelta(seconds=5))
        return asked()

    rig.stop = late_then_asked  # type: ignore[method-assign]

    def boom(ctx: object) -> None:
        raise RuntimeError("boom")

    end = rig.go(calls({first: [lambda c: c.buy(), boom]}))
    assert end.status == "failed" and "boom" in (end.error or "")
    assert rig.orders.writes() == [] and rig.orders.history == []
    final = rig.runs.last(RUN_ID)
    assert [(e.event, e.reason) for e in final.orders] == [
        ("placed", None), ("cancelled", "end_of_run"),
    ]  # fmt: skip


# AC-33: an ended run sends nothing more and its folder never changes


class Watched(LiveRunFiles):
    """`LiveRunFiles` that notes, at `seal`, the terminal's call count and the folder's bytes."""

    def __init__(self, root: Path, rig: Rig) -> None:
        super().__init__(root)
        self.rig = rig
        self.at_seal: tuple[int, dict[str, bytes]] | None = None

    def seal(self, run_id: str, record: dict, log: Sequence[LogRow] | None = None) -> None:
        super().seal(run_id, record, log)
        self.at_seal = (len(self.rig.orders.calls), folder_bytes(self.root / run_id))


def folder_bytes(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir())}


@pytest.mark.parametrize("fail", [False, True])
def test_ac_33_an_ended_run_sends_nothing_more_and_its_folder_never_changes(
    tmp_path: Path, fail: bool
) -> None:
    rig = Rig()
    rig.stop_at = STOP
    store = Watched(tmp_path, rig)
    rig.runs = store  # type: ignore[assignment]
    strategy = scripted({ENTRY: ["buy"]}, fail_at=utc(2025, 1, 6, 9, 4) if fail else None)
    end = rig.go(strategy)
    assert end.status == ("failed" if fail else "stopped")
    assert store.at_seal is not None
    calls_then, files_then = store.at_seal
    assert len(rig.orders.calls) == calls_then
    assert folder_bytes(tmp_path / RUN_ID) == files_then
    assert pq.read_table(tmp_path / RUN_ID / "trades.parquet").num_rows == 1


# AC-40: what the failed step asked for and was never sent leaves what MT5 holds


@pytest.mark.parametrize("refused", [True, False])
def test_ac_40_a_failure_close_out_names_the_order_price_mt5_holds(rig: Rig, refused: bool) -> None:
    """The failed step changed a pending order's price; the change is never sent, so the stop's
    `Left` row, or its `end_of_run` cancel, names the price on MT5."""

    def change_then_fail(c: Context) -> None:
        c.change(c.orders[0].id, price=1.09)
        raise RuntimeError("boom")

    if refused:
        rig.orders.refuse_all["cancel"] = (10018, "Market closed")
    end = rig.go(calls({ENTRY: [lambda c: c.buy_limit(1.095)], ENTRY + MINUTE: [change_then_fail]}))
    assert end.status == "failed" and "boom" in (end.error or "")
    assert [c[0] for c in rig.orders.writes()][:1] == ["place"]
    assert not any(c[0] == "modify" for c in rig.orders.calls)
    final = rig.runs.last(RUN_ID)
    if refused:
        (o,) = rig.orders.pending_orders
        assert [(x.kind, x.price) for x in end.left] == [("order", 1.095)]
        assert o["price"] == 1.095
    else:
        assert end.left == [] and rig.orders.pending_orders == []
        (e,) = [e for e in final.orders if e.event == "cancelled"]
        assert (e.reason, e.price) == ("end_of_run", 1.095)


@pytest.mark.parametrize("changes", [1, 2])
def test_ac_40_a_failure_close_out_records_the_exit_with_the_stops_mt5_holds(
    rig: Rig, changes: int
) -> None:
    """The failed step set new stops, once or twice; neither is sent, so the `end_of_run` exit
    carries the stops on MT5."""
    levels = [(1.092, 1.112), (1.093, 1.113)][:changes]

    def stops_then_fail(c: Context) -> None:
        for sl, tp in levels:
            c.set_stops(sl, tp)
        raise RuntimeError("boom")

    strategy = calls(
        {ENTRY: [lambda c: c.buy(sl=1.09, tp=1.11)], ENTRY + MINUTE: [stops_then_fail]}
    )
    end = rig.go(strategy)
    assert end.status == "failed" and end.left == []
    assert not any(c[0] == "stops" for c in rig.orders.calls)
    final = rig.runs.last(RUN_ID)
    (exit_,) = [e for e in final.orders if e.type == "position" and e.event == "filled"]
    assert (exit_.reason, exit_.sl, exit_.tp) == ("end_of_run", 1.09, 1.11)
