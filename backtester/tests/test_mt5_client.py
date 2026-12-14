import socket
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from conftest import RunningBridge
from fakes import MemoryClient

from backtester.adapters.mt5.client import BridgeClient, Mt5, Mt5Error
from backtester.domain.market.broker import Bar, BrokerProfile, Tick

PROFILE = BrokerProfile.model_validate(
    {
        "id": "test",
        "mt5_server": "MetaQuotes-Demo",
        "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
        "symbols": {"EURUSD": "EURUSD.r", "XAUUSD": "XAUUSD"},
        "demo_expiry": {"rule": "r", "source": "s"},
    }
)


def server_seconds(year: int, month: int, day: int, hour: int, minute: int = 0) -> int:
    """A server wall time as the package gives it: seconds counted as if UTC."""
    return int(datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp())


def rate(t: int, close: float = 1.15) -> dict:
    return {
        "time": t,
        "open": 1.1,
        "high": 1.2,
        "low": 1.0,
        "close": close,
        "tick_volume": 7,
        "spread": 3,
        "real_volume": 0,
    }


@pytest.fixture
def mt5(bridge: RunningBridge) -> Mt5:
    bridge.fake.symbols["EURUSD.r"] = bridge.fake.symbols.pop("EURUSD")
    # In process, no socket; the HTTP client itself is tested by the `slow` tests below.
    return Mt5(MemoryClient(bridge.bridge), PROFILE)  # type: ignore[arg-type]


# AC-12, AC-14, AC-15


@pytest.mark.parametrize("tf", ["M1", "M5", "M15", "M30", "H1", "H4", "D1"])
def test_bars_in_utc_and_ordered(bridge: RunningBridge, mt5: Mt5, tf: str) -> None:
    summer = server_seconds(2026, 7, 1, 12)  # EEST, +3
    bridge.fake.rates["EURUSD.r"] = [rate(summer + 60, close=2.0), rate(summer, close=1.5)]

    bars = mt5.bars(
        "EURUSD",
        tf,
        datetime(2026, 7, 1, 9, 0, tzinfo=UTC),
        datetime(2026, 7, 1, 10, 0, tzinfo=UTC),
    )

    assert bars == [
        Bar(datetime(2026, 7, 1, 9, 0, tzinfo=UTC), 1.1, 1.2, 1.0, 1.5, 7, 3),
        Bar(datetime(2026, 7, 1, 9, 1, tzinfo=UTC), 1.1, 1.2, 1.0, 2.0, 7, 3),
    ]
    [call] = [c for c in bridge.fake.calls if c.name == "copy_rates_range"]
    assert call.args[0] == "EURUSD.r"  # AC-15
    assert call.args[1] == getattr(bridge.fake, f"TIMEFRAME_{tf}")
    # The request range went out as server time: 09:00 UTC is 12:00 on the server.
    assert call.args[2].timestamp() == summer


def test_bars_in_winter_use_the_winter_offset(bridge: RunningBridge, mt5: Mt5) -> None:
    winter = server_seconds(2026, 1, 15, 12)  # EET, +2
    bridge.fake.rates["EURUSD.r"] = [rate(winter)]

    [bar] = mt5.bars(
        "EURUSD",
        "H1",
        datetime(2026, 1, 15, 10, 0, tzinfo=UTC),
        datetime(2026, 1, 15, 11, 0, tzinfo=UTC),
    )

    assert bar.time_utc == datetime(2026, 1, 15, 10, 0, tzinfo=UTC)


# AC-13


def test_ticks_in_utc_to_the_ms_and_ordered(bridge: RunningBridge, mt5: Mt5) -> None:
    base = server_seconds(2026, 7, 1, 12) * 1000
    bridge.fake.ticks["EURUSD.r"] = [
        {"time_msc": base + 1500, "bid": 1.2, "ask": 1.3},
        {"time_msc": base + 7, "bid": 1.1, "ask": 0.0},
    ]

    ticks = mt5.ticks(
        "EURUSD",
        datetime(2026, 7, 1, 9, 0, tzinfo=UTC),
        datetime(2026, 7, 1, 9, 0, 2, tzinfo=UTC),
    )

    start = datetime(2026, 7, 1, 9, 0, tzinfo=UTC)
    assert ticks == [
        Tick(start + timedelta(milliseconds=7), 1.1, 0.0),
        Tick(start + timedelta(milliseconds=1500), 1.2, 1.3),
    ]
    [call] = [c for c in bridge.fake.calls if c.name == "copy_ticks_range"]
    assert call.args[0] == "EURUSD.r"


def test_symbol_missing_from_profile(mt5: Mt5) -> None:
    with pytest.raises(Mt5Error, match="GBPUSD is not in broker profile test"):
        mt5.ticks("GBPUSD", datetime(2026, 7, 1, tzinfo=UTC), datetime(2026, 7, 1, tzinfo=UTC))


def test_symbols_use_broker_names(bridge: RunningBridge, mt5: Mt5) -> None:
    result = mt5.symbols(["EURUSD", "XAUUSD"])

    assert [(s["symbol"], s["name"], s["known"]) for s in result] == [
        ("EURUSD", "EURUSD.r", True),
        ("XAUUSD", "XAUUSD", True),
    ]


def test_open_positions_and_close_use_broker_names(bridge: RunningBridge, mt5: Mt5) -> None:
    opened = mt5.open("EURUSD", "buy", 0.01, 990001, "bt-smoke")

    assert opened["retcode"] == 10009
    [position] = mt5.positions("EURUSD")
    assert position["symbol"] == "EURUSD.r"
    assert position["ticket"] == opened["order"]
    assert mt5.close(opened["order"])["retcode"] == 10009
    assert mt5.positions() == []


def test_orders_deals_and_stops_use_plain_symbols_and_utc(bridge: RunningBridge, mt5: Mt5) -> None:
    expires = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
    placed = mt5.place("EURUSD", "limit", "buy", 0.01, 1.09, 1.08, 1.12, expires, 7, "run")
    opened = mt5.open("EURUSD", "sell", 0.02, 7, "run", sl=1.12, tp=1.08)

    assert placed["retcode"] == opened["retcode"] == 10009
    [order] = mt5.orders(7)
    assert (order["symbol"], order["type"], order["side"]) == ("EURUSD", "limit", "buy")
    # Athens in July is UTC+3 and the fake stores the server seconds as sent.
    assert order["expires_utc"] == expires
    assert mt5.orders(8) == []
    [position] = mt5.positions("EURUSD")
    assert (position["side"], position["sl"], position["tp"]) == ("sell", 1.12, 1.08)
    assert mt5.stops(position["ticket"], 1.11, 1.07)["retcode"] == 10009
    assert mt5.modify(order["ticket"], 1.095, 1.085, 1.125, None)["retcode"] == 10009
    assert mt5.close(position["ticket"], 0.01)["retcode"] == 10009
    [position] = mt5.positions("EURUSD")
    assert (position["volume"], position["sl"]) == (0.01, 1.11)
    [deal_in, deal_out] = mt5.deals(
        7, datetime(2026, 1, 1, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=UTC)
    )
    assert (deal_in["entry"], deal_in["side"], deal_out["entry"], deal_out["side"]) == (
        "in",
        "sell",
        "out",
        "buy",
    )
    assert mt5.cancel(order["ticket"])["retcode"] == 10009
    assert mt5.orders(7) == []


def test_account(mt5: Mt5) -> None:
    assert mt5.account()["server"] == "MetaQuotes-Demo"


@pytest.mark.slow
def test_bridge_error_text_is_raised(bridge: RunningBridge) -> None:
    client = BridgeClient(bridge.url)

    with pytest.raises(Mt5Error, match="^unknown operation: nope$"):
        client.call("nope")


@pytest.mark.slow
def test_bridge_error_text_is_one_clean_line(bridge: RunningBridge) -> None:
    client = BridgeClient(bridge.url)

    with pytest.raises(Mt5Error) as e:
        client.call("bars", {"symbol": "BAD\u0007NAME", "timeframe": "M1", "from": 0, "to": 0})

    assert "\u0007" not in str(e.value)


# AC-18


@pytest.mark.slow
def test_closed_port_is_unavailable() -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    with pytest.raises(Mt5Error, match=f"^MT5 bridge unavailable at 127.0.0.1:{port}$"):
        BridgeClient(f"http://127.0.0.1:{port}").call("health")


def test_unknown_host_is_unavailable() -> None:
    with pytest.raises(Mt5Error, match="^MT5 bridge unavailable at mt5.invalid:8100$"):
        BridgeClient("http://mt5.invalid:8100").call("health")


def test_default_timeouts() -> None:
    client = BridgeClient("http://mt5:8100")

    assert client.connect_timeout == 10
    assert {op: client.read_timeout(op) for op in ("bars", "ticks", "open", "close")} == {
        "bars": 60,
        "ticks": 60,
        "open": 30,
        "close": 30,
    }
    for op in ("health", "account", "symbols", "positions"):
        assert client.read_timeout(op) == 10


# AC-19


@pytest.fixture
def silent_server() -> Iterator[str]:
    """Accepts connections and never answers."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    accepted: list[socket.socket] = []
    stop = threading.Event()

    def accept() -> None:
        listener.settimeout(0.05)
        while not stop.is_set():
            try:
                accepted.append(listener.accept()[0])
            except TimeoutError:
                pass

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    stop.set()
    thread.join()
    for conn in accepted:
        conn.close()
    listener.close()


@pytest.mark.slow
@pytest.mark.parametrize("op", ["bars", "account"])
def test_no_answer_is_a_timeout(silent_server: str, op: str) -> None:
    client = BridgeClient(silent_server, read_timeouts={op: 0.2})

    with pytest.raises(Mt5Error, match=f"^MT5 bridge timeout: {op} after 0.2 s$"):
        client.call(op)


def test_timeout_message_shows_whole_seconds() -> None:
    assert BridgeClient.timeout_text("bars", 60.0) == "MT5 bridge timeout: bars after 60 s"
