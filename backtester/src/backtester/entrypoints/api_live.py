"""`POST /api/v1/live-runs` and `POST /api/v1/runs/{run_id}/stop`: start and stop a live or signal
run, for the web UI only, outside the v1 contract and MCP (B3-live-launcher D-1, AC-41).

Both act through `live_control`, the code `bt live start|stop` uses, so the CLI and the UI start and
stop the same runs with the same checks (`B3-live-runner` D-2). The `live` service takes the run and
the stop request from SQLite.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from backtester.adapters.mt5.client import Mt5Error, Mt5Unavailable, clean
from backtester.adapters.mt5.profiles import ProfileError, load_profile_files
from backtester.adapters.storage.catalog import SqliteCatalog
from backtester.adapters.storage.configs import ConfigStore
from backtester.adapters.storage.live_runs import SqliteLiveRuns
from backtester.adapters.storage.ulid import is_run_id
from backtester.app.live import LiveRefused, LiveRequest, _run_profile
from backtester.app.ports import OrderTerminal
from backtester.domain.jobs.jobs import escape_controls
from backtester.domain.market.broker import BrokerProfile
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import config_dict
from backtester.entrypoints.api_jobs import REQUESTER, Detail, _no_default, from_config, from_file
from backtester.entrypoints.live_control import (
    TAKE_SECONDS,
    NoLiveRun,
    NotRunning,
    NotTaken,
    start_run,
    stop_run,
)

LIVE_PATH = "/api/v1/live-runs"
WARMUP_DAYS = 90  # as `bt live start` (D-7)
UNAVAILABLE = "MT5 bridge unavailable"

log = logging.getLogger(__name__)


class LiveStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    mode: Literal["live", "signal"]
    signals: bool = Field(False, description="Send trade signals to the assistant")
    strategy: str = Field(
        "",
        pattern=r"^[a-z0-9_]{1,64}/[a-z0-9_-]{1,64}$",
        json_schema_extra=_no_default,
        description="A config name `<type>/<name>`. Exactly one of `strategy` and `config`.",
    )
    overrides: dict | None = Field(None, description="Merged over the config file, as for a job")
    config: dict | None = Field(None, description="A whole config in place of a name")


class LiveStartOut(BaseModel):
    run_id: str
    link: str | None = Field(
        description="The run viewer link, or null without `WEB_BASE_URL` or while still starting"
    )
    detail: str | None = Field(None, description="Set when the run is still starting (202)")


class StopIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    keep_positions: bool = Field(description="Leave the run's open MT5 positions on MT5")


class StopOut(BaseModel):
    run_id: str
    stop_requested: str = Field(description="UTC time the stop request was stored")


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def live_router(
    db_path: Path,
    configs: ConfigStore,
    types: Mapping[str, type[Strategy]],
    brokers: Path,
    base_url: str | None,
    terminal: Callable[[BrokerProfile], OrderTerminal],
    account: Callable[[], tuple[int, str]],
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
    page: Callable[[str], str | None],
) -> APIRouter:
    """`terminal(profile)` gives the order terminal, `account()` the target's login and server,
    `page(run_id)` the status in the run's record, None while it has no page."""
    router = APIRouter()

    def requester_of(x_requester: str | None) -> str:
        if x_requester is not None and not REQUESTER.fullmatch(x_requester):
            raise HTTPException(422, "bad X-Requester")
        return x_requester or "admin"

    @router.post(
        LIVE_PATH,
        status_code=201,
        responses={
            201: {"model": LiveStartOut},
            202: {"model": LiveStartOut},
            422: {"model": Detail},
            503: {"model": Detail},
        },
    )
    def start(
        body: LiveStartIn,
        x_requester: Annotated[str | None, Header(alias="X-Requester")] = None,
    ) -> JSONResponse:
        """Start a live or signal run; answers 201 once its page exists, 202 if it is still
        starting after the wait, 422 if it failed at once."""
        requester = requester_of(x_requester)
        given = [v for v in (body.strategy or None, body.config) if v is not None]
        if len(given) != 1:
            raise HTTPException(422, "strategy: give exactly one of strategy and config")
        if body.config is not None and body.overrides is not None:
            raise HTTPException(422, "overrides: not allowed with config")
        overrides = body.overrides or {}
        for key in ("type", "period"):
            if key in overrides:
                raise HTTPException(422, f"overrides.{key}: cannot be overridden")
        name = ""
        live = body.mode == "live"  # Costs neither checked nor stored (D-8)
        if body.strategy:
            type_id, name = body.strategy.split("/")
            parsed, _origin = from_file(configs, types, type_id, name, overrides, live=live)
        else:
            assert body.config is not None
            parsed = from_config(types, body.config, live=live)
        started = now()
        try:
            login, server = account()
        except ValueError as e:
            raise HTTPException(503, clean(str(e))) from e
        request = LiveRequest(
            parsed.config,
            parsed.params,
            parsed.strategy,
            body.mode,
            started.date() - timedelta(days=WARMUP_DAYS),
            login,
            server,
            name=name,
            requester=requester,
            signals=body.signals,
        )
        store = SqliteLiveRuns(db_path)
        catalog = SqliteCatalog(db_path)
        try:
            profiles = load_profile_files(brokers)
            profile = _run_profile(login, server, catalog, profiles)
            result = start_run(
                store,
                request,
                config_dict(parsed.config, live=live),
                terminal=terminal(profile),
                catalog=catalog,
                profiles=profiles,
                page=page,
                now=now,
                sleep=sleep,
                monotonic=monotonic,
            )
        except (LiveRefused, ProfileError) as e:
            raise HTTPException(422, escape_controls(clean(str(e)))) from e
        except Mt5Unavailable as e:
            raise HTTPException(503, UNAVAILABLE) from e
        except Mt5Error as e:
            raise HTTPException(503, clean(str(e))) from e
        except NotTaken as e:
            detail = (
                f"the live service is not running: it did not take run {e.run_id} within "
                f"{TAKE_SECONDS:.0f} s, so the run will not start"
            )
            raise HTTPException(503, detail) from e
        except NoLiveRun as e:
            raise HTTPException(503, f"run {e.run_id} disappeared while starting") from e
        finally:
            catalog.close()
            store.close()
        row = result.row
        log.info(
            json.dumps(
                {
                    "event": "live_start",
                    "run_id": row.run_id,
                    "mode": body.mode,
                    "requester": requester,
                    "status": row.status,
                    "outcome": result.outcome,
                }
            )  # fmt: skip
        )
        if result.outcome == "failed":
            error = escape_controls(clean(row.error or "no error recorded"))
            raise HTTPException(422, f"run {row.run_id} failed to start: {error}")
        if result.outcome == "starting":
            out = LiveStartOut(
                run_id=row.run_id,
                link=None,
                detail=(
                    f"run {row.run_id} is still starting; it will appear in Runs, Live now, "
                    "when it opens"
                ),
            )
            return JSONResponse(out.model_dump(), status_code=202)
        link = None if base_url is None else f"{base_url}/runs/{row.run_id}"
        return JSONResponse(
            LiveStartOut(run_id=row.run_id, link=link).model_dump(), status_code=201
        )

    @router.post(
        "/api/v1/runs/{run_id}/stop",
        status_code=202,
        response_model=StopOut,
        responses={404: {"model": Detail}, 409: {"model": Detail}},
    )
    def stop(
        run_id: str,
        body: StopIn,
        x_requester: Annotated[str | None, Header(alias="X-Requester")] = None,
    ) -> JSONResponse:
        """Store the run's stop request; the `live` service stops it, the page follows the
        stream (D-5)."""
        requester = requester_of(x_requester)
        shown = escape_controls(run_id)
        if not is_run_id(run_id):
            raise HTTPException(404, f"no live or signal run {shown}")
        store = SqliteLiveRuns(db_path)
        try:
            stored = stop_run(store, run_id, body.keep_positions, now())
            row = store.get(run_id)
        except NoLiveRun:
            raise HTTPException(404, f"no live or signal run {shown}") from None
        except NotRunning as e:
            raise HTTPException(409, f"run {shown} is {clean(e.status)}, not running") from None
        finally:
            store.close()
        asked = row.stop_requested_utc if row is not None else None
        out = StopOut(run_id=run_id, stop_requested=_iso(asked or now()))
        log.info(
            json.dumps(
                {
                    "event": "live_stop",
                    "run_id": run_id,
                    "keep_positions": body.keep_positions,
                    "requester": requester,
                    "stored": stored,
                }
            )  # fmt: skip
        )
        return JSONResponse(out.model_dump(), status_code=202)

    return router


__all__ = ["LIVE_PATH", "LiveStartIn", "LiveStartOut", "StopIn", "StopOut", "live_router"]
