"""Live and signal runs in `hedging` mode (B1-independent-positions AC-37–AC-44, D-8, D-10).

`LiveBroker` runs on the in-memory hedging account of `fakes.FakeOrderTerminal`, whose position
tickets are their orders' plus 500. The whole runs use the live test rig (`test_live_run`,
`test_live_resume`: the run starts at 09:00:30 on Monday 2025-01-06; its first step that trades
is 09:01) with a step script that supports hedging."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import pytest
from fakes import Clock, FakeOrderTerminal, FakeTerminal, spec_values
from test_live_resume import CallScript, Rig
from test_live_run import RUN_ID, SERIES, START, WARMUP_FROM, utc
from test_replay import REPLAY_ID, run
from test_run_backtest import LOGIN, SERVER, Env

from backtester.app.backtest import Replay, RunRequest
from backtester.app.live import LiveRequest
from backtester.app.live_broker import LiveBroker
from backtester.domain.execution.broker import PositionInfo
from backtester.domain.execution.costs import AccountSettings
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.base import Context
from backtester.domain.strategy.config import parse_config

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
BROKER_RUN = "01JFQ2X3V4W5Y6Z7A8B9C0D1E2"
T0 = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
M1 = Timeframe.M1


def make(
    fake: FakeOrderTerminal | None = None, mode: str = "hedging"
) -> tuple[FakeOrderTerminal, LiveBroker]:
    fake = fake or FakeOrderTerminal(position_offset=500)
    clock = Clock(T0)
    account = AccountSettings(10_000.0, 100, mode)  # type: ignore[arg-type]
    broker = LiveBroker(fake, EURUSD, 7, BROKER_RUN, account, volume=0.1, now=clock.now,
                        sleep=clock.sleep)  # fmt: skip
    return fake, broker


def at(fake: FakeOrderTerminal, minutes: int) -> datetime:
    fake.time = T0 + minutes * MINUTE
    return fake.time


def ticket(fake: FakeOrderTerminal, side: str) -> int:
    (found,) = [p["ticket"] for p in fake.open_positions if p["side"] == side]
    return found


def two_positions() -> tuple[FakeOrderTerminal, LiveBroker, int, int]:
    """A long with tag `up` and a short with tag `down`, each on its own MT5 position."""
    fake, b = make()
    up = b.place("market", "buy", T0, sl=1.09, tp=1.12, tag="up")
    down = b.place("market", "sell", T0, volume=0.2, sl=1.11, tp=1.08, tag="down")
    b.sync(T0)
    return fake, b, up, down


# AC-37: each entry fill is a position of its own, on one MT5 position


def test_ip_ac37_each_entry_fill_is_its_own_position_on_its_own_mt5_position() -> None:
    fake, b, up, down = two_positions()
    on_mt5 = [(p["ticket"], p["side"], p["volume"], p["sl"], p["tp"]) for p in fake.open_positions]
    assert on_mt5 == [(5501, "buy", 0.1, 1.09, 1.12), (5503, "sell", 0.2, 1.11, 1.08)]
    assert b.position is None
    assert b.positions == [
        PositionInfo("long", 0.1, 1.1002, T0, 1.09, 1.12, up, "up"),
        PositionInfo("short", 0.2, 1.1, T0, 1.11, 1.08, down, "down"),
    ]
    fills = [
        (e.order_id, e.position_id, e.tag, e.fill_price) for e in b.events if e.event == "filled"
    ]
    assert fills == [(up, up, "up", 1.1002), (down, down, "down", 1.1)]
    assert b.tickets == [[5501, up, "up"], [5503, down, "down"]]
    assert [w[0] for w in fake.writes()] == ["open", "open"]  # nothing closed as against a position


def test_ip_ac37_a_pending_fill_keeps_its_own_stops_and_mt5_fill_price() -> None:
    fake, b, up, _ = two_positions()
    lim = b.place("limit", "buy", T0, price=1.099, tag="dip")
    b.sync(T0)
    (pending,) = fake.pending_orders
    fake.time = at(fake, 1)
    fake.fill(pending["ticket"], price=1.0989)
    b.sync(fake.time)
    assert b.positions[-1] == PositionInfo("long", 0.1, 1.0989, T0 + MINUTE, None, None, lim, "dip")
    assert b.positions[0] == PositionInfo("long", 0.1, 1.1002, T0, 1.09, 1.12, up, "up")


# AC-38: a close touches that position's MT5 position only


def test_ip_ac38_a_close_closes_that_volume_of_that_positions_mt5_position_only() -> None:
    fake, b, up, down = two_positions()
    before = len(fake.writes())
    part = b.close(at(fake, 1), volume=0.05, position=down)
    b.sync(fake.time)
    assert fake.writes()[before:] == [("close", 5503, 0.05)]
    assert [(p["ticket"], p["volume"]) for p in fake.open_positions] == [(5501, 0.1), (5503, 0.15)]
    assert [(p.id, p.volume) for p in b.positions] == [(up, 0.1), (down, 0.15)]
    filled = [e for e in b.events if e.order_id == part and e.event == "filled"]
    assert [(e.position_id, e.volume, e.fill_price) for e in filled] == [(down, 0.05, 1.1002)]
    assert b.trades == []

    whole = b.close(at(fake, 2), position=up)
    b.sync(fake.time)
    assert fake.writes()[-1] == ("close", 5501, None)
    (trade,) = b.trades
    assert (trade.position_id, trade.tag, trade.exit_reason, trade.exit_time) == (
        up, "up", "signal", T0 + 2 * MINUTE,
    )  # fmt: skip
    assert [p.id for p in b.positions] == [down]
    assert [e.position_id for e in b.events if e.order_id == whole] == [up, up]


def test_ip_ac38_a_close_of_a_position_mt5_closed_meanwhile_is_rejected_no_position() -> None:
    fake, b, up, down = two_positions()
    b.close(at(fake, 1), position=up)
    oid = b.close(fake.time, position=up)  # the first close takes it before this one is sent
    b.sync(fake.time)
    assert [w for w in fake.writes() if w[0] == "close"] == [("close", 5501, None)]
    rejected = [e for e in b.events if e.order_id == oid and e.event == "rejected"]
    assert [(e.reason, e.position_id) for e in rejected] == [("no_position", up)]
    assert [p.id for p in b.positions] == [down]
    with pytest.raises(ValueError, match="not an open position"):
        b.close(at(fake, 2), position=up)
    with pytest.raises(ValueError, match="position is needed"):
        b.close(at(fake, 2))


# AC-39: new stops go on that position's MT5 position only


def test_ip_ac39_set_stops_sets_that_positions_mt5_position_only() -> None:
    fake, b, up, down = two_positions()
    b.on_bar(T0, 1.1, 1.1, 1.1, 1.1, 2)
    before = len(fake.writes())
    b.set_stops(at(fake, 1), 1.105, 1.095, position=down)
    b.sync(fake.time)
    assert fake.writes()[before:] == [("stops", 5503, 1.105, 1.095)]
    held = {p["ticket"]: (p["sl"], p["tp"]) for p in fake.open_positions}
    assert held == {5501: (1.09, 1.12), 5503: (1.105, 1.095)}
    assert [(p.id, p.sl, p.tp) for p in b.positions] == [(up, 1.09, 1.12), (down, 1.105, 1.095)]
    changed = [e for e in b.events if e.type == "position"]
    assert [(e.event, e.position_id, e.tag, e.sl, e.tp) for e in changed] == [
        ("changed", down, "down", 1.105, 1.095)
    ]


def test_ip_ac39_stops_mt5_refuses_leave_those_mt5_holds() -> None:
    fake, b, up, down = two_positions()
    fake.refuse["stops"] = (10016, "Invalid stops")
    b.set_stops(at(fake, 1), 1.095, None, position=up)
    b.sync(fake.time)
    assert [(p.id, p.sl, p.tp) for p in b.positions] == [(up, 1.09, 1.12), (down, 1.11, 1.08)]
    (refused,) = [e for e in b.events if e.type == "position"]
    assert (refused.event, refused.position_id, refused.reason) == (
        "rejected", up, "MT5 10016: Invalid stops",
    )  # fmt: skip


# AC-40: MT5 closes one position; the others stay open


def test_ip_ac40_an_mt5_stop_loss_records_that_positions_trade_and_keeps_the_others() -> None:
    fake, b, up, down = two_positions()
    at(fake, 3)
    fake.hit(5503, "sl")
    b.sync(fake.time)
    (trade,) = b.trades
    assert (trade.position_id, trade.tag, trade.direction, trade.volume) == (down, "down", -1, 0.2)
    assert (trade.exit_reason, trade.exit_time, trade.exit_price) == ("stop_loss", fake.time, 1.11)
    # MT5's deals: (1.1 - 1.11) * 100,000 * 0.2 = -200, plus 2 x -0.6 commission
    assert (trade.usd, trade.commission) == (-201.2, -1.2)
    assert [p.id for p in b.positions] == [up]
    exits = [e for e in b.events if e.type == "position" and e.event == "filled"]
    assert [(e.position_id, e.reason, e.fill_price) for e in exits] == [(down, "stop_loss", 1.11)]

    at(fake, 4)
    fake.close_by_hand(5501)
    b.sync(fake.time)
    assert [(t.position_id, t.exit_reason) for t in b.trades] == [
        (down, "stop_loss"), (up, "signal"),
    ]  # fmt: skip
    assert b.positions == [] and fake.open_positions == []


def test_ip_ac40_a_position_gone_from_mt5_whose_close_never_shows_ends_and_keeps_the_others() -> (
    None
):
    fake, b = make()
    up = b.place("market", "buy", T0, tag="up")
    b.sync(T0)
    down = b.place("market", "sell", at(fake, 30), tag="down")
    b.sync(fake.time)
    (gone,) = [p for p in fake.open_positions if p["side"] == "buy"]
    fake.open_positions.remove(gone)  # no exit deal: MT5 never reports its close
    b.sync(at(fake, 31))
    b.sync(at(fake, 32))  # its close still has not shown: none is coming
    assert b.trades == []  # no deal gives its exit
    assert [p.id for p in b.positions] == [down]
    assert [(i, tag) for _, i, tag in b.tickets] == [(down, "down")]
    assert b.deals_from == T0 + 30 * MINUTE - timedelta(hours=1)
    # only the short's commission counts: -3.0 a lot on 0.1, and its spread -2.00
    assert b.account.equity == pytest.approx(10_000.0 - 0.3 - 2.0)
    fake.hit(ticket(fake, "sell"), "tp")
    b.sync(at(fake, 33))
    assert [(t.position_id, t.tag) for t in b.trades] == [(down, "down")]
    assert b.positions == [] and up not in [t.position_id for t in b.trades]


def test_ip_ac40_a_position_whose_exit_deal_shows_a_read_after_it_vanished_records_that_deal() -> (
    None
):
    fake, b, up, down = two_positions()
    at(fake, 31)
    fake.hit(5501, "sl")
    late = fake.history.pop()  # read N: MT5 no longer lists the long, its exit deal not yet
    b.sync(fake.time)
    assert b.trades == []
    fake.history.append(late)  # read N+1: the exit deal shows
    b.sync(at(fake, 32))
    (trade,) = b.trades
    assert (trade.position_id, trade.tag, trade.direction, trade.volume) == (up, "up", 1, 0.1)
    assert (trade.exit_reason, trade.exit_time, trade.exit_price) == (
        "stop_loss", T0 + 31 * MINUTE, 1.09,
    )  # fmt: skip
    # MT5's deals: (1.09 - 1.1002) * 100,000 * 0.1 = -102, plus 2 x -0.3 commission
    assert (trade.usd, trade.commission) == (-102.6, -0.6)
    assert b.positions == [PositionInfo("short", 0.2, 1.1, T0, 1.11, 1.08, down, "down")]
    assert [(p["ticket"], p["volume"]) for p in fake.open_positions] == [(5503, 0.2)]
    assert [(i, tag) for _, i, tag in b.tickets] == [(down, "down")]


def test_ip_ac40_the_account_counts_each_positions_floating_pnl() -> None:
    fake, b, _, _ = two_positions()
    # long 0.1 at 1.1002, bid 1.1: -2.00; short 0.2 at 1.1, ask 1.1002: -4.00; commissions -0.9
    account = b.account
    assert account.balance == 10_000.0
    assert account.equity == pytest.approx(10_000.0 - 6.9)


# AC-43: netting acts as B3-live-runner AC-16–AC-18 say


def test_ip_ac43_netting_keeps_one_net_position_and_closes_a_fill_against_it() -> None:
    fake, b = make(mode="netting")
    up = b.place("market", "buy", T0, sl=1.09)
    down = b.place("market", "sell", T0)
    b.sync(T0)
    assert [p.id for p in b.positions] == [up] and b.position is not None
    rejected = [e for e in b.events if e.order_id == down and e.event == "rejected"]
    assert [e.reason for e in rejected] == ["opposite_position"]
    assert [w[0] for w in fake.writes()] == ["open"]
    stray = fake.open_by_hand("sell", 0.1, magic=7)  # a fill against the net position
    b.sync(at(fake, 1))
    assert fake.writes()[-1] == ("close", stray["ticket"], None)  # closed at once (AC-19)
    assert all(e.position_id is None for e in b.events)

    fake2, h = make()
    h.place("market", "buy", T0, sl=1.09)
    h.place("market", "sell", T0)
    h.sync(T0)
    fake2.open_by_hand("sell", 0.1, magic=7)
    h.sync(at(fake2, 1))
    assert len(h.positions) == 3 and [w[0] for w in fake2.writes()] == ["open", "open"]


# AC-41, AC-42: a resumed broker keeps its positions' IDs and adopts an unknown one


def test_ip_ac41_ip_ac42_a_resumed_broker_keeps_ids_records_closes_and_adopts_new_ones() -> None:
    fake, first, up, down = two_positions()
    tickets = {t: (i, tag) for t, i, tag in first.tickets}
    cut = T0
    at(fake, 2)
    fake.hit(5503, "tp")  # while the run is down
    at(fake, 3)
    by_hand = fake.open_by_hand("buy", 0.3, magic=7)

    _, resumed = make(fake)
    resumed.resume_from(first.trades, first.events, cut, tickets=tickets)
    resumed.deals_from = T0 - timedelta(hours=1)
    resumed.sync(at(fake, 4))
    shown = [(p.id, p.tag, p.side, p.sl, p.tp) for p in resumed.positions]
    assert shown[0] == (up, "up", "long", 1.09, 1.12)
    (adopted,) = shown[1:]
    assert adopted[0] > max(up, down) and adopted[1:] == (None, "long", None, None)
    assert [t for t, *_ in resumed.tickets] == [5501, by_hand["ticket"]]
    (trade,) = resumed.trades
    assert (trade.position_id, trade.tag, trade.exit_reason) == (down, "down", "take_profit")
    assert (trade.exit_time, trade.exit_price, trade.initial_sl) == (T0 + 2 * MINUTE, 1.08, 1.11)
    new = resumed.place("market", "buy", fake.time)
    assert new > adopted[0]


# Whole runs on the live test rig


class Hedger(CallScript):
    """`CallScript` of a type that supports hedging; it notes how many positions each step saw,
    as `ctx.position` raises in hedging (B1-independent-positions AC-8)."""

    supports_hedging = True

    def on_step(self, ctx: Context, closed: object) -> None:
        self.seen.append((ctx.time, (), str(len(ctx.positions))))
        for call in self.script.get(ctx.time, []):  # type: ignore[arg-type]
            call(ctx)  # type: ignore[operator]


def hedged(script: dict) -> type[Hedger]:
    return type("Hedged", (Hedger,), {"script_for": script, "fail_at": None, "made": []})


@dataclass
class HedgeRig(Rig):
    """`Rig` whose run's config has `account.mode` `hedging`."""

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
            "account": {"mode": "hedging"},
            "params": {},
        } | (config or {})
        parsed = parse_config(data, {"step_script": Hedger})
        return LiveRequest(
            parsed.config,
            parsed.params,
            strategy or hedged({}),
            mode,  # type: ignore[arg-type]
            warmup_from,
            LOGIN,
            SERVER,
            name="eurusd_m1",
            signals=self.signals,
        )


def oldest(c: Context) -> int:
    return c.positions[0].id


def test_ip_ac37_ip_ac38_a_live_hedging_run_holds_two_positions_and_records_open_positions() -> (
    None
):
    script = {
        utc(2025, 1, 6, 9, 1): [
            lambda c: c.buy(sl=1.09, tp=1.12, tag="up"),
            lambda c: c.sell(sl=1.12, tp=1.09, tag="down"),
        ],
        utc(2025, 1, 6, 9, 3): [lambda c: c.close(position=oldest(c))],
    }
    rig = HedgeRig(stop_at=utc(2025, 1, 6, 9, 6))
    end = rig.go(hedged(script))
    assert end.status == "stopped" and end.left == []
    writes = rig.runs.writes[RUN_ID]
    both = next(
        w for w in writes if (w.record["live"].get("open_positions") or {}).get("count") == 2
    )
    (long_p,) = [p for p in rig.orders.history if p["entry"] == "in" and p["side"] == "buy"]
    v = long_p["volume"]
    # each pays one spread at the fake's fixed bid 1.1 / ask 1.1002 and -3.0 a lot commission
    assert both.record["live"]["open_positions"] == {
        "count": 2,
        "floating_usd": pytest.approx(2 * (-0.0002 * 100_000 * v) + 2 * (-3.0 * v)),
        "as_of": both.record["period"]["end_utc"],
    }
    assert both.record["live"]["position"] is None
    assert [i for _, i, _ in both.record["live"]["tickets"]] == [1, 2]
    one = writes[-2].record["live"]  # the last write while running: the short is left
    assert (one["open_positions"]["count"], [tag for *_, tag in one["tickets"]]) == (1, ["down"])
    final = rig.runs.last(RUN_ID)
    assert final.record["live"]["open_positions"] is None  # ended
    assert [(t.position_id, t.tag, t.exit_reason) for t in final.trades] == [
        (1, "up", "signal"), (2, "down", "end_of_run"),
    ]  # fmt: skip
    closes = [w for w in rig.orders.writes() if w[0] == "close"]
    assert [w[1] for w in closes] == [5001, 5003]  # each its own MT5 position
    # both open from the first fill; the long risks 1.1002 - 1.09, the short 1.12 - 1.1
    assert final.metrics["max_open_positions"] == 2
    assert final.metrics["peak_open_risk_usd"] == pytest.approx(round(0.0302 * 100_000 * v, 2))


def test_ip_ac41_ip_ac42_a_resumed_hedging_run_keeps_its_positions_ids_and_tags() -> None:
    seen: list[list[tuple]] = []
    script = {
        utc(2025, 1, 6, 9, 1): [
            lambda c: c.buy(sl=1.09, tag="up"),
            lambda c: c.sell(sl=1.105, tag="down"),
        ],
        utc(2025, 1, 6, 9, 12): [
            lambda c: seen.append([(p.id, p.tag, p.side, p.sl) for p in c.positions])
        ],
    }
    strategy = hedged(script)
    rig = HedgeRig()
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    stored = rig.runs.last(RUN_ID)
    assert [[t, i, tag] for t, i, tag in stored.record["live"]["tickets"]] == [
        [5001, 1, "up"], [5003, 2, "down"],
    ]  # fmt: skip
    rig.orders.time = utc(2025, 1, 6, 9, 6)  # while the service is down
    rig.orders.hit(5003, "sl")
    rig.orders.time = utc(2025, 1, 6, 9, 7)
    by_hand = rig.orders.open_by_hand("buy", 0.3, magic=7)
    rig.stop_at = utc(2025, 1, 6, 9, 14)
    rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))

    (shown,) = seen
    assert shown[0] == (1, "up", "long", 1.09)
    adopted = shown[1]
    assert adopted[0] > 2 and adopted[1:] == (None, "long", None)
    final = rig.runs.last(RUN_ID)
    assert final.orders[: len(stored.orders)] == stored.orders
    stop = [e for e in final.orders if e.type == "position" and e.reason == "stop_loss"]
    assert [(e.position_id, e.tag, e.time, e.fill_price) for e in stop] == [
        (2, "down", utc(2025, 1, 6, 9, 6), 1.105)
    ]
    by_id = {t.position_id: t for t in final.trades}
    assert (by_id[2].exit_reason, by_id[2].exit_time, by_id[2].exit_price) == (
        "stop_loss", utc(2025, 1, 6, 9, 6), 1.105,
    )  # fmt: skip
    assert (by_id[1].tag, by_id[1].exit_reason) == ("up", "end_of_run")
    assert (by_id[adopted[0]].tag, by_id[adopted[0]].entry_time) == (None, by_hand["time_utc"])
    filled = [e for e in final.orders if e.event == "filled" and e.position_id == 1]
    assert len([e for e in filled if e.type == "market"]) == 1  # its entry is not stored again


def test_ip_ac41_a_stored_pending_order_mt5_filled_while_down_opens_its_own_position() -> None:
    seen: list[list[tuple]] = []
    script = {
        utc(2025, 1, 6, 9, 1): [lambda c: c.buy_limit(1.099, tag="dip")],
        utc(2025, 1, 6, 9, 12): [lambda c: seen.append([(p.id, p.tag) for p in c.positions])],
    }
    strategy = hedged(script)
    rig = HedgeRig()
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    (placed,) = [e for e in rig.runs.last(RUN_ID).orders if e.event == "placed"]
    rig.orders.time = utc(2025, 1, 6, 9, 6)
    (pending,) = rig.orders.pending_orders
    rig.orders.fill(pending["ticket"])
    rig.stop_at = utc(2025, 1, 6, 9, 14)
    rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert seen == [[(placed.order_id, "dip")]]
    final = rig.runs.last(RUN_ID)
    fills = [e for e in final.orders if e.order_id == placed.order_id and e.event == "filled"]
    assert [(e.position_id, e.tag, e.time) for e in fills] == [
        (placed.order_id, "dip", utc(2025, 1, 6, 9, 6))
    ]
    (trade,) = final.trades
    assert (trade.position_id, trade.tag) == (placed.order_id, "dip")


def test_ip_ac41_a_stored_pending_order_mt5_fills_after_the_resume_keeps_its_id_and_tag() -> None:
    pending: list[list[tuple]] = []
    seen: list[list[tuple]] = []

    def stops(c: Context) -> None:
        seen.append([(p.id, p.tag) for p in c.positions])
        c.set_stops(sl=1.09, tp=None, position=c.positions[0].id)

    script = {
        utc(2025, 1, 6, 9, 1): [lambda c: c.buy_limit(1.099, tag="dip")],
        utc(2025, 1, 6, 9, 11): [lambda c: pending.append([(o.id, o.tag) for o in c.orders])],
        utc(2025, 1, 6, 9, 12): [stops],
    }
    strategy = hedged(script)
    rig = HedgeRig()
    rig.start(strategy, crash_at=utc(2025, 1, 6, 9, 4, 30))
    (placed,) = [e for e in rig.runs.last(RUN_ID).orders if e.event == "placed"]
    oid = placed.order_id

    def fill() -> None:  # after the resume's first read of MT5
        rig.orders.time = utc(2025, 1, 6, 9, 11, 30)
        (order,) = rig.orders.pending_orders
        rig.orders.fill(order["ticket"])

    rig.at_time.append((utc(2025, 1, 6, 9, 11, 30), fill))
    rig.stop_at = utc(2025, 1, 6, 9, 14)
    rig.resume(strategy, utc(2025, 1, 6, 9, 10, 30))
    assert pending == [[(oid, "dip")]]
    assert seen == [[(oid, "dip")]]
    held = [w.record["live"]["tickets"] for w in rig.runs.writes[RUN_ID]]
    assert [[i, tag] for t in held for _, i, tag in t] == [[oid, "dip"]] * len(
        [t for t in held if t]
    )
    final = rig.runs.last(RUN_ID)
    fills = [e for e in final.orders if e.event == "filled" and e.type == "limit"]
    assert [(e.order_id, e.position_id, e.tag) for e in fills] == [(oid, oid, "dip")]
    changed = [e for e in final.orders if e.type == "position" and e.event == "changed"]
    assert [(e.position_id, e.tag, e.sl) for e in changed] == [(oid, "dip", 1.09)]
    (trade,) = final.trades
    assert (trade.position_id, trade.tag, trade.exit_reason) == (oid, "dip", "end_of_run")


# AC-44: a signal run in hedging records what the engine records over the same bars


def test_ip_ac44_a_hedging_signal_run_records_the_engines_orders_fills_and_trades() -> None:
    def shorts_closed(c: Context) -> None:
        for p in c.positions:
            if p.side == "short":
                c.close(position=p.id)

    script = {
        utc(2025, 1, 6, 9, 2): [
            lambda c: c.buy(sl=1.0999, tag="a"),
            lambda c: c.sell(tag="b"),
        ],
        utc(2025, 1, 6, 9, 4): [shorts_closed],
        utc(2025, 1, 6, 9, 8): [lambda c: c.buy(tp=1.101, tag="c"), lambda c: c.sell(tag="d")],
        utc(2025, 1, 6, 9, 12): [shorts_closed],
    }
    rig = HedgeRig(stop_at=utc(2025, 1, 6, 9, 20))
    rig.go(hedged(script), mode="signal")
    running = [w.record["live"]["open_positions"] for w in rig.runs.writes[RUN_ID]]
    assert any(o is not None and o["count"] == 2 for o in running)
    record = rig.runs.record(RUN_ID)
    cutoff = datetime.fromisoformat(record["period"]["end_utc"])
    env = Env(
        terminal=FakeTerminal(
            specs_by_symbol={"EURUSD": spec_values(), "EURGBP": spec_values()},
            series={("EURUSD", M1): SERIES},
        ),
        catalog=rig.catalog,
        cache=rig.cache,
        datasets=rig.datasets,
    )
    parsed = parse_config(record["config"], {"step_script": Hedger})
    assert parsed.config.account.mode == "hedging"
    request = RunRequest(
        parsed.config,
        parsed.params,
        hedged(script),
        date.fromisoformat(record["live"]["warmup_from"]),
        date.fromisoformat(record["period"]["to"]),
        record["seed"],
        LOGIN,
        SERVER,
        name="eurusd_m1",
        replay=Replay(RUN_ID, START, cutoff),
    )
    run(env, request, now=utc(2025, 1, 6, 12))
    final, replay = rig.runs.last(RUN_ID), env.runs.runs[REPLAY_ID]
    trades = final.trades
    assert {(t.tag, t.exit_reason) for t in trades} >= {("a", "stop_loss"), ("b", "signal")}
    a, b = (next(t for t in trades if t.tag == tag) for tag in ("a", "b"))
    assert a.entry_time == b.entry_time < b.exit_time  # a long and a short open together
    assert all(t.position_id is not None for t in trades)
    assert [t for t in replay.trades if t.exit_reason != "end_of_run"] == trades
    assert [e for e in replay.orders if e.reason != "end_of_run"] == final.orders
