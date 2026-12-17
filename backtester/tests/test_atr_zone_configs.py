"""The three committed `atr_zone_e50` configs (B1-atr-zone-e50 AC-30)."""

import json
from pathlib import Path

import pytest

from backtester.domain.strategy.config import parse_config
from backtester.domain.strategy.registry import STRATEGY_TYPES

FOLDER = Path(__file__).resolve().parent.parent / "strategies" / "atr_zone_e50"
WANT = {
    "xauusd_v2": ("mz50", 0.70, "short"),
    "xauusd_v1": ("mz0", 1.0, "short"),
    "xauusd_v2_both": ("mz50", 0.70, "both"),
}


@pytest.mark.parametrize("name", WANT)
def test_ac30_config(name: str) -> None:
    data = json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))
    parsed = parse_config(data, STRATEGY_TYPES)
    take_profit, sl_fraction, direction = WANT[name]
    assert data["type"] == "atr_zone_e50"
    assert data["instruments"] == ["XAUUSD"]
    assert data["period"] == {"from": "2026-01-02", "to": "2026-12-15"}
    assert data["risk"] == {"volume": 1.0}
    assert data["costs"] == {"spread_points": "bar", "slippage_points": 5}
    assert data["params"]["take_profit"] == take_profit
    assert data["params"]["sl_fraction"] == sl_fraction
    assert data["params"]["direction"] == direction
    assert parsed.params.take_profit == take_profit


def test_ac30_exactly_three_files() -> None:
    assert sorted(p.name for p in FOLDER.glob("*")) == sorted(f"{n}.json" for n in WANT)


def test_ac33_golden_case_has_real_xauusd_bars_and_a_trade() -> None:
    case = Path(__file__).resolve().parent / "golden" / "atr_zone_e50"
    assert (case / "case" / "m1.parquet").stat().st_size <= 2_000_000
    trades = json.loads((case / "v1" / "engine-4" / "trades.json").read_text(encoding="utf-8"))
    assert len(trades) >= 1
