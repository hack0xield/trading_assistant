"""`POST /api/v1/strategies/{type}/{name}`: save a config under a new name (B4-launcher AC-32–AC-34,
D-1). The file lands in the saved-configs folder and never replaces a config of the same type and
name. The type must be a registered one and the name must match AC-32 before any path is built
(7.3). The route stays outside the v1 contract file (AC-48)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from backtester.adapters.storage.configs import ConfigExists, ConfigStore
from backtester.domain.jobs.jobs import escape_controls
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import config_file_problem
from backtester.entrypoints.api_jobs import Detail

SAVE_NAME = re.compile(r"^[a-z0-9][a-z0-9_]{0,63}$")  # B1-strategy-sdk AC-7 within 64 characters


class SavedOut(BaseModel):
    config: str


def configs_router(store: ConfigStore, types: Mapping[str, type[Strategy]]) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/api/v1/strategies/{type}/{name}",
        response_model=None,
        status_code=201,
        responses={201: {"model": SavedOut}, 409: {"model": Detail}, 422: {"model": Detail}},
    )
    def save(type: str, name: str, body: Annotated[dict[str, Any], Body()]) -> JSONResponse:
        """Saves the config object as `strategies/<type>/<name>.json`."""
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
        try:
            saved = store.save(type, name, body)
        except ConfigExists:
            raise HTTPException(409, f"strategy config {type}/{name} exists") from None
        return JSONResponse({"config": saved}, status_code=201)

    return router
