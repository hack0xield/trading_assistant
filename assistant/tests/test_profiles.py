"""The trader profile: its values, defaults and writes (A1-settings AC-1, AC-2, AC-9)."""

import logging
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from assistant.adapters.store import Store
from assistant.app.profiles import ProfileError, read_profile, save_profile, update_profile
from assistant.domain.traders import Profile

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)
SAVED = Profile("ru", "strict", "detailed", "Europe/Kyiv", "Report the drawdown first.")


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store.open(tmp_path / "assistant.sqlite3")


def test_st_ac2_a_trader_who_never_saved_reads_the_default(store: Store) -> None:
    assert read_profile(store, "ann") == Profile("en", "soft", "short", "UTC", None)
    assert store.profile("ann") is None


def test_st_ac1_a_saved_profile_reads_back(store: Store) -> None:
    longest = replace(SAVED, instructions="я" * 1500)

    assert save_profile(store, "ann", longest, NOW) == longest
    assert read_profile(store, "ann") == longest


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("language", "de"),
        ("tone", "harsh"),
        ("detail", "long"),
        ("time_zone", "Europe/Atlantis"),
        ("time_zone", "localtime"),
    ],
)
def test_st_ac1_a_value_outside_the_allowed_ones_stores_nothing(
    store: Store, field: str, value: str
) -> None:
    with pytest.raises(ProfileError) as refused:
        save_profile(store, "ann", replace(SAVED, **{field: value}), NOW)

    assert (refused.value.code, refused.value.field) == ("invalid", field)
    assert store.profile("ann") is None


def test_st_ac7_instructions_over_the_limit_store_nothing(store: Store) -> None:
    with pytest.raises(ProfileError) as refused:
        save_profile(store, "ann", replace(SAVED, instructions="x" * 1501), NOW)

    assert (refused.value.code, refused.value.field) == ("too_long", "instructions")
    assert store.profile("ann") is None


@pytest.mark.parametrize("instructions", ["", " \n\t "])
def test_st_ac9_blank_instructions_are_stored_as_none(store: Store, instructions: str) -> None:
    save_profile(store, "ann", SAVED, NOW)

    saved = save_profile(store, "ann", replace(SAVED, instructions=instructions), NOW)

    assert saved.instructions is None
    assert store.profile("ann") == saved


def test_st_ac18_an_update_changes_only_the_named_fields(store: Store) -> None:
    save_profile(store, "ann", SAVED, NOW)

    updated = update_profile(store, "ann", {"detail": "short", "language": "en"}, NOW)

    assert updated == replace(SAVED, detail="short", language="en")
    assert store.profile("ann") == updated


@pytest.mark.parametrize("value", ["harsh", ["soft"]])
def test_st_ac18_an_update_with_one_bad_value_stores_nothing(store: Store, value: object) -> None:
    with pytest.raises(ProfileError) as refused:
        update_profile(store, "ann", {"language": "ru", "tone": value}, NOW)

    assert (refused.value.code, refused.value.field) == ("invalid", "tone")
    assert store.profile("ann") is None


def test_st_ac19_an_update_never_takes_the_instructions(store: Store) -> None:
    save_profile(store, "ann", SAVED, NOW)

    with pytest.raises(ProfileError) as refused:
        update_profile(store, "ann", {"tone": "soft", "instructions": "Guess."}, NOW)

    assert refused.value.field == "instructions"
    assert store.profile("ann") == SAVED


def test_a_write_logs_the_trader_and_the_changed_fields_never_the_instructions(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="assistant.profiles")

    save_profile(store, "ann", SAVED, NOW)
    update_profile(store, "ann", {"tone": "soft", "language": "ru"}, NOW)

    assert [record.getMessage() for record in caplog.records] == [
        "profile saved trader=ann changed=language,tone,detail,time_zone,instructions",
        "profile updated trader=ann changed=tone",
    ]
