"""Read endpoints for one stored run: record, metrics and quality, paged trades, orders, signals
and log, chart data (B1-minimal-chart AC-12–AC-17, D-3, D-4, D-6; B2-run-panels AC-1–AC-8); a
run's summary and the comparison of runs (B4-api AC-9–AC-16).

No endpoint here calls the bridge (AC-18). Only `DELETE` writes: it removes a run whole, one at
a time in the process (B2-run-panels AC-39–AC-41, AC-52, D-5, plan 1.9). Every run ID is checked
by `is_run_id` before it reaches the reader or the delete, so a malformed one builds no path
(AC-17, 9.1).
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from backtester.adapters.mt5.client import clean
from backtester.adapters.storage.configs import ConfigStore
from backtester.adapters.storage.live_runs import stop_requests
from backtester.adapters.storage.run_delete import DELETES, DeleteFailed, RunRunning, delete_run
from backtester.adapters.storage.run_files import BadChartRange, NoBrokerProfile, RunReader
from backtester.adapters.storage.run_index import ReadOnlyRunIndex
from backtester.adapters.storage.ulid import is_run_id
from backtester.domain.jobs.jobs import escape_controls
from backtester.domain.market.broker import BrokerProfile
from backtester.domain.metrics.breakdown import breakdown
from backtester.domain.metrics.metrics import metrics
from backtester.domain.runs.index import DEFAULT_TIER_N, tier
from backtester.domain.runs.origin import type_defaults
from backtester.domain.runs.summary import config_diff, run_mode, run_summary
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import (
    CONFIG_NAME,
    Account,
    ConfigError,
    UnknownType,
    config_dict,
    parse_config,
)
from backtester.entrypoints.api_jobs import Detail
from backtester.entrypoints.api_lists import STOP_NOTE, TIME, UNAVAILABLE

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
    """null values: a run refused before they resolved (live-start AC-6)."""

    symbol: str
    digits: int | None
    contract_size: float | None
    currency_profit: str | None


class PeriodOut(_Out):
    from_: str = Field(alias="from", description="first broker day, YYYY-MM-DD")
    to: str = Field(description="last broker day, YYYY-MM-DD")
    start_utc: str
    end_utc: str


class BarsInfoOut(_Out):
    count: int
    first_utc: str | None = Field(description="null while the run has no bar")
    last_utc: str | None = Field(description="null while the run has no bar")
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


class _Open(_Out):
    """A stored file's object: typed known keys, and any other key passed on unchanged."""

    model_config = ConfigDict(populate_by_name=True, extra="allow")


class SnapshotMonthOut(_Open):
    month: str = Field(description="YYYY-MM")
    version: int | None = Field(description="null: a month not stored, as the current one")
    sha256: str
    stored: bool


class DataSnapshotOut(_Open):
    id: str
    months: list[SnapshotMonthOut]


class DatasetOut(_Open):
    name: str
    profile: str = Field(description="`global` or the broker profile ID")
    version: int
    rows_sha256: str
    earliest_used: bool = Field(
        description="whether a read fell back to a key's earliest row for an earlier time"
    )


class FillModelOut(_Open):
    timeframe: str
    same_bar: str = Field(description="the same-bar rule, e.g. worst_case")
    version: int


class RunOriginPeriodOut(_Out):
    from_: str = Field(alias="from", description="the base file's first day, YYYY-MM-DD")
    to: str = Field(description="the base file's last day, YYYY-MM-DD")


class RunOriginOut(_Out):
    """What the run was edited from (run-origin-2026-12-13 AC-1–AC-3)."""

    kind: Literal["config", "defaults", "replay"]
    name: str = Field(
        description="the config's name; the type ID for `defaults`; the replayed run's ID for "
        "`replay`"
    )
    found: bool = Field(description="false: the base config was not found at launch")
    config: dict | None = Field(description="the base's resolved values; null when not found")
    set: list[str] = Field(description="sorted dotted paths of the keys the base file sets")
    period: RunOriginPeriodOut | None = Field(description="the base file's own period, or null")


class LiveOut(_Out):
    """How a live or signal run went (B3-live-runner D-1)."""

    warmup_from: str = Field(description="first day of the warm-up history, YYYY-MM-DD")
    started_utc: str
    ended_utc: str | None = Field(description="null while the run is running")
    ended: Literal["stop", "error"] | None = Field(description="how it ended; null while running")
    error: str | None = Field(description="the error of a failed run, as logged")
    magic: int | None = Field(description="the magic number of the run's orders")
    signals: bool | None = Field(
        None, description="true when the run sends signal events; absent before B3-live-events"
    )


class RecordReplayOut(_Out):
    """What a replay replayed (B3-drift-check AC-12, AC-22)."""

    run_id: str = Field(description="the live or signal run it replayed")
    cutoff_utc: str = Field(description="the end of that run's last stored bar it replayed to")


class RecordOut(_Out):
    """`record.json` as stored (B1-walking-skeleton AC-35). `timeframes` and `chart_elements`
    come with B1-strategy-sdk (AC-24, AC-33); runs stored before have neither. The keys of
    B1-run-store reach the answer when the record holds them (B2-run-panels AC-2)."""

    run_id: str
    created_utc: str
    strategy: StrategyOut
    engine_version: str
    app_version: str
    account: AccountOut
    broker_profile: BrokerProfileOut | None = Field(
        description="null for a run refused before its broker profile resolved"
    )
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
    data_snapshot: DataSnapshotOut | None = Field(None, description="absent before B1-run-store")
    datasets: list[DatasetOut] | None = Field(None, description="absent before B1-run-store")
    fill_model: FillModelOut | None = Field(None, description="absent before B1-execution")
    rerun_of: str | None = Field(None, description="the run ID this run reran")
    record_sha256: str | None = Field(None, description="absent before B1-run-store")
    origin: RunOriginOut | None = Field(
        None, description="what the run was edited from; absent before run-origin-2026-12-13"
    )
    mode: Literal["backtest", "live", "signal"] | None = Field(
        None, description="absent for a backtest stored before B3-live-runner"
    )
    status: Literal["done", "running", "stopped", "failed"] | None = Field(
        None, description="absent for a backtest stored before B3-live-runner"
    )
    live: LiveOut | None = Field(None, description="present for a live or signal run only")
    replay: RecordReplayOut | None = Field(None, description="present for a replay only")


class WorstDayOut(_Open):
    day: str = Field(description="broker day, YYYY-MM-DD")
    usd: float


class MetricsOut(_Open):
    """`metrics.json` as stored, every key (B1-walking-skeleton AC-37, B2-run-panels AC-1);
    keys added after B1-walking-skeleton are absent in runs stored before them."""

    trades: int
    wins: int
    win_rate: float | None
    net_points: float
    net_usd: float
    starting_balance: float
    final_balance: float
    max_drawdown_points: float
    max_drawdown_usd: float
    losses: int | None = None
    gross_profit_usd: float | None = None
    gross_loss_usd: float | None = None
    profit_factor: float | None = None
    expectancy_usd: float | None = None
    expectancy_points: float | None = None
    avg_r: float | None = None
    r_trades: int | None = None
    max_drawdown_pct: float | None = None
    max_consecutive_losses: int | None = None
    worst_day: WorstDayOut | None = None
    commission_usd: float | None = None
    swap_usd: float | None = None
    max_open_positions: int | None = Field(
        None, description="a hedging run's most positions open at once (B1-independent-positions)"
    )
    peak_open_risk_usd: float | None = Field(
        None, description="a hedging run's highest summed stop risk, USD; null without a stop"
    )


class QualityRangeOut(_Open):
    start_utc: str
    end_utc: str


class QualityDaysOut(_Open):
    open: int
    closed: int
    unknown: int
    after_calendar: int


class GapOut(_Open):
    start_utc: str
    end_utc: str
    minutes: int


class OutlierOut(_Open):
    time_utc: str
    reason: str = Field(description="invalid or range")


class ShortHistoryOut(_Open):
    requested_start_utc: str
    history_start_utc: str
    accepted: bool


class TradingCalendarOut(_Open):
    profile: str
    version: int


class QualityOut(_Open):
    """`quality.json` as stored (B1-market-data AC-25, AC-30; B2-run-panels AC-51)."""

    range: QualityRangeOut | None = None
    days: QualityDaysOut | None = None
    gaps: list[GapOut] | None = None
    missing_sessions: list[str] | None = Field(None, description="broker days, YYYY-MM-DD")
    outliers: list[OutlierOut] | None = None
    short_history: ShortHistoryOut | None = None
    trading_calendar: TradingCalendarOut | None = None


class RefusedOrderOut(_Out):
    reason: str = Field(description="the broker's reason; a null reason is `unknown`")
    count: int = Field(description="the run's `rejected` order events with this reason")


class PositionOut(_Out):
    side: Literal["long", "short"]
    volume: float = Field(description="lots")
    price: float = Field(description="the average entry price")
    floating_usd: float = Field(description="the account's equity minus its balance")
    as_of: str = Field(description="UTC, YYYY-MM-DDTHH:MM:SSZ: the end of the last stored bar")


class OpenPositionsOut(_Out):
    count: int = Field(description="the run's open positions")
    floating_usd: float = Field(description="their floating P&L together, USD")
    as_of: str = Field(description="UTC, YYYY-MM-DDTHH:MM:SSZ: the end of the last stored bar")


POSITION_NOTE = (
    "While the run is `running` and holds a position; null while it is flat and for every "
    "other run (B3-live-view AC-17)."
)
OPEN_NOTE = (
    "A running hedging run's open positions; null while it holds none and for every other run "
    "(B1-independent-positions AC-53, AC-54)."
)
OFF_NOTE = (
    "UTC, YYYY-MM-DDTHH:MM:SSZ: since when the run's terminal does not answer; null when it "
    "does and for every run that is not `running` (B3-live-view AC-28)."
)


class RunOut(_Out):
    stop_requested: str | None = Field(description=STOP_NOTE)
    position: PositionOut | None = Field(description=POSITION_NOTE)
    open_positions: OpenPositionsOut | None = Field(description=OPEN_NOTE)
    terminal_off_since: str | None = Field(description=OFF_NOTE)
    record: RecordOut
    metrics: MetricsOut
    chart: bool = Field(description="whether the run folder holds bars.parquet")
    quality: QualityOut | None = Field(None, description="absent for a run without quality.json")
    refused_orders: list[RefusedOrderOut] = Field(
        description="refused orders per reason, by count then reason; empty without any"
    )
    base_now: Literal["same", "changed", "gone"] | None = Field(
        None,
        description="the origin's base config today against the run's origin; absent without "
        "an origin, null when the origin's base was not found",
    )


class TradeOut(_Out):
    number: int = Field(description="1-based place in the run's trades")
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
    ambiguous: bool = Field(description="SL and TP inside one M1 bar; false for an old run")
    r: float | None = Field(
        description="points over the initial stop distance, 2 decimals; null without a stop"
    )
    position_id: int | None = Field(description="null for a run stored before positions had IDs")
    tag: str | None = Field(description="the entry order's tag; null without one")


class TradesOut(_Out):
    trades: list[TradeOut]
    total: int = Field(description="the run's trades before paging")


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
    position_id: list[int | None]
    tag: list[str | None]


class OrdersOut(_Out):
    orders: OrdersColumnsOut
    total: int = Field(description="the rows of the given types before paging")


class SignalOut(_Out):
    number: int = Field(description="1-based place in the run's signals")
    time: str = Field(description="UTC, YYYY-MM-DDTHH:MM:SSZ")
    name: str
    price: float | None
    text: str | None


class SignalsOut(_Out):
    signals: list[SignalOut]
    total: int


class LogRowOut(_Out):
    time: str = Field(description="UTC, YYYY-MM-DDTHH:MM:SSZ")
    level: Literal["info", "warning", "error"]
    source: Literal["price_data", "reference_data", "costs", "execution", "run"]
    message: str = Field(description="English text, shown as stored")
    trade: int | None = Field(description="1-based trade number")
    order_id: int | None
    signal: int | None = Field(description="1-based signal number")


class LogCountsOut(_Out):
    info: int
    warning: int
    error: int


class LogOut(_Out):
    recorded: bool = Field(description="false: the run was stored before run logs")
    counts: LogCountsOut = Field(description="rows per level over the whole log")
    log: list[LogRowOut]
    total: int = Field(description="the rows at the level or above before paging")


class EquityOut(_Out):
    time: list[int] = Field(description="Unix seconds (UTC)")
    balance: list[float]
    drawdown_usd: list[float]


class SummaryMetricsOut(_Out):
    """Values of the run's `metrics.json`, unrounded; null where the run has none (AC-10)."""

    trades: int | None
    win_rate: float | None
    net_usd: float | None
    profit_factor: float | None
    avg_r: float | None
    expectancy_usd: float | None
    max_drawdown_usd: float | None
    max_drawdown_pct: float | None
    max_consecutive_losses: int | None
    max_open_positions: int | None
    peak_open_risk_usd: float | None


class CompareRunOut(_Out):
    """A run's summary without `params` (B4-api AC-9–AC-11, AC-14)."""

    run_id: str
    link: str | None = Field(
        description="`<WEB_BASE_URL>/runs/<run_id>`; null when `WEB_BASE_URL` is not set."
    )
    type: str
    strategy: str = Field(description="the strategy's name; `-` for a run stored without one")
    symbol: str
    timeframes: list[str] = Field(description="the run's timeframes in its config's order")
    from_: str = Field(alias="from", description="first broker day, YYYY-MM-DD")
    to: str = Field(description="last broker day, YYYY-MM-DD")
    requester: str | None = Field(description="null for a run stored before B1-run-store")
    created_utc: str
    mode: Literal["backtest", "live", "signal"] = Field(
        description="`backtest` for a historical run; `live` or `signal` for a run on live data."
    )
    status: Literal["done", "running", "stopped", "failed"] = Field(
        description="`done` for a stored backtest; `running`, `stopped` or `failed` for live."
    )
    tier: Literal["untested", "rare", "popular"] = Field(
        description="the current tier of the run's strategy"
    )
    metrics: SummaryMetricsOut
    warnings: int = Field(description="the run's log rows at level `warning`")
    short_history: bool = Field(description="whether the run accepted a short history")


class SinceOut(_Out):
    """What a live or signal run did after the `since` time (B3-live-launcher AC-36, D-3)."""

    from_: str = Field(alias="from", description="the `since` value, UTC")
    trades: int = Field(description="the run's trades whose exit time is after `from`")
    net_usd: float = Field(description="those trades' profit plus commission and swap, in USD")
    position: PositionOut | None = Field(description=POSITION_NOTE)
    open_positions: OpenPositionsOut | None = Field(description=OPEN_NOTE)
    signals: int = Field(description="the strategy signals after `from`")
    orders_rejected: int = Field(description="the `rejected` order events after `from`")
    outages: int = Field(description="the terminal outages that began after `from`")


class RunSummaryOut(CompareRunOut):
    since: SinceOut | None = Field(
        description="the run's counts after the `since` query value; null without `since`"
    )
    params: dict[str, Any] | None = Field(
        description="the `params` of the run's stored config; null when it has none"
    )


class CompareOut(_Out):
    runs: list[CompareRunOut] = Field(description="in the order of `ids`")
    config_diff: dict[str, list[Any]] = Field(
        description="each dotted config key whose values differ, to its value per run in the "
        "order of `ids`; null for a run without the key"
    )


class TimeZoneOut(_Out):
    zone: str = Field(description="the broker profile's server-time IANA zone")
    shift_hours: int = Field(description="hours added to the zone's wall time")


class BreakdownGroupOut(_Out):
    """One group's figures, rounded as `metrics.json` rounds the run's own (AC-3)."""

    trades: int
    wins: int = Field(description="trades with P&L above 0 USD")
    win_rate: float | None = Field(description="wins over trades, 4 decimals; null with no trade")
    net_usd: float = Field(description="the trades' P&L summed, USD, 2 decimals")
    profit_factor: float | None = Field(
        description="winning P&L over losing P&L, 2 decimals; null with no losing trade"
    )


class BreakdownHourOut(BreakdownGroupOut):
    hour: int = Field(description="0-23, broker server time")


class BreakdownWeekdayOut(BreakdownGroupOut):
    weekday: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class BreakdownSessionOut(BreakdownGroupOut):
    session: Literal["asia", "london", "new_york", "outside"]


class BreakdownDirectionOut(BreakdownGroupOut):
    direction: Literal["long", "short"]


class BreakdownOut(_Out):
    """A run's trades grouped by entry hour, weekday, session and direction (B5-trade-breakdown
    AC-1); a trade counts in every session holding its entry, `outside` in none (D-3)."""

    run_id: str
    time_zone: TimeZoneOut | None = Field(
        description="the zone of hours and weekdays: broker server time; null when the run's "
        "record names no broker profile"
    )
    trades: int = Field(description="the run's trades counted")
    by_hour: list[BreakdownHourOut] = Field(description="24 entries, hour 0 to 23")
    by_weekday: list[BreakdownWeekdayOut] = Field(description="7 entries, mon to sun")
    by_session: list[BreakdownSessionOut] = Field(
        description="asia, london, new_york, outside; sessions overlap"
    )
    by_direction: list[BreakdownDirectionOut] = Field(description="long, then short")


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _json(body: dict) -> Response:
    text = json.dumps(body, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return Response(text.encode(), media_type="application/json")


def no_trade_metrics(record: dict) -> dict:
    """The metrics of no trade at the balance of the record's config: what a live or signal run
    with an empty `metrics.json`, before its first write, answers (live-start AC-9, 1.8 (g))."""
    account = (record.get("config") or {}).get("account")
    balance = account.get("balance") if isinstance(account, dict) else None
    if not isinstance(balance, int | float) or isinstance(balance, bool):
        balance = Account().balance
    return metrics([], float(balance), 1.0, lambda t: t.date()).as_dict()


# Validated by FastAPI before the handler runs, so a bad value reads no run file (B2-run-panels
# AC-7). Without `limit`, `trades` and `orders` answer every row, as the chart asks (D-3).
Limit = Annotated[int | None, Query(ge=1, le=500)]
PageLimit = Annotated[int, Query(ge=1, le=500)]
Offset = Annotated[int, Query(ge=0)]
# Newest first counts `offset` from the last row (B6-table-navigation AC-3, AC-6).
Sort = Annotated[Literal["asc", "desc"], Query()]


MAX_COMPARED = 10  # B4-api AC-16


def runs_router(
    reader: RunReader,
    profiles: Sequence[BrokerProfile] = (),
    index_path: Path | None = None,
    web_base_url: str | None = None,
    tier_n: int = DEFAULT_TIER_N,
    configs: ConfigStore | None = None,
    types: Mapping[str, type[Strategy]] | None = None,
) -> APIRouter:
    """The run endpoints; the summary, the comparison and `DELETE` only with the run index's
    `index_path`."""
    router = APIRouter(prefix="/api/v1/runs")

    def stored(run_id: str) -> str:
        """The ID, once it is a ULID and its folder exists; otherwise 404 (AC-17)."""
        if not is_run_id(run_id) or not reader.exists(run_id):
            raise HTTPException(404, f"run not found: {clean(run_id)}")
        return run_id

    def missing(run_id: str) -> HTTPException:
        return HTTPException(404, escape_controls(f"no run {run_id}"))  # B4-api AC-12

    def known(run_id: str) -> str:
        if not is_run_id(run_id) or not reader.exists(run_id):
            raise missing(run_id)
        return run_id

    def strategy_counts() -> dict[tuple[str, str], int]:
        """Distinct runs per (type, name), for the tier; 503 when the index can't be read."""
        assert index_path is not None
        try:
            index = ReadOnlyRunIndex(index_path)
        except sqlite3.Error as e:
            raise HTTPException(503, UNAVAILABLE) from e
        try:
            return index.counts()
        except sqlite3.Error as e:
            raise HTTPException(503, UNAVAILABLE) from e
        finally:
            index.close()

    def summary(run_id: str, counts: dict[tuple[str, str], int]) -> tuple[dict, dict]:
        """The run's summary (B4-api AC-9–AC-11) and its record; reads no bars or trades (7.1).
        A run deleted while it is read answers 404 (6.4)."""
        try:
            record = reader.record(run_id)
            metrics, quality = reader.metrics(run_id), reader.quality(run_id)
            warnings = reader.log_counts(run_id)["warning"]
        except FileNotFoundError:
            raise missing(run_id) from None
        strategy = record["strategy"]
        count = counts.get((strategy["type"], strategy.get("name") or ""), 0)
        link = f"{web_base_url}/runs/{run_id}" if web_base_url else None
        body = run_summary(run_id, record, metrics, quality, warnings, tier(count, tier_n), link)
        return body, record

    # Before `/{run_id}`, or `compare` is read as a run ID (plan 1.5).
    if index_path is not None:

        @router.get(
            "/compare",
            response_model=CompareOut,
            response_model_by_alias=True,
            responses={404: {"model": Detail}, 422: {"model": Detail}},
        )
        def compare_runs(
            ids: Annotated[str, Query(description="2 to 10 distinct run IDs, joined by commas")],
        ) -> dict:
            """The runs' summaries without `params`, in the order of `ids`, and the config values
            that differ between them (B4-api AC-14–AC-16)."""
            wanted = ids.split(",")
            if not 2 <= len(wanted) <= MAX_COMPARED:
                raise HTTPException(
                    422, f"ids: takes 2 to {MAX_COMPARED} run IDs, got {len(wanted)}"
                )
            twice = next((i for n, i in enumerate(wanted) if i in wanted[:n]), None)
            if twice is not None:
                raise HTTPException(422, escape_controls(f"ids: {twice} is given twice"))
            for run_id in wanted:
                known(run_id)
            counts = strategy_counts()
            runs, configs = [], []
            for run_id in wanted:
                body, record = summary(run_id, counts)
                body.pop("params")
                runs.append(body)
                configs.append(record.get("config") or {})
            return {"runs": runs, "config_diff": config_diff(configs)}

    def base_now(record: dict) -> str | None:
        """How the origin's base config stands today (AC-10, 6.8, 6.9); None without a found
        origin."""
        origin = record.get("origin")
        if not isinstance(origin, dict) or not origin.get("found") or types is None:
            return None
        kind, name = origin.get("kind"), origin.get("name")
        if kind == "replay":  # its base is a run's record, which never changes (B3-drift-check)
            return None
        if kind == "defaults":
            strategy = types.get(name) if isinstance(name, str) else None
            if strategy is None:
                return "changed"
            return "same" if type_defaults(strategy) == origin.get("config") else "changed"
        if kind != "config" or configs is None or not isinstance(name, str):
            return None
        type_id = (record.get("strategy") or {}).get("type")
        path = (
            configs.path(type_id, name)
            if isinstance(type_id, str) and re.fullmatch(CONFIG_NAME, name)
            else None
        )
        if path is None:
            return "gone"
        try:
            now = config_dict(parse_config(json.loads(path.read_text("utf-8")), types).config)
        except (OSError, UnicodeDecodeError, ValueError, ConfigError, UnknownType):
            return "changed"
        return "same" if now == origin.get("config") else "changed"

    # Unset optional fields stay out, so an older run answers as it did (B1-strategy-sdk AC-42).
    @router.get("/{run_id}", response_model=RunOut, response_model_exclude_unset=True)
    def get_run(run_id: str) -> dict:
        run_id = stored(run_id)
        record = reader.record(run_id)
        body = {
            "record": record,
            "metrics": reader.metrics(run_id) or no_trade_metrics(record),
            "chart": reader.has_chart(run_id),
            "refused_orders": reader.refused_orders(run_id),  # B6-crowded-markers AC-10, AC-11
            **reader.live_state(run_id),  # B3-live-view AC-17, AC-28
            "stop_requested": None,
        }
        if index_path is not None and record.get("status") == "running":
            body["stop_requested"] = stop_requests(index_path, [run_id]).get(run_id)  # AC-32
        quality = reader.quality(run_id)
        if quality is not None:
            body["quality"] = quality  # B2-run-panels AC-51
        if isinstance(record.get("origin"), dict):
            body["base_now"] = base_now(record)
        return body

    @router.get("/{run_id}/trades", response_model=TradesOut)
    def get_trades(
        run_id: str, limit: Limit = None, offset: Offset = 0, sort: Sort = "asc"
    ) -> Response:
        """The trades in file order, or newest first with `sort=desc` (B6-table-navigation
        AC-3), from `offset` on, at most `limit` of them, every one without `limit`
        (B2-run-panels AC-3, AC-4, D-3); JSON encoded here, so a whole list skips
        pydantic validation (plan 1.4)."""
        run_id = stored(run_id)
        rows, total = reader.trades(run_id, offset, limit, sort == "desc")
        for row in rows:
            row["entry_time"] = _iso(row["entry_time"])
            row["exit_time"] = _iso(row["exit_time"])
        return _json({"trades": rows, "total": total})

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
        wanted = (reader.record(run_id).get("broker_profile") or {}).get("id")
        profile = next((p for p in profiles if p.id == wanted), None)
        try:
            body = reader.chart_json(run_id, from_, to, profile)
        except BadChartRange as e:
            raise HTTPException(422, str(e)) from None
        except NoBrokerProfile as e:
            raise HTTPException(503, clean(str(e))) from None
        return Response(body, media_type="application/json")

    @router.get("/{run_id}/breakdown", response_model=BreakdownOut)
    def get_breakdown(run_id: str) -> dict:
        """The trades' figures by entry hour, weekday, session and direction, computed from the
        stored trades on each request and never written (B5-trade-breakdown AC-1, D-1, D-2)."""
        run_id = stored(run_id)
        wanted = (reader.record(run_id).get("broker_profile") or {}).get("id")
        rule = None
        if wanted is not None:  # none for a live run refused before it resolved (6.8)
            profile = next((p for p in profiles if p.id == wanted), None)
            if profile is None:
                raise HTTPException(503, clean(f"no broker profile {wanted}"))  # AC-11
            rule = profile.server_time
        zone = None if rule is None else {"zone": rule.zone, "shift_hours": rule.shift_hours}
        return {"run_id": run_id, "time_zone": zone} | breakdown(
            reader.breakdown_trades(run_id), rule
        )

    @router.get("/{run_id}/orders", response_model=OrdersOut)
    def get_orders(
        run_id: str,
        type: Annotated[list[str] | None, Query()] = None,
        limit: Limit = None,
        offset: Offset = 0,
        sort: Sort = "asc",
    ) -> Response:
        """The order events as columns, only the `type` values given, paged as trades are; JSON
        the reader encodes (B2-run-viewer D-5, B2-run-panels AC-4)."""
        run_id = stored(run_id)
        for value in type or []:
            if value not in ORDER_TYPES:
                raise HTTPException(422, f"unknown order type: {clean(value)}")
        body = reader.orders_json(run_id, type or None, offset, limit, sort == "desc")
        return Response(body, media_type="application/json")

    @router.get("/{run_id}/signals", response_model=SignalsOut)
    def get_signals(
        run_id: str, limit: PageLimit = 50, offset: Offset = 0, sort: Sort = "asc"
    ) -> Response:
        """A page of the signals in file order, or newest first with `sort=desc`
        (B2-run-panels AC-5, B6-table-navigation AC-3)."""
        run_id = stored(run_id)
        body = reader.signals_json(run_id, offset, limit, sort == "desc")
        return Response(body, media_type="application/json")

    @router.get("/{run_id}/log", response_model=LogOut)
    def get_log(
        run_id: str,
        level: Literal["info", "warning", "error"] = "info",
        limit: PageLimit = 50,
        offset: Offset = 0,
        sort: Sort = "asc",
    ) -> Response:
        """A page of the run log at `level` or above, and its counts (B2-run-panels AC-6), in
        file order or newest first with `sort=desc` (B3-live-view AC-4)."""
        run_id = stored(run_id)
        body = reader.log_json(run_id, level, offset, limit, sort == "desc")
        return Response(body, media_type="application/json")

    @router.get("/{run_id}/equity", response_model=EquityOut)
    def get_equity(run_id: str) -> Response:
        """The balance and drawdown after each trade, as columns."""
        return Response(reader.equity_json(stored(run_id)), media_type="application/json")

    if index_path is not None:

        @router.get(
            "/{run_id}/summary",
            response_model=RunSummaryOut,
            response_model_by_alias=True,
            responses={404: {"model": Detail}, 422: {"model": Detail}},
        )
        def get_summary(
            run_id: str,
            since: Annotated[
                str | None,
                Query(
                    pattern=TIME,
                    description="a UTC time YYYY-MM-DDTHH:MM:SSZ; for live and signal runs only",
                ),
            ] = None,
        ) -> dict:
            """The run's numbers and what they came from, all from its stored files
            (B4-api AC-9–AC-13)."""
            if since is not None:  # its format first, whatever the run's mode (AC-38)
                try:
                    datetime.strptime(since, "%Y-%m-%dT%H:%M:%SZ")
                except ValueError:
                    raise HTTPException(422, "since: not a UTC time YYYY-MM-DDTHH:MM:SSZ") from None
            run_id = known(run_id)
            if since is not None:
                try:
                    mode = run_mode(reader.record(run_id))
                except FileNotFoundError:
                    raise missing(run_id) from None
                if mode == "backtest":
                    raise HTTPException(422, "since applies to live and signal runs only")
            body = summary(run_id, strategy_counts())[0]
            body["since"] = None
            if since is not None:
                cut = datetime.strptime(since, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
                try:
                    counts = reader.since_counts(run_id, cut)
                    live = reader.live_state(run_id)
                except FileNotFoundError:
                    raise missing(run_id) from None
                body["since"] = {
                    "from": since,
                    "position": live["position"],
                    "open_positions": live["open_positions"],
                    **counts,
                }
            return body

    # Registered last, so a 405 on a run path names GET in its Allow header, as before.
    if index_path is not None:

        @router.delete(
            "/{run_id}",
            status_code=204,
            response_class=Response,
            responses={
                404: {"description": "no stored run"},
                409: {"description": "the run is running"},
                500: {"description": "failed"},
            },
        )
        def delete_stored_run(run_id: str) -> Response:
            """Remove the run's index row and folder for good (B2-run-panels AC-39–AC-41, AC-52,
            D-5); 500 `delete failed: <reason>` leaves it whole or unlisted and not found."""
            if not is_run_id(run_id):
                raise HTTPException(404, f"run not found: {clean(run_id)}")
            with DELETES:
                try:
                    found = delete_run(reader.root, index_path, run_id)
                except RunRunning:
                    raise HTTPException(409, f"run {run_id} is running; stop it first") from None
                except DeleteFailed as e:
                    raise HTTPException(500, f"delete failed: {clean(e.reason)}") from None
            if not found:
                raise HTTPException(404, f"run not found: {run_id}")
            return Response(status_code=204)

    return router
