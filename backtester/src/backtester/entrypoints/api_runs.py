"""Read endpoints for one stored run: record and metrics, trades, chart data
(B1-minimal-chart AC-12–AC-17, D-3, D-4, D-6).

No endpoint here calls the bridge (AC-18) or writes. Every run ID is checked by `is_run_id`
before it reaches the reader, so a malformed one builds no path (AC-17, 9.1).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from backtester.adapters.mt5.client import clean
from backtester.adapters.storage.run_files import BadChartRange, NoBrokerProfile, RunReader
from backtester.adapters.storage.ulid import is_run_id
from backtester.domain.market.broker import BrokerProfile

ORDER_TYPES = ("market", "limit", "stop", "close", "position")  # B2-run-viewer AC-60


class _Out(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class StrategyOut(_Out):
    type: str
    version: int | str = Field(description="an integer; a string in runs stored before B1")
    name: str | None = Field(None, description="the strategy's name; absent before B1-run-store")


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
    requester: str | None = Field(None, description="absent before B1-run-store")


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
    exit_reason: Literal["signal", "stop_loss", "take_profit", "end_of_run"]
    initial_sl: float | None = Field(description="null: no stop, or an old run")
    initial_tp: float | None = Field(description="null: no target, or an old run")


class TradesOut(_Out):
    trades: list[TradeOut]


class ChartBarsOut(_Out):
    time: list[int] = Field(description="bar open times, Unix seconds (UTC)")
    open: list[float]
    high: list[float]
    low: list[float]
    close: list[float]


class ElementColumnsOut(_Out):
    """The columns of one element's values (B2-run-viewer AC-11): `value` for a line or level,
    `low` and `high` for a zone, `value` and `text` for a marker; a removed final value is null."""

    time: list[int] = Field(description="chart bar open times, Unix seconds (UTC)")
    value: list[float | None] | None = None
    low: list[float | None] | None = None
    high: list[float | None] | None = None
    text: list[str | None] | None = None


class ElementEdgeOut(_Out):
    """An element's values at one edge of the range, at most one row per view (AC-95)."""

    used: ElementColumnsOut
    final: ElementColumnsOut


class ElementOut(_Out):
    name: str
    kind: Literal["line", "level", "zone", "marker"]
    has_final: bool = Field(description="whether the run has any final row for the element")
    used: ElementColumnsOut
    final: ElementColumnsOut
    before: ElementEdgeOut | None = Field(
        None, description="the last value before `from`; absent for a marker (AC-95)"
    )
    after: ElementEdgeOut | None = Field(
        None, description="the first value at or after `to`; absent for a marker (AC-95)"
    )


class ChartOut(_Out):
    timeframe: str = Field(description="the chart timeframe the server picked (AC-9)")
    from_: int = Field(alias="from", description="Unix seconds (UTC), inclusive")
    to: int = Field(description="Unix seconds (UTC), exclusive")
    bars: ChartBarsOut
    elements: list[ElementOut] = Field(description="in declaration order")


class OrdersColumnsOut(_Out):
    """One list per column of `orders.parquet`, rows in file order (B2-run-viewer AC-7)."""

    order_id: list[int | None]
    time: list[int] = Field(description="Unix seconds (UTC)")
    event: list[str]
    type: list[str]
    side: list[str]
    volume: list[float | None]
    price: list[float | None]
    sl: list[float | None]
    tp: list[float | None]
    expires: list[int | None] = Field(description="Unix seconds (UTC)")
    oco: list[str | None]
    fill_price: list[float | None]
    reason: list[str | None]


class OrdersOut(_Out):
    orders: OrdersColumnsOut


class EquityOut(_Out):
    time: list[int] = Field(description="Unix seconds (UTC)")
    balance: list[float]
    drawdown_usd: list[float]


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def runs_router(reader: RunReader, profiles: Sequence[BrokerProfile] = ()) -> APIRouter:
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

    @router.get("/{run_id}/chart", response_model=ChartOut, response_model_by_alias=True)
    def get_chart(
        run_id: str,
        from_: Annotated[int | None, Query(alias="from")] = None,
        to: Annotated[int | None, Query()] = None,
    ) -> Response:
        """The bars with open time in `[from, to)` at the timeframe of AC-9, and the elements'
        values; JSON the reader encodes, so the arrays skip pydantic validation (spec 7.2)."""
        run_id = stored(run_id)
        if not reader.has_chart(run_id):
            raise HTTPException(404, f"no chart data for run {run_id}")
        wanted = reader.record(run_id)["broker_profile"]["id"]
        profile = next((p for p in profiles if p.id == wanted), None)
        try:
            body = reader.chart_json(run_id, from_, to, profile)
        except BadChartRange as e:
            raise HTTPException(422, str(e)) from None
        except NoBrokerProfile as e:
            raise HTTPException(503, clean(str(e))) from None
        return Response(body, media_type="application/json")

    @router.get("/{run_id}/orders", response_model=OrdersOut)
    def get_orders(run_id: str, type: Annotated[list[str] | None, Query()] = None) -> Response:
        """The order events as columns, only the `type` values given; JSON the reader encodes
        (B2-run-viewer D-5)."""
        run_id = stored(run_id)
        for value in type or []:
            if value not in ORDER_TYPES:
                raise HTTPException(422, f"unknown order type: {clean(value)}")
        return Response(reader.orders_json(run_id, type or None), media_type="application/json")

    @router.get("/{run_id}/equity", response_model=EquityOut)
    def get_equity(run_id: str) -> Response:
        """The balance and drawdown after each trade, as columns."""
        return Response(reader.equity_json(stored(run_id)), media_type="application/json")

    return router
