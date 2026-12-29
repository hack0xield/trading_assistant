"""The trader profile: its values, defaults and writes (A1-settings AC-1, AC-2, AC-9)."""

import logging
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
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
        ("brief_time", "7:30"),
    ],
)
def test_st_ac1_a_value_outside_the_allowed_ones_stores_nothing(
    store: Store, field: str, value: str
) -> None:
    with pytest.raises(ProfileError) as refused:
        save_profile(store, "ann", replace(SAVED, **{field: value}), NOW)

    assert (refused.value.code, refused.value.field) == ("invalid", field)
    assert store.profile("ann") is None


@pytest.mark.parametrize("brief_time", ["06:45", "off"])
def test_mb_ac1_the_profile_holds_a_brief_time_08_00_until_set(
    store: Store, brief_time: str
) -> None:
    assert read_profile(store, "ann").brief_time == "08:00"  # spec AC-1 default

    save_profile(store, "ann", replace(SAVED, brief_time=brief_time), NOW)

    assert read_profile(store, "ann").brief_time == brief_time
    assert read_profile(store, "bob").brief_time == "08:00"


def test_mb_ac9_the_brief_time_is_marked_set_only_when_it_changes(store: Store) -> None:
    later = NOW + timedelta(hours=1)
    save_profile(store, "ann", SAVED, NOW)  # the default time: nothing was set
    assert store.brief_set_at("ann") is None

    update_profile(store, "ann", {"brief_time": "07:30"}, NOW)
    update_profile(store, "ann", {"tone": "soft"}, later)
    assert store.brief_set_at("ann") == NOW
    assert store.brief_set_at("bob") is None

    update_profile(store, "ann", {"brief_time": "off"}, later)
    assert store.brief_set_at("ann") == later


def test_mb_ac29_the_brief_time_survives_a_reopen_and_an_older_row_reads_the_default(
    store: Store,
) -> None:
    save_profile(store, "ann", replace(SAVED, brief_time="off"), NOW)
    save_profile(store, "bob", SAVED, NOW)
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute("UPDATE profiles SET brief_time = NULL WHERE trader_id = 'bob'")

    reopened = Store.open(store.path)

    assert read_profile(reopened, "ann").brief_time == "off"
    assert read_profile(reopened, "bob").brief_time == "08:00"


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


def test_rm_ac1_a_new_trader_and_an_older_row_read_the_news_defaults(store: Store) -> None:
    save_profile(store, "bob", replace(SAVED, market_dates="off", news_lead="off"), NOW)
    with closing(sqlite3.connect(store.path)) as db, db:  # a row stored before this feature
        db.execute(
            "UPDATE profiles SET market_dates = NULL, news_lead = NULL, news_currencies = NULL"
        )

    for trader in ("ann", "bob"):  # ann never saved
        profile = read_profile(Store.open(store.path), trader)
        assert (profile.market_dates, profile.news_lead, profile.news_currencies) == (
            "on",
            30,
            ("USD", "EUR", "GBP"),
        )


TEN = ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY", "SEK")


@pytest.mark.parametrize(
    ("field", "value"),
    [("news_lead", 5), ("news_lead", 240), ("news_lead", "off"), ("news_currencies", TEN)],
)
def test_rm_ac1_the_allowed_limits_are_stored(store: Store, field: str, value: object) -> None:
    save_profile(store, "ann", replace(SAVED, **{field: value}), NOW)

    assert getattr(read_profile(store, "ann"), field) == value


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("market_dates", "yes"),
        ("news_lead", 4),
        ("news_lead", 241),
        ("news_lead", "30"),
        ("news_lead", True),
        ("news_currencies", ()),
        ("news_currencies", (*TEN, "NOK")),
        ("news_currencies", ("usd",)),
        ("news_currencies", ("USD", "USD")),
        ("news_currencies", ("EURO",)),
        ("news_currencies", "USD"),
    ],
)
def test_rm_ac2_a_bad_news_setting_stores_nothing(store: Store, field: str, value: object) -> None:
    with pytest.raises(ProfileError) as refused:
        update_profile(store, "ann", {"tone": "strict", field: value}, NOW)

    assert (refused.value.code, refused.value.field) == ("invalid", field)
    assert store.profile("ann") is None


def test_rm_ac28_the_news_settings_survive_a_reopen(store: Store) -> None:
    changed = replace(SAVED, market_dates="off", news_lead=45, news_currencies=("JPY",))
    save_profile(store, "ann", changed, NOW)

    assert read_profile(Store.open(store.path), "ann") == changed
