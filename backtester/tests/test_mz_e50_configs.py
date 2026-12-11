"""The fifteen `margin_zone_e50` configs: runs A, B, C and D on EURUSD, GBPUSD and XAUUSD
(B1-mz-e50-core AC-34, D-8) and a `_c_money` of each symbol sized by 1000 money
(B1-shared-parts AC-36)."""

import json
from pathlib import Path

import pytest

from backtester.domain.strategy.config import parse_config
from backtester.domain.strategy.registry import STRATEGY_TYPES

FOLDER = Path(__file__).resolve().parent.parent / "strategies" / "margin_zone_e50"
SYMBOLS = ("eurusd", "gbpusd", "xauusd")
# Runs of source §12: the take profit and whether the early exit is on.
RUNS = {"a": ("mz100", False), "b": ("mz0", False), "c": ("mz0", True), "d": ("mz0", True)}
# The median M1 spread of each symbol over 2025 (UTC months 2025-01 to 2025-12), measured on the
# local price cache on 2026-12-10: 370,639, 370,873 and 351,821 bars.
MEDIAN_SPREAD = {"eurusd": 4, "gbpusd": 6, "xauusd": 16}
NAMES = [f"{s}_{r}" for s in SYMBOLS for r in RUNS]
MONEY_NAMES = [f"{s}_c_money" for s in SYMBOLS]


def load(name: str) -> dict:
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


def test_the_folder_holds_exactly_the_fifteen_configs() -> None:
    names = NAMES + MONEY_NAMES
    assert sorted(p.name for p in FOLDER.iterdir()) == sorted(f"{n}.json" for n in names)


@pytest.mark.parametrize("symbol", SYMBOLS)
def test_a_money_config_is_its_c_config_with_a_money_risk(symbol: str) -> None:
    money = load(f"{symbol}_c_money")
    parse_config(money, STRATEGY_TYPES)
    assert money.pop("risk") == {"mode": "money", "money": 1000}
    c = load(f"{symbol}_c")
    c.pop("risk")
    assert money == c


@pytest.mark.parametrize("name", NAMES)
def test_every_config_is_valid_and_runs_the_same_period_with_both_datasets(name: str) -> None:
    data = load(name)
    parse_config(data, STRATEGY_TYPES)
    symbol, run = name.split("_")
    assert data["type"] == "margin_zone_e50"
    assert data["instruments"] == [symbol.upper()]
    assert data["timeframes"] == ["M1", "H4"]
    assert data["risk"] == {"volume": 1.0}
    assert data["period"] == {"from": "2020-10-01", "to": "2026-09-30"}
    assert data["datasets"] == ["cme_margins", "trading_calendar"]
    take_profit, early_exit = RUNS[run]
    expected = {"take_profit": take_profit, "early_exit": early_exit}
    if run == "d":
        expected["chain"] = True
    assert data["params"] == expected


@pytest.mark.parametrize("symbol", SYMBOLS)
def test_the_runs_of_a_symbol_share_one_costs_block_with_its_2025_median_spread(
    symbol: str,
) -> None:
    costs = [load(f"{symbol}_{run}")["costs"] for run in RUNS]
    assert costs[0] == costs[1] == costs[2] == costs[3]
    assert costs[0] == {"spread_points": "bar", "min_spread_points": MEDIAN_SPREAD[symbol]}
