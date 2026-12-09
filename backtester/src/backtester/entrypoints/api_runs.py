"""Read endpoints for one stored run: record and metrics, trades, chart data
(B1-minimal-chart AC-12–AC-17, D-3, D-4, D-6).

No endpoint here calls the bridge (AC-18) or writes. Every run ID is checked by `is_run_id`
before it reaches the reader, so a malformed one builds no path (AC-17, 9.1).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from backtester.adapters.mt5.client import clean
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.ulid import is_run_id

CHART_MAX_BARS = 200_000  # AC-14, D-6


class _Out(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class StrategyOut(_Out):
    type: str
    version: int | str = Field(description="an integer; a string in runs stored before B1")


class AccountOut(_Out):
    login: int
    server: str


class BrokerProfileOut(_Out):
    id: str
    sha256: str


class InstrumentOut(_Out):
    symbol: str
    digits: int
    contract_size: float
    currency_profit: str


class PeriodOut(_Out):
    from_: str = Field(alias="from", description="first broker day, YYYY-MM-DD")
    to: str = Field(description="last broker day, YYYY-MM-DD")
    start_utc: str
    end_utc: str


class BarsInfoOut(_Out):
    count: int
    first_utc: str
    last_utc: str
    sha256: str


class TimeframeInfoOut(_Out):
    timeframe: str
    count: int
    first_utc: str | None
    last_utc: str | None
    sha256: str


class ChartElementOut(_Out):
    name: str
    kind: Literal["line", "level", "zone", "marker"]


class RecordOut(_Out):
    """`record.json` as stored (B1-walking-skeleton AC-35). `timeframes` and `chart_elements`
    come with B1-strategy-sdk (AC-24, AC-33); runs stored before have neither."""

    run_id: str
    created_utc: str
    strategy: StrategyOut
    engine_version: str
    app_version: str
    account: AccountOut
    broker_profile: BrokerProfileOut
    instrument: InstrumentOut
    timeframe: str
    period: PeriodOut
    config: dict
    config_sha256: str
    seed: int
    bars: BarsInfoOut
    timeframes: list[TimeframeInfoOut] | None = Field(None, description="lowest first")
    chart_elements: list[ChartElementOut] | None = Field(None, description="in declared order")


class MetricsOut(_Out):
    """`metrics.json` as stored (B1-walking-skeleton AC-37)."""

    trades: int
    wins: int
    win_rate: float | None
    net_points: float
    net_usd: float
    starting_balance: float
    final_balance: float
    max_drawdown_points: float
    max_drawdown_usd: float


class RunOut(_Out):
    record: RecordOut
    metrics: MetricsOut
    chart: bool = Field(description="whether the run folder holds bars.parquet")


class TradeOut(_Out):
    direction: Literal["long", "short"]
    entry_time: str = Field(description="UTC, YYYY-MM-DDTHH:MM:SSZ")
    entry_price: float
    exit_time: str = Field(description="UTC, YYYY-MM-DDTHH:MM:SSZ")
    exit_price: float
    volume: float
    points: float
    usd: float
    exit_reason: Literal["signal", "end_of_run"]


class TradesOut(_Out):
    trades: list[TradeOut]


class ChartBarsOut(_Out):
    time: list[int] = Field(description="bar open times, Unix seconds (UTC)")
    open: list[float]
    high: list[float]
    low: list[float]
    close: list[float]


class ElementOut(_Out):
    name: str
    time: list[int] = Field(description="Unix seconds (UTC)")
    value: list[float]


class ChartOut(_Out):
    bars: ChartBarsOut
    elements: list[ElementOut] = Field(description="sorted by name")


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def runs_router(reader: RunReader) -> APIRouter:
    router = APIRouter(prefix="/api/v1/runs")

    def stored(run_id: str) -> str:
        """The ID, once it is a ULID and its folder exists; otherwise 404 (AC-17)."""
        if not is_run_id(run_id) or not reader.exists(run_id):
            raise HTTPException(404, f"run not found: {clean(run_id)}")
        return run_id

    # Unset optional fields stay out, so an older run answers as it did (B1-strategy-sdk AC-42).
    @router.get("/{run_id}", response_model=RunOut, response_model_exclude_unset=True)
    def get_run(run_id: str) -> dict:
        run_id = stored(run_id)
        return {
            "record": reader.record(run_id),
            "metrics": reader.metrics(run_id),
            "chart": reader.has_chart(run_id),
        }

    @router.get("/{run_id}/trades", response_model=TradesOut)
    def get_trades(run_id: str) -> dict:
        run_id = stored(run_id)
        rows = reader.trades(run_id)
        for row in rows:
            row["entry_time"] = _iso(row["entry_time"])
            row["exit_time"] = _iso(row["exit_time"])
        return {"trades": rows}

    @router.get("/{run_id}/chart", response_model=ChartOut)
    def get_chart(run_id: str) -> Response:
        """JSON the reader encodes, so the bar arrays skip pydantic validation (spec 7.2)."""
        run_id = stored(run_id)
        if not reader.has_chart(run_id):
            raise HTTPException(404, f"no chart data for run {run_id}")
        n = reader.bar_count(run_id)
        if n > CHART_MAX_BARS:
            raise HTTPException(
                422, f"run has {n} bars; charts above 200,000 bars come with range loading"
            )
        return Response(reader.chart_json(run_id), media_type="application/json")

    return router
