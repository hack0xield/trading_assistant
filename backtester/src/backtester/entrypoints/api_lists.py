"""`GET /api/v1/strategies` and `GET /api/v1/runs`: the strategy list with run counts and tiers,
and the indexed runs, paged (B2-run-viewer AC-1–AC-4).

The index is opened per request through a read-only connection (plan 1.4); any SQLite error or a
missing file answers 503.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backtester.adapters.storage.run_index import ReadOnlyRunIndex
from backtester.domain.runs.index import tier
from backtester.domain.strategy.base import Strategy
from backtester.entrypoints.cli_runs import config_names

UNAVAILABLE = "run index unavailable"
NO_NAME = "-"  # the shown name of an empty one (B1-run-store AC-55)


def config_path(type_: str, name: str) -> str:
    return f"strategies/{type_}/{name}.json"


class StrategyOut(BaseModel):
    name: str
    config: str | None
    runs: int
    tier: str


class TypeOut(BaseModel):
    type: str
    version: int | None
    runs: int
    strategies: list[StrategyOut]


class StrategiesOut(BaseModel):
    types: list[TypeOut]


class RunRowOut(BaseModel):
    run_id: str
    created_utc: str
    type: str
    strategy: str
    symbol: str
    timeframe: str
    first_day: str
    last_day: str
    requester: str
    trades: int
    net_usd: float


class RunsOut(BaseModel):
    runs: list[RunRowOut]
    total: int


def lists_router(
    db_path: Path, strategies_dir: Path, types: Mapping[str, type[Strategy]], tier_n: int
) -> APIRouter:
    router = APIRouter()

    def open_index() -> ReadOnlyRunIndex:
        try:
            return ReadOnlyRunIndex(db_path)
        except sqlite3.Error as e:
            raise HTTPException(503, UNAVAILABLE) from e

    @router.get("/api/v1/strategies")
    def strategies() -> StrategiesOut:
        """Every strategy type of the registry or the index, with its strategies and tiers."""
        index = open_index()
        try:
            counts, type_runs = index.counts(), index.type_runs()
        except sqlite3.Error as e:
            raise HTTPException(503, UNAVAILABLE) from e
        finally:
            index.close()
        configs = config_names(strategies_dir)
        out = []
        for type_ in sorted(set(types) | set(type_runs) | {t for t, _ in configs}):
            names = sorted({n for t, n in configs | set(counts) if t == type_})
            cls = types.get(type_)
            out.append(
                TypeOut(
                    type=type_,
                    version=cls.version if cls else None,
                    runs=type_runs.get(type_, 0),
                    strategies=[
                        StrategyOut(
                            name=name or NO_NAME,
                            config=config_path(type_, name) if (type_, name) in configs else None,
                            runs=counts.get((type_, name), 0),
                            tier=tier(counts.get((type_, name), 0), tier_n),
                        )
                        for name in names
                    ],
                )
            )
        return StrategiesOut(types=out)

    @router.get("/api/v1/runs")
    def runs(
        type: str | None = None,
        strategy: str | None = None,
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ) -> RunsOut:
        """The indexed runs matching the filters, newest first; `strategy=-` is the empty name."""
        name = "" if strategy == NO_NAME else strategy
        index = open_index()
        try:
            rows = index.find(type, name, limit, offset)
            total = index.total(type, name)
        except sqlite3.Error as e:
            raise HTTPException(503, UNAVAILABLE) from e
        finally:
            index.close()
        return RunsOut(
            runs=[
                RunRowOut(
                    run_id=r.run_id, created_utc=r.created_utc, type=r.type,
                    strategy=r.name or NO_NAME, symbol=r.symbol, timeframe=r.timeframe,
                    first_day=r.first_day, last_day=r.last_day, requester=r.requester,
                    trades=r.trades, net_usd=r.net_usd,
                )
                for r in rows
            ],
            total=total,
        )  # fmt: skip

    return router
