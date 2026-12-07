"""`Mt5Terminal` through the real bridge around `FakeMt5` (B1-walking-skeleton AC-14, 6.11)."""

import math
from datetime import UTC, datetime

import pytest
from conftest import RunningBridge

from backtester.adapters.mt5.client import BridgeClient, Mt5, Mt5Error
from backtester.adapters.mt5.terminal import BadBar, Mt5Terminal
from backtester.domain.market.broker import BrokerProfile
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.timeframe import Timeframe

PROFILE = BrokerProfile.model_validate(
    {
        "id": "test",
        "mt5_server": "MetaQuotes-Demo",
        "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
        "symbols": {"EURUSD": "EURUSD", "XAUUSD": "XAUUSD", "GBPUSD": "GBPUSD.x"},
        "demo_expiry": {"rule": "r", "source": "s"},
    }
)
# 2025-01-06 10:00 server (EET) = 08:00 UTC.
SERVER_T = int(datetime(2025, 1, 6, 10, tzinfo=UTC).timestamp())
UTC_T = datetime(2025, 1, 6, 8, tzinfo=UTC)


def rate(t: int, close: float = 1.15) -> dict:
    return {"time": t, "open": 1.1, "high": 1.2, "low": 1.0, "close": close} | {
        "tick_volume": 7,
        "spread": 3,
    }


@pytest.fixture
def terminal(bridge: RunningBridge) -> Mt5Terminal:
    return Mt5Terminal(Mt5(BridgeClient(bridge.url), PROFILE))


def test_account(terminal: Mt5Terminal) -> None:
    assert terminal.account() == (5012345, "MetaQuotes-Demo")


def test_account_server_is_cleaned(terminal: Mt5Terminal, bridge: RunningBridge) -> None:
    bridge.fake.server = "Meta\x1bQuotes-Demo\n"
    assert terminal.account() == (5012345, "MetaQuotes-Demo")


# AC-14, AC-16


def test_instrument(terminal: Mt5Terminal, bridge: RunningBridge) -> None:
    assert terminal.instrument("EURUSD") == Instrument("EURUSD", 5, 100_000.0, "USD")
    assert terminal.instrument("XAUUSD") == Instrument("XAUUSD", 2, 100.0, "USD")
    assert bridge.fake.count("symbol_info") == 2


def test_unknown_symbol(terminal: Mt5Terminal) -> None:
    with pytest.raises(Mt5Error) as e:
        terminal.instrument("GBPUSD")
    assert str(e.value) == "unknown symbol: GBPUSD.x"


# 6.11


def test_bars_in_utc(terminal: Mt5Terminal, bridge: RunningBridge) -> None:
    bridge.fake.rates["EURUSD"] = [rate(SERVER_T), rate(SERVER_T + 3600, close=1.16)]
    bars = terminal.bars("EURUSD", Timeframe.H1, UTC_T, datetime(2025, 1, 6, 9, tzinfo=UTC))
    assert [(b.time_utc, b.close) for b in bars] == [
        (UTC_T, 1.15),
        (datetime(2025, 1, 6, 9, tzinfo=UTC), 1.16),
    ]


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_non_finite_price_is_a_bad_bar(
    terminal: Mt5Terminal, bridge: RunningBridge, bad: float
) -> None:
    bridge.fake.rates["EURUSD"] = [rate(SERVER_T - 3600), rate(SERVER_T, close=bad)]
    with pytest.raises(BadBar) as e:
        terminal.bars("EURUSD", Timeframe.H1, datetime(2025, 1, 6, tzinfo=UTC), UTC_T)
    assert (e.value.symbol, e.value.tf, e.value.time_utc) == ("EURUSD", Timeframe.H1, UTC_T)
