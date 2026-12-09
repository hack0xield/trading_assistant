"""The skeleton's metric set (B1-walking-skeleton AC-37, D-5). `B1-run-store` widens it."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from backtester.domain.execution.broker import Trade

STARTING_BALANCE = 100_000.0


@dataclass(frozen=True)
class Metrics:
    trades: int
    wins: int
    win_rate: float | None
    net_points: float
    net_usd: float
    starting_balance: float
    final_balance: float
    max_drawdown_points: float
    max_drawdown_usd: float
    commission_usd: float
    swap_usd: float

    def as_dict(self) -> dict:
        return asdict(self)


def _max_drawdown(results: list[float], start: float) -> float:
    """The largest drop from the running peak of `start` plus the results so far, positive."""
    balance = peak = start
    worst = 0.0
    for r in results:
        balance += r
        peak = max(peak, balance)
        worst = max(worst, peak - balance)
    return worst


def metrics(trades: list[Trade], starting_balance: float = STARTING_BALANCE) -> Metrics:
    """Sums come from each trade's rounded points and USD and are rounded again (plan 1.4).

    A win is a trade with points above 0.
    """
    points = [t.points for t in trades]
    usd = [t.usd for t in trades]
    wins = sum(1 for p in points if p > 0)
    net_usd = round(sum(usd), 2) + 0.0
    return Metrics(
        trades=len(trades),
        wins=wins,
        win_rate=round(wins / len(trades), 4) if trades else None,
        net_points=round(sum(points), 1) + 0.0,
        net_usd=net_usd,
        starting_balance=starting_balance,
        final_balance=round(starting_balance + net_usd, 2),
        max_drawdown_points=round(_max_drawdown(points, 0.0), 1) + 0.0,
        max_drawdown_usd=round(_max_drawdown(usd, starting_balance), 2) + 0.0,
        commission_usd=round(sum(t.commission for t in trades), 2) + 0.0,
        swap_usd=round(sum(t.swap for t in trades), 2) + 0.0,
    )
