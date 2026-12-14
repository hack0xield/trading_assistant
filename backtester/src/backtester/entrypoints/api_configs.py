"""`POST /api/v1/strategies/{type}/{name}`: save a config under a new name (B4-launcher AC-32–AC-34,
D-1). The file lands in the saved-configs folder and never replaces a config of the same type and
name. The type must be a registered one and the name must match AC-32 before any path is built
(7.3). The route stays outside the v1 contract file (AC-48).

Saved from a run or a job, the run is renamed to the new config after the file is stored
(run-origin-2026-12-13 AC-14–AC-20, AC-26, D-3): a `run_id` passes `is_run_id` before any path
is built; a `queued` or `running` job keeps the name for the worker to rename its run when it ends
`done`.

`DELETE` of a saved config removes its runs and then its file (B6-open-access AC-9–AC-12, AC-19,
AC-24, plan 1.3); like the save, it stays outside the v1 contract file (AC-20)."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from backtester.adapters.storage.configs import ConfigExists, ConfigStore
from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.run_delete import DELETES, DeleteFailed, RunRunning, delete_run
from backtester.adapters.storage.run_index import ReadOnlyRunIndex
from backtester.adapters.storage.run_rename import RenameFailed, rename_run
from backtester.adapters.storage.ulid import is_run_id
from backtester.domain.jobs.jobs import JobStatus, escape_controls
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import config_file_problem
from backtester.entrypoints.api_jobs import Detail
from backtester.entrypoints.api_lists import NAME_RE, TYPE_RE, UNAVAILABLE

log = logging.getLogger(__name__)
SAVE_NAME = re.compile(r"^[a-z0-9][a-z0-9_]{0,63}$")  # B1-strategy-sdk AC-7 within 64 characters


class SavedOut(BaseModel):
    config: str


def configs_router(
    store: ConfigStore,
    types: Mapping[str, type[Strategy]],
    runs_root: Path,
    index_path: Path,
    jobs: Callable[[], SqliteJobs],
) -> APIRouter:
    router = APIRouter()

    def rename(run_id: str, name: str) -> None:
        try:
            rename_run(runs_root, index_path, run_id, name)
        except RenameFailed as e:
            detail = f"config saved, but run {run_id} was not renamed: {escape_controls(e.reason)}"
            raise HTTPException(500, detail) from None

    def rename_from_job(job_id: str, name: str) -> None:
        job = jobs().set_save_as(job_id, name)
        if job is not None and job.status == JobStatus.DONE and is_run_id(job.run_id or ""):
            rename(job.run_id or "", name)

    def run_type(run_id: str) -> object:
        """The strategy type in the run's `record.json`; None when it can't be read, so a
        deleted run still lets the config be saved (AC-20)."""
        try:
            text = (runs_root / run_id / "record.json").read_text(encoding="utf-8")
            strategy = json.loads(text).get("strategy")
        except (OSError, UnicodeDecodeError, ValueError, AttributeError):
            return None
        return strategy.get("type") if isinstance(strategy, dict) else None

    def other_type(type: str, run_id: str | None, job_id: str | None) -> str | None:
        """Why the run or job saved can't take a config of `type`: it is of another type, so
        its rename would list it under a config that doesn't exist (run-origin R1.3)."""
        if run_id is not None:
            found, what = run_type(run_id), f"run {run_id}"
        elif job_id is not None:
            job = jobs().get(job_id)
            found, what = (None if job is None else job.type), f"job {escape_controls(job_id)}"
        else:
            return None
        if found is None or found == type:
            return None
        return f"{what} is of strategy type {escape_controls(str(found))}, not {type}"

    @router.post(
        "/api/v1/strategies/{type}/{name}",
        response_model=None,
        status_code=201,
        responses={
            201: {"model": SavedOut},
            409: {"model": Detail},
            422: {"model": Detail},
            500: {"model": Detail},
        },
    )
    def save(
        type: str,
        name: str,
        body: Annotated[dict[str, Any], Body()],
        run_id: Annotated[str | None, Query(description="The run saved: renamed to it.")] = None,
        job_id: Annotated[
            str | None, Query(description="The job saved: its run is renamed to it when done.")
        ] = None,
    ) -> JSONResponse:
        """Saves the config object as `strategies/<type>/<name>.json`, and renames the run given
        by `run_id`, or the run of the job `job_id`, to it."""
        if run_id is not None and job_id is not None:
            raise HTTPException(422, "run_id and job_id: give one, not both")
        if run_id is not None and not is_run_id(run_id):
            raise HTTPException(422, f"run_id {escape_controls(run_id)}: not a run ID")
        shown_name = escape_controls(name)
        if not SAVE_NAME.fullmatch(name):
            raise HTTPException(422, f"name {shown_name}: must match ^[a-z0-9][a-z0-9_]{{0,63}}$")
        if type not in types:
            raise HTTPException(422, f"type {escape_controls(type)}: no such strategy type")
        if store.path(type, name) is not None:
            raise HTTPException(409, f"strategy config {type}/{name} exists")
        shown = f"strategies/{type}/{name}.json"
        problem = config_file_problem(shown, body, types)
        if problem is not None:
            raise HTTPException(422, escape_controls(problem))
        mismatch = other_type(type, run_id, job_id)
        if mismatch is not None:
            raise HTTPException(422, mismatch)
        try:
            saved = store.save(type, name, body)
        except ConfigExists:
            raise HTTPException(409, f"strategy config {type}/{name} exists") from None
        if run_id is not None:
            rename(run_id, name)
        elif job_id is not None:
            rename_from_job(job_id, name)
        return JSONResponse({"config": saved}, status_code=201)

    def blocking_jobs(type: str, name: str) -> list[str]:
        """IDs of the `queued` or `running` jobs of `type` whose final name is `name`: its
        `save_as` when set, else its own (AC-19)."""
        found = []
        for status in (JobStatus.QUEUED, JobStatus.RUNNING):
            for job in jobs().find(status.value, None, 1_000_000, 0):
                if job.type == type and (job.save_as or job.name) == name:
                    found.append(job.job_id)
        return sorted(found)

    def indexed_runs(type: str, name: str) -> list[str]:
        try:
            index = ReadOnlyRunIndex(index_path)
            try:
                return index.run_ids(type, name)
            finally:
                index.close()
        except sqlite3.Error:
            raise HTTPException(503, UNAVAILABLE) from None

    def running_runs(type: str, name: str) -> list[str]:
        try:
            index = ReadOnlyRunIndex(index_path)
            try:
                return index.running_ids(type, name)
            finally:
                index.close()
        except sqlite3.Error:
            raise HTTPException(503, UNAVAILABLE) from None

    @router.delete(
        "/api/v1/strategies/{type}/{name}",
        status_code=204,
        response_class=Response,
        responses={404: {"model": Detail}, 409: {"model": Detail}, 500: {"model": Detail}},
    )
    def delete(type: str, name: str) -> Response:
        """Deletes the saved config `strategies/<type>/<name>.json` and every run stored under
        that type and name, runs first. 409 for a config of the image, while a run of it is
        running or while a job would save under the name; 500 names the run that could not be
        deleted and leaves the config."""
        missing = HTTPException(404, escape_controls(f"no strategy config {type}/{name}"))
        if not TYPE_RE.fullmatch(type) or not NAME_RE.fullmatch(name):
            raise missing
        with DELETES:
            saved = store.saved(type, name)
            if saved is None:
                raise missing
            if not saved:
                raise HTTPException(409, f"strategy config {type}/{name} is in the repository")
            blocked = blocking_jobs(type, name)
            if blocked:
                ids = ", ".join(escape_controls(j) for j in blocked)
                raise HTTPException(409, f"strategy config {type}/{name} is in use by jobs: {ids}")
            running = running_runs(type, name)
            if running:  # before any run is deleted (B3-live-runner AC-47)
                raise HTTPException(
                    409, f"strategy config {type}/{name} has running runs: {', '.join(running)}"
                )
            run_ids = indexed_runs(type, name)
            for run_id in run_ids:
                try:
                    delete_run(runs_root, index_path, run_id)
                except RunRunning:
                    detail = f"strategy config {type}/{name} has running runs: {run_id}"
                    raise HTTPException(409, detail) from None
                except DeleteFailed as e:
                    detail = f"delete failed: run {run_id}: {escape_controls(e.reason)}"
                    raise HTTPException(500, detail) from None
            if not store.delete(type, name):
                raise missing
        log.info(json.dumps({"config": f"{type}/{name}", "run_ids": run_ids}))
        return Response(status_code=204)

    return router
