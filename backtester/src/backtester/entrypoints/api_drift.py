"""`GET /api/v1/runs/{run_id}/drift` and `POST /api/v1/runs/{run_id}/replay`: a live or signal
run's replay and its trade-by-trade comparison, for the web UI only, outside the v1 contract and
MCP (B3-drift-check D-5, AC-7, AC-8, AC-10, AC-15, AC-16).

A replay is a historical job (B4-jobs) on the run's type, name, seed and config, read from the
run's warm-up day; `run_backtest` trades it from the run's start to the cut-off, the end of the
run's last stored bar (AC-12, D-1). Every run ID passes `is_run_id` before it builds a path.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.run_index import ReadOnlyRunIndex
from backtester.adapters.storage.ulid import is_run_id
from backtester.domain.jobs.jobs import Create, Job, NewJob, QueueFull, escape_controls
from backtester.domain.runs.drift import Drift, DriftLeg, commission_per_lot, compare
from backtester.domain.runs.origin import replay_origin
from backtester.domain.runs.summary import run_mode
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import (
    BAR_COSTS,
    ConfigError,
    UnknownType,
    config_dict,
    parse_config,
)
from backtester.entrypoints.api_jobs import REQUESTER, Detail, JobOut, job_out
from backtester.entrypoints.api_lists import UNAVAILABLE

_PAGE = 200  # rows per read while looking for a run's replay jobs


class CostsOut(BaseModel):
    """A config's `costs` object (`B1-costs-margin`)."""

    spread_points: int | Literal["bar"]
    min_spread_points: int
    commission_per_lot: float
    slippage_points: int


class DriftJobOut(BaseModel):
    job_id: str
    status: Literal["queued", "running", "done", "failed", "cancelled"]
    error: str | None


class DriftReplayOut(BaseModel):
    run_id: str
    link: str | None = Field(description="`<WEB_BASE_URL>/runs/<run_id>`; null without it")
    costs: CostsOut = Field(description="the Costs the replay ran with")
    started_utc: str = Field(description="when the replay was started: its record's creation")
    cutoff_utc: str = Field(description="the end of the run's last stored bar it replayed to")


class DriftLegOut(BaseModel):
    """One side's trade in a row; an open trade has exit reason `open` and no exit (AC-26)."""

    trade: int | None = Field(
        description="1-based place in the side's trades; null for a position still held"
    )
    entry_time: str
    entry_price: float
    exit_time: str | None
    exit_price: float | None
    exit_reason: str = Field(description="the trade's exit reason, or `open`")
    volume: float
    net_usd: float | None = Field(description="profit plus commission and swap; null while open")


class DriftRowOut(BaseModel):
    result: Literal["paired", "missed", "extra"]
    reason: Literal["rejected", "not_filled", "run_down", "no_order"] | None = Field(
        description="why a missed or extra trade has no pair (AC-24); null for a pair"
    )
    direction: Literal["long", "short"]
    step_utc: str | None = Field(description="when its entry order was placed")
    run: DriftLegOut | None
    replay: DriftLegOut | None
    entry_slippage_points: float | None = Field(description="positive: the run was worse")
    exit_slippage_points: float | None = Field(description="positive: the run was worse")
    extra_costs_usd: float | None = Field(description="positive: the run paid more")
    net_difference_usd: float | None = Field(description="the run's net minus the replay's")


class DriftSummaryOut(BaseModel):
    """The numbers of AC-27; `paired_usd + missed_usd + extra_usd` is `net_difference_usd`."""

    cutoff_utc: str
    run_trades: int
    replay_trades: int
    paired: int
    missed: int
    extra: int
    missed_reasons: dict[str, int]
    extra_reasons: dict[str, int]
    run_net_usd: float
    replay_net_usd: float
    net_difference_usd: float
    paired_usd: float
    missed_usd: float
    extra_usd: float
    entry_slippage_points: float | None
    exit_slippage_points: float | None
    extra_costs_usd: float


class DriftComparisonOut(BaseModel):
    summary: DriftSummaryOut
    rows: list[DriftRowOut] = Field(description="newest entry first")


class DriftOut(BaseModel):
    run_id: str
    mode: Literal["live", "signal"]
    cutoff_utc: str | None = Field(
        description="the end of the run's last stored bar; null while none ends after its start"
    )
    offer: CostsOut | None = Field(
        description="the Costs a live run's replay dialog starts from (AC-7, AC-8); null for a "
        "signal run"
    )
    job: DriftJobOut | None = Field(description="the run's newest replay job")
    replay: DriftReplayOut | None = Field(description="the run's newest replay that ended done")
    comparison: DriftComparisonOut | None = Field(description="the run against that replay")


class ReplayIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    costs: dict | None = Field(
        None, description="the Costs of a live run's replay; null for a signal run (D-4)"
    )


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(UTC)


def cutoff_of(record: dict) -> str | None:
    """The run's period end, once a stored bar ends after its start (AC-3, AC-4)."""
    end = (record.get("period") or {}).get("end_utc")
    started = (record.get("live") or {}).get("started_utc")
    if not isinstance(end, str) or not isinstance(started, str):
        return None
    return end if _time(end) > _time(started) else None


def comparison_out(drift: Drift) -> dict:
    """`Drift` as `DriftComparisonOut` keys: times as UTC strings, 1-based trade numbers."""

    def leg(x: DriftLeg | None) -> dict | None:
        if x is None:
            return None
        return {
            **vars(x),
            "trade": None if x.trade is None else x.trade + 1,
            "entry_time": _iso(x.entry_time),
            "exit_time": None if x.exit_time is None else _iso(x.exit_time),
        }

    s = drift.summary
    return {
        "summary": {**vars(s), "cutoff_utc": _iso(s.cutoff_utc)},
        "rows": [
            {
                **vars(r),
                "step_utc": None if r.step_utc is None else _iso(r.step_utc),
                "run": leg(r.run),
                "replay": leg(r.replay),
            }
            for r in drift.rows
        ],
    }


def drift_router(
    reader: RunReader,
    index_path: Path,
    jobs: Callable[[], SqliteJobs],
    types: Mapping[str, type[Strategy]],
    web_base_url: str | None,
    now: Callable[[], datetime],
    new_id: Callable[[], str],
) -> APIRouter:
    """`jobs()` gives this thread's job store (a SQLite connection serves one thread)."""
    router = APIRouter(prefix="/api/v1/runs")

    def live_record(run_id: str) -> dict:
        """The record of a stored live or signal run; 404 for a backtest or no run."""
        missing = HTTPException(404, escape_controls(f"no live or signal run {run_id}"))
        if not is_run_id(run_id) or not reader.exists(run_id):
            raise missing
        try:
            record = reader.record(run_id)
        except FileNotFoundError:
            raise missing from None
        if run_mode(record) not in ("live", "signal") or not isinstance(record.get("live"), dict):
            raise missing
        return record

    def replay_jobs(run_id: str) -> tuple[Job | None, Job | None]:
        """The run's newest replay job, and its newest `done` one whose run folder exists."""
        store = jobs()
        newest = done = None
        offset = 0
        while done is None:
            page = store.find(None, None, _PAGE, offset)
            for job in page:
                if (job.replay or {}).get("run_id") != run_id:
                    continue
                newest = newest or job
                if str(job.status) == "done" and job.run_id and reader.exists(job.run_id):
                    done = job
                    break
            if len(page) < _PAGE:
                break
            offset += _PAGE
        return newest, done

    def indexed_replay(run_id: str) -> str | None:
        """The newest indexed replay of the run whose folder exists, whatever the run is named
        now (6.1, 6.2)."""
        try:
            index = ReadOnlyRunIndex(index_path)
        except sqlite3.Error as e:
            raise HTTPException(503, UNAVAILABLE) from e
        try:
            return next((i for i in index.replays(run_id) if reader.exists(i)), None)
        except sqlite3.Error as e:
            raise HTTPException(503, UNAVAILABLE) from e
        finally:
            index.close()

    @router.get(
        "/{run_id}/drift",
        response_model=DriftOut,
        responses={404: {"model": Detail}, 503: {"model": Detail}},
    )
    def get_drift(run_id: str) -> dict:
        """The run's newest replay job and replay, and the comparison with that replay
        (AC-10, AC-23–AC-29); the Costs a live run's replay starts from (AC-7, AC-8)."""
        record = live_record(run_id)
        mode = run_mode(record)
        job, done = replay_jobs(run_id)
        replay_id = done.run_id if done is not None else indexed_replay(run_id)
        replay = comparison = None
        offer: dict | None = None
        try:
            run_side = reader.drift_side(run_id)
            if replay_id is not None:
                replayed = reader.record(replay_id)
                costs = (replayed.get("config") or {}).get("costs") or {}
                cutoff = replayed["replay"]["cutoff_utc"]
                replay = {
                    "run_id": replay_id,
                    "link": f"{web_base_url}/runs/{replay_id}" if web_base_url else None,
                    "costs": costs,
                    "started_utc": replayed["created_utc"],
                    "cutoff_utc": cutoff,
                }
                untraded = [(_time(a), _time(b)) for a, b in record["live"].get("untraded") or []]
                drift = compare(
                    run_side,
                    reader.drift_side(replay_id),
                    cutoff=_time(cutoff),
                    untraded=untraded,
                    point=10.0 ** -int(record["instrument"]["digits"]),
                )
                comparison = comparison_out(drift)
                if mode == "live":
                    offer = dict(costs)
        except FileNotFoundError:  # the run or its replay was deleted while read
            raise HTTPException(404, escape_controls(f"no live or signal run {run_id}")) from None
        if mode == "live" and offer is None:
            offer = BAR_COSTS | {"commission_per_lot": commission_per_lot(run_side.trades)}
        return {
            "run_id": run_id,
            "mode": mode,
            "cutoff_utc": cutoff_of(record),
            "offer": offer,
            "job": None
            if job is None
            else {"job_id": job.job_id, "status": str(job.status), "error": job.error},
            "replay": replay,
            "comparison": comparison,
        }

    @router.post(
        "/{run_id}/replay",
        response_model=None,
        responses={
            200: {"model": JobOut},
            201: {"model": JobOut},
            404: {"model": Detail},
            422: {"model": Detail},
            429: {"model": Detail},
        },
    )
    def start_replay(
        run_id: str,
        body: ReplayIn,
        x_requester: Annotated[str | None, Header(alias="X-Requester")] = None,
    ) -> JSONResponse:
        """Store a replay job of the run (AC-10, AC-12, D-4); 200 with the run's queued or
        running replay job instead of a new one (AC-16)."""
        record = live_record(run_id)
        if x_requester is not None and not REQUESTER.fullmatch(x_requester):
            raise HTTPException(422, "bad X-Requester")
        mode = run_mode(record)
        cutoff = cutoff_of(record)
        if cutoff is None:
            raise HTTPException(422, "nothing to compare yet: no stored bar ends after the start")
        strategy = record.get("strategy") or {}
        type_id = strategy.get("type")
        known = types.get(type_id) if isinstance(type_id, str) else None
        if known is None:
            raise HTTPException(422, escape_controls(f"unknown strategy type: {type_id}"))
        if str(strategy.get("version")) != str(known.version):  # AC-15
            detail = (
                f"strategy type {type_id} is version {known.version} now; the run recorded "
                f"version {strategy.get('version')}"
            )
            raise HTTPException(422, escape_controls(detail))
        config = recorded = record.get("config")
        if not isinstance(config, dict):
            raise HTTPException(422, "the run's record holds no config")
        if mode == "live":
            if body.costs is None:
                raise HTTPException(422, "costs: required to replay a live run")
            config = {k: v for k, v in config.items() if k != "costs"} | {"costs": body.costs}
        elif body.costs is not None:
            raise HTTPException(422, "costs: a signal run is replayed with its own Costs")
        try:
            parsed = parse_config(config, types)
        except ConfigError as e:
            field = e.field if e.field.startswith("costs") else f"config: {e.field}"
            raise HTTPException(422, escape_controls(f"{field}: {e.message}")) from e
        except UnknownType as e:
            raise HTTPException(422, escape_controls(str(e))) from e
        live = record["live"]
        resolved = config_dict(parsed.config)
        at = now()
        new = NewJob(
            new_id(), type_id, strategy.get("name") or "", resolved, live["warmup_from"],
            record["period"]["to"], record["seed"], True, x_requester or "admin", at,
            origin=replay_origin(run_id, recorded),  # AC-22: the run's recorded config
            replay={"run_id": run_id, "start_utc": live["started_utc"], "cutoff_utc": cutoff},
        )  # fmt: skip
        job, decision = jobs().submit(new, None, at)
        if isinstance(decision, QueueFull):
            return JSONResponse({"detail": "queue full (20 jobs)"}, status_code=429)
        assert job is not None
        return JSONResponse(job_out(job), status_code=201 if isinstance(decision, Create) else 200)

    return router
