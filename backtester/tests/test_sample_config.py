"""The committed sample config (B1-walking-skeleton AC-46, D-6)."""

import json
from pathlib import Path

from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.config import parse_config

PROJECT = Path(__file__).resolve().parent.parent
SAMPLE = PROJECT / "strategies" / "sample_ma_cross" / "eurusd_h1.json"


def test_sample_config_parses() -> None:
    config, params = parse_config(json.loads(SAMPLE.read_text(encoding="utf-8")))
    assert (config.type, config.symbol, config.timeframe) == (
        "sample_ma_cross",
        "EURUSD",
        Timeframe.H1,
    )
    assert (config.volume, config.spread_points) == (1.0, 10)
    assert (params.fast, params.slow) == (10, 30)


def test_sample_symbol_is_in_the_broker_profile() -> None:
    profile = json.loads((PROJECT / "brokers" / "metaquotes-demo.json").read_text())
    assert "EURUSD" in profile["symbols"]


def test_strategies_reach_the_image() -> None:
    assert "!strategies/" in (PROJECT / ".dockerignore").read_text().splitlines()
    assert "COPY --chown=app:app strategies /app/strategies" in (PROJECT / "Dockerfile").read_text()
