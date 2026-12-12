"""`POST /api/v1/jobs`, `GET /api/v1/jobs/{job_id}` and `POST /api/v1/jobs/{job_id}/cancel`
(B4-jobs AC-1–AC-7, AC-24–AC-26, AC-28, AC-30–AC-33).

The body is validated by pattern and type first (AC-3, answered by `jobs_validation_handler`), then
the config file is read and checked as `bt run` checks it (AC-4). The strategy name matches
`<type>/<name>` patterns with no `.` or `/` in a part, so it only picks a file under `strategies/`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.domain.jobs.jobs import (
    Create,
    Job,
    KeyConflict,
    NewJob,
    QueueFull,
    escape_controls,
)
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import (
    ConfigError,
    UnknownType,
    config_dict,
    config_file_problem,
    merge_overrides,
    parse_config,
)

JOBS_PATH = "/api/v1/jobs"
REQUESTER = re.compile(r"[a-z0-9_-]{1,64}")
KEY = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
DAY = r"^\d{4}-\d{2}-\d{2}$"


class JobIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=False)

    strategy: str = Field(pattern=r"^[a-z0-9_]{1,64}/[a-z0-9_-]{1,64}$")
    from_: str | None = Field(None, alias="from", pattern=DAY)
    to: str | None = Field(None, pattern=DAY)
    seed: int = Field(0, ge=-(2**63), le=2**63 - 1)  # a SQLite integer holds 64 bits
    accept_short_history: bool = False
    overrides: dict | None = Field(
        None,
        description=(
            "Values merged over the strategy file's config: objects key by key, every other "
            "value replaced whole. `type` and `period` cannot be overridden."
        ),
    )


class JobOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    job_id: str
    status: str
    strategy: str
    from_: str = Field(alias="from")
    to: str
    seed: int
    accept_short_history: bool
    requester: str
    created_utc: str
    started_utc: str | None
    finished_utc: str | None
    progress: str | None
    run_id: str | None
    link: str | None
    reused: bool
    error_code: str | None
    error: str | None
    available_from: str | None


class JobListOut(BaseModel):
    jobs: list[JobOut]
    total: int = Field(description="Matching jobs before paging")


class Detail(BaseModel):
    detail: str


def job_out(job: Job) -> dict:
    return JobOut(
        job_id=job.job_id,
        status=str(job.status),
        strategy=f"{job.type}/{job.name}",
        from_=job.from_day,
        to=job.to_day,
        seed=job.seed,
        accept_short_history=job.accept_short_history,
        requester=job.requester,
        created_utc=job.created_utc,
        started_utc=job.started_utc,
        finished_utc=job.finished_utc,
        progress=job.progress,
        run_id=job.run_id,
        link=job.link,
        reused=job.reused,
        error_code=job.error_code,
        error=job.error,
        available_from=job.available_from,
    ).model_dump(by_alias=True)


AGENT_PATHS = re.compile(
    r"^/api/v1/(runs/?|runs/compare/?|runs/[^/]+/summary/?|jobs(/.*)?|events/?)$"
)


async def jobs_validation_handler(request: Request, exc: Exception) -> Response:
    """422 `<parameter>: <message>` for the agent-facing paths (plan 1.4); every other path keeps
    FastAPI's answer."""
    assert isinstance(exc, RequestValidationError)
    if not AGENT_PATHS.match(request.url.path):
        return await request_validation_exception_handler(request, exc)
    first = exc.errors()[0]
    loc = first["loc"]
    field = str(loc[1]) if loc[0] in ("body", "query", "header") and len(loc) > 1 else str(loc[0])
    return JSONResponse({"detail": escape_controls(f"{field}: {first['msg']}")}, status_code=422)


def _day(value: str | None, field: str, fallback: date | None) -> date:
    if value is None:
        if fallback is None:
            raise HTTPException(422, f"{field}: not in the body or the config's period")
        return fallback
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, f"{field}: not a date YYYY-MM-DD") from None


def jobs_router(
    jobs: Callable[[], SqliteJobs],
    configs_root: Path,
    types: Mapping[str, type[Strategy]],
    now: Callable[[], datetime],
    new_id: Callable[[], str],
) -> APIRouter:
    """`jobs()` gives this thread's store (a SQLite connection serves one thread)."""
    router = APIRouter()
    responses: dict[int | str, dict] = {
        200: {"model": JobOut},
        201: {"model": JobOut},
        422: {"model": Detail},
        429: {"model": Detail},
    }

    @router.get(JOBS_PATH, responses={422: {"model": Detail}})
    def list_jobs(
        status: Annotated[
            Literal["queued", "running", "done", "failed", "cancelled"] | None,
            Query(description="Only jobs in this status"),
        ] = None,
        requester: Annotated[
            str | None,
            Query(pattern=r"^[a-z0-9_-]{1,64}$", description="Only jobs of this requester"),
        ] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> JobListOut:
        """Jobs newest first, by `created_utc` then `job_id`; `total` counts before paging."""
        store = jobs()
        return JobListOut(
            jobs=[
                JobOut.model_validate(job_out(j))
                for j in store.find(status, requester, limit, offset)
            ],
            total=store.count(status, requester),
        )

    @router.post(JOBS_PATH, response_model=None, responses=responses)
    def submit(
        body: JobIn,
        idempotency_key: Annotated[str | None, Header()] = None,
        x_requester: Annotated[str | None, Header(alias="X-Requester")] = None,
    ) -> JSONResponse:
        if idempotency_key is not None and not KEY.fullmatch(idempotency_key):
            raise HTTPException(422, "bad Idempotency-Key")
        if x_requester is not None and not REQUESTER.fullmatch(x_requester):
            raise HTTPException(422, "bad X-Requester")
        requester = x_requester or "admin"
        overrides = body.overrides or {}
        for key in ("type", "period"):
            if key in overrides:
                raise HTTPException(422, f"overrides.{key}: cannot be overridden")
        type_id, name = body.strategy.split("/")
        shown = f"strategies/{type_id}/{name}.json"
        path = configs_root / type_id / f"{name}.json"
        if not path.is_file():
            raise HTTPException(422, f"no strategy config {type_id}/{name}")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as e:
            detail = f"{shown}: not a readable JSON file: {e}"
            raise HTTPException(422, escape_controls(detail)) from e
        problem = config_file_problem(shown, data, types)
        if problem is not None:
            raise HTTPException(422, escape_controls(problem))
        try:
            parsed = parse_config(merge_overrides(data, overrides), types)
        except ConfigError as e:
            detail = f"overrides: {e.field}: {e.message}" if overrides else f"{shown}: {e}"
            raise HTTPException(422, escape_controls(detail)) from e
        except UnknownType as e:  # config_file_problem passed, so not reached
            raise HTTPException(422, escape_controls(f"{shown}: {e}")) from e
        period = parsed.config.period
        first = _day(body.from_, "from", period.first if period else None)
        last = _day(body.to, "to", period.last if period else None)
        if first > last:
            raise HTTPException(422, "from: is after to")
        at = now()
        new = NewJob(
            new_id(), type_id, name, config_dict(parsed.config), first.isoformat(),
            last.isoformat(), body.seed, body.accept_short_history, requester, at,
        )  # fmt: skip
        job, decision = jobs().submit(new, idempotency_key, at)
        if isinstance(decision, QueueFull):
            return JSONResponse({"detail": "queue full (20 jobs)"}, status_code=429)
        if isinstance(decision, KeyConflict):
            detail = "Idempotency-Key reused with a different request"
            return JSONResponse({"detail": detail}, status_code=422)
        assert job is not None
        return JSONResponse(job_out(job), status_code=201 if isinstance(decision, Create) else 200)

    @router.get(JOBS_PATH + "/{job_id}", responses={404: {"model": Detail}})
    def get_job(job_id: str) -> JobOut:
        job = jobs().get(job_id)
        if job is None:
            raise HTTPException(404, f"no job {escape_controls(job_id)}")
        return JobOut.model_validate(job_out(job))

    @router.post(
        JOBS_PATH + "/{job_id}/cancel",
        response_model=None,
        responses={200: {"model": JobOut}, 202: {"model": JobOut}, 404: {"model": Detail},
                   409: {"model": Detail}},
    )  # fmt: skip
    def cancel(job_id: str) -> JSONResponse:
        job, outcome = jobs().cancel(job_id, now())
        shown = escape_controls(job_id)
        if job is None:
            raise HTTPException(404, f"no job {shown}")
        if outcome == "ended":
            raise HTTPException(409, f"job {shown} is {job.status}")
        return JSONResponse(job_out(job), status_code=200 if outcome == "cancelled" else 202)

    return router
