"""`POST /api/v1/jobs`, `GET /api/v1/jobs/{job_id}`, `POST /api/v1/jobs/{job_id}/cancel` and
`DELETE /api/v1/jobs/{job_id}` (B4-jobs AC-1–AC-7, AC-24–AC-26, AC-28, AC-30–AC-33; B4-launcher
AC-17–AC-19, AC-22, AC-24, AC-25, AC-44, AC-45).

The body is validated by pattern and type first (AC-3, answered by `jobs_validation_handler`), then
the config file is read and checked as `bt run` checks it (AC-4). The strategy name matches
`<type>/<name>` patterns with no `.` or `/` in a part, so it only picks a file under `strategies/`.
A `rerun_of` run ID passes `is_run_id` before it builds a path. The remove route stays outside the
v1 contract (B4-launcher AC-48).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from backtester.adapters.storage.configs import ConfigStore
from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.ulid import is_run_id
from backtester.domain.jobs.jobs import (
    Create,
    Job,
    KeyConflict,
    NewJob,
    QueueFull,
    escape_controls,
)
from backtester.domain.runs.origin import config_origin, defaults_origin, rerun_origin
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import (
    CONFIG_NAME,
    ConfigError,
    ParsedConfig,
    UnknownType,
    config_dict,
    config_file_problem,
    merge_overrides,
    parse_config,
    rerun_config,
)

JOBS_PATH = "/api/v1/jobs"
REQUESTER = re.compile(r"[a-z0-9_-]{1,64}")
KEY = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
DAY = r"^\d{4}-\d{2}-\d{2}$"


def _no_default(schema: dict) -> None:
    schema.pop("default", None)


class JobIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=False)

    # A plain `str` with an empty default, not `str | None`: the v1 contract check reads a type
    # that gains `null` as a break (B4-launcher AC-48).
    strategy: str = Field(
        "",
        pattern=r"^[a-z0-9_]{1,64}/[a-z0-9_-]{1,64}$",
        json_schema_extra=_no_default,
        description="A config name `<type>/<name>`. Exactly one of `strategy`, `config` and "
        "`rerun_of` is given.",
    )
    config: dict | None = Field(
        None,
        description="A whole config object in place of a name; the run has an empty strategy "
        "name. Not with `overrides`.",
    )
    rerun_of: str | None = Field(
        None,
        description="A stored run ID: the job reruns that run with its config, period, seed and "
        "strategy name, `overrides` merged over its config.",
    )
    from_: str | None = Field(None, alias="from", pattern=DAY)
    to: str | None = Field(None, pattern=DAY)
    seed: int = Field(
        0,
        ge=-(2**63),
        le=2**63 - 1,  # a SQLite integer holds 64 bits
        description="Default 0; a rerun without `seed` takes its run's seed.",
    )
    accept_short_history: bool = False
    overrides: dict | None = Field(
        None,
        description=(
            "Values merged over the base config (the strategy file's, or the run's for "
            "`rerun_of`): objects key by key, a `null` deletes the key from the base config, "
            "every other value replaced whole. `type` and `period` cannot be overridden."
        ),
    )


class JobOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    job_id: str
    status: str
    strategy: str = Field(description="`<type>/<name>`, or `<type>` for a job from a `config`")
    config: dict = Field(description="The resolved config the job runs")
    overrides: dict | None = Field(description="The overrides as sent, or null")
    rerun_of: str | None = Field(description="The run ID the job reruns, or null")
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
        strategy=f"{job.type}/{job.name}" if job.name else job.type,
        config=job.config,
        overrides=job.overrides,
        rerun_of=job.rerun_of,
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
    r"^/api/v1/(runs/?|runs/compare/?|runs/[^/]+/summary/?|jobs(/.*)?|events/?|live-runs/?|runs/[^/]+/stop/?)$"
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


def from_file(
    store: ConfigStore,
    types: Mapping[str, type[Strategy]],
    type_id: str,
    name: str,
    overrides: dict,
    *,
    live: bool = False,
) -> tuple[ParsedConfig, dict | None]:
    """The config file `<type_id>/<name>` with `overrides` merged, checked as `bt run` checks it,
    and its origin (AC-2, AC-4); 422 on a problem. With `live`, the Costs of the file and of
    `overrides` are left out and unchecked, and there is no origin (B3-live-launcher D-8)."""
    shown = f"strategies/{type_id}/{name}.json"
    path = store.path(type_id, name)
    if path is None:
        raise HTTPException(422, f"no strategy config {type_id}/{name}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as e:
        detail = f"{shown}: not a readable JSON file: {e}"
        raise HTTPException(422, escape_controls(detail)) from e
    problem = config_file_problem(shown, data, types, live=live)
    if problem is not None:
        raise HTTPException(422, escape_controls(problem))
    if live:
        overrides = {k: v for k, v in overrides.items() if k != "costs"}
    try:
        origin = None if live else config_origin(name, data, types)  # before `overrides` (AC-2)
        return parse_config(merge_overrides(data, overrides), types, live=live), origin
    except ConfigError as e:
        detail = f"overrides: {e.field}: {e.message}" if overrides else f"{shown}: {e}"
        raise HTTPException(422, escape_controls(detail)) from e
    except UnknownType as e:  # config_file_problem passed, so not reached
        raise HTTPException(422, escape_controls(f"{shown}: {e}")) from e


def from_config(
    types: Mapping[str, type[Strategy]], config: dict, *, live: bool = False
) -> ParsedConfig:
    """A whole config as `bt run` reads a file (AC-17, AC-18); `live` as `from_file` takes it."""
    try:
        return parse_config(config, types, live=live)
    except ConfigError as e:
        raise HTTPException(422, escape_controls(f"config: {e.field}: {e.message}")) from e
    except UnknownType as e:
        raise HTTPException(422, escape_controls(f"config: {e}")) from e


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
    store: ConfigStore,
    runs: RunReader,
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

    def _from_run(
        run_id: str, overrides: dict
    ) -> tuple[ParsedConfig, str, tuple[date, date], int, dict]:
        """The stored run's config with `overrides` merged, its strategy name, period and seed
        (AC-22, AC-24, AC-25)."""
        shown = escape_controls(run_id)
        if not is_run_id(run_id) or not runs.exists(run_id):
            raise HTTPException(422, f"rerun_of: no run {shown}")
        try:
            record = runs.record(run_id)
            config = rerun_config(record)  # before overrides: `{"costs": null}` removes it (6.19)
            period = record["period"]
            stored = (date.fromisoformat(period["from"]), date.fromisoformat(period["to"]))
            seed = record["seed"]
            strategy = record.get("strategy")
            name = (strategy.get("name") or "") if isinstance(strategy, dict) else ""
            if type(seed) is not int or not isinstance(config, dict) or not isinstance(name, str):
                raise ValueError("wrong type")
        except (OSError, ValueError, KeyError, TypeError) as e:
            detail = f"rerun_of: run {shown}: record.json is not usable: {e}"
            raise HTTPException(422, escape_controls(detail)) from e
        try:
            parsed = parse_config(merge_overrides(config, overrides), types)
        except ConfigError as e:
            raise HTTPException(
                422, escape_controls(f"rerun_of: config {e.field}: {e.message}")
            ) from e
        except UnknownType as e:
            raise HTTPException(422, escape_controls(f"rerun_of: config {e}")) from e
        return parsed, name, stored, seed, record

    def _read(type_id: str) -> Callable[[str], object | None]:
        def read(name: str) -> object | None:
            path = store.path(type_id, name) if re.fullmatch(CONFIG_NAME, name) else None
            try:
                return None if path is None else json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, ValueError):
                return None

        return read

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
        given = [
            f for f, v in (("strategy", body.strategy or None), ("config", body.config),
                           ("rerun_of", body.rerun_of)) if v is not None
        ]  # fmt: skip
        if len(given) != 1:
            raise HTTPException(422, "strategy: give exactly one of strategy, config and rerun_of")
        if body.config is not None and body.overrides is not None:
            raise HTTPException(422, "overrides: not allowed with config")
        overrides = body.overrides or {}
        for key in ("type", "period"):
            if key in overrides:
                raise HTTPException(422, f"overrides.{key}: cannot be overridden")
        name = ""
        seed = body.seed
        stored: tuple[date, date] | None = None  # a rerun's period
        if body.strategy:
            type_id, name = body.strategy.split("/")
            parsed, origin = from_file(store, types, type_id, name, overrides)
        elif body.config is not None:
            parsed = from_config(types, body.config)
            origin = defaults_origin(parsed.strategy)
        else:
            assert body.rerun_of is not None
            parsed, name, stored, record_seed, record = _from_run(body.rerun_of, overrides)
            origin = rerun_origin(record, _read(parsed.strategy.type_id), types)
            seed = body.seed if "seed" in body.model_fields_set else record_seed
        type_id = parsed.strategy.type_id
        period = parsed.config.period
        if stored is not None:
            first_default, last_default = stored
        else:
            first_default, last_default = (period.first, period.last) if period else (None, None)
        first = _day(body.from_, "from", first_default)
        last = _day(body.to, "to", last_default)
        if first > last:
            raise HTTPException(422, "from: is after to")
        at = now()
        new = NewJob(
            new_id(), type_id, name, config_dict(parsed.config), first.isoformat(),
            last.isoformat(), seed, body.accept_short_history, requester,
            at, body.overrides, body.rerun_of, origin,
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

    @router.delete(
        JOBS_PATH + "/{job_id}",
        status_code=204,
        response_model=None,
        responses={404: {"model": Detail}, 409: {"model": Detail}},
    )
    def remove(job_id: str) -> Response:
        """Deletes a `failed` or `cancelled` job; its feed event stays (B4-launcher AC-44)."""
        job, removed = jobs().remove(job_id)
        shown = escape_controls(job_id)
        if job is None:
            raise HTTPException(404, f"no job {shown}")
        if not removed:
            raise HTTPException(409, f"job {shown} is {job.status}")
        return Response(status_code=204)

    return router
