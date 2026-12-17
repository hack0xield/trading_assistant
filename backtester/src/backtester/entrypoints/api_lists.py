"""`GET /api/v1/strategies`, `GET /api/v1/strategies/{type}/{name}` and `GET /api/v1/runs`: the
strategy list with run counts and tiers, a stored config, and the indexed runs, filtered, sorted
and paged (B2-run-viewer AC-1–AC-4, B4-api AC-1–AC-8).

The index is opened per request through a read-only connection (plan 1.4); any SQLite error or a
missing file answers 503.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backtester.adapters.storage.configs import ConfigStore
from backtester.adapters.storage.live_runs import stop_requests
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.run_index import ReadOnlyRunIndex, RunFilter
from backtester.domain.jobs.jobs import escape_controls
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.runs.index import tier
from backtester.domain.strategy.base import Strategy
from backtester.entrypoints.api_jobs import Detail

UNAVAILABLE = "run index unavailable"
NO_NAME = "-"  # the shown name of an empty one (B1-run-store AC-55)
TYPE_PATTERN = r"^[a-z0-9_]{1,64}$"
NAME_PATTERN = r"^[a-z0-9_-]{1,64}$"  # B4-jobs AC-3; `-` is also the empty name
TYPE_RE, NAME_RE = re.compile(TYPE_PATTERN), re.compile(NAME_PATTERN)
DAY = r"^\d{4}-\d{2}-\d{2}$"
TIME = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"


STOP_NOTE = (
    "UTC, YYYY-MM-DDTHH:MM:SSZ: when a stop request of this `running` run was stored; null for "
    "every run without one (B3-live-launcher AC-32)."
)


def config_path(type_: str, name: str) -> str:
    return f"strategies/{type_}/{name}.json"


class StrategyOut(BaseModel):
    name: str
    config: str | None
    runs: int
    tier: str
    saved: bool | None = Field(
        description="true for a config saved from the UI, which can be deleted; false for one "
        "of the repository; null for a name that has runs but no config."
    )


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
    timeframe: str = Field(description="The run's lowest timeframe.")
    first_day: str
    last_day: str
    requester: str
    trades: int
    net_usd: float
    link: str | None = Field(
        description="`<WEB_BASE_URL>/runs/<run_id>`; null when `WEB_BASE_URL` is not set."
    )
    mode: Literal["backtest", "live", "signal"] = Field(
        description="`backtest` for a historical run; `live` or `signal` for a run on live data."
    )
    status: Literal["done", "running", "stopped", "failed"] = Field(
        description="`done` for a stored backtest; `running`, `stopped` or `failed` for live."
    )
    position: RunPositionOut | None = Field(
        description="A `running` run's open position; null while flat and for every other run."
    )
    open_positions: RunOpenPositionsOut | None = Field(
        description="A `running` hedging run's open positions; null while it holds none and for "
        "every other run."
    )
    terminal_off_since: str | None = Field(
        description="UTC, YYYY-MM-DDTHH:MM:SSZ: since when a `running` run's terminal does not "
        "answer; null when it does and for every other run."
    )
    stop_requested: str | None = Field(description=STOP_NOTE)


class RunPositionOut(BaseModel):
    side: Literal["long", "short"]
    volume: float = Field(description="lots")
    price: float = Field(description="the average entry price")
    floating_usd: float = Field(description="the account's equity minus its balance")
    as_of: str = Field(description="UTC, YYYY-MM-DDTHH:MM:SSZ: the end of the last stored bar")


class RunOpenPositionsOut(BaseModel):
    count: int = Field(description="the run's open positions")
    floating_usd: float = Field(description="their floating P&L together, USD")
    as_of: str = Field(description="UTC, YYYY-MM-DDTHH:MM:SSZ: the end of the last stored bar")


class RunsOut(BaseModel):
    runs: list[RunRowOut]
    total: int


def _day(value: str | None, name: str) -> str | None:
    if value is not None:
        try:
            date.fromisoformat(value)
        except ValueError:
            raise HTTPException(422, f"{name}: not a date YYYY-MM-DD") from None
    return value


def _time(value: str | None, name: str) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        raise HTTPException(422, f"{name}: not a UTC time YYYY-MM-DDTHH:MM:SSZ") from None


def lists_router(
    db_path: Path,
    store: ConfigStore,
    types: Mapping[str, type[Strategy]],
    tier_n: int,
    web_base_url: str | None = None,
    reader: RunReader | None = None,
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
        configs = store.names()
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
                            saved=store.saved(type_, name),
                        )
                        for name in names
                    ],
                )
            )
        return StrategiesOut(types=out)

    @router.get("/api/v1/strategies/{type}/{name}", responses={404: {"model": Detail}})
    def strategy_config(type: str, name: str) -> dict[str, Any]:
        """The JSON object of `strategies/<type>/<name>.json` as stored."""
        missing = HTTPException(404, escape_controls(f"no strategy config {type}/{name}"))
        if not TYPE_RE.fullmatch(type) or not NAME_RE.fullmatch(name):
            raise missing
        path = store.path(type, name)
        if path is None:
            raise missing
        try:
            data = json.loads(path.read_text("utf-8"))
            json.dumps(data, allow_nan=False)  # NaN or Infinity could not be answered
        except (OSError, ValueError, RecursionError):
            raise missing from None
        if not isinstance(data, dict):
            raise missing
        return data

    @router.get("/api/v1/runs")
    def runs(
        type: Annotated[str | None, Query(pattern=TYPE_PATTERN)] = None,
        strategy: Annotated[str | None, Query(pattern=NAME_PATTERN)] = None,
        symbol: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_.#-]{1,32}$")] = None,
        timeframe: Timeframe | None = None,
        requester: Annotated[str | None, Query(pattern=NAME_PATTERN)] = None,
        from_: Annotated[str | None, Query(alias="from", pattern=DAY)] = None,
        to: Annotated[str | None, Query(pattern=DAY)] = None,
        created_after: Annotated[str | None, Query(pattern=TIME)] = None,
        mode: Literal["backtest", "live", "signal"] | None = None,
        status: Literal["done", "running", "stopped", "failed"] | None = None,
        running: bool | None = None,
        sort: Literal["created", "net_usd"] = "created",
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
    ) -> RunsOut:
        """The indexed runs matching every filter given: newest first, or by net profit with
        `sort=net_usd`. `from` and `to` match runs whose period overlaps them; `strategy=-` is the
        empty name. `running=false` leaves the `running` runs out and `running=true` keeps only
        them (B3-live-view AC-29)."""
        found = RunFilter(
            type=type,
            name="" if strategy == NO_NAME else strategy,
            symbol=symbol,
            timeframe=timeframe.value if timeframe else None,
            requester=requester,
            from_day=_day(from_, "from"),
            to_day=_day(to, "to"),
            created_after=_time(created_after, "created_after"),
            mode=mode,
            status=status,
            running=running,
        )
        index = open_index()
        try:
            rows = index.find(found, sort, limit, offset)
            total = index.total(found)
        except sqlite3.Error as e:
            raise HTTPException(503, UNAVAILABLE) from e
        finally:
            index.close()

        def live(run_id: str, status: str) -> dict:
            if status != "running" or reader is None:
                return {"position": None, "open_positions": None, "terminal_off_since": None}
            try:
                return reader.live_state(run_id)
            except (OSError, ValueError):  # the folder is gone or half-written
                return {"position": None, "open_positions": None, "terminal_off_since": None}

        asked = stop_requests(db_path, [r.run_id for r in rows if r.run_status == "running"])
        return RunsOut(
            runs=[
                RunRowOut(
                    run_id=r.run_id, created_utc=r.created_utc, type=r.type,
                    strategy=r.name or NO_NAME, symbol=r.symbol, timeframe=r.timeframe,
                    first_day=r.first_day, last_day=r.last_day, requester=r.requester,
                    trades=r.trades, net_usd=r.net_usd,
                    link=f"{web_base_url}/runs/{r.run_id}" if web_base_url else None,
                    mode=r.run_mode, status=r.run_status, **live(r.run_id, r.run_status),
                    stop_requested=asked.get(r.run_id),
                )
                for r in rows
            ],
            total=total,
        )  # fmt: skip

    return router
