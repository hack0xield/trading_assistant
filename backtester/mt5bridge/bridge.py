"""The MT5 bridge: a fixed list of operations over JSON and HTTP (B0-mt5-bridge D-1).

Runs under Windows Python in Wine, with the standard library and `MetaTrader5` only. Only
`main()` imports `MetaTrader5`; everything else takes the module as an argument, so Linux
tests pass a fake. The bridge is broker-agnostic (D-2): times are raw server times as
integer seconds (ticks: `time_msc` in ms), symbols are broker names.

`POST /<operation>` with a JSON object of arguments answers `200 {"result": ...}` or an
error status with `{"error": "<text>"}`.
"""

from __future__ import annotations

import json
import sys
import threading
import time
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, TextIO

HOST = "0.0.0.0"  # the compose network only: the port is never published (AC-2)
PORT = 8100
TERMINAL = r"C:\Program Files\MetaTrader 5\terminal64.exe"
INIT_TIMEOUT_MS = 10_000
GIVE_UP_AFTER = 60.0  # seconds of failed initialize() or missing terminal_info() (AC-10)
WATCH_POLL = 5.0
MAX_BARS = 100_000
MAX_TICKS = 1_000_000
MAX_BODY = 64 * 1024
MAX_TIME = 4_102_444_800  # 2100-01-01
DEVIATION_POINTS = 20
TIMEFRAMES = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")
OPERATIONS = {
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


class BridgeError(Exception):
    def __init__(self, status: int, text: str) -> None:
        super().__init__(text)
        self.status = status
        self.text = text


NOT_CONNECTED = BridgeError(503, "MT5 not connected")


def clean(text: str) -> str:
    """One line of plain text: whitespace controls become spaces, other controls are dropped."""
    out = []
    for ch in text:
        if ch in "\t\n\r\v\f":
            out.append(" ")
        elif not unicodedata.category(ch).startswith("C"):
            out.append(ch)
    return " ".join("".join(out).split())


# B1-reference-data AC-32, AC-33: answer key -> (MT5 symbol property, type). Broker strings are
# cleaned (B1-reference-data 9.2).
_SPECS = {
    "digits": ("digits", int),
    "contract_size": ("trade_contract_size", float),
    "currency_base": ("currency_base", str),
    "currency_profit": ("currency_profit", str),
    "currency_margin": ("currency_margin", str),
    "calc_mode": ("trade_calc_mode", int),
    "margin_initial": ("margin_initial", float),
    "margin_maintenance": ("margin_maintenance", float),
    "margin_hedged": ("margin_hedged", float),
    "tick_size": ("trade_tick_size", float),
    "tick_value": ("trade_tick_value", float),
    "swap_mode": ("swap_mode", int),
    "swap_long": ("swap_long", float),
    "swap_short": ("swap_short", float),
    "swap_rollover3days": ("swap_rollover3days", int),
    "volume_min": ("volume_min", float),
    "volume_step": ("volume_step", float),
}


def _specs(info: object) -> dict:
    out: dict = {}
    for key, (prop, kind) in _SPECS.items():
        value = getattr(info, prop)
        out[key] = clean(str(value)) if kind is str else kind(value)
    return out


# Argument checks (spec 9.2): before any terminal call, never evaluated.


def _only(args: dict, allowed: set[str]) -> None:
    for key in args:
        if key not in allowed:
            raise BridgeError(400, f"bad argument: {clean(str(key))[:40]} is not allowed")


def _symbol(args: dict, key: str = "symbol") -> str:
    value = args.get(key)
    if not isinstance(value, str) or not 0 < len(value) <= 32 or not value.isprintable():
        raise BridgeError(400, f"bad argument: {key} must be 1-32 printable characters")
    return value


def _int(args: dict, key: str, low: int, high: int) -> int:
    value = args.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise BridgeError(400, f"bad argument: {key} must be an integer in {low}..{high}")
    return value


def _side(args: dict) -> str:
    side = args.get("side")
    if side not in ("buy", "sell"):
        raise BridgeError(400, "bad argument: side must be buy or sell")
    return side


def _positive(args: dict, key: str) -> float:
    value = args.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float) or not value > 0:
        raise BridgeError(400, f"bad argument: {key} must be a positive number")
    return float(value)


def _price(args: dict, key: str, default: float) -> float:
    """An optional price: 0 means none."""
    if key not in args:
        return default
    value = args[key]
    if isinstance(value, bool) or not isinstance(value, int | float) or not value >= 0:
        raise BridgeError(400, f"bad argument: {key} must be a number, 0 or more")
    return float(value)


def _expires(args: dict, default: int) -> int:
    return _int(args, "expires", 0, MAX_TIME) if "expires" in args else default


def _comment(args: dict) -> str:
    comment = args.get("comment")
    if not isinstance(comment, str) or len(comment) > 31 or not comment.isprintable():
        raise BridgeError(400, "bad argument: comment must be at most 31 printable characters")
    return comment


def _range(args: dict) -> tuple[datetime, datetime]:
    start, end = _int(args, "from", 0, MAX_TIME), _int(args, "to", 0, MAX_TIME)
    if start > end:
        raise BridgeError(400, "from is after to")
    # The package reads these as server time counted as UTC (plan 1.6).
    return datetime.fromtimestamp(start, UTC), datetime.fromtimestamp(end, UTC)


class Bridge:
    """The operations, one package call at a time behind one lock (AC-4, D-9)."""

    def __init__(
        self,
        mt5: Any,
        clock: Callable[[], float] = time.monotonic,
        out: TextIO = sys.stdout,
    ) -> None:
        self.mt5 = mt5
        self.clock = clock
        self.out = out
        self.ready = False  # initialize() has succeeded once
        self._lock = threading.Lock()
        self._out_lock = threading.Lock()
        self._failing_since: float | None = None

    # The watchdog (AC-10, AC-34, AC-35, D-10).

    def watch(self) -> bool:
        """One watchdog round. True when the bridge must exit.

        Before the first success it calls `initialize()`; after it, only `terminal_info()`,
        so a lost terminal is never started again by this process.
        """
        with self._lock:
            if not self.ready:
                ok = bool(
                    self.mt5.initialize(path=TERMINAL, portable=True, timeout=INIT_TIMEOUT_MS)
                )
                self.ready = ok
            else:
                ok = self.mt5.terminal_info() is not None
        now = self.clock()
        if ok:
            self._failing_since = None
            return False
        if self._failing_since is None:
            self._failing_since = now
        return now - self._failing_since >= GIVE_UP_AFTER

    # Requests.

    def handle(self, op: str, args: dict | BridgeError) -> Any:
        """The operation's result, or BridgeError. Writes one log line (AC-11).

        `args` is the request's error when its body was unusable: the operation is checked
        first (AC-1), and the request is still logged.
        """
        started = time.perf_counter()
        result = "ok"
        try:
            if op not in OPERATIONS:
                raise BridgeError(404, f"unknown operation: {clean(op)[:40]}")
            if isinstance(args, BridgeError):
                raise args
            return getattr(self, f"_op_{op}")(args)
        except BridgeError as e:
            result = e.text
            raise
        except Exception as e:  # a package failure must not kill the server thread
            result = f"internal error: {clean(type(e).__name__)}"
            raise BridgeError(500, result) from e
        finally:
            ms = round((time.perf_counter() - started) * 1000)
            self.log({"op": clean(op)[:40], "ms": ms, "result": result})

    def log(self, line: dict) -> None:
        with self._out_lock:
            self.out.write(json.dumps(line) + "\n")
            self.out.flush()

    def _connected(self) -> None:
        """AC-6: every operation but `health` needs a terminal connected to the broker."""
        info = self.mt5.terminal_info()
        if info is None or not info.connected:
            raise NOT_CONNECTED

    def _known(self, symbol: str) -> Any:
        info = self.mt5.symbol_info(symbol)
        if info is None:
            raise BridgeError(400, f"unknown symbol: {symbol}")
        return info

    def _op_health(self, args: dict) -> dict:
        _only(args, set())
        with self._lock:
            info = self.mt5.terminal_info()
            account = self.mt5.account_info() if info is not None else None
        return {
            "connected": bool(info is not None and info.connected and account and account.login),
            "server": str(account.server) if account else None,
            "build": int(info.build) if info is not None else None,
        }

    def _op_account(self, args: dict) -> dict:
        _only(args, set())
        with self._lock:
            self._connected()
            a = self.mt5.account_info()
        if a is None:
            raise NOT_CONNECTED
        return {
            "login": int(a.login),
            "server": str(a.server),
            "trade_mode": int(a.trade_mode),
            "margin_mode": int(a.margin_mode),
            "leverage": int(a.leverage),
            "currency": str(a.currency),
            "balance": float(a.balance),
            "equity": float(a.equity),
        }

    def _op_symbols(self, args: dict) -> list[dict]:
        _only(args, {"names"})
        names = args.get("names")
        if not isinstance(names, list) or not 0 < len(names) <= 100:
            raise BridgeError(400, "bad argument: names must be a list of 1-100 symbols")
        names = [_symbol({"name": n}, "name") for n in names]
        out = []
        with self._lock:
            self._connected()
            for name in names:
                info = self.mt5.symbol_info(name)
                if info is None:
                    unknown = {"name": name, "known": False, "last_tick_msc": None}
                    out.append(unknown | dict.fromkeys(_SPECS))
                    continue
                # The last tick updates only in Market Watch (AC-31 reads it).
                self.mt5.symbol_select(name, True)
                tick = self.mt5.symbol_info_tick(name)
                last = int(tick.time_msc) if tick is not None else None
                known = {"name": name, "known": True, "last_tick_msc": last}
                out.append(known | _specs(info))
        return out

    def _op_bars(self, args: dict) -> list[list]:
        _only(args, {"symbol", "timeframe", "from", "to"})
        symbol = _symbol(args)
        tf = args.get("timeframe")
        if tf not in TIMEFRAMES:
            raise BridgeError(
                400, f"bad argument: timeframe must be one of {', '.join(TIMEFRAMES)}"
            )
        start, end = _range(args)
        with self._lock:
            self._connected()
            self._known(symbol)
            self.mt5.symbol_select(symbol, True)  # AC-9
            rates = self.mt5.copy_rates_range(
                symbol, getattr(self.mt5, f"TIMEFRAME_{tf}"), start, end
            )
        # Spec 6.1: no data is an empty list. Before its local history the terminal answers
        # with a stray bar from later, so keep only rows inside the range.
        lo, hi = int(start.timestamp()), int(end.timestamp())
        rates = [r for r in rates if lo <= int(r["time"]) <= hi] if rates is not None else []
        if len(rates) > MAX_BARS:
            raise BridgeError(422, f"too many rows: {len(rates)} > {MAX_BARS}, split the range")
        return [
            [
                int(r["time"]),
                float(r["open"]),
                float(r["high"]),
                float(r["low"]),
                float(r["close"]),
                int(r["tick_volume"]),
                int(r["spread"]),
            ]
            for r in rates
        ]

    def _op_ticks(self, args: dict) -> list[list]:
        _only(args, {"symbol", "from", "to"})
        symbol = _symbol(args)
        start, end = _range(args)
        with self._lock:
            self._connected()
            self._known(symbol)
            self.mt5.symbol_select(symbol, True)  # AC-9
            ticks = self.mt5.copy_ticks_range(symbol, start, end, self.mt5.COPY_TICKS_ALL)
        lo, hi = int(start.timestamp()) * 1000, int(end.timestamp()) * 1000 + 999
        ticks = [t for t in ticks if lo <= int(t["time_msc"]) <= hi] if ticks is not None else []
        if len(ticks) > MAX_TICKS:
            raise BridgeError(422, f"too many rows: {len(ticks)} > {MAX_TICKS}, split the range")
        return [[int(t["time_msc"]), float(t["bid"]), float(t["ask"])] for t in ticks]

    def _op_positions(self, args: dict) -> list[dict]:
        _only(args, {"symbol"})
        kwargs = {"symbol": _symbol(args)} if "symbol" in args else {}
        with self._lock:
            self._connected()
            positions = self.mt5.positions_get(**kwargs)
        return [
            {
                "ticket": int(p.ticket),
                "symbol": str(p.symbol),
                "type": int(p.type),
                "volume": float(p.volume),
                "price_open": float(p.price_open),
                "sl": float(p.sl),
                "tp": float(p.tp),
                "profit": float(p.profit),
                "swap": float(p.swap),
                "time": int(p.time),
                "magic": int(p.magic),
                "comment": str(p.comment),
            }
            for p in positions or ()
        ]

    def _op_orders(self, args: dict) -> list[dict]:
        _only(args, {"magic"})
        magic = _int(args, "magic", 0, 2**63 - 1)
        with self._lock:
            self._connected()
            orders = self.mt5.orders_get()
        return [
            {
                "ticket": int(o.ticket),
                "symbol": str(o.symbol),
                "type": int(o.type),
                "volume": float(o.volume_current),
                "price": float(o.price_open),
                "sl": float(o.sl),
                "tp": float(o.tp),
                "expires": int(o.time_expiration),
                "magic": int(o.magic),
                "comment": str(o.comment),
            }
            for o in orders or ()
            if int(o.magic) == magic
        ]

    def _op_deals(self, args: dict) -> list[dict]:
        _only(args, {"magic", "from", "to"})
        magic = _int(args, "magic", 0, 2**63 - 1)
        start, end = _range(args)
        with self._lock:
            self._connected()
            deals = self.mt5.history_deals_get(start, end)
        # A close made by hand on the terminal has magic 0; keep it when its
        # position was opened by a deal with this magic.
        positions = {int(d.position_id) for d in deals or () if int(d.magic) == magic}
        positions.discard(0)
        return [
            {
                "ticket": int(d.ticket),
                "order": int(d.order),
                "position": int(d.position_id),
                "time": int(d.time),
                "type": int(d.type),
                "entry": int(d.entry),
                "volume": float(d.volume),
                "price": float(d.price),
                "commission": float(d.commission),
                "swap": float(d.swap),
                "profit": float(d.profit),
                "reason": int(d.reason),
                "magic": int(d.magic),
            }
            for d in deals or ()
            if int(d.magic) == magic or int(d.position_id) in positions
        ]

    def _demo_only(self) -> None:
        """AC-5, D-5: the last check before the terminal, on every order."""
        account = self.mt5.account_info()
        if account is None:
            raise NOT_CONNECTED
        if account.trade_mode != self.mt5.ACCOUNT_TRADE_MODE_DEMO:
            raise BridgeError(422, "not a demo account, no order placed")

    def _filling(self, info: Any) -> int:
        """The first filling mode the symbol allows: FOK (flag 1), IOC (flag 2), else RETURN."""
        if info.filling_mode & 1:
            return self.mt5.ORDER_FILLING_FOK
        if info.filling_mode & 2:
            return self.mt5.ORDER_FILLING_IOC
        return self.mt5.ORDER_FILLING_RETURN

    def _send(self, request: dict) -> dict:
        result = self.mt5.order_send(request)
        if result is None:
            code, text = self.mt5.last_error()
            raise BridgeError(502, f"order_send failed: {int(code)} {clean(str(text))}")
        return {
            "retcode": int(result.retcode),
            "comment": str(result.comment),
            "order": int(result.order),
        }

    def _op_open(self, args: dict) -> dict:
        _only(args, {"symbol", "side", "volume", "magic", "comment", "sl", "tp"})
        symbol = _symbol(args)
        side = _side(args)
        volume = _positive(args, "volume")
        magic = _int(args, "magic", 0, 2**63 - 1)
        comment = _comment(args)
        sl, tp = _price(args, "sl", 0.0), _price(args, "tp", 0.0)
        with self._lock:
            self._connected()
            self._demo_only()
            info = self._known(symbol)
            self.mt5.symbol_select(symbol, True)
            tick = self.mt5.symbol_info_tick(symbol)
            if tick is None:
                raise BridgeError(422, f"no price for {symbol}")
            buy = side == "buy"
            return self._send(
                {
                    "action": self.mt5.TRADE_ACTION_DEAL,
                    "symbol": symbol,
                    "volume": float(volume),
                    "type": self.mt5.ORDER_TYPE_BUY if buy else self.mt5.ORDER_TYPE_SELL,
                    "price": float(tick.ask if buy else tick.bid),
                    "sl": sl,
                    "tp": tp,
                    "deviation": DEVIATION_POINTS,
                    "magic": magic,
                    "comment": comment,
                    "type_time": self.mt5.ORDER_TIME_GTC,
                    "type_filling": self._filling(info),
                }
            )

    def _op_close(self, args: dict) -> dict:
        _only(args, {"ticket", "volume"})
        ticket = _int(args, "ticket", 1, 2**63 - 1)
        part = _positive(args, "volume") if "volume" in args else None
        with self._lock:
            self._connected()
            self._demo_only()
            found = self.mt5.positions_get(ticket=ticket)
            if not found:
                raise BridgeError(400, f"unknown position: {ticket}")
            p = found[0]
            if part is not None and part > float(p.volume):
                raise BridgeError(400, "bad argument: volume is more than the position's")
            info = self._known(str(p.symbol))
            tick = self.mt5.symbol_info_tick(p.symbol)
            if tick is None:
                raise BridgeError(422, f"no price for {p.symbol}")
            was_buy = p.type == self.mt5.POSITION_TYPE_BUY
            return self._send(
                {
                    "action": self.mt5.TRADE_ACTION_DEAL,
                    "symbol": str(p.symbol),
                    "volume": float(p.volume) if part is None else part,
                    "type": self.mt5.ORDER_TYPE_SELL if was_buy else self.mt5.ORDER_TYPE_BUY,
                    "position": ticket,
                    "price": float(tick.bid if was_buy else tick.ask),
                    "deviation": DEVIATION_POINTS,
                    "magic": int(p.magic),
                    "type_time": self.mt5.ORDER_TIME_GTC,
                    "type_filling": self._filling(info),
                }
            )

    def _op_place(self, args: dict) -> dict:
        keys = {"symbol", "type", "side", "volume", "price", "sl", "tp", "expires"}
        _only(args, keys | {"magic", "comment"})
        symbol = _symbol(args)
        kind = args.get("type")
        if kind not in ("limit", "stop"):
            raise BridgeError(400, "bad argument: type must be limit or stop")
        side = _side(args)
        volume = _positive(args, "volume")
        price = _positive(args, "price")
        sl, tp = _price(args, "sl", 0.0), _price(args, "tp", 0.0)
        expires = _expires(args, 0)
        magic = _int(args, "magic", 0, 2**63 - 1)
        comment = _comment(args)
        order_type = {
            ("limit", "buy"): self.mt5.ORDER_TYPE_BUY_LIMIT,
            ("limit", "sell"): self.mt5.ORDER_TYPE_SELL_LIMIT,
            ("stop", "buy"): self.mt5.ORDER_TYPE_BUY_STOP,
            ("stop", "sell"): self.mt5.ORDER_TYPE_SELL_STOP,
        }[(kind, side)]
        with self._lock:
            self._connected()
            self._demo_only()
            self._known(symbol)
            self.mt5.symbol_select(symbol, True)
            request = {
                "action": self.mt5.TRADE_ACTION_PENDING,
                "symbol": symbol,
                "volume": volume,
                "type": order_type,
                "price": price,
                "sl": sl,
                "tp": tp,
                "magic": magic,
                "comment": comment,
                "type_filling": self.mt5.ORDER_FILLING_RETURN,
            }
            request.update(self._expiry(expires))
            return self._send(request)

    def _expiry(self, expires: int) -> dict:
        if not expires:
            return {"type_time": self.mt5.ORDER_TIME_GTC}
        # Server time counted as UTC, like the ranges (plan 1.6).
        return {
            "type_time": self.mt5.ORDER_TIME_SPECIFIED,
            "expiration": datetime.fromtimestamp(expires, UTC),
        }

    def _op_modify(self, args: dict) -> dict:
        _only(args, {"ticket", "price", "sl", "tp", "expires"})
        ticket = _int(args, "ticket", 1, 2**63 - 1)
        with self._lock:
            self._connected()
            self._demo_only()
            found = self.mt5.orders_get(ticket=ticket)
            if not found:
                raise BridgeError(400, f"unknown order: {ticket}")
            o = found[0]
            # A field left out keeps the order's value.
            price = _positive(args, "price") if "price" in args else float(o.price_open)
            sl = _price(args, "sl", 0.0) if "sl" in args else float(o.sl)
            tp = _price(args, "tp", 0.0) if "tp" in args else float(o.tp)
            expires = _expires(args, int(o.time_expiration))
            request = {
                "action": self.mt5.TRADE_ACTION_MODIFY,
                "order": ticket,
                "symbol": str(o.symbol),
                "price": price,
                "sl": sl,
                "tp": tp,
            }
            request.update(self._expiry(expires))
            return self._send(request)

    def _op_cancel(self, args: dict) -> dict:
        _only(args, {"ticket"})
        ticket = _int(args, "ticket", 1, 2**63 - 1)
        with self._lock:
            self._connected()
            self._demo_only()
            if not self.mt5.orders_get(ticket=ticket):
                raise BridgeError(400, f"unknown order: {ticket}")
            return self._send({"action": self.mt5.TRADE_ACTION_REMOVE, "order": ticket})

    def _op_stops(self, args: dict) -> dict:
        _only(args, {"ticket", "sl", "tp"})
        ticket = _int(args, "ticket", 1, 2**63 - 1)
        with self._lock:
            self._connected()
            self._demo_only()
            found = self.mt5.positions_get(ticket=ticket)
            if not found:
                raise BridgeError(400, f"unknown position: {ticket}")
            p = found[0]
            sl = _price(args, "sl", 0.0) if "sl" in args else float(p.sl)
            tp = _price(args, "tp", 0.0) if "tp" in args else float(p.tp)
            return self._send(
                {
                    "action": self.mt5.TRADE_ACTION_SLTP,
                    "position": ticket,
                    "symbol": str(p.symbol),
                    "sl": sl,
                    "tp": tp,
                }
            )


def make_server(bridge: Bridge, host: str, port: int) -> ThreadingHTTPServer:
    """A bound HTTP server for `bridge`; the caller runs `serve_forever()`."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 (the stdlib's name)
            op = self.path.lstrip("/")
            try:
                args: dict | BridgeError = self._args()
            except BridgeError as e:
                args = e
            try:
                status, body = 200, {"result": bridge.handle(op, args)}
            except BridgeError as e:
                status, body = e.status, {"error": e.text}
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _args(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= MAX_BODY:
                raise BridgeError(400, "bad request: body too large or no length")
            raw = self.rfile.read(length) if length else b"{}"
            try:
                args = json.loads(raw)
            except ValueError as e:
                raise BridgeError(400, "bad request: body is not JSON") from e
            if not isinstance(args, dict):
                raise BridgeError(400, "bad request: body must be a JSON object")
            return args

        def log_message(self, format: str, *args: Any) -> None:
            pass  # one line per request comes from Bridge.handle (AC-11)

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def main() -> int:
    import MetaTrader5 as mt5

    bridge = Bridge(mt5)
    # The wrapper (mt5ctl.py bridge) starts us only once the terminal runs (AC-34).
    while not bridge.ready:
        if bridge.watch():
            bridge.log({"event": "exit", "reason": "initialize() failed for 60 s"})
            return 1
        if not bridge.ready:
            time.sleep(WATCH_POLL)
    server = make_server(bridge, HOST, PORT)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    bridge.log({"event": "start", "port": PORT})
    while not bridge.watch():
        time.sleep(WATCH_POLL)
    bridge.log({"event": "exit", "reason": "terminal_info() returned nothing for 60 s"})
    return 1


if __name__ == "__main__":
    sys.exit(main())
