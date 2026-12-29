"""A browser's push subscription over HTTP (`A3-push` AC-3, AC-6, AC-7, AC-9, AC-23). Its
shapes are not contract: only the chat app reads them.

Every route takes the trader from the session, never from the request; the routes that change
state are behind the origin check, as every other one is. An endpoint travels in the body, never
in the path, which the request log shows (AC-22).
"""

# No `from __future__ import annotations`: FastAPI could not resolve the local dependency.

from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from starlette.responses import Response

from assistant.app.ports import Store
from assistant.domain.push import PushSubscription, accepted
from assistant.entrypoints.auth import ApiError


class KeysBody(BaseModel):
    p256dh: str
    auth: str


class SubscriptionBody(BaseModel):
    endpoint: str
    keys: KeysBody


class EndpointBody(BaseModel):
    endpoint: str


def push_router(
    store: Store,
    public_key: str,
    current_trader: Callable[..., str],
    now: Callable[[], datetime],
) -> APIRouter:
    """Takes only the public key, so no answer can hold the private one (spec 7.2)."""
    router = APIRouter(prefix="/api/push")
    Trader = Annotated[str, Depends(current_trader)]

    @router.get("/key", dependencies=[Depends(current_trader)])
    async def key() -> dict[str, str]:
        return {"public_key": public_key}

    @router.put("/subscription", status_code=204)
    async def turn_on(body: SubscriptionBody, trader_id: Trader) -> Response:
        sub = PushSubscription(body.endpoint, body.keys.p256dh, body.keys.auth)
        if not accepted(sub):
            raise ApiError(422, "push_unsupported")
        store.put_push_subscription(trader_id, sub, now())
        return Response(status_code=204)

    @router.post("/subscription/state")
    async def state(body: EndpointBody, trader_id: Trader) -> dict[str, bool]:
        return {"on": store.holds_push_subscription(trader_id, body.endpoint)}

    @router.delete("/subscription", status_code=204)
    async def turn_off(body: EndpointBody, trader_id: Trader) -> Response:
        store.delete_push_subscription(body.endpoint, trader_id)
        return Response(status_code=204)

    return router
