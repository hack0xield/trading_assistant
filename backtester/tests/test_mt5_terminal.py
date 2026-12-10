"""`Mt5Terminal` through the real bridge around `FakeMt5` (B1-walking-skeleton 6.11,
B1-reference-data AC-33, AC-51)."""

import math
from datetime import UTC, datetime

import pytest
from conftest import RunningBridge

from backtester.adapters.mt5.client import BridgeClient, Mt5, Mt5Error
from backtester.adapters.mt5.terminal import SPEC_KEYS, BadBar, Mt5Terminal
from backtester.domain.market.broker import BrokerProfile
from backtester.domain.market.timeframe import Timeframe

pytestmark = pytest.mark.slow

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


# B1-reference-data AC-33, AC-51


def test_specs(terminal: Mt5Terminal, bridge: RunningBridge) -> None:
    eurusd, xauusd = terminal.specs(["EURUSD", "XAUUSD"])
    assert eurusd["symbol"] == "EURUSD"
    assert (eurusd["digits"], eurusd["contract_size"], eurusd["currency_profit"]) == (
        5,
        100_000.0,
        "USD",
    )
    assert (xauusd["symbol"], xauusd["digits"], xauusd["contract_size"]) == ("XAUUSD", 2, 100.0)
    assert set(eurusd) == {"symbol", *SPEC_KEYS}
    assert bridge.fake.count("symbol_info") == 2


def test_specs_clean_broker_strings(terminal: Mt5Terminal, bridge: RunningBridge) -> None:
    bridge.fake.symbols["EURUSD"] |= {"currency_margin": "E\u200eUR"}
    [eurusd] = terminal.specs(["EURUSD"])
    assert eurusd["currency_margin"] == "EUR"


def test_unknown_symbol(terminal: Mt5Terminal) -> None:
    with pytest.raises(Mt5Error) as e:
        terminal.specs(["EURUSD", "GBPUSD"])
    assert str(e.value) == "unknown symbol: GBPUSD.x"


# B1-reference-data AC-54

UNEXPECTED = "MT5 bridge sent an unexpected answer: symbols"


def answer(bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch, result: object) -> None:
    monkeypatch.setattr(bridge.bridge, "_op_symbols", lambda args: result)


def entry(**drop: None) -> dict:
    """A known EURUSD entry with every field, minus those named."""
    full = {"name": "EURUSD", "known": True, "last_tick_msc": 1} | dict.fromkeys(SPEC_KEYS, 1)
    return {k: v for k, v in full.items() if k not in drop}


@pytest.mark.parametrize(
    "result",
    [
        {"name": "EURUSD"},  # an object, not a list
        "EURUSD",
        [],  # fewer entries than names
        [entry(), entry()],  # more entries than names
        ["EURUSD"],  # an entry that is not an object
        [entry(swap_long=None)],
        [entry(known=None)],
        [entry(name=None, known=None) | {"known": False}],
    ],
    ids=["object", "string", "none", "two", "not-object", "no-swap_long", "no-known", "no-name"],
)
def test_specs_unexpected_answer(
    terminal: Mt5Terminal, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch, result: object
) -> None:
    answer(bridge, monkeypatch, result)
    with pytest.raises(Mt5Error) as e:
        terminal.specs(["EURUSD"])
    assert str(e.value) == UNEXPECTED


def older_bridge(bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch) -> None:
    """A bridge older than the app: its `symbols` answer lacks the AC-32 properties (6.16)."""
    real = bridge.bridge._op_symbols
    kept = {"name", "known", "last_tick_msc", "digits"}

    def older(args: dict) -> list[dict]:
        return [{k: v for k, v in e.items() if k in kept} for e in real(args)]

    monkeypatch.setattr(bridge.bridge, "_op_symbols", older)


def test_specs_unexpected_answer_from_an_older_bridge(
    terminal: Mt5Terminal, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    older_bridge(bridge, monkeypatch)
    with pytest.raises(Mt5Error) as e:
        terminal.specs(["EURUSD", "XAUUSD"])
    assert str(e.value) == UNEXPECTED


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
