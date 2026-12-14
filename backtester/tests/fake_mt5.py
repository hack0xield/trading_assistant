"""A fake `MetaTrader5` module: the package's function names and constants, in memory.

Rates and ticks are lists of dicts, which index like the package's numpy rows. Every call
records when it started and ended, so a test can show that no two calls overlapped.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from types import SimpleNamespace
from typing import Any

TIMEFRAME_M1 = 1
TIMEFRAME_M5 = 5
TIMEFRAME_M15 = 15
TIMEFRAME_M30 = 30
TIMEFRAME_H1 = 16385
TIMEFRAME_H4 = 16388
TIMEFRAME_D1 = 16408
COPY_TICKS_ALL = -1
ACCOUNT_TRADE_MODE_DEMO = 0
ACCOUNT_TRADE_MODE_CONTEST = 1
ACCOUNT_TRADE_MODE_REAL = 2
ACCOUNT_MARGIN_MODE_RETAIL_NETTING = 0
ACCOUNT_MARGIN_MODE_RETAIL_HEDGING = 2
TRADE_ACTION_DEAL = 1
ORDER_TYPE_BUY = 0
ORDER_TYPE_SELL = 1
ORDER_TYPE_BUY_LIMIT = 2
ORDER_TYPE_SELL_LIMIT = 3
ORDER_TYPE_BUY_STOP = 4
ORDER_TYPE_SELL_STOP = 5
TRADE_ACTION_PENDING = 5
TRADE_ACTION_SLTP = 6
TRADE_ACTION_MODIFY = 7
TRADE_ACTION_REMOVE = 8
ORDER_TIME_SPECIFIED = 2
DEAL_ENTRY_IN = 0
DEAL_ENTRY_OUT = 1
ORDER_FILLING_FOK = 0
ORDER_FILLING_IOC = 1
ORDER_FILLING_RETURN = 2
ORDER_TIME_GTC = 0
POSITION_TYPE_BUY = 0
POSITION_TYPE_SELL = 1
TRADE_RETCODE_DONE = 10009
TRADE_RETCODE_MARKET_CLOSED = 10018


# MT5 symbol properties a symbol in `FakeMt5.symbols` has unless it sets them (B1-reference-data
# AC-32); EURUSD-like values.
SPEC_DEFAULTS = {
    "trade_contract_size": 100000.0,
    "currency_profit": "USD",
    "currency_base": "EUR",
    "currency_margin": "EUR",
    "trade_calc_mode": 0,
    "margin_initial": 0.0,
    "margin_maintenance": 0.0,
    "margin_hedged": 50000.0,
    "trade_tick_size": 0.00001,
    "trade_tick_value": 1.0,
    "swap_mode": 1,
    "swap_long": -7.5,
    "swap_short": 2.1,
    "swap_rollover3days": 3,
    "volume_step": 0.01,
}


@dataclass
class Call:
    name: str
    args: tuple
    kwargs: dict
    start: float
    end: float


@dataclass
class FakeMt5:
    """One terminal. Change the public fields to set up a test."""

    init_ok: bool = True
    alive: bool = True  # False: terminal_info() returns None
    connected: bool = True
    login: int = 5012345
    server: str = "MetaQuotes-Demo"
    trade_mode: int = ACCOUNT_TRADE_MODE_DEMO
    margin_mode: int = ACCOUNT_MARGIN_MODE_RETAIL_HEDGING
    balance: float = 10_000.0
    equity: float = 10_050.5
    build: int = 6380
    delay: float = 0.0
    # True: copy_rates_range returns nothing when its start is before the symbol's first rate,
    # like the terminal before its local history (backtester/INSIGHTS.md).
    empty_before_history: bool = False
    # name -> {volume_min, digits, filling_mode, trade_contract_size, currency_profit};
    # a name not here is unknown.
    symbols: dict[str, dict] = field(
        default_factory=lambda: {
            "EURUSD": {
                "volume_min": 0.01,
                "digits": 5,
                "filling_mode": 1,
                "trade_contract_size": 100000.0,
                "currency_profit": "USD",
            },
            "XAUUSD": {
                "volume_min": 0.01,
                "digits": 2,
                "filling_mode": 2,
                "trade_contract_size": 100.0,
                "currency_profit": "USD",
            },
        }
    )
    selected: set[str] = field(default_factory=set)
    rates: dict[str, list[dict]] = field(default_factory=dict)
    ticks: dict[str, list[dict]] = field(default_factory=dict)
    last_tick_msc: dict[str, int] = field(default_factory=dict)
    positions: list[dict] = field(default_factory=list)
    orders: list[dict] = field(default_factory=list)  # pending orders
    deals: list[dict] = field(default_factory=list)  # the deal history
    open_retcode: int = TRADE_RETCODE_DONE
    close_failures: int = 0  # close attempts to answer with a rejection before one succeeds
    next_ticket: int = 900001
    position_ticket_offset: int = 0  # a new position's ticket minus its order's ticket
    calls: list[Call] = field(default_factory=list)
    _record_lock: threading.Lock = field(default_factory=threading.Lock)

    def __getattr__(self, name: str) -> Any:
        if name.isupper() and name in globals():
            return globals()[name]
        raise AttributeError(name)

    def _record(self, name: str, args: tuple, kwargs: dict, start: float) -> None:
        if self.delay:
            time.sleep(self.delay)
        with self._record_lock:
            self.calls.append(Call(name, args, kwargs, start, time.perf_counter()))

    def count(self, name: str) -> int:
        return sum(1 for c in self.calls if c.name == name)

    def names(self) -> list[str]:
        return [c.name for c in self.calls]

    # The package's functions.

    def initialize(self, *args: Any, **kwargs: Any) -> bool:
        self._record("initialize", args, kwargs, time.perf_counter())
        return self.init_ok

    def shutdown(self) -> None:
        self._record("shutdown", (), {}, time.perf_counter())

    def last_error(self) -> tuple[int, str]:
        self._record("last_error", (), {}, time.perf_counter())
        return (-1, "fake error")

    def terminal_info(self) -> SimpleNamespace | None:
        self._record("terminal_info", (), {}, time.perf_counter())
        if not self.alive:
            return None
        return SimpleNamespace(connected=self.connected, build=self.build)

    def account_info(self) -> SimpleNamespace | None:
        self._record("account_info", (), {}, time.perf_counter())
        if not self.alive:
            return None
        return SimpleNamespace(
            login=self.login,
            server=self.server,
            trade_mode=self.trade_mode,
            margin_mode=self.margin_mode,
            leverage=100,
            currency="USD",
            balance=self.balance,
            equity=self.equity,
        )

    def symbol_info(self, name: str) -> SimpleNamespace | None:
        self._record("symbol_info", (name,), {}, time.perf_counter())
        spec = self.symbols.get(name)
        if spec is None:
            return None
        return SimpleNamespace(name=name, select=name in self.selected, **(SPEC_DEFAULTS | spec))

    def symbol_select(self, name: str, enable: bool = True) -> bool:
        self._record("symbol_select", (name, enable), {}, time.perf_counter())
        if name not in self.symbols:
            return False
        self.selected.add(name)
        return True

    def symbol_info_tick(self, name: str) -> SimpleNamespace | None:
        self._record("symbol_info_tick", (name,), {}, time.perf_counter())
        if name not in self.symbols:
            return None
        msc = self.last_tick_msc.get(name, 1_782_900_000_000)
        return SimpleNamespace(time=msc // 1000, time_msc=msc, bid=1.1, ask=1.1002)

    def copy_rates_range(self, name: str, timeframe: int, start: datetime, end: datetime):
        self._record("copy_rates_range", (name, timeframe, start, end), {}, time.perf_counter())
        lo, hi = start.timestamp(), end.timestamp()
        rates = self.rates.get(name, [])
        if self.empty_before_history and rates and lo < min(r["time"] for r in rates):
            return []
        return [r for r in rates if lo <= r["time"] <= hi]

    def copy_ticks_range(self, name: str, start: datetime, end: datetime, flags: int):
        self._record("copy_ticks_range", (name, start, end, flags), {}, time.perf_counter())
        lo, hi = start.timestamp() * 1000, end.timestamp() * 1000
        return [t for t in self.ticks.get(name, []) if lo <= t["time_msc"] <= hi]

    def positions_get(self, **kwargs: Any) -> tuple[SimpleNamespace, ...]:
        self._record("positions_get", (), kwargs, time.perf_counter())
        found = self.positions
        if "symbol" in kwargs:
            found = [p for p in found if p["symbol"] == kwargs["symbol"]]
        if "ticket" in kwargs:
            found = [p for p in found if p["ticket"] == kwargs["ticket"]]
        defaults = {"price_open": 0.0, "sl": 0.0, "tp": 0.0, "profit": 0.0, "swap": 0.0, "time": 0}
        return tuple(SimpleNamespace(**(defaults | p)) for p in found)

    def orders_get(self, **kwargs: Any) -> tuple[SimpleNamespace, ...]:
        self._record("orders_get", (), kwargs, time.perf_counter())
        found = self.orders
        if "ticket" in kwargs:
            found = [o for o in found if o["ticket"] == kwargs["ticket"]]
        return tuple(SimpleNamespace(**o) for o in found)

    def history_deals_get(self, start: datetime, end: datetime) -> tuple[SimpleNamespace, ...]:
        self._record("history_deals_get", (start, end), {}, time.perf_counter())
        lo, hi = start.timestamp(), end.timestamp()
        return tuple(SimpleNamespace(**d) for d in self.deals if lo <= d["time"] <= hi)

    def _ticket(self) -> int:
        ticket, self.next_ticket = self.next_ticket, self.next_ticket + 1
        return ticket

    def _deal(self, order: int, position: int, request: dict, entry: int, volume: float) -> None:
        self.deals.append(
            {
                "ticket": self._ticket(),
                "order": order,
                "position_id": position,
                "time": self.last_tick_msc.get(request["symbol"], 1_782_900_000_000) // 1000,
                "type": request["type"],
                "entry": entry,
                "volume": volume,
                "price": request.get("price", 0.0),
                "commission": 0.0,
                "swap": 0.0,
                "profit": 0.0,
                "reason": 0,
                "magic": request.get("magic", 0),
                "symbol": request["symbol"],
            }
        )

    def _done(self, order: int) -> SimpleNamespace:
        return SimpleNamespace(retcode=TRADE_RETCODE_DONE, comment="Request executed", order=order)

    def order_send(self, request: dict) -> SimpleNamespace | None:
        self._record("order_send", (request,), {}, time.perf_counter())
        action = request["action"]
        if action == TRADE_ACTION_PENDING:
            ticket = self._ticket()
            self.orders.append(
                {
                    "ticket": ticket,
                    "symbol": request["symbol"],
                    "type": request["type"],
                    "volume_current": request["volume"],
                    "price_open": request["price"],
                    "sl": request.get("sl", 0.0),
                    "tp": request.get("tp", 0.0),
                    "time_expiration": self._expiration(request),
                    "magic": request["magic"],
                    "comment": request["comment"],
                }
            )
            return self._done(ticket)
        if action == TRADE_ACTION_MODIFY:
            for o in self.orders:
                if o["ticket"] == request["order"]:
                    o.update(
                        price_open=request["price"],
                        sl=request["sl"],
                        tp=request["tp"],
                        time_expiration=self._expiration(request),
                    )
            return self._done(request["order"])
        if action == TRADE_ACTION_REMOVE:
            self.orders = [o for o in self.orders if o["ticket"] != request["order"]]
            return self._done(request["order"])
        if action == TRADE_ACTION_SLTP:
            for p in self.positions:
                if p["ticket"] == request["position"]:
                    p.update(sl=request["sl"], tp=request["tp"])
            return self._done(request["position"])
        if "position" in request:
            if self.close_failures > 0:
                self.close_failures -= 1
                return SimpleNamespace(retcode=10004, comment="Requote", order=0)
            ticket = self._ticket()
            for p in self.positions:
                if p["ticket"] == request["position"]:
                    self._deal(ticket, p["ticket"], request, DEAL_ENTRY_OUT, request["volume"])
                    p["volume"] = round(p["volume"] - request["volume"], 8)
            self.positions = [p for p in self.positions if p["volume"] > 0]
            return self._done(ticket)
        if self.open_retcode != TRADE_RETCODE_DONE:
            return SimpleNamespace(retcode=self.open_retcode, comment="Market closed", order=0)
        ticket = self._ticket()
        position = ticket + self.position_ticket_offset
        self.positions.append(
            {
                "ticket": position,
                "symbol": request["symbol"],
                "type": request["type"],
                "volume": request["volume"],
                "price_open": request.get("price", 0.0),
                "sl": request.get("sl", 0.0),
                "tp": request.get("tp", 0.0),
                "magic": request["magic"],
                "comment": request["comment"],
            }
        )
        self._deal(ticket, position, request, DEAL_ENTRY_IN, request["volume"])
        return self._done(ticket)

    @staticmethod
    def _expiration(request: dict) -> int:
        expiration = request.get("expiration")
        return int(expiration.timestamp()) if expiration is not None else 0

    def sent_orders(self) -> list[dict]:
        return [c.args[0] for c in self.calls if c.name == "order_send"]
