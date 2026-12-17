"""The known strategy types (B1-walking-skeleton AC-4; B1-strategy-sdk AC-28).

`REGISTERED` lists every type, so the checks see two that share an id; `STRATEGY_TYPES` keys
them by id.
"""

from __future__ import annotations

from backtester.domain.strategy.atr_zone_e50.strategy import AtrZoneE50
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.margin_zone_e50.strategy import MarginZoneE50
from backtester.domain.strategy.sample_ma_cross import SampleMaCross

REGISTERED: tuple[type[Strategy], ...] = (
    SampleMaCross,
    MarginZoneE50,
    AtrZoneE50,
)
STRATEGY_TYPES: dict[str, type[Strategy]] = {t.type_id: t for t in REGISTERED}
