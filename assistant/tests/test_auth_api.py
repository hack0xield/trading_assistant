"""Login, sessions and the origin check (`A0-runtime` AC-3–AC-8, spec 7.1)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

import pytest
from fakes import ScriptedModel
from fastapi import Depends
from fastapi.testclient import TestClient

from assistant.adapters.store import Store
from assistant.app.traders import add_trader, login, set_password
from assistant.domain.passwords import Scrypt
from assistant.entrypoints.api import create_app

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)
ORIGIN = "https://chat.example"
PASSWORDS = Scrypt(n=16, p=1)  # the real hash at a cost a test can pay
SALT = b"salt-of-16-bytes"
PASSWORD = "correct-horse-9"


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    add_trader(store, PASSWORDS, "anna", PASSWORD, SALT, NOW)
    return store


@pytest.fixture
def client(store: Store, clock: Clock, tmp_path: Path) -> Callable[..., TestClient]:
    """A browser on a freshly started service over the same store. It has one probe route behind
    the dependency the chat routes use."""

    def make(base_url: str = ORIGIN, origin: str | None = ORIGIN) -> TestClient:
        app = create_app(
            db_path=store.path,
            web_dist=tmp_path / "no-dist",
            chat_base_url=base_url,
            passwords=PASSWORDS,
            now=clock,
            model=ScriptedModel(),
        )

        @app.get("/api/probe")
        def probe(trader_id: Annotated[str, Depends(app.state.current_trader)]) -> str:
            return trader_id

        headers = {"Origin": origin} if origin else {}
        return TestClient(app, base_url=base_url, headers=headers)

    return make


def log_in(api: TestClient, trader_id: str = "anna", password: str = PASSWORD):
    return api.post("/api/login", json={"trader_id": trader_id, "password": password})


def test_rt_ac5_a_login_opens_a_session_that_lasts_30_days_across_restarts(
    client, clock: Clock
) -> None:
    api = client()

    response = log_in(api)

    assert response.status_code == 204
    cookie = response.headers["set-cookie"].lower()
    assert cookie.startswith("session=")
    for attribute in ["httponly", "samesite=lax", "secure", "max-age=2592000"]:
        assert attribute in cookie
    restarted = client()
    restarted.cookies = api.cookies
    clock.now = NOW + timedelta(days=30, seconds=-1)
    assert restarted.get("/api/me").json() == {"trader_id": "anna"}
    assert restarted.get("/api/probe").json() == "anna"
    clock.now = NOW + timedelta(days=30)
    assert restarted.get("/api/me").status_code == 401


def test_the_cookie_is_not_secure_on_http_and_no_token_is_stored(client, store: Store) -> None:
    api = client("http://localhost:8100", origin="http://localhost:8100")

    response = log_in(api)

    assert response.status_code == 204
    assert "secure" not in response.headers["set-cookie"].lower()
    assert api.cookies["session"].encode() not in store.path.read_bytes() + b"".join(
        p.read_bytes() for p in store.path.parent.glob("*-wal")
    )


@pytest.mark.parametrize("cookie", [None, "forged"])
def test_rt_ac4_without_a_session_there_is_no_trader(client, cookie: str | None) -> None:
    api = client()
    if cookie:
        api.cookies.set("session", cookie)

    for path in ["/api/me", "/api/probe"]:
        response = api.get(path)
        assert response.status_code == 401
        assert response.json() == {"code": "unauthorized"}


@pytest.mark.parametrize(("trader_id", "password"), [("anna", "wrong"), ("boris", PASSWORD)])
def test_rt_ac6_a_wrong_id_and_a_wrong_password_answer_the_same(
    client, trader_id: str, password: str
) -> None:
    response = log_in(client(), trader_id, password)

    assert response.status_code == 401
    assert response.json() == {"code": "bad_login"}
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize("trader_id", ["anna", "nobody"])
def test_rt_ac7_five_failures_lock_the_id_for_15_minutes(
    client, clock: Clock, trader_id: str
) -> None:
    api = client()
    for minute in range(5):
        clock.now = NOW + timedelta(minutes=minute)
        assert log_in(api, trader_id, "wrong").status_code == 401

    restarted = client()
    # The fifth failure was at minute 4; refused attempts do not extend the lock.
    for minute in [5, 18]:
        clock.now = NOW + timedelta(minutes=minute)
        response = log_in(restarted, trader_id)
        assert response.status_code == 429
        assert response.json() == {"code": "locked"}
    clock.now = NOW + timedelta(minutes=19)
    assert log_in(restarted, trader_id).status_code == (204 if trader_id == "anna" else 401)


def test_rt_ac7_five_failures_spread_over_more_than_15_minutes_do_not_lock(
    client, clock: Clock
) -> None:
    api = client()
    for minute in [0, 4, 8, 12, 16]:
        clock.now = NOW + timedelta(minutes=minute)
        log_in(api, password="wrong")

    assert log_in(api).status_code == 204


def test_rt_ac8_logout_ends_that_session_only(client) -> None:
    api, other = client(), client()
    log_in(api)
    log_in(other)
    token = api.cookies["session"]

    assert api.post("/api/logout").status_code == 204

    assert "session" not in api.cookies
    api.cookies.set("session", token)
    assert api.get("/api/probe").status_code == 401
    assert other.get("/api/probe").status_code == 200


def test_rt_ac3_a_new_password_ends_every_session_of_that_trader(client, store: Store) -> None:
    add_trader(store, PASSWORDS, "boris", PASSWORD, SALT, NOW)
    first, second, boris = client(), client(), client()
    log_in(first)
    log_in(second)
    log_in(boris, "boris")

    set_password(store, PASSWORDS, "anna", "another-horse-9", SALT)

    assert first.get("/api/me").status_code == 401
    assert second.get("/api/me").status_code == 401
    assert boris.get("/api/me").status_code == 200
    assert log_in(first).status_code == 401
    assert log_in(first, password="another-horse-9").status_code == 204


@pytest.mark.parametrize(
    "origin", [None, "https://evil.example", "http://chat.example", "https://chat.example:8443"]
)
def test_a_post_from_another_origin_is_refused_and_changes_nothing(
    client, origin: str | None
) -> None:
    api = client()
    log_in(api)
    api.headers.pop("Origin")

    headers = {"Origin": origin} if origin else {}
    response = api.post("/api/logout", headers=headers)

    assert response.status_code == 403
    assert response.json() == {"code": "bad_origin"}
    assert api.get("/api/me").status_code == 200


@pytest.mark.parametrize(
    ("base_url", "origin"),
    [("https://Chat.Example:443/", ORIGIN), ("http://localhost:8100/", "http://localhost:8100")],
)
def test_the_origin_is_compared_as_a_browser_writes_it(client, base_url: str, origin: str) -> None:
    api = client(base_url, origin=origin)

    assert api.post("/api/logout").status_code == 204


class Watched(Store):
    """The real store, noting each login lookup and write."""

    looked_up: list[str]

    def password_hash(self, trader_id: str) -> str | None:
        self.looked_up.append(f"password_hash {trader_id!r}")
        return super().password_hash(trader_id)

    def failed_logins(self, trader_id: str, since: datetime) -> list[datetime]:
        self.looked_up.append(f"failed_logins {trader_id!r}")
        return super().failed_logins(trader_id, since)

    def add_failed_login(self, trader_id: str, now: datetime) -> None:
        self.looked_up.append(f"add_failed_login {trader_id!r}")
        super().add_failed_login(trader_id, now)


BAD_IDS = ["anna\n", "Anna", " anna", "", "a" * 65, "anna;--"]


@pytest.mark.parametrize("trader_id", BAD_IDS)
def test_an_id_that_fails_the_pattern_is_a_bad_login_without_any_lookup(
    tmp_path: Path, trader_id: str
) -> None:
    store = Watched.open(tmp_path / "assistant.sqlite3")
    store.looked_up = []
    add_trader(store, PASSWORDS, "anna", PASSWORD, SALT, NOW)

    result = login(store, PASSWORDS, trader_id, PASSWORD, "token", NOW)

    assert result == "bad_login"
    assert store.looked_up == []


@pytest.mark.parametrize("trader_id", BAD_IDS)
def test_an_id_that_fails_the_pattern_is_never_counted_toward_a_lock(
    client, trader_id: str
) -> None:
    api = client()

    for _ in range(6):
        response = log_in(api, trader_id)
        assert (response.status_code, response.json()) == (401, {"code": "bad_login"})


@pytest.mark.parametrize(
    "body",
    [
        {"password": "secret-pass-123"},
        {"trader_id": ["anna"], "password": "secret-pass-123"},
        {"trader_id": "anna", "password": {"text": "secret-pass-123"}},
    ],
)
def test_a_malformed_login_is_answered_without_echoing_its_input(client, body: dict) -> None:
    response = client().post("/api/login", json=body)

    assert (response.status_code, response.json()) == (422, {"code": "bad_request"})
    assert b"secret-pass-123" not in response.content


def test_a_body_that_is_no_json_is_answered_without_echoing_it(client) -> None:
    response = client().post(
        "/api/login", content=b"secret-pass-123", headers={"content-type": "application/json"}
    )

    assert (response.status_code, response.json()) == (422, {"code": "bad_request"})
