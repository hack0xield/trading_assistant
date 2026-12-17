"""`LiveBroker` on `Mt5` over the real bridge around a `FakeMt5`, in process with no socket
(B3-live-runner AC-14, AC-25, D-3)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from conftest import RunningBridge
from fakes import Clock, MemoryClient

from backtester.adapters.mt5.client import Mt5
from backtester.app.live_broker import LiveBroker
from backtester.domain.execution.broker import PositionInfo
from backtester.domain.execution.costs import AccountSettings
from backtester.domain.market.broker import BrokerProfile
from backtester.domain.market.instrument import Instrument

PROFILE = BrokerProfile.model_validate(
    {
        "id": "test",
        "mt5_server": "MetaQuotes-Demo",
        "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
        "symbols": {"EURUSD": "EURUSD.r"},
        "demo_expiry": {"rule": "r", "source": "s"},
    }
)
EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
RUN_ID = "01JFQ2X3V4W5Y6Z7A8B9C0D1E2"
T0 = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)  # 12:00 on the server (EEST)


@pytest.fixture
def broker(bridge: RunningBridge) -> LiveBroker:
    fake = bridge.fake
    fake.symbols["EURUSD.r"] = fake.symbols.pop("EURUSD")
    fake.position_ticket_offset = 100  # a position's ticket is not its order's
    server_ms = int(datetime(2026, 7, 1, 12, 0, tzinfo=UTC).timestamp()) * 1000
    fake.last_tick_msc["EURUSD.r"] = server_ms  # the time of its deals
    mt5 = Mt5(MemoryClient(bridge.bridge), PROFILE)  # type: ignore[arg-type]
    clock = Clock(T0)
    return LiveBroker(mt5, EURUSD, 4242, RUN_ID, AccountSettings(10_000.0, 100), volume=0.1,
                      now=clock.now, sleep=clock.sleep)  # fmt: skip


def test_ac_14_a_market_order_opens_an_mt5_position_through_the_bridge(
    bridge: RunningBridge, broker: LiveBroker
) -> None:
    oid = broker.place("market", "buy", T0, volume=0.2, sl=1.09, tp=1.12)
    broker.sync(T0)

    [p] = bridge.fake.positions
    assert (p["symbol"], p["type"], p["volume"], p["sl"], p["tp"]) == (
        "EURUSD.r",
        bridge.fake.ORDER_TYPE_BUY,
        0.2,
        1.09,
        1.12,
    )
    assert broker.position == PositionInfo("long", 0.2, 1.1002, T0, 1.09, 1.12, 1)
    filled = broker.events[-1]
    assert (filled.order_id, filled.event, filled.fill_price, filled.time) == (
        oid,
        "filled",
        1.1002,
        T0,
    )


def test_ac_25_orders_and_positions_carry_the_run_magic_and_id_through_the_bridge(
    bridge: RunningBridge, broker: LiveBroker
) -> None:
    broker.place("market", "sell", T0)
    broker.place("limit", "sell", T0, price=1.11, expires=T0 + timedelta(hours=2))
    broker.sync(T0)

    sent = bridge.fake.sent_orders()
    assert [(r["magic"], r["comment"]) for r in sent] == [(4242, RUN_ID)] * 2
    stored = bridge.fake.positions + bridge.fake.orders
    assert [(x["magic"], x["comment"]) for x in stored] == [(4242, RUN_ID)] * 2
    assert broker.position is not None and broker.position.side == "short"
    assert [(o.type, o.price) for o in broker.pending] == [("limit", 1.11)]


def test_change_cancel_stops_partial_close_and_close_out_through_the_bridge(
    bridge: RunningBridge, broker: LiveBroker
) -> None:
    fake = bridge.fake
    lim = broker.place("limit", "buy", T0, price=1.095)
    broker.place("stop", "buy", T0, price=1.105)
    broker.place("market", "buy", T0, sl=1.09)
    broker.place("market", "buy", T0, volume=0.3)
    broker.sync(T0)
    assert [(p["volume"], p["sl"]) for p in fake.positions] == [(0.1, 1.09), (0.3, 1.09)]

    broker.on_bar(T0, 1.1, 1.1, 1.1, 1.1, 2)
    broker.change(lim, T0, price=1.094, tp=1.12)
    broker.cancel(broker.pending[1].id, T0)
    broker.set_stops(T0, 1.095, 1.115)
    broker.close(T0, volume=0.2)
    broker.sync(T0)

    [order] = fake.orders
    assert (order["price_open"], order["tp"]) == (1.094, 1.12)
    assert [(p["volume"], p["sl"], p["tp"]) for p in fake.positions] == [(0.2, 1.095, 1.115)]
    assert broker.position is not None and broker.position.volume == 0.2

    assert broker.close_out(keep_positions=False) == []
    assert fake.positions == [] and fake.orders == []
    [trade] = broker.trades
    assert (trade.volume, trade.exit_reason) == (0.4, "end_of_run")
