"""Trading costs of the simulated broker: spread, commission, slippage and swaps
(B1-costs-margin AC-4, AC-6–AC-11, D-1–D-4). Pure rules; the broker applies them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from backtester.domain.market.broker import ServerTimeRule
from backtester.domain.refdata.rows import Row

_SWAP_POINTS = 1  # `swap_mode` 1: swaps in points; mode 0 charges none
_NO_SWAP = 0
_MARGIN_CFD = 4  # `calc_mode` 4: margin follows the price; mode 0 is forex


@dataclass(frozen=True)
class CostSettings:
    """`spread_points` None means the spread of each M1 bar, never below `min_spread_points`."""

    spread_points: int | None
    min_spread_points: int = 0
    commission_per_lot: float = 0.0
    slippage_points: int = 0


@dataclass(frozen=True)
class AccountSettings:
    """The simulated account: USD balance at the start and the leverage (AC-2, D-5)."""

    balance: float = 100_000.0
    leverage: int = 100
    mode: Literal["netting", "hedging"] = "netting"


@dataclass(frozen=True)
class AccountInfo:
    """The account as the strategy sees it, in USD (AC-15, AC-18)."""

    balance: float
    equity: float
    margin: float
    free_margin: float


@dataclass(frozen=True)
class Terms:
    """The `instrument_specs` values the costs and the margin need, as of one time."""

    swap_mode: int
    swap_long: float
    swap_short: float
    swap_rollover3days: int
    calc_mode: int
    contract_size: float
    margin_in_base: bool


def day_ends(rule: ServerTimeRule, after: datetime, until: datetime) -> list[tuple[datetime, int]]:
    """The UTC time of each broker day end (00:00 server time) in (`after`, `until`], with the
    weekday of the day that ends (0 Sunday … 6 Saturday)."""
    out: list[tuple[datetime, int]] = []
    midnight = rule.to_server(after).replace(hour=0, minute=0, second=0, microsecond=0)
    midnight -= timedelta(days=1)  # a DST edge can put the first end before `after`'s date
    while True:
        midnight += timedelta(days=1)
        utc = rule.to_utc(midnight)
        if utc > until:
            return out
        if utc > after:
            out.append((utc, (midnight - timedelta(days=1)).isoweekday() % 7))


def commission(costs: CostSettings, volume: float) -> float:
    """The commission of one fill of `volume` lots, at most 0, rounded to cents (AC-6)."""
    return -round(costs.commission_per_lot * volume, 2) + 0.0


def swap(terms: Terms, direction: int, volume: float, point: float, weekday: int) -> float:
    """The swap for holding `volume` lots over the end of the day `weekday`, rounded to cents:
    none on Saturday and Sunday, three times on the triple-swap day (AC-9–AC-11)."""
    if terms.swap_mode == _NO_SWAP or weekday in (0, 6):
        return 0.0
    if terms.swap_mode != _SWAP_POINTS:
        raise ValueError(f"swap mode {terms.swap_mode} is not supported")
    rate = terms.swap_long if direction == 1 else terms.swap_short
    charge = rate * point * terms.contract_size * volume
    if weekday == terms.swap_rollover3days:
        charge *= 3
    return round(charge, 2) + 0.0


def margin(terms: Terms, volume: float, price: float, leverage: int) -> float:
    """The USD margin of `volume` lots at `price` (AC-13): contract size per lot ÷ leverage for
    `calc_mode` 0, and × price for `calc_mode` 4; × price again when the margin is in the base
    currency."""
    value = volume * terms.contract_size / leverage
    if terms.calc_mode == _MARGIN_CFD:
        value *= price
    if terms.margin_in_base:
        value *= price
    return value


_FOREX = 0
_USD = "USD"


def _row_problem(symbol: str, row: Row) -> str | None:
    swap_mode, calc_mode = int(row["swap_mode"]), int(row["calc_mode"])  # type: ignore[call-overload]
    if swap_mode not in (_NO_SWAP, _SWAP_POINTS):
        return f"{symbol}: swap mode {swap_mode} is not supported yet"
    if calc_mode not in (_FOREX, _MARGIN_CFD):
        return f"{symbol}: margin calc mode {calc_mode} is not supported yet"
    if float(row["margin_initial"]) > 0:  # type: ignore[arg-type]
        return f"{symbol}: fixed margin per lot is not supported yet"
    margin_in = str(row["currency_margin"])
    in_base = (
        calc_mode == _FOREX and row["currency_profit"] == _USD and margin_in == row["currency_base"]
    )
    if margin_in != _USD and not in_base:
        return f"{symbol}: margin in {margin_in} is not supported yet"
    return None


def unsupported(symbol: str, rows: list[Row], start: datetime, end: datetime) -> str | None:
    """Why a run of `symbol` over [`start`, `end`) can't be simulated (AC-12, AC-17): the text for
    the first row, by `valid_from`, that holds a swap mode, margin mode, fixed margin or margin
    currency not supported yet and is valid at some time of the run. A row is valid until the next
    row's `valid_from`; the earliest row also before its own."""
    ordered = sorted(rows, key=lambda r: r["valid_from"])  # type: ignore[arg-type, return-value]
    for i, row in enumerate(ordered):
        first = row["valid_from"] if i > 0 else None
        until = ordered[i + 1]["valid_from"] if i + 1 < len(ordered) else None
        if (first is not None and first >= end) or (until is not None and until <= start):  # type: ignore[operator]
            continue
        problem = _row_problem(symbol, row)
        if problem is not None:
            return problem
    return None
