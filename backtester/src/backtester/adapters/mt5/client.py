"""The Linux side of the MT5 bridge (B0-mt5-bridge D-2).

`BridgeClient` speaks the bridge's wire format. `Mt5` adds the broker profile: plain symbols
become broker names, and server times become UTC, in this one place (ARCH-7.6).
"""

from __future__ import annotations

import unicodedata
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx

from backtester.domain.market.broker import Bar, BrokerProfile, Tick

CONNECT_TIMEOUT = 10.0  # AC-18
READ_TIMEOUTS = {"bars": 60.0, "ticks": 60.0, "open": 30.0, "close": 30.0}  # AC-19
DEFAULT_READ_TIMEOUT = 10.0
EPOCH = datetime(1970, 1, 1)


class Mt5Error(Exception):
    """The bridge is unreachable, too slow, or answered with an error. One line of text."""


class Mt5Unavailable(Mt5Error):
    """The bridge did not accept the connection or did not answer in time."""


def clean(text: str) -> str:
    """One line of plain text: whitespace controls become spaces, other controls are dropped.

    A copy of `mt5bridge/mt5ctl.py` `clean`: the `app` image doesn't contain `mt5bridge/`.
    """
    out = []
    for ch in text:
        if ch in "\t\n\r\v\f":
            out.append(" ")
        elif not unicodedata.category(ch).startswith("C"):
            out.append(ch)
    return " ".join("".join(out).split())


def _seconds(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else str(n)


class BridgeClient:
    def __init__(
        self,
        url: str,
        connect_timeout: float = CONNECT_TIMEOUT,
        read_timeouts: dict[str, float] | None = None,
    ) -> None:
        parts = urlsplit(url)
        self.address = f"{parts.hostname}:{parts.port or 80}"
        self.connect_timeout = connect_timeout
        self._read_timeouts = {**READ_TIMEOUTS, **(read_timeouts or {})}
        self._http = httpx.Client(base_url=url.rstrip("/"), trust_env=False)

    def read_timeout(self, op: str) -> float:
        return self._read_timeouts.get(op, DEFAULT_READ_TIMEOUT)

    @staticmethod
    def timeout_text(op: str, seconds: float) -> str:
        return f"MT5 bridge timeout: {op} after {_seconds(seconds)} s"

    def call(self, op: str, args: dict | None = None) -> Any:
        """The operation's result, or Mt5Error with a message for the admin."""
        read = self.read_timeout(op)
        timeout = httpx.Timeout(read, connect=self.connect_timeout)
        try:
            response = self._http.post(f"/{op}", json=args or {}, timeout=timeout)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise Mt5Unavailable(f"MT5 bridge unavailable at {self.address}") from e
        except httpx.TimeoutException as e:
            raise Mt5Unavailable(self.timeout_text(op, read)) from e
        except httpx.HTTPError as e:
            raise Mt5Error(f"MT5 bridge request failed: {op}: {type(e).__name__}") from e
        try:
            body = response.json()
        except ValueError as e:
            raise Mt5Error(f"MT5 bridge sent no JSON: {op}, HTTP {response.status_code}") from e
        if not isinstance(body, dict):
            raise Mt5Error(f"MT5 bridge sent an unexpected answer: {op}")
        if "error" in body:
            raise Mt5Error(clean(str(body["error"])))
        return body.get("result")


class Mt5:
    """The terminal as the core sees it: plain symbols and UTC times (AC-12–AC-15)."""

    def __init__(self, client: BridgeClient, profile: BrokerProfile) -> None:
        self.client = client
        self.profile = profile
        self._rule = profile.server_time

    def broker_name(self, symbol: str) -> str:
        try:
            return self.profile.symbols[symbol]
        except KeyError:
            raise Mt5Error(f"{symbol} is not in broker profile {self.profile.id}") from None

    def server_time(self, server_ms: int) -> datetime:
        """A raw server time in ms (counted as if UTC) as naive server wall time."""
        return EPOCH + timedelta(milliseconds=server_ms)

    def to_utc(self, server_ms: int) -> datetime:
        return self._rule.to_utc(self.server_time(server_ms))

    def _server_range(self, start_utc: datetime, end_utc: datetime) -> dict:
        start = self._rule.to_server(start_utc) - EPOCH
        end = self._rule.to_server(end_utc) - EPOCH
        # Whole seconds that cover the range.
        return {"from": int(start.total_seconds() // 1), "to": -int(-end.total_seconds() // 1)}

    def bars(self, symbol: str, tf: str, start_utc: datetime, end_utc: datetime) -> list[Bar]:
        args = {"symbol": self.broker_name(symbol), "timeframe": tf}
        rows = self.client.call("bars", args | self._server_range(start_utc, end_utc))
        bars = [
            Bar(self.to_utc(int(t) * 1000), float(o), float(h), float(lo), float(c), int(v), int(s))
            for t, o, h, lo, c, v, s in rows
        ]
        return sorted(bars, key=lambda b: b.time_utc)

    def ticks(self, symbol: str, start_utc: datetime, end_utc: datetime) -> list[Tick]:
        args = {"symbol": self.broker_name(symbol)}
        rows = self.client.call("ticks", args | self._server_range(start_utc, end_utc))
        ticks = [Tick(self.to_utc(int(ms)), float(bid), float(ask)) for ms, bid, ask in rows]
        return sorted(ticks, key=lambda t: t.time_utc)

    def account(self) -> dict:
        return self.client.call("account")

    def symbols(self, plain: list[str]) -> list[dict]:
        """Per plain symbol: the bridge's answer for its broker name, plus `symbol`. An answer
        that is not one object per name raises (B1-reference-data AC-54)."""
        names = [self.broker_name(s) for s in plain]
        result = self.client.call("symbols", {"names": names})
        if (
            not isinstance(result, list)
            or len(result) != len(names)
            or not all(isinstance(r, dict) for r in result)
        ):
            raise Mt5Error("MT5 bridge sent an unexpected answer: symbols")
        return [{"symbol": s, **r} for s, r in zip(plain, result, strict=True)]

    def positions(self, symbol: str | None = None) -> list[dict]:
        args = {} if symbol is None else {"symbol": self.broker_name(symbol)}
        return self.client.call("positions", args)

    def open(self, symbol: str, side: str, volume: float, magic: int, comment: str) -> dict:
        args = {"symbol": self.broker_name(symbol), "side": side, "volume": volume}
        return self.client.call("open", args | {"magic": magic, "comment": comment})

    def close(self, ticket: int) -> dict:
        return self.client.call("close", {"ticket": ticket})
