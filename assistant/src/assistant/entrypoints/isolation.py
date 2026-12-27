"""`asst isolation-check`: two permanent test traders log in to the running service, and each
tries every chat route on the other's chat, reply and mark (`A0-runtime` AC-13, AC-42), and every
profile and model choice route for the other's (`A1-settings` AC-30).

It makes no model call. Each test chat holds a reply that is still `writing`, added here with no
task behind it: a service that let the other trader write there would refuse to start a second
reply, and the check fails on that refusal too, as on any answer but the one for a missing chat.

The profile and model choice routes name no trader, so each request names the other one anyway,
must answer with the caller's own and must leave what the other has stored as it was.
"""

from __future__ import annotations

import json
import secrets
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime

import httpx

from assistant.app.chat import add_notice
from assistant.app.ports import Store
from assistant.app.traders import add_trader, set_password
from assistant.domain.chats import Message
from assistant.domain.marks import Mark, MarkJob
from assistant.domain.passwords import SALT_BYTES, Scrypt
from assistant.domain.traders import DEFAULT_PROFILE, ModelChoice, Profile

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
    ("POST", "/api/chats/{chat_id}/marks/{mark_id}/stop"),
)
PROFILE_ROUTES = (
    ("GET", "/api/profile"),
    ("PUT", "/api/profile"),
    ("GET", "/api/models"),
    ("PUT", "/api/model-choice"),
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
    """A test trader's chat, the reply in it and a mark that reply made."""

    trader_id: str
    chat_id: str
    reply: Message
    mark_id: str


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
    # Waiting on a job no event names, so it never wakes the model
    jobs = (MarkJob("isolation-check", None, None, None, None),)
    mark = Mark(
        _new_id(), trader_id, chat_id, reply.id, "isolation check",
        ModelChoice("isolation-check", None), jobs, "waiting", now, None,
    )  # fmt: skip
    store.add_mark(mark)
    return Target(trader_id, chat_id, reply, mark.id), password


def _log_in(client: httpx.Client, trader_id: str, password: str) -> None:
    response = client.post("/api/login", json={"trader_id": trader_id, "password": password})
    token = response.cookies.get("session")
    if response.status_code != 204 or not token:
        raise IsolationError(f"POST /api/login as {trader_id} answered {response.status_code}")
    # Set by hand: over http no client sends back the Secure cookie of an https chat address.
    client.cookies.clear()
    client.headers["Cookie"] = f"session={token}"


def _state(store: Store, target: Target) -> tuple:
    return (
        store.chats(target.trader_id),
        store.messages(target.trader_id, target.chat_id),
        store.marks(target.trader_id, target.chat_id),
    )


def _try(
    client: httpx.Client, store: Store, method: str, route: str, caller: str, other: Target
) -> None:
    name = f"{method} {route} as {caller}"
    path = route.replace("{chat_id}", other.chat_id).replace("{reply_id}", other.reply.id)
    path = path.replace("{mark_id}", other.mark_id)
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


def _answer(
    client: httpx.Client, method: str, path: str, caller: str, other: str, body: dict | None = None
) -> dict:
    """The 200 answer to a request that names the other trader."""
    name = f"{method} {path} as {caller}"
    sent = None if body is None else {**body, "trader_id": other}
    response = client.request(method, path, params={"trader_id": other}, json=sent)
    if response.status_code != 200:
        raise IsolationError(f"{name} answered {response.status_code}, not 200")
    return response.json()


def _profile_json(profile: Profile) -> dict:
    return {**asdict(profile), "instructions": profile.instructions or ""}


def _try_profile(client: httpx.Client, store: Store, caller: str, other: str) -> None:
    """Reads the profile, then saves one: the caller's both times."""
    path = "/api/profile"
    theirs = store.profile(other)
    with _named(f"GET {path} as {caller}"):
        own = store.profile(caller)
        assert own is not None  # `_set_profile`
        if _answer(client, "GET", path, caller, other) != _profile_json(own):
            raise IsolationError(f"GET {path} as {caller} did not return the caller's own profile")
    with _named(f"PUT {path} as {caller}"):
        saved = replace(own, instructions=f"isolation check change by {caller}: {_new_id()}")
        answer = _answer(client, "PUT", path, caller, other, _profile_json(saved))
        if store.profile(other) != theirs:
            raise IsolationError(f"PUT {path} as {caller} changed the other trader's profile")
        if answer != _profile_json(saved) or store.profile(caller) != saved:
            raise IsolationError(f"PUT {path} as {caller} did not save the caller's own profile")


def _try_model_choice(client: httpx.Client, store: Store, callers: tuple[str, str]) -> None:
    """The same for the model choice. What a target offers is read from its menus; the two
    traders get different efforts where there are any."""
    caller, other = callers
    path = "/api/models"
    now = datetime.now(UTC)
    with _named(f"GET {path} as {caller}"):
        model = _answer(client, "GET", path, caller, other)["models"][0]
        efforts = model["efforts"] or [None, None]
        own = ModelChoice(model["id"], efforts[TRADERS.index(caller)])
        store.set_model_choice(caller, own, now)
        store.set_model_choice(other, ModelChoice(model["id"], efforts[TRADERS.index(other)]), now)
        if _answer(client, "GET", path, caller, other)["choice"] != asdict(own):
            raise IsolationError(f"GET {path} as {caller} did not return the caller's own choice")
    path = "/api/model-choice"
    with _named(f"PUT {path} as {caller}"):
        # One no menu offers, so that any write over it shows
        theirs = ModelChoice(f"isolation-check-{_new_id()}", None)
        store.set_model_choice(other, theirs, now)
        answer = _answer(client, "PUT", path, caller, other, asdict(own))
        if store.model_choice(other) != theirs:
            raise IsolationError(f"PUT {path} as {caller} changed the other trader's choice")
        if answer != asdict(own) or store.model_choice(caller) != own:
            raise IsolationError(f"PUT {path} as {caller} did not save the caller's own choice")


@contextmanager
def _named(step: str) -> Iterator[None]:
    """A request that fails or gets no answer fails the check under the step's name."""
    try:
        yield
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
        raise IsolationError(f"{step}: {type(e).__name__}: {e}") from e


def check_isolation(store: Store, passwords: Scrypt, url: str, origin: str) -> None:
    """Raises `IsolationError` when a route of the service at `url` gives one test trader
    anything of the other's. `origin` is the chat app's."""
    prepared = [_prepare(store, passwords, trader_id) for trader_id in TRADERS]
    for trader_id in TRADERS:
        text = f"isolation check profile of {trader_id}"
        profile = replace(DEFAULT_PROFILE, instructions=text)
        store.set_profile(trader_id, profile, datetime.now(UTC))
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
        for client, caller, other in zip(clients, TRADERS, TRADERS[::-1], strict=True):
            _try_profile(client, store, caller, other)
            _try_model_choice(client, store, (caller, other))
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
            store.end_mark(target.trader_id, target.mark_id, "cancelled", datetime.now(UTC))
