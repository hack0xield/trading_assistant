"""P&L and win rate of a run's trades by entry hour, weekday, session and direction
(B5-trade-breakdown AC-2–AC-9, D-2–D-4)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from backtester.domain.market.broker import ServerTimeRule
from backtester.domain.strategy.parts.filters import in_session

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
SESSIONS = ("asia", "london", "new_york")
OUTSIDE = "outside"
DIRECTIONS = ("long", "short")


class _Group:
    __slots__ = ("gross_loss", "gross_profit", "net", "trades", "wins")

    def __init__(self) -> None:
        self.trades = self.wins = 0
        self.net = self.gross_profit = self.gross_loss = 0.0

    def add(self, usd: float) -> None:
        self.trades += 1
        self.net += usd
        if usd > 0:
            self.wins += 1
            self.gross_profit += usd
        elif usd < 0:
            self.gross_loss -= usd

    def figures(self) -> dict:
        """Rounded as `metrics()` rounds the run's own (plan 1.3)."""
        gross_profit = round(self.gross_profit, 2) + 0.0
        gross_loss = round(self.gross_loss, 2) + 0.0
        return {
            "trades": self.trades,
            "wins": self.wins,
            "win_rate": round(self.wins / self.trades, 4) if self.trades else None,
            "net_usd": round(self.net, 2) + 0.0,
            "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss > 0 else None,
        }


def breakdown(trades: Iterable[tuple[datetime, str, float]], rule: ServerTimeRule | None) -> dict:
    """Groups each trade `(entry time UTC, "long" | "short", usd)` by its entry time (D-4).

    Hours and weekdays are in broker server time by `rule` (D-2); a trade counts in every
    session that holds its entry and in `outside` only when in none (D-3). `rule` may be None
    only when there are no trades (spec 6.8).
    """
    hours = [_Group() for _ in range(24)]
    weekdays = [_Group() for _ in WEEKDAYS]
    sessions = {name: _Group() for name in (*SESSIONS, OUTSIDE)}
    directions = {name: _Group() for name in DIRECTIONS}
    n = 0
    for entry, direction, usd in trades:
        if rule is None:
            raise ValueError("a run with trades needs its broker's server time rule")
        server = rule.to_server(entry)
        n += 1
        hours[server.hour].add(usd)
        weekdays[server.weekday()].add(usd)
        for name in [s for s in SESSIONS if in_session(s, entry)] or [OUTSIDE]:
            sessions[name].add(usd)
        directions[direction].add(usd)
    return {
        "trades": n,
        "by_hour": [{"hour": h, **g.figures()} for h, g in enumerate(hours)],
        "by_weekday": [
            {"weekday": name, **g.figures()} for name, g in zip(WEEKDAYS, weekdays, strict=True)
        ],
        "by_session": [{"session": name, **g.figures()} for name, g in sessions.items()],
        "by_direction": [{"direction": name, **g.figures()} for name, g in directions.items()],
    }
