"""`resume_live` and a run's outages with in-memory fakes and a fake clock (B3-live-runner AC-36–
AC-39, AC-52, AC-54; D-5, D-9, D-11, spec 6.3, 6.8–6.10, 6.13).

A run is started as in `test_live_run` (09:00:30 on a Monday; the first step that trades is
09:01) and "crashes" when its stop check raises `Crash`, leaving its folder as last written. The
resumed run uses the same store, terminal and account."""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import pytest
from fakes import CALENDAR_D, LiveTerminal, Outage, spec_values
from test_live_run import MINUTE, RUN_ID, SERIES, START, Live, Script, minutes, scripted, utc
from test_run_backtest import PROFILES, SPECS_D

from backtester.adapters.mt5.client import Mt5Unavailable
from backtester.app.datasets import CALENDAR
from backtester.app.live import (
    LiveEnd,
    LiveRunState,
    StopRequest,
    fail_stored,
    resume_live,
    run_live,
    stored_end,
)
from backtester.app.live_broker import Left
from backtester.app.specs import SPECS
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.base import Context

M1 = Timeframe.M1


class Crash(Exception):
    """The `live` service went down."""


class CallScript(Script):
    """`Script` whose script holds calls on the context instead of method names."""

    def on_step(self, ctx: Context, closed: object) -> None:
        side = None if ctx.position is None else ctx.position.side
        self.seen.append((ctx.time, (), side))
        for call in self.script.get(ctx.time, []):  # type: ignore[arg-type]
            call(ctx)  # type: ignore[operator]


def calls(script: dict[datetime, list[Callable[[Context], object]]]) -> type[CallScript]:
    attrs = {"script_for": script, "fail_at": None, "made": []}
    return type("Calls", (CallScript,), attrs)


@dataclass
class Rig(Live):
    """`Live` that can crash, resume, and lose its terminal: `bars_side` and `order_side` raise
    while their `error` is set."""

    crash_at: datetime | None = None
    stop_at: datetime = utc(2025, 1, 6, 9, 30)
    config: dict | None = None  # merged into the run's config, as `Live.request` does
    poll: float = 2.0  # seconds between polls
    bars_side: Outage = field(init=False)
    order_side: Outage = field(init=False)

    def __post_init__(self) -> None:
        super().__post_init__()
        self.bars_side = Outage(self.terminal)
        self.order_side = Outage(self.orders)

    def stop(self) -> StopRequest | None:
        if self.crash_at is not None and self.clock.t >= self.crash_at:
            raise Crash
        return super().stop()

    def state(self, mode: str, strategy: type) -> LiveRunState:
        return LiveRunState(
            RUN_ID,
            7,
            self.request(mode, strategy, self.config),
            START,
            link=f"https://bt.example/runs/{RUN_ID}",
        )

    def ports(self) -> dict:
        return {
            "profiles": PROFILES,
            "catalog": self.catalog,
            "cache": self.cache,
            "terminal_for": lambda p: self.bars_side,
            "orders": self.order_side,
            "runs": self.runs,
            "index": self.index,
            "events": self.events,
            "strategies": self.strategies,
            "definitions": {SPECS: SPECS_D, CALENDAR: CALENDAR_D},
            "datasets": self.datasets,
            "make_rng": random.Random,
            "app_version": "1a2b3c4",
            "now": self.now,
            "sleep": self.clock.sleep,
            "stop_requested": self.stop,
            "log": self.log.append,
            "poll_seconds": self.poll,
        }

    def start(self, strategy: type, crash_at: datetime, mode: str = "live") -> None:
        """Run from START until the service goes down at `crash_at`."""
        self.crash_at = crash_at
        with pytest.raises(Crash):
            run_live(self.state(mode, strategy), **self.ports())
        self.crash_at = None

    def go(self, strategy: type, mode: str = "live") -> LiveEnd:
        return run_live(self.state(mode, strategy), **self.ports())

    def resume(self, strategy: type, at: datetime, mode: str = "live") -> LiveEnd:
        """The service is back at `at` and resumes the run."""
        self.clock.t = at
        self.orders.time = at
        return resume_live(self.state(mode, strategy), **self.ports())

    def resume_until_crash(
        self, strategy: type, at: datetime, crash_at: datetime, mode: str = "live"
    ) -> None:
        """Resume at `at`, then go down again at `crash_at`."""
        self.crash_at = crash_at
        with pytest.raises(Crash):
            self.resume(strategy, at, mode)
        self.crash_at = None

    def down(self, start: datetime, end: datetime, bars: bool = True) -> None:
        """The account, and the bars unless `bars` is false, fail to answer from `start` to
        `end`."""
        sides = [self.order_side, self.bars_side] if bars else [self.order_side]

        def fail() -> None:
            for side in sides:
                side.error = Mt5Unavailable("the bridge did not answer")

        def back() -> None:
            for side in sides:
                side.error = None

        self.at_time += [(start, fail), (end, back)]


def steps(first: datetime, last: datetime) -> list[datetime]:
    out, t = [], first
    while t <= last:
        out.append(t)
        t += MINUTE
    return out


def seen(strategy: type, k: int = -1) -> list[datetime]:
    return [s[0] for s in strategy.made[k].seen]  # type: ignore[attr-defined]


def entries(rig: Rig) -> list[dict]:
    return [d for d in rig.orders.history if d["entry"] == "in"]


@pytest.fixture
def rig() -> Rig:
    return Rig()


# AC-36: the steps closed while down are replayed with no order


def test_ac_36_a_resumed_run_replays_every_step_and_trades_from_the_first_after_it(
    rig: Rig,
) -> None:
    missed, after = utc(2025, 1, 6, 9, 5), utc(2025, 1, 6, 9, 12)
    strategy = scripted({missed: ["buy"], after: ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 3, 30))
    stored = rig.runs.last(RUN_ID)
    assert stored.orders == [] and entries(rig) == []
    rig.stop_at = utc(2025, 1, 6, 9, 14)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "stopped"
    assert seen(strategy) == steps(utc(2025, 1, 6, 8, 1), seen(strategy)[-1])
    assert seen(strategy)[-1] >= after
    opened = entries(rig)
    assert len(opened) == 1  # the missed step's buy is never sent
    assert after <= opened[0]["time_utc"] <= after + timedelta(seconds=10)
    final = rig.runs.last(RUN_ID)
    assert all(e.time != missed for e in final.orders)
    assert [e.time for e in final.orders if e.event == "placed"] == [after]
    first_bar = utc(2025, 1, 6, 9)  # the stored bars still begin at the start, with no hole
    assert final.bars[M1] == [b for b in SERIES if first_bar <= b.time_utc][: len(final.bars[M1])]
    assert final.bars[M1][-1].time_utc >= after - MINUTE
    assert rig.runs.created[RUN_ID]["status"] == "running"  # created once, by the start
    assert [e["data"]["status"] for e in rig.events.stored] == ["started", "restarted", "stopped"]
    assert [x["event"] for x in rig.log if x["event"].startswith("live_run_")] == [
        "live_run_started",
        "live_run_resumed",
        "live_run_ended",
    ]


# AC-37: MT5's positions and orders are kept; what MT5 did while down is recorded


def test_ac_37_a_resumed_live_run_keeps_its_mt5_orders_and_records_what_mt5_did(
    rig: Rig,
) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    held: dict = {}

    def place() -> None:  # a pending order of the run on MT5 (spec 6.10)
        held.update(rig.orders.place_by_hand("buy", 1.099, magic=7))

    rig.at_time.append((utc(2025, 1, 6, 9, 2, 30), place))
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    stored = rig.runs.last(RUN_ID)
    pending = [e for e in stored.orders if e.event == "placed" and e.type == "limit"]
    assert len(pending) == 1
    first = rig.orders.open_positions[0]
    entry_price = first["price_open"]
    # While the service is down: MT5 fills the pending order, then the first position's stop.
    rig.orders.time = utc(2025, 1, 6, 9, 6)
    second = rig.orders.fill(held["ticket"])
    first["sl"] = 1.095
    rig.orders.time = utc(2025, 1, 6, 9, 7)
    rig.orders.hit(first["ticket"], "sl")
    writes_before = len(rig.orders.writes())
    on_mt5: list[list[int]] = []

    def look() -> None:
        on_mt5.append([p["ticket"] for p in rig.orders.open_positions])

    rig.at_time.append((utc(2025, 1, 6, 9, 11), look))
    rig.stop_at = utc(2025, 1, 6, 9, 12)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "stopped" and end.left == []
    assert on_mt5 == [[second["ticket"]]]  # kept as it was until the stop
    assert [w[0] for w in rig.orders.writes()[writes_before:]] == ["close"]  # the stop's close
    final = rig.runs.last(RUN_ID)
    assert final.orders[: len(stored.orders)] == stored.orders
    new = final.orders[len(stored.orders) :]
    fill = [e for e in new if e.order_id == pending[0].order_id]
    assert [(e.event, e.time, e.fill_price) for e in fill] == [
        ("filled", utc(2025, 1, 6, 9, 6), 1.099)
    ]
    stop = [e for e in new if e.type == "position" and e.reason == "stop_loss"]
    assert [(e.time, e.fill_price) for e in stop] == [(utc(2025, 1, 6, 9, 7), 1.095)]
    replayed = [e for e in final.orders if e.event == "filled" and e.fill_price == entry_price]
    assert len(replayed) == 1  # the entry filled before the stop is not recorded again
    ids = [e.order_id for e in new if e.order_id is not None]
    assert all(
        i == pending[0].order_id
        or i > max(e.order_id for e in stored.orders if e.order_id is not None)
        for i in ids
    )
    (trade,) = final.trades
    assert trade.exit_reason == "end_of_run" and trade.entry_time == first["time_utc"]


def test_ac_37_a_position_entered_long_before_the_crash_and_closed_while_down_is_recorded() -> None:
    """6.10: the entry is more than an hour before the folder's newest time and MT5 has no
    position of the run at the resume, so only the folder tells the run where to read from."""
    balances: list[float] = []
    script = {
        utc(2025, 1, 6, 9, 2): [lambda c: c.buy()],
        utc(2025, 1, 6, 10, 14): [lambda c: balances.append(c.account.balance)],
    }
    rig = long_rig()
    rig.stop_at = utc(2025, 1, 6, 10, 15)
    strategy = calls(script)
    rig.start(strategy, crash_at=utc(2025, 1, 6, 10, 10))
    (position,) = rig.orders.open_positions
    assert position["time_utc"] < utc(2025, 1, 6, 10, 10) - timedelta(hours=1)
    rig.orders.time = utc(2025, 1, 6, 10, 11)  # the stop loss is hit while the service is down
    position["sl"] = 1.095
    rig.orders.hit(position["ticket"], "sl")
    assert rig.orders.open_positions == []
    rig.resume(strategy, utc(2025, 1, 6, 10, 12, 30))
    final = rig.runs.last(RUN_ID)
    (trade,) = final.trades
    assert (trade.entry_time, trade.exit_time, trade.exit_reason, trade.exit_price) == (
        position["time_utc"], utc(2025, 1, 6, 10, 11), "stop_loss", 1.095,
    )  # fmt: skip
    stops = [e for e in final.orders if e.type == "position" and e.reason == "stop_loss"]
    assert [(e.time, e.fill_price) for e in stops] == [(utc(2025, 1, 6, 10, 11), 1.095)]
    assert trade.usd < 0
    balance = rig.request("live").config.account_settings().balance
    assert balances == [pytest.approx(balance + trade.usd)]


# AC-38: an outage keeps the run running, sends nothing, then resumes as AC-36 and AC-37 say


def test_ac_38_an_outage_keeps_the_run_running_and_sends_nothing_until_mt5_answers(
    rig: Rig,
) -> None:
    missed, after = utc(2025, 1, 6, 9, 5), utc(2025, 1, 6, 9, 10)
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"], missed: ["sell"], after: ["buy"]})
    start, end_ = utc(2025, 1, 6, 9, 3, 30), utc(2025, 1, 6, 9, 8, 30)
    rig.down(start, end_)
    during: list[tuple] = []

    def watch() -> None:
        during.append((len(rig.orders.calls), len(rig.runs.writes[RUN_ID])))
        if len(during) == 1:  # MT5 closes the position by hand while the run can't see it
            rig.orders.close_by_hand(rig.orders.open_positions[0]["ticket"], 1.1007)

    rig.at_time += [(utc(2025, 1, 6, 9, 6), watch), (utc(2025, 1, 6, 9, 8, 20), watch)]
    rig.stop_at = utc(2025, 1, 6, 9, 12)
    end = rig.go(strategy)
    assert end.status == "stopped"
    assert during[1][0] == during[0][0]  # nothing reached MT5 while it was down
    assert during[1][1] == during[0][1]  # and the folder did not change
    assert seen(strategy) == steps(utc(2025, 1, 6, 8, 1), seen(strategy)[-1])
    opened = entries(rig)
    assert len(opened) == 2  # the 09:02 buy and the 09:10 buy; the missed sell is dropped
    assert after <= opened[1]["time_utc"] <= after + timedelta(seconds=10)
    final = rig.runs.last(RUN_ID)
    assert all(e.time != missed for e in final.orders)
    closed = [e for e in final.orders if e.type == "position" and e.reason == "external"]
    assert [(e.time, e.fill_price) for e in closed] == [(utc(2025, 1, 6, 9, 6), 1.1007)]
    assert final.trades[0].exit_time == utc(2025, 1, 6, 9, 6)
    events = [x["event"] for x in rig.log]
    assert events.count("live_run_unavailable") == 1 and events.count("live_run_available") == 1
    assert all(w.record["status"] == "running" for w in rig.runs.writes[RUN_ID][:-1])


def test_ac_38_a_resume_while_mt5_does_not_answer_adopts_once_it_answers(rig: Rig) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 3, 30))
    rig.orders.time = utc(2025, 1, 6, 9, 5)
    rig.orders.close_by_hand(rig.orders.open_positions[0]["ticket"], 1.1009)
    rig.down(utc(2025, 1, 6, 9, 10, 30), utc(2025, 1, 6, 9, 12), bars=False)
    rig.stop_at = utc(2025, 1, 6, 9, 14)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "stopped"
    final = rig.runs.last(RUN_ID)
    closed = [e for e in final.orders if e.type == "position" and e.reason == "external"]
    assert [(e.time, e.fill_price) for e in closed] == [(utc(2025, 1, 6, 9, 5), 1.1009)]
    assert len(final.trades) == 1 and final.trades[0].exit_time == utc(2025, 1, 6, 9, 5)
    assert len(entries(rig)) == 1


# AC-32 on a resume while MT5 does not answer: not having read MT5 is work left to retry


def ended_at(rig: Rig) -> datetime:
    return datetime.fromisoformat(rig.runs.sealed[RUN_ID]["live"]["ended_utc"])


def unread_rows(rig: Rig) -> list:
    return [r for r in rig.runs.last(RUN_ID).log if "were not read" in r.message]


def test_ac_32_a_stop_on_a_resume_that_has_not_read_mt5_closes_once_mt5_answers(
    rig: Rig,
) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 3, 30))
    assert len(rig.orders.open_positions) == 1
    rig.down(utc(2025, 1, 6, 9, 10, 30), utc(2025, 1, 6, 9, 11, 50), bars=False)
    stop = rig.stop_at = utc(2025, 1, 6, 9, 11, 40)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert (end.status, end.left) == ("stopped", [])
    assert rig.orders.open_positions == []  # closed once MT5 answered, inside the 60 s
    assert timedelta(seconds=10) <= ended_at(rig) - stop < timedelta(seconds=15)
    final = rig.runs.last(RUN_ID)
    assert [t.exit_reason for t in final.trades] == ["end_of_run"]
    assert unread_rows(rig) == []


def test_ac_32_a_stop_on_a_resume_that_never_reads_mt5_retries_60_s_and_says_so(
    rig: Rig,
) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 3, 30))
    rig.down(utc(2025, 1, 6, 9, 10, 30), utc(2025, 1, 6, 9, 20), bars=False)
    stop = rig.stop_at = utc(2025, 1, 6, 9, 11, 40)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "stopped"
    assert len(rig.orders.open_positions) == 1  # MT5 never answered
    assert timedelta(seconds=60) <= ended_at(rig) - stop < timedelta(seconds=63)
    (row,) = unread_rows(rig)
    assert row.level == "warning" and "not closed: the bridge did not answer" in row.message


def test_ac_39_a_version_end_on_a_resume_that_has_not_read_mt5_closes_once_mt5_answers(
    rig: Rig,
) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    rig.down(utc(2025, 1, 6, 9, 10, 30), utc(2025, 1, 6, 9, 10, 50), bars=False)
    newer = type("Newer", (strategy,), {"version": 2, "made": []})
    end = rig.resume(newer, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "failed" and "version" in (end.error or "") and end.left == []
    assert rig.orders.open_positions == []
    assert [t.exit_reason for t in rig.runs.last(RUN_ID).trades] == ["end_of_run"]
    assert unread_rows(rig) == []


# AC-39: a changed strategy type version ends the run failed, after closing out


def test_ac_39_a_changed_strategy_type_version_ends_the_run_failed_naming_both(
    rig: Rig,
) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    stored = rig.runs.last(RUN_ID)
    newer = type("Newer", (strategy,), {"version": 2, "made": []})
    end = rig.resume(newer, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "failed" and end.error is not None
    assert "step_script" in end.error and "1" in end.error and "2" in end.error
    assert rig.orders.open_positions == []  # closed as a stop closes (AC-28)
    assert newer.made == [] or newer.made[0].seen == []  # type: ignore[attr-defined]
    sealed = rig.runs.sealed[RUN_ID]
    assert sealed["status"] == "failed" and sealed["live"]["error"] == end.error
    assert sealed["strategy"]["version"] == 1
    final = rig.runs.last(RUN_ID)
    assert final.orders[: len(stored.orders)] == stored.orders
    assert final.trades[0].exit_reason == "end_of_run"
    assert final.bars == stored.bars


def test_ac_39_a_signal_run_with_a_changed_version_keeps_its_folder_and_fails(rig: Rig) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30), mode="signal")
    stored = rig.runs.last(RUN_ID)
    newer = type("Newer", (strategy,), {"version": 2, "made": []})
    end = rig.resume(newer, utc(2025, 1, 6, 9, 10, 30), mode="signal")
    assert end.status == "failed" and "version" in (end.error or "")
    final = rig.runs.last(RUN_ID)
    assert (final.orders, final.trades, final.bars) == (stored.orders, stored.trades, stored.bars)
    assert rig.orders.writes() == []


# AC-52: a signal run's simulated broker fills on the bars it missed


def test_ac_52_a_resumed_signal_run_fills_its_simulated_orders_on_the_missed_bars(
    rig: Rig,
) -> None:
    held: list[int] = []
    script = {
        utc(2025, 1, 6, 9, 2): [lambda c: c.buy(sl=1.0999), lambda c: c.buy_limit(1.0995)],
        utc(2025, 1, 6, 9, 13): [lambda c: held.append(len(c.orders))],
    }
    reference = Rig()
    reference.stop_at = utc(2025, 1, 6, 9, 14)
    reference.go(calls(script), mode="signal")
    want = reference.runs.last(RUN_ID)

    strategy = calls(script)
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 3, 30), mode="signal")
    assert rig.runs.last(RUN_ID).trades == []
    rig.stop_at = utc(2025, 1, 6, 9, 14)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 12, 30), mode="signal")
    assert end.status == "stopped"
    final = rig.runs.last(RUN_ID)
    (trade,) = final.trades
    assert trade.exit_reason == "stop_loss"
    assert utc(2025, 1, 6, 9, 3, 30) < trade.exit_time < utc(2025, 1, 6, 9, 12, 30)
    assert final.trades == want.trades  # the prices a backtest fills at
    assert final.orders == want.orders
    assert final.bars == want.bars
    assert held == [1, 1]  # the pending order is held in both runs
    assert rig.orders.writes() == []


# AC-54: a stop asked for while the service was down is carried out before any step acts


def test_ac_54_a_pending_stop_is_carried_out_before_any_step_acts(rig: Rig) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"], utc(2025, 1, 6, 9, 11): ["sell"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    last_stored = rig.runs.last(RUN_ID).bars[M1][-1].time_utc + MINUTE
    writes_before = len(rig.orders.writes())
    rig.stop_at = utc(2025, 1, 6, 9, 8)  # asked while the service was down
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "stopped" and end.left == []
    assert seen(strategy)[-1] <= last_stored
    assert [w[0] for w in rig.orders.writes()[writes_before:]] == ["close"]
    assert rig.orders.open_positions == []
    final = rig.runs.last(RUN_ID)
    assert final.trades[0].exit_reason == "end_of_run"
    assert rig.runs.sealed[RUN_ID]["status"] == "stopped"


def test_ac_54_a_signal_run_with_a_pending_stop_ends_stopped_with_its_folder_as_stored(
    rig: Rig,
) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30), mode="signal")
    stored = rig.runs.last(RUN_ID)
    rig.stop_at = utc(2025, 1, 6, 9, 8)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30), mode="signal")
    assert end.status == "stopped"
    assert seen(strategy)[-1] <= stored.bars[M1][-1].time_utc + MINUTE
    final = rig.runs.last(RUN_ID)
    assert (final.orders, final.trades, final.bars) == (stored.orders, stored.trades, stored.bars)


M5_BUY = {utc(2025, 1, 6, 9, 10): [lambda c: c.buy(sl=1.1005)]}  # stopped out at 09:11


def m5_rig() -> Rig:
    """A signal run on M5: steps at 09:05, 09:10, …; between them its simulated broker fills on
    the M1 bars of each poll (the 09:10 buy at 09:10, its stop loss at 09:11)."""
    return Rig(config={"timeframes": ["M5"]})


def test_ac_54_an_m5_signal_run_with_a_pending_stop_keeps_the_fills_after_its_last_step() -> None:
    rig = m5_rig()
    strategy = calls(M5_BUY)
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 13, 30), mode="signal")
    stored = rig.runs.last(RUN_ID)
    assert stored.bars[Timeframe.M5][-1].time_utc + 5 * MINUTE == utc(2025, 1, 6, 9, 10)
    (trade,) = stored.trades  # filled on M1 bars after the last stored step
    assert (trade.entry_time, trade.exit_reason) == (utc(2025, 1, 6, 9, 10), "stop_loss")
    rig.stop_at = utc(2025, 1, 6, 9, 14)  # asked while the service was down
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 17, 30), mode="signal")
    assert end.status == "stopped"
    final = rig.runs.last(RUN_ID)
    assert (final.orders, final.trades, final.bars) == (stored.orders, stored.trades, stored.bars)


def test_ac_52_an_m5_signal_run_resumed_keeps_the_fills_after_its_last_step() -> None:
    reference = m5_rig()
    reference.stop_at = utc(2025, 1, 6, 9, 20)
    reference.go(calls(M5_BUY), mode="signal")
    want = reference.runs.last(RUN_ID)
    assert len(want.trades) == 1

    rig = m5_rig()
    strategy = calls(M5_BUY)
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 13, 30), mode="signal")
    stored = rig.runs.last(RUN_ID)
    rig.stop_at = utc(2025, 1, 6, 9, 20)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 17, 30), mode="signal")
    assert end.status == "stopped"
    final = rig.runs.last(RUN_ID)
    assert final.orders[: len(stored.orders)] == stored.orders
    assert (final.orders, final.trades, final.bars) == (want.orders, want.trades, want.bars)


def test_ac_52_a_signal_run_resumed_twice_holds_what_it_stored(rig: Rig) -> None:
    """D-11: a step that a resume gave no order gets none again at the next resume, so the run
    ends as one that lost its terminal over the same minutes."""
    script = {
        utc(2025, 1, 6, 9, 2): [lambda c: c.buy()],
        utc(2025, 1, 6, 9, 5): [lambda c: c.close()],  # missed by the first resume
        utc(2025, 1, 6, 9, 8): [lambda c: c.buy_limit(1.09)],
        utc(2025, 1, 6, 9, 11): [lambda c: c.close()],  # missed by the second
    }
    down = [
        (utc(2025, 1, 6, 9, 3, 30), utc(2025, 1, 6, 9, 6, 30)),
        (utc(2025, 1, 6, 9, 9, 30), utc(2025, 1, 6, 9, 12, 30)),
    ]
    reference = Rig()
    reference.stop_at = utc(2025, 1, 6, 9, 14)
    for start, end_ in down:
        reference.down(start, end_)
    reference.go(calls(script), mode="signal")
    want = reference.runs.last(RUN_ID)

    strategy = calls(script)
    rig.start(strategy, crash_at=down[0][0], mode="signal")
    rig.resume_until_crash(strategy, down[0][1], down[1][0], mode="signal")
    stored = rig.runs.last(RUN_ID)
    assert stored.trades == [] and any(e.event == "filled" for e in stored.orders)
    rig.stop_at = utc(2025, 1, 6, 9, 14)
    end = rig.resume(strategy, down[1][1], mode="signal")
    assert end.status == "stopped"
    final = rig.runs.last(RUN_ID)
    assert final.orders[: len(stored.orders)] == stored.orders
    assert final.trades == []  # neither close was ever traded
    assert (final.orders, final.trades, final.bars) == (want.orders, want.trades, want.bars)
    assert rig.orders.writes() == []


def test_ac_52_a_signal_run_resumed_after_an_outage_holds_what_it_stored(rig: Rig) -> None:
    script = {
        utc(2025, 1, 6, 9, 2): [lambda c: c.buy()],
        utc(2025, 1, 6, 9, 5): [lambda c: c.close()],  # closed while the terminal was down
        utc(2025, 1, 6, 9, 11): [lambda c: c.buy_limit(1.09)],
    }
    outage = (utc(2025, 1, 6, 9, 3, 30), utc(2025, 1, 6, 9, 6, 30))
    reference = Rig()
    reference.stop_at = utc(2025, 1, 6, 9, 14)
    reference.down(*outage)
    reference.go(calls(script), mode="signal")
    want = reference.runs.last(RUN_ID)

    rig.down(*outage)
    strategy = calls(script)
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 9, 30), mode="signal")
    stored = rig.runs.last(RUN_ID)
    rig.stop_at = utc(2025, 1, 6, 9, 14)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 9, 30), mode="signal")
    assert end.status == "stopped"
    final = rig.runs.last(RUN_ID)
    assert final.orders[: len(stored.orders)] == stored.orders
    assert final.trades == []
    assert (final.orders, final.trades, final.bars) == (want.orders, want.trades, want.bars)


# AC-22: a resumed live run's account counts the trades it closed before the restart


def long_rig() -> Rig:
    """A rig whose terminal serves bars until 10:30, polled every 30 s."""
    terminal = LiveTerminal(
        specs_by_symbol={"EURUSD": spec_values(), "EURGBP": spec_values()},
        series={("EURUSD", M1): minutes(utc(2025, 1, 6, 8), utc(2025, 1, 6, 10, 30))},
    )
    return Rig(terminal=terminal, poll=30.0)


def test_ac_22_a_resumed_live_run_counts_the_trades_it_closed_before_the_restart() -> None:
    balances: list[float] = []
    script = {
        utc(2025, 1, 6, 9, 2): [lambda c: c.buy()],
        utc(2025, 1, 6, 9, 4): [lambda c: c.close()],
        utc(2025, 1, 6, 10, 14): [lambda c: balances.append(c.account.balance)],
    }
    reference = long_rig()
    reference.stop_at = utc(2025, 1, 6, 10, 15)
    reference.go(calls(script))

    rig = long_rig()
    rig.stop_at = utc(2025, 1, 6, 10, 15)
    strategy = calls(script)
    rig.start(strategy, crash_at=utc(2025, 1, 6, 10, 12))
    (trade,) = rig.runs.last(RUN_ID).trades
    assert trade.exit_time < utc(2025, 1, 6, 10, 12) - timedelta(hours=1)  # its deals aren't read
    rig.resume(strategy, utc(2025, 1, 6, 10, 12, 30))
    balance = rig.request("live").config.account_settings().balance
    assert balances == [pytest.approx(balance + trade.usd)] * 2


def test_ac_22_a_resumed_live_run_counts_a_stray_fill_it_closed_before_the_restart() -> None:
    """A sell of the run's magic against its long position is closed at once (AC-19); its P&L
    stays in the balance after a restart whose deal read no longer reaches it."""
    balances: list[float] = []
    script = {
        utc(2025, 1, 6, 9, 2): [lambda c: c.buy()],
        utc(2025, 1, 6, 9, 4): [lambda c: c.close()],
        utc(2025, 1, 6, 10, 14): [lambda c: balances.append(c.account.balance)],
    }

    def rig_with_stray() -> Rig:
        r = long_rig()
        r.stop_at = utc(2025, 1, 6, 10, 15)
        r.at_time.append(
            (utc(2025, 1, 6, 9, 3), lambda: r.orders.open_by_hand("sell", 0.1, magic=7))
        )
        return r

    reference = rig_with_stray()
    reference.go(calls(script))
    rig = rig_with_stray()
    strategy = calls(script)
    rig.start(strategy, crash_at=utc(2025, 1, 6, 10, 12))
    rig.resume(strategy, utc(2025, 1, 6, 10, 12, 30))
    (trade,) = rig.runs.last(RUN_ID).trades
    balance = rig.request("live").config.account_settings().balance
    assert reference.orders.open_positions == rig.orders.open_positions == []
    assert balances[0] != pytest.approx(balance + trade.usd)  # the stray's P&L counts
    assert balances == [pytest.approx(balances[0])] * 2


def test_ac_19_a_stray_fill_mt5_would_not_close_is_not_adopted_after_a_restart(rig: Rig) -> None:
    """A sell of the run's magic against its long position, whose close MT5 refuses, stays open
    on MT5; the strategy closes its long, so it is flat when the run resumes, and the stray
    must not become the run's position then. It is still the run's (AC-26): the stop tries to
    close it and names it as left (AC-32)."""

    def stray() -> None:
        p = rig.orders.open_by_hand("sell", 0.1, magic=7)
        rig.orders.refuse_ticket[p["ticket"]] = (10018, "Market closed")

    rig.at_time.append((utc(2025, 1, 6, 9, 3), stray))
    strategy = calls({utc(2025, 1, 6, 9, 2): [lambda c: c.buy()], utc(2025, 1, 6, 9, 4): [
        lambda c: c.close()
    ]})  # fmt: skip
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 6, 30))
    (left,) = rig.orders.open_positions
    assert left["side"] == "sell" and left["magic"] == 7
    rig.stop_at = utc(2025, 1, 6, 9, 12)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "stopped"
    assert end.left == [
        Left("position", left["ticket"], "sell", 0.1, left["price_open"], None, None,
             "MT5 10018: Market closed")
    ]  # fmt: skip
    after = [side for t, _, side in strategy.made[-1].seen if t > utc(2025, 1, 6, 9, 10)]  # type: ignore[attr-defined]
    assert after and set(after) == {None}
    final = rig.runs.last(RUN_ID)
    assert len(final.trades) == 1 and final.trades[0].direction == 1
    assert rig.orders.open_positions == [left]  # MT5 refused its close to the end
    (row,) = [r for r in final.log if str(left["ticket"]) in r.message]
    assert row.level == "warning" and "not closed: MT5 10018: Market closed" in row.message


@pytest.mark.parametrize("how", ["refused", "raised"])
@pytest.mark.parametrize("refused", ["modify", "cancel"])
def test_ac_37_an_order_whose_change_or_cancel_mt5_refused_keeps_its_id_after_a_restart(
    rig: Rig, refused: str, how: str
) -> None:
    """MT5 refuses the strategy's change or cancel of its pending order, or the terminal raises
    at it, and the order stays on MT5: the resumed run takes it as the stored order, not as a
    new one it adopts (spec 6.10)."""

    def touch(c: Context) -> None:
        for o in c.orders:
            if refused == "modify":
                c.change(o.id, price=1.089)
            else:
                c.cancel(o.id)

    if how == "refused":
        rig.orders.refuse[refused] = (10018, "Market closed")
        reason = "MT5 10018: Market closed"
    else:
        rig.orders.fail[refused] = Mt5Unavailable("the bridge did not answer")
        reason = "not sent: the bridge did not answer"
    strategy = calls(
        {utc(2025, 1, 6, 9, 2): [lambda c: c.buy_limit(1.09)], utc(2025, 1, 6, 9, 3): [touch]}
    )
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    stored = rig.runs.last(RUN_ID)
    (placed,) = [e for e in stored.orders if e.event == "placed"]
    mine = [(e.event, e.reason) for e in stored.orders if e.order_id == placed.order_id]
    assert mine == [("placed", None), ("rejected", reason)]
    rig.stop_at = utc(2025, 1, 6, 9, 12)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "stopped" and end.left == []
    final = rig.runs.last(RUN_ID)
    new = [e for e in final.orders[len(stored.orders) :] if e.order_id is not None]
    assert [(e.order_id, e.event, e.price, e.reason) for e in new] == [
        (placed.order_id, "cancelled", 1.09, "end_of_run")
    ]


def test_ac_37_a_pending_order_whose_placement_mt5_refused_is_not_cancelled_after_a_restart(
    rig: Rig,
) -> None:
    """The order was never on MT5, so the resumed run does not find it gone (spec 6.10)."""
    rig.orders.refuse["place"] = (10018, "Market closed")
    strategy = calls({utc(2025, 1, 6, 9, 2): [lambda c: c.buy_limit(1.09)]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    stored = rig.runs.last(RUN_ID)
    assert [(e.event, e.reason) for e in stored.orders] == [
        ("placed", None),
        ("rejected", "MT5 10018: Market closed"),
    ]
    rig.stop_at = utc(2025, 1, 6, 9, 12)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "stopped" and end.left == []
    assert rig.runs.last(RUN_ID).orders == stored.orders


def test_ac_37_an_order_filled_before_its_cancel_was_dropped_stays_filled_after_a_restart(
    rig: Rig,
) -> None:
    """MT5 fills the pending order as the strategy cancels it, in a step whose second placement
    raises: the cancel, never sent, leaves no event, and the resumed run does not record the
    filled order cancelled (spec 6.10)."""
    found: list[int] = []

    def cancel_as_it_fills(c: Context) -> None:
        if found:  # the resumed run replays the step with no order
            return
        (lim,) = c.orders
        found.append(lim.id)
        rig.orders.fill(rig.orders.pending_orders[0]["ticket"])
        rig.orders.fail["place"] = Mt5Unavailable("the bridge did not answer")
        c.buy()
        c.buy_limit(1.08)
        c.cancel(lim.id)

    strategy = calls({
        utc(2025, 1, 6, 9, 2): [lambda c: c.buy_limit(1.09)],
        utc(2025, 1, 6, 9, 3): [cancel_as_it_fills],
    })  # fmt: skip
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    stored = rig.runs.last(RUN_ID)
    mine = [e.event for e in stored.orders if e.order_id == found[0]]
    assert mine == ["placed", "filled"]
    assert len(rig.orders.open_positions) == 2
    rig.stop_at = utc(2025, 1, 6, 9, 12)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "stopped" and end.left == []
    final = rig.runs.last(RUN_ID)
    assert final.orders[: len(stored.orders)] == stored.orders
    assert [e.event for e in final.orders if e.order_id == found[0]] == ["placed", "filled"]
    assert not [e for e in final.orders if e.reason == "external"]


# AC-38: a poll whose MT5 read fails stores nothing past the last read that answered


def test_ac_38_a_poll_whose_mt5_read_fails_stores_nothing_past_the_last_read(rig: Rig) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    rig.down(utc(2025, 1, 6, 9, 3, 30), utc(2025, 1, 6, 9, 8), bars=False)

    def by_hand() -> None:  # MT5 closes the position while the run can't read it
        rig.orders.close_by_hand(rig.orders.open_positions[0]["ticket"], 1.1009)

    rig.at_time.append((utc(2025, 1, 6, 9, 5), by_hand))
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 6, 30))
    stored = rig.runs.last(RUN_ID)
    assert stored.bars[M1][-1].time_utc + MINUTE <= utc(2025, 1, 6, 9, 3, 30)
    rig.stop_at = utc(2025, 1, 6, 9, 12)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert end.status == "stopped"
    final = rig.runs.last(RUN_ID)
    closed = [e for e in final.orders if e.type == "position" and e.reason == "external"]
    assert [(e.time, e.fill_price) for e in closed] == [(utc(2025, 1, 6, 9, 5), 1.1009)]
    assert [t.exit_time for t in final.trades] == [utc(2025, 1, 6, 9, 5)]


# AC-33: a run whose folder ended is never resumed; one that can't resume is sealed failed


def test_ac_33_a_resume_of_a_run_whose_folder_ended_changes_nothing(rig: Rig) -> None:
    """The process was killed after it sealed the folder and before it ended the run's row."""
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    rig.stop_at = utc(2025, 1, 6, 9, 6)
    rig.go(strategy)
    writes, events = len(rig.runs.writes[RUN_ID]), list(rig.events.stored)
    calls_ = list(rig.orders.calls)
    end = rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    sealed = rig.runs.sealed[RUN_ID]
    assert (end.status, end.error, end.left) == ("stopped", None, [])
    assert end.ended_utc == datetime.fromisoformat(sealed["live"]["ended_utc"])
    assert stored_end(sealed) == end
    assert len(rig.runs.writes[RUN_ID]) == writes and rig.events.stored == events
    assert rig.orders.calls == calls_


def test_a_run_that_cannot_resume_is_sealed_failed_with_its_error(rig: Rig) -> None:
    strategy = scripted({utc(2025, 1, 6, 9, 2): ["buy"]})
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    writes = len(rig.runs.writes[RUN_ID])
    error, t = "the run's config is not valid: boom", utc(2025, 1, 6, 9, 10)
    stored = rig.runs.load(RUN_ID)
    assert stored_end(stored.record) is None
    end = fail_stored(stored, RUN_ID, error, runs=rig.runs, index=rig.index, now=t)
    assert (end.status, end.error, end.ended_utc) == ("failed", error, t)
    sealed = rig.runs.sealed[RUN_ID]
    assert (sealed["status"], sealed["live"]["ended"], sealed["live"]["error"]) == (
        "failed", "error", error,
    )  # fmt: skip
    assert sealed["live"]["ended_utc"] == "2025-01-06T09:10:00Z"
    assert stored_end(sealed) == end
    row = rig.index.rows[RUN_ID]
    assert (row.run_status, row.trades) == ("failed", stored.metrics["trades"])  # type: ignore[attr-defined]
    assert len(rig.runs.writes[RUN_ID]) == writes  # only the record, by the seal
