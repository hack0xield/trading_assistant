"""`asst isolation-check`: two permanent test traders log in to the running service, and each
tries every chat route on the other's chat and reply (`A0-runtime` AC-13, AC-42).

It makes no model call. Each test chat holds a reply that is still `writing`, added here with no
task behind it: a service that let the other trader write there would refuse to start a second
reply, and the check fails on that refusal too, as on any answer but the one for a missing chat.
"""

from __future__ import annotations

import json
import secrets
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime

import httpx

from assistant.app.chat import add_notice
from assistant.app.ports import Store
from assistant.app.traders import add_trader, set_password
from assistant.domain.chats import Message
from assistant.domain.passwords import SALT_BYTES, Scrypt

TRADERS = ("isolation-a", "isolation-b")
CHAT_ROUTES = (
    ("GET", "/api/chats"),
    ("POST", "/api/chats"),
    ("GET", "/api/chats/{chat_id}"),
    ("POST", "/api/chats/{chat_id}/messages"),
    ("POST", "/api/chats/{chat_id}/replies/{reply_id}/stop"),
    ("POST", "/api/chats/{chat_id}/replies/{reply_id}/retry"),
    ("GET", "/api/chats/{chat_id}/replies/{reply_id}/stream"),
    ("GET", "/api/events"),
)
# The routes that name no chat: what each must answer. The empty text is refused before
# anything is stored, so no reply starts on the caller's own chat.
UNNAMED = {("GET", "/api/chats"): 200, ("POST", "/api/chats"): 422}
BODIES = {
    ("POST", "/api/chats"): {"text": ""},
    ("POST", "/api/chats/{chat_id}/messages"): {"text": "isolation check"},
}
TIMEOUT = 10.0  # seconds for one answer, and for a notice to reach an open stream


class IsolationError(Exception):
    """The check failed; the message names the route or the step."""


@dataclass(frozen=True)
class Target:
    """A test trader's chat and the reply in it."""

    trader_id: str
    chat_id: str
    reply: Message


def _new_id() -> str:
    return uuid.uuid4().hex


def _prepare(store: Store, passwords: Scrypt, trader_id: str) -> tuple[Target, str]:
    password = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    if store.trader(trader_id) is None:
        add_trader(store, passwords, trader_id, password, secrets.token_bytes(SALT_BYTES), now)
    else:
        set_password(store, passwords, trader_id, password, secrets.token_bytes(SALT_BYTES))
    store.clear_failed_logins(trader_id)  # anyone can lock it from the public login page
    chat_id, _ = add_notice(store, trader_id, f"isolation check: {trader_id}", now, _new_id)
    parts = [{"type": "text", "text": f"isolation check reply of {trader_id}"}]
    reply = Message(_new_id(), chat_id, "assistant", parts, "writing", now)
    store.add_message(trader_id, reply)
    return Target(trader_id, chat_id, reply), password


def _log_in(client: httpx.Client, trader_id: str, password: str) -> None:
    response = client.post("/api/login", json={"trader_id": trader_id, "password": password})
    token = response.cookies.get("session")
    if response.status_code != 204 or not token:
        raise IsolationError(f"POST /api/login as {trader_id} answered {response.status_code}")
    # Set by hand: over http no client sends back the Secure cookie of an https chat address.
    client.cookies.clear()
    client.headers["Cookie"] = f"session={token}"


def _state(store: Store, target: Target) -> tuple:
    return store.chats(target.trader_id), store.messages(target.trader_id, target.chat_id)


def _try(
    client: httpx.Client, store: Store, method: str, route: str, caller: str, other: Target
) -> None:
    name = f"{method} {route} as {caller}"
    path = route.replace("{chat_id}", other.chat_id).replace("{reply_id}", other.reply.id)
    before = _state(store, other)
    # Streamed, so that a stream that opens for the other trader fails on its status at once.
    with client.stream(method, path, json=BODIES.get((method, route))) as response:
        expected = UNNAMED.get((method, route), 404)
        if response.status_code != expected:
            raise IsolationError(f"{name} answered {response.status_code}, not {expected}")
        body = response.read().decode()
    if expected == 404 and json.loads(body) != {"code": "not_found"}:
        raise IsolationError(f"{name} answered other than for a missing chat")
    if other.chat_id in body or other.reply.id in body:
        raise IsolationError(f"{name} returned the other trader's chat")
    if _state(store, other) != before:
        raise IsolationError(f"{name} changed the other trader's chat")


def _try_events(client: httpx.Client, store: Store, caller: Target, other: Target) -> None:
    """A notice to the other trader, then one to the caller: the caller's stream must give its
    own without the other's before it."""
    name = f"GET /api/events as {caller.trader_id}"
    with client.stream("GET", "/api/events") as response:
        if response.status_code != 200:
            raise IsolationError(f"{name} answered {response.status_code}, not 200")
        now = datetime.now(UTC)
        theirs = add_notice(
            store, other.trader_id, f"isolation check: {other.trader_id}", now, _new_id
        )[1]
        own = add_notice(
            store, caller.trader_id, f"isolation check: {caller.trader_id}", now, _new_id
        )[1]
        deadline = time.monotonic() + TIMEOUT
        for line in response.iter_lines():
            if other.chat_id in line or theirs.id in line:
                raise IsolationError(f"{name} returned the other trader's chat")
            if own.id in line:
                return
            if time.monotonic() > deadline:
                break
    raise IsolationError(f"{name} did not show the caller's own notice")


@contextmanager
def _named(step: str) -> Iterator[None]:
    """A request that fails or gets no answer fails the check under the step's name."""
    try:
        yield
    except (httpx.HTTPError, ValueError) as e:
        raise IsolationError(f"{step}: {type(e).__name__}: {e}") from e


def check_isolation(store: Store, passwords: Scrypt, url: str, origin: str) -> None:
    """Raises `IsolationError` when a route of the service at `url` gives one test trader
    anything of the other's. `origin` is the chat app's."""
    prepared = [_prepare(store, passwords, trader_id) for trader_id in TRADERS]
    targets = [target for target, _ in prepared]
    clients = [
        httpx.Client(base_url=url, headers={"Origin": origin}, timeout=TIMEOUT, trust_env=False)
        for _ in TRADERS
    ]
    try:
        for client, (target, password) in zip(clients, prepared, strict=True):
            with _named(f"POST /api/login as {target.trader_id}"):
                _log_in(client, target.trader_id, password)
        for client, caller, other in zip(clients, targets, targets[::-1], strict=True):
            for method, route in CHAT_ROUTES:
                with _named(f"{method} {route} as {caller.trader_id}"):
                    if route == "/api/events":
                        _try_events(client, store, caller, other)
                    else:
                        _try(client, store, method, route, caller.trader_id, other)
        # Last, as reading marks a chat read: each sees its own, so the refusals above were
        # about these chats and not about a service that reads another store.
        for client, target in zip(clients, targets, strict=True):
            name = f"GET /api/chats/{{chat_id}} as {target.trader_id}"
            with _named(name):
                response = client.get(f"/api/chats/{target.chat_id}")
                if response.status_code != 200 or target.reply.id not in response.text:
                    raise IsolationError(f"{name} did not show the trader's own chat")
    finally:
        for client in clients:
            client.close()
        for target in targets:
            store.update_message(target.trader_id, replace(target.reply, status="stopped"))
