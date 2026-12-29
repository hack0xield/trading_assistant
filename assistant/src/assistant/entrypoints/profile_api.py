"""The Settings page's profile and the composer's model choice over HTTP (`A1-settings` AC-4,
AC-5, AC-7, AC-20–AC-27). Its shapes are not contract: only the chat app reads them.

Every route takes the trader from the session, never from the request (AC-29); the routes that
change state are behind the origin check, as every other one is.
"""

# No `from __future__ import annotations`: FastAPI could not resolve the local dependency.

from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from assistant.app.chat import ChatService
from assistant.app.profiles import (
    ProfileError,
    read_model_choice,
    read_profile,
    save_model_choice,
    save_profile,
    time_zones,
)
from assistant.domain.traders import Profile


async def profile_error(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, ProfileError)
    body = {"code": error.code}
    if error.code == "invalid":
        body["field"] = error.field
    return JSONResponse(body, status_code=422)


async def not_offered(request: Request, error: Exception) -> JSONResponse:
    """`NotOffered`, of these routes and of the chat's (AC-26)."""
    return JSONResponse({"code": "not_offered"}, status_code=422)


def _profile_json(profile: Profile) -> dict[str, Any]:
    return {**asdict(profile), "instructions": profile.instructions or ""}


def _offset(zone: str, at: datetime) -> str:
    """The zone's UTC offset at `at`, as `+02:00`."""
    z = at.astimezone(ZoneInfo(zone)).strftime("%z")
    return f"{z[:3]}:{z[3:5]}"


class ProfileBody(BaseModel):
    language: str
    tone: str
    detail: str
    time_zone: str
    instructions: str
    brief_time: str
    market_dates: str
    news_lead: int | str
    news_currencies: list[str]


class ModelChoiceBody(BaseModel):
    model: str
    effort: str | None


def profile_router(chats: ChatService, current_trader: Callable[[Request], str]) -> APIRouter:
    router = APIRouter()
    Trader = Annotated[str, Depends(current_trader)]

    @router.get("/api/profile")
    async def get_profile(trader_id: Trader) -> dict[str, Any]:
        return _profile_json(read_profile(chats.store, trader_id))

    @router.put("/api/profile")
    async def put_profile(body: ProfileBody, trader_id: Trader) -> dict[str, Any]:
        profile = Profile(**body.model_dump())
        return _profile_json(save_profile(chats.store, trader_id, profile, chats.clock()))

    @router.get("/api/time-zones", dependencies=[Depends(current_trader)])
    def list_time_zones() -> list[dict[str, str]]:
        now = chats.clock()
        return [{"name": name, "offset": _offset(name, now)} for name in sorted(time_zones())]

    @router.get("/api/models")
    async def get_models(trader_id: Trader) -> dict[str, Any]:
        default = chats.catalogue.resolve(None)
        return {
            "models": [
                {"id": m.id, "name": m.name, "efforts": list(m.efforts)}
                for m in chats.catalogue.offered()
            ],
            "default_model": default.model,
            "default_effort": default.effort,
            "choice": asdict(read_model_choice(chats.store, chats.catalogue, trader_id)),
        }

    @router.put("/api/model-choice")
    async def put_model_choice(body: ModelChoiceBody, trader_id: Trader) -> dict[str, Any]:
        choice = save_model_choice(
            chats.store, chats.catalogue, trader_id, body.model, body.effort, chats.clock()
        )
        return asdict(choice)

    return router
