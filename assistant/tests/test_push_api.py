"""The push routes and logout (`A3-push` AC-3, AC-6–AC-10, AC-23), on the real store."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fakes import ScriptedModel
from fastapi.testclient import TestClient

from assistant.adapters.store import Store
from assistant.app.traders import add_trader
from assistant.domain.passwords import Scrypt
from assistant.entrypoints.api import create_app

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)
ORIGIN = "https://chat.example"
PASSWORDS = Scrypt(n=16, p=1)
SALT = b"salt-of-16-bytes"
PASSWORD = "correct-horse-9"
ENDPOINT = "https://fcm.googleapis.com/fcm/send/device-1"
# 65 bytes starting 0x04, and 16 bytes
KEYS = {"p256dh": "BA" + "A" * 85, "auth": "A" * 22}
SUBSCRIPTION = {"endpoint": ENDPOINT, "keys": KEYS}


@pytest.fixture
def store(tmp_path: Path) -> Store:
    store = Store.open(tmp_path / "assistant.sqlite3")
    for trader in ("anna", "boris"):
        add_trader(store, PASSWORDS, trader, PASSWORD, SALT, NOW)
    return store


@pytest.fixture
def browser(store: Store, tmp_path: Path) -> Callable[..., TestClient]:
    """A browser on a freshly started service over the same store, logged in as `trader`."""

    def make(trader: str | None = "anna", web_dist: Path | None = None) -> TestClient:
        app = create_app(
            db_path=store.path,
            web_dist=web_dist or tmp_path / "no-dist",
            chat_base_url=ORIGIN,
            passwords=PASSWORDS,
            now=lambda: NOW,
            model=ScriptedModel(),
        )
        api = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
        if trader:
            login = {"trader_id": trader, "password": PASSWORD}
            assert api.post("/api/login", json=login).status_code == 204
        return api

    return make


def is_on(api: TestClient, endpoint: str = ENDPOINT) -> bool:
    response = api.post("/api/push/subscription/state", json={"endpoint": endpoint})
    assert response.status_code == 200
    return response.json()["on"]


def held(store: Store, trader: str) -> list[str]:
    return [s.endpoint for s in store.push_subscriptions(trader)]


def test_pu_ac3_turning_push_on_stores_the_subscription_for_the_session_trader(
    browser, store: Store
) -> None:
    api = browser()
    assert is_on(api) is False

    # as the browser's `toJSON` gives it
    response = api.put("/api/push/subscription", json={**SUBSCRIPTION, "expirationTime": None})

    assert response.status_code == 204
    [sub] = store.push_subscriptions("anna")
    assert (sub.endpoint, sub.p256dh, sub.auth) == (ENDPOINT, KEYS["p256dh"], KEYS["auth"])
    assert is_on(api) is True


def test_pu_ac6_turning_push_off_deletes_the_session_traders_subscription_only(
    browser, store: Store
) -> None:
    anna, boris = browser(), browser("boris")
    anna.put("/api/push/subscription", json=SUBSCRIPTION)

    boris.request("DELETE", "/api/push/subscription", json={"endpoint": ENDPOINT})
    assert held(store, "anna") == [ENDPOINT]
    response = anna.request("DELETE", "/api/push/subscription", json={"endpoint": ENDPOINT})

    assert response.status_code == 204
    assert held(store, "anna") == []
    assert is_on(anna) is False


def test_pu_ac7_a_subscription_is_on_only_for_the_trader_who_holds_it(browser) -> None:
    anna, boris = browser(), browser("boris")
    anna.put("/api/push/subscription", json=SUBSCRIPTION)

    assert (is_on(anna), is_on(boris)) == (True, False)


def test_pu_ac8_logout_deletes_the_devices_subscription(browser, store: Store) -> None:
    api = browser()
    other = "https://fcm.googleapis.com/fcm/send/device-2"
    for endpoint in (ENDPOINT, other):
        api.put("/api/push/subscription", json={**SUBSCRIPTION, "endpoint": endpoint})

    response = api.post("/api/logout", json={"endpoint": ENDPOINT})

    assert response.status_code == 204
    assert held(store, "anna") == [other]
    assert api.get("/api/me").status_code == 401


def test_pu_ac8_logout_leaves_another_traders_subscription_and_works_with_no_body(
    browser, store: Store
) -> None:
    anna, boris = browser(), browser("boris")
    anna.put("/api/push/subscription", json=SUBSCRIPTION)

    assert boris.post("/api/logout", json={"endpoint": ENDPOINT}).status_code == 204
    assert held(store, "anna") == [ENDPOINT]
    assert anna.post("/api/logout").status_code == 204
    assert anna.get("/api/me").status_code == 401


def test_pu_ac9_turning_push_on_moves_the_subscription_from_another_trader(
    browser, store: Store
) -> None:
    anna, boris = browser(), browser("boris")
    anna.put("/api/push/subscription", json=SUBSCRIPTION)

    assert boris.put("/api/push/subscription", json=SUBSCRIPTION).status_code == 204

    assert (held(store, "anna"), held(store, "boris")) == ([], [ENDPOINT])


def test_pu_ac10_a_restarted_service_keeps_the_same_key_and_never_gives_the_private_one(
    browser, store: Store
) -> None:
    first = browser().get("/api/push/key")
    again = browser().get("/api/push/key")

    keys = store.push_keys()
    assert keys is not None
    assert first.json() == again.json() == {"public_key": keys.public_key}
    assert keys.private_key not in first.text


@pytest.mark.parametrize(
    "sent",
    [
        {"endpoint": "https://push.example/send/1", "keys": KEYS},
        {"endpoint": ENDPOINT, "keys": {**KEYS, "auth": "short"}},
    ],
    ids=["unknown host", "bad key"],
)
def test_pu_ac23_a_subscription_of_no_known_push_service_is_refused(
    browser, store: Store, sent: dict
) -> None:
    api = browser()

    response = api.put("/api/push/subscription", json=sent)

    assert (response.status_code, response.json()) == (422, {"code": "push_unsupported"})
    assert held(store, "anna") == []


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/push/key"),
        ("PUT", "/api/push/subscription"),
        ("POST", "/api/push/subscription/state"),
        ("DELETE", "/api/push/subscription"),
    ],
)
def test_pu_ac3_the_push_routes_need_a_session(
    browser, store: Store, method: str, path: str
) -> None:
    api = browser(None)

    response = api.request(method, path, json=None if method == "GET" else SUBSCRIPTION)

    assert response.status_code == 401
    assert held(store, "anna") == []


def test_pu_ac1_the_manifest_is_served_with_its_type(browser, tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "manifest.webmanifest").write_text("{}")

    response = browser(None, dist).get("/manifest.webmanifest")

    assert response.headers["content-type"].startswith("application/manifest+json")
