"""The known strategy types by id (B1-walking-skeleton AC-4)."""

from __future__ import annotations

from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.sample_ma_cross import SampleMaCross

STRATEGY_TYPES: dict[str, type[Strategy]] = {SampleMaCross.type_id: SampleMaCross}
