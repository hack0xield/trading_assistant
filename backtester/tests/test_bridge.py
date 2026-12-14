import io
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator

import bridge
import pytest
from fake_mt5 import (
    ACCOUNT_TRADE_MODE_CONTEST,
    ACCOUNT_TRADE_MODE_DEMO,
    ACCOUNT_TRADE_MODE_REAL,
    ORDER_FILLING_FOK,
    ORDER_FILLING_IOC,
    FakeMt5,
)

T0 = 1_782_900_000  # 2026-07-01 10:00:00 as server time counted as UTC


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Server:
    """The `Bridge` driven in this process through `Bridge.handle`: the status and body the HTTP
    handler would send, with no socket. `url` starts the HTTP server, for the few tests of the
    request body and of the server itself (they are `slow`)."""

    def __init__(self, fake: FakeMt5, clock: Clock, out: io.StringIO) -> None:
        self.fake, self.clock, self.out = fake, clock, out
        self.bridge = bridge.Bridge(fake, clock=clock, out=out)
        self._httpd: bridge.ThreadingHTTPServer | None = None

    @property
    def url(self) -> str:
        if self._httpd is None:
            self._httpd = bridge.make_server(self.bridge, "127.0.0.1", 0)
            thread = threading.Thread(target=self._httpd.serve_forever, args=(0.02,), daemon=True)
            thread.start()
        return f"http://127.0.0.1:{self._httpd.server_address[1]}"

    def close(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()

    def call(self, op: str, args: dict | None = None) -> tuple[int, dict]:
        try:
            result = self.bridge.handle(op, json.loads(json.dumps(args or {})))
        except bridge.BridgeError as e:
            return e.status, {"error": e.text}
        return 200, {"result": result}

    def log(self) -> list[dict]:
        return [json.loads(line) for line in self.out.getvalue().splitlines()]


@pytest.fixture
def fake() -> FakeMt5:
    return FakeMt5()


@pytest.fixture
def server(fake: FakeMt5) -> Iterator[Server]:
    s = Server(fake, Clock(), io.StringIO())
    assert s.bridge.watch() is False  # initialize() succeeds
    yield s
    s.close()


def rate(t: int) -> dict:
    return {
        "time": t,
        "open": 1.1,
        "high": 1.2,
        "low": 1.0,
        "close": 1.15,
        "tick_volume": 7,
        "spread": 3,
        "real_volume": 0,
    }


# AC-1


def test_unknown_operation(server: Server) -> None:
    assert server.call("order_send") == (404, {"error": "unknown operation: order_send"})


def test_allowed_operations() -> None:
    assert bridge.OPERATIONS == {
        "health",
        "account",
        "symbols",
        "bars",
        "ticks",
        "positions",
        "orders",
        "deals",
        "open",
        "close",
        "place",
        "modify",
        "cancel",
        "stops",
    }


# AC-3, AC-6


def test_health_while_connected(server: Server) -> None:
    status, body = server.call("health")

    assert status == 200
    assert body == {"result": {"connected": True, "server": "MetaQuotes-Demo", "build": 6380}}


def test_health_while_not_connected(server: Server, fake: FakeMt5) -> None:
    fake.connected = False

    assert server.call("health") == (
        200,
        {"result": {"connected": False, "server": "MetaQuotes-Demo", "build": 6380}},
    )


@pytest.mark.parametrize(
    ("op", "args"),
    [
        ("account", {}),
        ("symbols", {"names": ["EURUSD"]}),
        ("bars", {"symbol": "EURUSD", "timeframe": "M1", "from": T0, "to": T0 + 60}),
        ("ticks", {"symbol": "EURUSD", "from": T0, "to": T0 + 60}),
        ("positions", {}),
        ("open", {"symbol": "EURUSD", "side": "buy", "volume": 0.01, "magic": 1, "comment": "x"}),
        ("close", {"ticket": 5}),
    ],
)
def test_not_connected_for_every_operation_but_health(
    server: Server, fake: FakeMt5, op: str, args: dict
) -> None:
    fake.connected = False

    assert server.call(op, args) == (503, {"error": "MT5 not connected"})
    assert fake.count("order_send") == 0


# AC-4


@pytest.mark.slow
def test_calls_never_overlap(server: Server, fake: FakeMt5) -> None:
    fake.delay = 0.005
    fake.rates["EURUSD"] = [rate(T0 + 60 * i) for i in range(10)]
    results: list[int] = []

    def worker() -> None:
        status, _ = server.call(
            "bars", {"symbol": "EURUSD", "timeframe": "M1", "from": T0, "to": T0 + 600}
        )
        results.append(status)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results == [200] * 8
    calls = sorted(fake.calls, key=lambda c: c.start)
    assert len(calls) > 8
    for before, after in zip(calls, calls[1:], strict=False):
        assert after.start >= before.end


# AC-5


def test_open_refused_on_non_demo_account(server: Server, fake: FakeMt5) -> None:
    fake.trade_mode = ACCOUNT_TRADE_MODE_REAL

    status, body = server.call(
        "open", {"symbol": "EURUSD", "side": "buy", "volume": 0.01, "magic": 1, "comment": "x"}
    )

    assert (status, body) == (422, {"error": "not a demo account, no order placed"})
    assert fake.count("order_send") == 0


def test_open_on_demo_sends_a_market_buy(server: Server, fake: FakeMt5) -> None:
    status, body = server.call(
        "open",
        {"symbol": "EURUSD", "side": "buy", "volume": 0.01, "magic": 990001, "comment": "bt-smoke"},
    )

    assert status == 200
    assert body["result"]["retcode"] == 10009
    [request] = fake.sent_orders()
    assert request["symbol"] == "EURUSD"
    assert request["type"] == fake.ORDER_TYPE_BUY
    assert request["volume"] == 0.01
    assert request["magic"] == 990001
    assert request["comment"] == "bt-smoke"
    assert request["price"] == 1.1002  # the ask
    assert request["type_filling"] == ORDER_FILLING_FOK  # EURUSD's filling_mode is 1 (FOK)
    assert body["result"]["order"] == fake.positions[0]["ticket"]


def test_open_uses_ioc_when_fok_is_not_allowed(server: Server, fake: FakeMt5) -> None:
    server.call(
        "open", {"symbol": "XAUUSD", "side": "sell", "volume": 0.01, "magic": 1, "comment": "x"}
    )

    [request] = fake.sent_orders()
    assert request["type_filling"] == ORDER_FILLING_IOC
    assert request["type"] == fake.ORDER_TYPE_SELL
    assert request["price"] == 1.1  # the bid


def test_open_returns_the_broker_rejection(server: Server, fake: FakeMt5) -> None:
    fake.open_retcode = 10018

    status, body = server.call(
        "open", {"symbol": "EURUSD", "side": "buy", "volume": 0.01, "magic": 1, "comment": "x"}
    )

    assert (status, body) == (
        200,
        {"result": {"retcode": 10018, "comment": "Market closed", "order": 0}},
    )


def test_close_closes_only_that_ticket(server: Server, fake: FakeMt5) -> None:
    fake.positions = [
        {"ticket": 11, "symbol": "EURUSD", "type": 0, "volume": 0.1, "magic": 7, "comment": "a"},
        {"ticket": 12, "symbol": "EURUSD", "type": 0, "volume": 0.01, "magic": 1, "comment": "b"},
    ]

    status, body = server.call("close", {"ticket": 12})

    assert status == 200
    assert body["result"]["retcode"] == 10009
    [request] = fake.sent_orders()
    assert request["position"] == 12
    assert request["type"] == fake.ORDER_TYPE_SELL
    assert request["volume"] == 0.01
    assert [p["ticket"] for p in fake.positions] == [11]


def test_close_refused_on_non_demo_account(server: Server, fake: FakeMt5) -> None:
    fake.trade_mode = ACCOUNT_TRADE_MODE_REAL
    fake.positions = [
        {"ticket": 12, "symbol": "EURUSD", "type": 0, "volume": 0.01, "magic": 1, "comment": "b"}
    ]

    assert server.call("close", {"ticket": 12}) == (
        422,
        {"error": "not a demo account, no order placed"},
    )
    assert fake.count("order_send") == 0


def test_close_unknown_position(server: Server) -> None:
    assert server.call("close", {"ticket": 99}) == (400, {"error": "unknown position: 99"})


# B3-live-runner AC-42

TERMINAL_WRITES = {"order_send", "order_check"}
NOT_DEMO = (422, {"error": "not a demo account, no order placed"})


def _demo_position_and_pending_order(server: Server) -> tuple[int, int]:
    """A position (with stops) and a pending order of magic 7, made on the demo account through
    the bridge itself: their tickets."""
    status, _ = server.call(
        "open",
        {
            "symbol": "EURUSD",
            "side": "buy",
            "volume": 0.02,
            "magic": 7,
            "comment": "run",
            "sl": 1.09,
            "tp": 1.12,
        },
    )
    assert status == 200
    [position] = server.call("positions")[1]["result"]
    status, body = server.call(
        "place",
        {
            "symbol": "EURUSD",
            "type": "limit",
            "side": "buy",
            "volume": 0.01,
            "price": 1.09,
            "sl": 1.08,
            "tp": 1.12,
            "expires": T0 + 3600,
            "magic": 7,
            "comment": "run",
        },
    )
    assert status == 200
    assert body["result"]["retcode"] == 10009
    return position["ticket"], body["result"]["order"]


def _write_calls(position: int, order: int) -> dict[str, dict]:
    return {
        "open": {
            "symbol": "EURUSD",
            "side": "sell",
            "volume": 0.01,
            "magic": 7,
            "comment": "run",
            "sl": 1.12,
            "tp": 1.09,
        },
        "close": {"ticket": position, "volume": 0.01},
        "place": {
            "symbol": "EURUSD",
            "type": "stop",
            "side": "sell",
            "volume": 0.01,
            "price": 1.09,
            "sl": 1.1,
            "tp": 1.08,
            "expires": T0 + 3600,
            "magic": 7,
            "comment": "run",
        },
        "modify": {"ticket": order, "price": 1.095, "sl": 1.085, "tp": 1.125, "expires": T0 + 7200},
        "cancel": {"ticket": order},
        "stops": {"ticket": position, "sl": 1.095, "tp": 1.13},
    }


@pytest.mark.parametrize("trade_mode", [ACCOUNT_TRADE_MODE_REAL, ACCOUNT_TRADE_MODE_CONTEST])
@pytest.mark.parametrize("op", ["open", "close", "place", "modify", "cancel", "stops"])
def test_ac_42_every_order_write_refused_on_non_demo_account(
    server: Server, fake: FakeMt5, op: str, trade_mode: int
) -> None:
    position, order = _demo_position_and_pending_order(server)
    before = len(fake.calls)
    positions_before = server.call("positions")[1]["result"]
    orders_before = server.call("orders", {"magic": 7})[1]["result"]
    fake.trade_mode = trade_mode

    assert server.call(op, _write_calls(position, order)[op]) == NOT_DEMO

    assert not TERMINAL_WRITES & {c.name for c in fake.calls[before:]}
    fake.trade_mode = ACCOUNT_TRADE_MODE_DEMO
    assert server.call("positions")[1]["result"] == positions_before
    assert server.call("orders", {"magic": 7})[1]["result"] == orders_before


@pytest.mark.parametrize("op", ["open", "close", "place", "modify", "cancel", "stops"])
def test_ac_42_order_writes_reach_the_terminal_on_demo(
    server: Server, fake: FakeMt5, op: str
) -> None:
    position, order = _demo_position_and_pending_order(server)
    before = len(fake.calls)

    status, body = server.call(op, _write_calls(position, order)[op])

    assert status == 200
    assert body["result"]["retcode"] == 10009
    assert "order_send" in {c.name for c in fake.calls[before:]}


def test_ac_42_reads_still_answer_on_non_demo_account(server: Server, fake: FakeMt5) -> None:
    _demo_position_and_pending_order(server)
    fake.trade_mode = ACCOUNT_TRADE_MODE_REAL

    assert server.call("positions")[0] == 200
    assert server.call("orders", {"magic": 7})[0] == 200
    assert server.call("deals", {"magic": 7, "from": T0 - 86400, "to": T0 + 86400})[0] == 200


# AC-7


def test_too_many_bars(server: Server, fake: FakeMt5) -> None:
    fake.rates["EURUSD"] = [rate(T0 + 60 * i) for i in range(100_001)]

    status, body = server.call(
        "bars", {"symbol": "EURUSD", "timeframe": "M1", "from": T0, "to": T0 + 60 * 200_000}
    )

    assert (status, body) == (422, {"error": "too many rows: 100001 > 100000, split the range"})


@pytest.mark.slow
def test_bars_at_the_limit(server: Server, fake: FakeMt5) -> None:
    fake.rates["EURUSD"] = [rate(T0 + 60 * i) for i in range(100_000)]

    status, body = server.call(
        "bars", {"symbol": "EURUSD", "timeframe": "M1", "from": T0, "to": T0 + 60 * 200_000}
    )

    assert status == 200
    assert len(body["result"]) == 100_000


@pytest.mark.slow
def test_too_many_ticks(server: Server, fake: FakeMt5) -> None:
    fake.ticks["EURUSD"] = [{"time_msc": T0 * 1000, "bid": 1.1, "ask": 1.2}] * 1_000_001

    status, body = server.call("ticks", {"symbol": "EURUSD", "from": T0, "to": T0 + 1})

    assert (status, body) == (
        422,
        {"error": "too many rows: 1000001 > 1000000, split the range"},
    )


# AC-8, AC-9, spec 6.1, 6.2, 9.2


def test_bars_rows_in_raw_server_time(server: Server, fake: FakeMt5) -> None:
    fake.rates["EURUSD"] = [rate(T0), rate(T0 + 60), rate(T0 + 7200)]

    status, body = server.call(
        "bars", {"symbol": "EURUSD", "timeframe": "H1", "from": T0, "to": T0 + 3600}
    )

    assert status == 200
    assert body["result"] == [
        [T0, 1.1, 1.2, 1.0, 1.15, 7, 3],
        [T0 + 60, 1.1, 1.2, 1.0, 1.15, 7, 3],
    ]
    [call] = [c for c in fake.calls if c.name == "copy_rates_range"]
    assert call.args[1] == fake.TIMEFRAME_H1
    assert call.args[2].timestamp() == T0
    assert call.args[2].tzinfo is not None


def test_ticks_rows(server: Server, fake: FakeMt5) -> None:
    fake.ticks["EURUSD"] = [
        {"time_msc": T0 * 1000 + 5, "bid": 1.1, "ask": 1.2},
        {"time_msc": T0 * 1000 + 900, "bid": 1.1, "ask": 0.0},
    ]

    status, body = server.call("ticks", {"symbol": "EURUSD", "from": T0, "to": T0 + 1})

    assert status == 200
    assert body["result"] == [[T0 * 1000 + 5, 1.1, 1.2], [T0 * 1000 + 900, 1.1, 0.0]]


@pytest.mark.parametrize("op", ["bars", "ticks"])
def test_unknown_symbol(server: Server, fake: FakeMt5, op: str) -> None:
    args = {"symbol": "NOPE", "from": T0, "to": T0 + 60}
    if op == "bars":
        args["timeframe"] = "M1"

    assert server.call(op, args) == (400, {"error": "unknown symbol: NOPE"})


def test_unknown_symbol_on_open(server: Server, fake: FakeMt5) -> None:
    args = {"symbol": "NOPE", "side": "buy", "volume": 0.01, "magic": 1, "comment": "x"}

    assert server.call("open", args) == (400, {"error": "unknown symbol: NOPE"})
    assert fake.count("order_send") == 0


@pytest.mark.parametrize("op", ["bars", "ticks"])
def test_symbol_selected_into_market_watch_first(server: Server, fake: FakeMt5, op: str) -> None:
    args = {"symbol": "EURUSD", "from": T0, "to": T0 + 60}
    if op == "bars":
        args["timeframe"] = "M1"

    status, body = server.call(op, args)

    assert (status, body) == (200, {"result": []})  # spec 6.1: no data is not an error
    names = fake.names()
    fetch = "copy_rates_range" if op == "bars" else "copy_ticks_range"
    assert names.index("symbol_select") < names.index(fetch)
    assert "EURUSD" in fake.selected


def test_from_after_to(server: Server, fake: FakeMt5) -> None:
    calls_before = len(fake.calls)

    status, body = server.call("ticks", {"symbol": "EURUSD", "from": T0 + 1, "to": T0})

    assert (status, body) == (400, {"error": "from is after to"})
    assert len(fake.calls) == calls_before


@pytest.mark.parametrize(
    ("op", "args", "error"),
    [
        ("bars", {"symbol": "EURUSD", "timeframe": "W1", "from": T0, "to": T0}, "timeframe"),
        ("bars", {"symbol": "EURUSD", "timeframe": "M1", "from": "x", "to": T0}, "from"),
        ("bars", {"symbol": "EURUSD", "timeframe": "M1", "from": 1.5, "to": T0}, "from"),
        ("ticks", {"symbol": "A" * 33, "from": T0, "to": T0}, "symbol"),
        ("ticks", {"symbol": "EUR\nUSD", "from": T0, "to": T0}, "symbol"),
        ("ticks", {"symbol": "EURUSD", "from": T0, "to": T0, "x": 1}, "x"),
        (
            "open",
            {"symbol": "EURUSD", "side": "buy", "volume": 0, "magic": 1, "comment": "x"},
            "volume",
        ),
        (
            "open",
            {"symbol": "EURUSD", "side": "up", "volume": 1, "magic": 1, "comment": "x"},
            "side",
        ),
        ("close", {"ticket": "12"}, "ticket"),
        ("close", {"ticket": True}, "ticket"),
        ("symbols", {"names": "EURUSD"}, "names"),
    ],
)
def test_bad_arguments_rejected_before_any_terminal_call(
    server: Server, fake: FakeMt5, op: str, args: dict, error: str
) -> None:
    calls_before = len(fake.calls)

    status, body = server.call(op, args)

    assert status == 400
    assert body["error"].startswith("bad argument")
    assert error in body["error"]
    assert len(fake.calls) == calls_before


@pytest.mark.slow
def test_body_must_be_a_json_object(server: Server) -> None:
    req = urllib.request.Request(f"{server.url}/health", data=b"[1]", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)
    assert e.value.code == 400


def test_account(server: Server) -> None:
    assert server.call("account") == (
        200,
        {
            "result": {
                "login": 5012345,
                "server": "MetaQuotes-Demo",
                "trade_mode": 0,
                "margin_mode": 2,
                "leverage": 100,
                "currency": "USD",
                "balance": 10_000.0,
                "equity": 10_050.5,
            }
        },
    )


def test_symbols(server: Server, fake: FakeMt5) -> None:
    fake.last_tick_msc["EURUSD"] = T0 * 1000 + 250

    status, body = server.call("symbols", {"names": ["EURUSD", "GBPUSD.x"]})

    assert status == 200
    # B1-reference-data AC-33: every AC-32 property, named after MT5's symbol properties.
    assert body["result"] == [
        {
            "name": "EURUSD",
            "known": True,
            "last_tick_msc": T0 * 1000 + 250,
            "digits": 5,
            "contract_size": 100000.0,  # B1-walking-skeleton AC-16
            "currency_base": "EUR",
            "currency_profit": "USD",
            "currency_margin": "EUR",
            "calc_mode": 0,
            "margin_initial": 0.0,
            "margin_maintenance": 0.0,
            "margin_hedged": 50000.0,
            "tick_size": 0.00001,
            "tick_value": 1.0,
            "swap_mode": 1,
            "swap_long": -7.5,
            "swap_short": 2.1,
            "swap_rollover3days": 3,
            "volume_min": 0.01,
            "volume_step": 0.01,
        },
        {
            "name": "GBPUSD.x",
            "known": False,
            "last_tick_msc": None,
            "digits": None,
            "contract_size": None,
            "currency_base": None,
            "currency_profit": None,
            "currency_margin": None,
            "calc_mode": None,
            "margin_initial": None,
            "margin_maintenance": None,
            "margin_hedged": None,
            "tick_size": None,
            "tick_value": None,
            "swap_mode": None,
            "swap_long": None,
            "swap_short": None,
            "swap_rollover3days": None,
            "volume_min": None,
            "volume_step": None,
        },
    ]


def test_symbols_cleans_broker_strings_and_types_numbers(server: Server, fake: FakeMt5) -> None:
    fake.symbols["EURUSD"] |= {"currency_base": "E\x1bUR\n", "trade_calc_mode": 2.0, "swap_long": 1}
    _, body = server.call("symbols", {"names": ["EURUSD"]})
    [eurusd] = body["result"]
    assert eurusd["currency_base"] == "EUR"
    assert eurusd["calc_mode"] == 2 and isinstance(eurusd["calc_mode"], int)
    assert eurusd["swap_long"] == 1.0 and isinstance(eurusd["swap_long"], float)


def test_symbols_gives_contract_size_and_profit_currency(server: Server, fake: FakeMt5) -> None:
    fake.symbols["XAUUSD"] |= {"trade_contract_size": 100, "currency_profit": "USD"}
    dax = {"trade_contract_size": 1, "currency_profit": "EUR"}
    fake.symbols["DE40"] = fake.symbols["XAUUSD"] | dax

    status, body = server.call("symbols", {"names": ["XAUUSD", "DE40"]})

    assert status == 200
    gold, dax = body["result"]
    assert (gold["contract_size"], gold["currency_profit"]) == (100.0, "USD")
    assert isinstance(gold["contract_size"], float)
    assert (dax["contract_size"], dax["currency_profit"]) == (1.0, "EUR")


def test_positions(server: Server, fake: FakeMt5) -> None:
    fake.positions = [
        {"ticket": 11, "symbol": "EURUSD", "type": 0, "volume": 0.1, "magic": 7, "comment": "a"},
        {
            "ticket": 12,
            "symbol": "XAUUSD",
            "type": 1,
            "volume": 0.01,
            "price_open": 2300.5,
            "sl": 2310.0,
            "tp": 2290.0,
            "profit": 1.5,
            "swap": -0.2,
            "time": 1_782_900_000,
            "magic": 1,
            "comment": "b",
        },
    ]

    assert server.call("positions", {"symbol": "XAUUSD"}) == (
        200,
        {
            "result": [
                {
                    "ticket": 12,
                    "symbol": "XAUUSD",
                    "type": 1,
                    "volume": 0.01,
                    "price_open": 2300.5,
                    "sl": 2310.0,
                    "tp": 2290.0,
                    "profit": 1.5,
                    "swap": -0.2,
                    "time": 1_782_900_000,
                    "magic": 1,
                    "comment": "b",
                }
            ]
        },
    )
    assert len(server.call("positions")[1]["result"]) == 2


# AC-11


def test_one_json_log_line_per_request(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MT5_PASSWORD", "s3cret-pass")
    server.call("health")
    server.call("bars", {"symbol": "NOPE", "timeframe": "M1", "from": T0, "to": T0})

    log = server.log()

    assert [line["op"] for line in log] == ["health", "bars"]
    assert log[0]["result"] == "ok"
    assert log[1]["result"] == "unknown symbol: NOPE"
    assert all(isinstance(line["ms"], int) for line in log)
    assert set(log[0]) == {"op", "ms", "result"}
    assert "s3cret-pass" not in server.out.getvalue()


# AC-10, AC-35


def test_exits_after_initialize_fails_for_60_s() -> None:
    fake, clock = FakeMt5(init_ok=False), Clock()
    b = bridge.Bridge(fake, clock=clock, out=io.StringIO())

    assert b.watch() is False
    clock.now += 59
    assert b.watch() is False
    clock.now += 1
    assert b.watch() is True


def test_initialize_retried_until_it_works() -> None:
    fake, clock = FakeMt5(init_ok=False), Clock()
    b = bridge.Bridge(fake, clock=clock, out=io.StringIO())

    assert b.watch() is False
    clock.now += 30
    fake.init_ok = True
    assert b.watch() is False
    assert b.ready
    assert fake.count("initialize") == 2


def test_exits_after_terminal_lost_for_60_s(server: Server, fake: FakeMt5) -> None:
    fake.alive = False

    assert server.bridge.watch() is False
    assert server.call("account") == (503, {"error": "MT5 not connected"})
    assert server.call("health")[1]["result"]["connected"] is False
    server.clock.now += 59
    assert server.bridge.watch() is False
    server.clock.now += 1
    assert server.bridge.watch() is True
    assert fake.count("initialize") == 1


def test_lost_terminal_never_initialized_again(server: Server, fake: FakeMt5) -> None:
    fake.alive = False
    for _ in range(5):
        server.bridge.watch()
        server.clock.now += 5
    fake.alive = True
    fake.connected = True

    server.call("account")
    server.bridge.watch()

    assert fake.count("initialize") == 1


def test_loss_timer_resets_when_the_terminal_answers_again(server: Server, fake: FakeMt5) -> None:
    fake.alive = False
    server.bridge.watch()
    server.clock.now += 50
    fake.alive = True
    assert server.bridge.watch() is False
    fake.alive = False
    server.clock.now += 10
    assert server.bridge.watch() is False
    server.clock.now += 59
    assert server.bridge.watch() is False
    server.clock.now += 1
    assert server.bridge.watch() is True


@pytest.mark.parametrize("op", ["bars", "ticks"])
def test_rows_outside_the_range_are_dropped(server: Server, fake: FakeMt5, op: str) -> None:
    # Before its local history the terminal answers with a stray row from later (spec 6.1).
    stray_bar = rate(T0 + 10**7)
    stray_tick = {"time_msc": (T0 + 10**7) * 1000, "bid": 1.1, "ask": 1.2}
    edge_tick = {"time_msc": (T0 + 60) * 1000 + 999, "bid": 1.1, "ask": 1.2}
    fake.copy_rates_range = lambda *args: [stray_bar, rate(T0)]
    fake.copy_ticks_range = lambda *args: [stray_tick, edge_tick]
    args = {"symbol": "EURUSD", "from": T0, "to": T0 + 60}
    if op == "bars":
        args["timeframe"] = "M1"

    status, body = server.call(op, args)

    assert status == 200
    if op == "bars":
        assert body["result"] == [[T0, 1.1, 1.2, 1.0, 1.15, 7, 3]]
    else:
        assert body["result"] == [[(T0 + 60) * 1000 + 999, 1.1, 1.2]]


@pytest.mark.slow
def test_unknown_operation_with_a_bad_body(server: Server) -> None:
    req = urllib.request.Request(f"{server.url}/order_send", data=b"[1]", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=10)

    assert e.value.code == 404
    assert json.loads(e.value.read()) == {"error": "unknown operation: order_send"}


@pytest.mark.slow
def test_bad_body_is_logged(server: Server) -> None:
    req = urllib.request.Request(f"{server.url}/health", data=b"not json", method="POST")
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(req, timeout=10)

    [line] = server.log()
    assert (line["op"], line["result"]) == ("health", "bad request: body is not JSON")


def test_deals_include_a_hand_close_of_the_runs_position(server: Server, fake: FakeMt5) -> None:
    """6.4, AC-20: a close made by hand has magic 0 but belongs to the run's position."""
    common = {"commission": 0.0, "swap": 0.0, "profit": 0.0, "reason": 0, "symbol": "EURUSD.r"}
    fake.deals = [
        {"ticket": 1, "order": 11, "position_id": 11, "time": T0, "type": 0, "entry": 0,
         "volume": 0.1, "price": 1.1, "magic": 7, **common},
        {"ticket": 2, "order": 12, "position_id": 11, "time": T0 + 60, "type": 1, "entry": 1,
         "volume": 0.1, "price": 1.2, "magic": 0, **common},
        {"ticket": 3, "order": 13, "position_id": 13, "time": T0 + 60, "type": 0, "entry": 0,
         "volume": 0.1, "price": 1.1, "magic": 0, **common},
        {"ticket": 4, "order": 14, "position_id": 14, "time": T0 + 60, "type": 0, "entry": 0,
         "volume": 0.1, "price": 1.1, "magic": 8, **common},
    ]  # fmt: skip
    status, body = server.call("deals", {"magic": 7, "from": T0 - 60, "to": T0 + 120})
    assert status == 200
    assert [d["ticket"] for d in body["result"]] == [1, 2]
