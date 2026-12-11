"""The committed sample config (B1-strategy-sdk AC-8; B1-walking-skeleton AC-46, D-6)."""

import json
from pathlib import Path

from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.config import parse_config
from backtester.domain.strategy.registry import STRATEGY_TYPES

PROJECT = Path(__file__).resolve().parent.parent
SAMPLE = PROJECT / "strategies" / "sample_ma_cross" / "eurusd_h1.json"


def test_sample_config_parses() -> None:
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    parsed = parse_config(data, STRATEGY_TYPES)
    config = parsed.config
    assert (config.type, config.instruments, config.timeframes) == (
        "sample_ma_cross",
        ["EURUSD"],
        [Timeframe.H1],
    )
    assert (config.risk.volume, config.costs.spread_points) == (1.0, 10)
    assert (parsed.params.fast, parsed.params.slow) == (10, 30)
    assert set(data) == {"type", "instruments", "timeframes", "risk", "costs", "params"}


def test_sample_symbol_is_in_the_broker_profile() -> None:
    profile = json.loads((PROJECT / "brokers" / "metaquotes-demo.json").read_text())
    assert "EURUSD" in profile["symbols"]


def test_strategies_reach_the_image() -> None:
    assert "!strategies/" in (PROJECT / ".dockerignore").read_text().splitlines()
    assert "COPY --chown=app:app strategies /app/strategies" in (PROJECT / "Dockerfile").read_text()


def test_the_parts_config_turns_every_part_on_and_sizes_by_percent() -> None:
    data = json.loads((SAMPLE.parent / "eurusd_h1_parts.json").read_text(encoding="utf-8"))
    parsed = parse_config(data, STRATEGY_TYPES)
    assert (parsed.config.risk.mode, parsed.config.risk.percent) == ("percent", 1)
    p = parsed.params
    assert p.session != "all" and p.min_atr_points > 0 and p.max_atr_points > 0
    assert p.trail_points > 0 and p.breakeven_at_points > 0
    assert p.partial_at_points > 0 and p.max_bars > 0 and p.stop_points > 0
