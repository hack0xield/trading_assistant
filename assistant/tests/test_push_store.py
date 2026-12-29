"""The stored push key pair and subscriptions (A3-push AC-9, AC-10)."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from assistant.adapters.store import Store
from assistant.domain.push import PushKeys, PushSubscription

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
PHONE = PushSubscription("https://fcm.googleapis.com/phone", "p1", "a1")
LAPTOP = PushSubscription("https://fcm.googleapis.com/laptop", "p2", "a2")
KEYS = PushKeys("private", "public")


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store.open(tmp_path / "assistant.sqlite3")


def test_a_subscription_is_read_and_deleted_as_its_traders_only(store: Store) -> None:
    store.put_push_subscription("anna", PHONE, NOW)
    store.put_push_subscription("anna", LAPTOP, NOW)

    assert store.push_subscriptions("anna") == [PHONE, LAPTOP]
    assert store.push_subscriptions("boris") == []
    assert store.holds_push_subscription("anna", PHONE.endpoint)
    assert not store.holds_push_subscription("boris", PHONE.endpoint)
    assert not store.delete_push_subscription(PHONE.endpoint, "boris")
    assert store.delete_push_subscription(PHONE.endpoint, "anna")
    assert store.push_subscriptions("anna") == [LAPTOP]


def test_a_subscription_is_deleted_whoever_holds_it(store: Store) -> None:
    store.put_push_subscription("anna", PHONE, NOW)

    assert store.delete_push_subscription(PHONE.endpoint)
    assert not store.delete_push_subscription(PHONE.endpoint)
    assert store.push_subscriptions("anna") == []


def test_pu_ac9_a_subscription_moves_to_the_trader_who_turns_push_on(store: Store) -> None:
    store.put_push_subscription("anna", PHONE, NOW)
    renewed = PushSubscription(PHONE.endpoint, "p3", "a3")

    store.put_push_subscription("boris", renewed, NOW)

    assert store.push_subscriptions("anna") == []
    assert store.push_subscriptions("boris") == [renewed]


def test_pu_ac10_the_first_key_pair_stays(store: Store) -> None:
    assert store.push_keys() is None
    assert store.add_push_keys(KEYS) == KEYS
    assert store.add_push_keys(PushKeys("other", "pair")) == KEYS
    assert store.push_keys() == KEYS


def test_pu_ac10_keys_and_subscriptions_survive_a_restart_and_a_restore(
    store: Store, tmp_path: Path
) -> None:
    store.add_push_keys(KEYS)
    store.put_push_subscription("anna", PHONE, NOW)
    copy = tmp_path / "restored.sqlite3"
    with closing(sqlite3.connect(store.path)) as source, closing(sqlite3.connect(copy)) as dest:
        source.backup(dest)

    for path in (store.path, copy):
        opened = Store.open(path)
        assert opened.push_keys() == KEYS
        assert opened.push_subscriptions("anna") == [PHONE]
