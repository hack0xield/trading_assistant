import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from backtester.adapters.mt5.profiles import ProfileError, find_profile, load_profiles
from backtester.domain.market.broker import BrokerProfile, DailyClose, ServerTimeRule

ATHENS = ServerTimeRule(zone="Europe/Athens", shift_hours=0)
NY_PLUS_7 = ServerTimeRule(zone="America/New_York", shift_hours=7)


def profile_dict(**overrides: object) -> dict:
    data = {
        "id": "test-broker",
        "mt5_server": "Test-Server",
        "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
        "symbols": {"EURUSD": "EURUSD.r"},
        "demo_expiry": {"rule": "30 days without login", "source": "support page"},
    }
    data.update(overrides)
    return data


def write(dir_: Path, name: str, data: object) -> Path:
    path = dir_ / name
    path.write_text(json.dumps(data) if not isinstance(data, str) else data)
    return path


@pytest.mark.parametrize(
    ("rule", "server", "utc"),
    [
        (ATHENS, datetime(2026, 7, 1, 12, 0), datetime(2026, 7, 1, 9, 0, tzinfo=UTC)),
        (NY_PLUS_7, datetime(2026, 1, 15, 0, 0), datetime(2026, 1, 14, 22, 0, tzinfo=UTC)),
        (NY_PLUS_7, datetime(2026, 7, 15, 0, 0), datetime(2026, 7, 14, 21, 0, tzinfo=UTC)),
        # Spec 6.3: a skipped local time is shifted forward by the gap...
        (ATHENS, datetime(2026, 3, 29, 3, 30), datetime(2026, 3, 29, 1, 30, tzinfo=UTC)),
        # ...and a repeated one takes its first occurrence.
        (ATHENS, datetime(2026, 10, 25, 3, 30), datetime(2026, 10, 25, 0, 30, tzinfo=UTC)),
    ],
)
def test_server_time_converts_to_utc(rule: ServerTimeRule, server: datetime, utc: datetime) -> None:
    result = rule.to_utc(server)

    assert result == utc
    assert result.utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    ("rule", "utc", "server"),
    [
        (ATHENS, datetime(2026, 7, 1, 9, 0, tzinfo=UTC), datetime(2026, 7, 1, 12, 0)),
        (ATHENS, datetime(2026, 1, 1, 9, 0, tzinfo=UTC), datetime(2026, 1, 1, 11, 0)),
        (NY_PLUS_7, datetime(2026, 1, 14, 22, 0, tzinfo=UTC), datetime(2026, 1, 15, 0, 0)),
        (NY_PLUS_7, datetime(2026, 7, 14, 21, 0, tzinfo=UTC), datetime(2026, 7, 15, 0, 0)),
    ],
)
def test_utc_converts_to_naive_server_time(
    rule: ServerTimeRule, utc: datetime, server: datetime
) -> None:
    assert rule.to_server(utc) == server
    assert rule.to_utc(rule.to_server(utc)) == utc


def test_offset_follows_dst() -> None:
    assert ATHENS.offset(datetime(2026, 7, 1, tzinfo=UTC)) == timedelta(hours=3)
    assert ATHENS.offset(datetime(2026, 1, 1, tzinfo=UTC)) == timedelta(hours=2)
    assert NY_PLUS_7.offset(datetime(2026, 7, 1, tzinfo=UTC)) == timedelta(hours=3)
    assert NY_PLUS_7.offset(datetime(2026, 1, 1, tzinfo=UTC)) == timedelta(hours=2)


def test_fixed_offset_rule() -> None:
    rule = ServerTimeRule(zone="UTC", shift_hours=2)

    assert rule.to_utc(datetime(2026, 7, 1, 12, 0)) == datetime(2026, 7, 1, 10, 0, tzinfo=UTC)


def test_profile_rejects_unknown_zone() -> None:
    with pytest.raises(ValidationError, match="Mars/Olympus"):
        BrokerProfile.model_validate(profile_dict(server_time={"zone": "Mars/Olympus"}))


def test_load_profiles_reads_every_file(tmp_path: Path) -> None:
    write(tmp_path, "a.json", profile_dict(id="a", mt5_server="A-Demo"))
    write(tmp_path, "b.json", profile_dict(id="b", mt5_server="B-Demo"))

    profiles = load_profiles(tmp_path)

    assert sorted(p.id for p in profiles) == ["a", "b"]
    assert profiles[0].server_time == ATHENS
    assert profiles[0].symbols == {"EURUSD": "EURUSD.r"}


def test_load_profiles_names_file_and_field_on_schema_failure(tmp_path: Path) -> None:
    data = profile_dict()
    del data["mt5_server"]
    write(tmp_path, "broken.json", data)

    with pytest.raises(ProfileError, match=r"broken\.json.*mt5_server"):
        load_profiles(tmp_path)


def test_load_profiles_names_file_and_field_on_wrong_type(tmp_path: Path) -> None:
    write(tmp_path, "typed.json", profile_dict(server_time={"zone": "UTC", "shift_hours": "x"}))

    with pytest.raises(ProfileError, match=r"typed\.json.*server_time\.shift_hours"):
        load_profiles(tmp_path)


def test_load_profiles_names_file_and_field_on_unknown_zone(tmp_path: Path) -> None:
    write(tmp_path, "zone.json", profile_dict(server_time={"zone": "Europe/Atlantis"}))

    with pytest.raises(ProfileError, match=r"zone\.json.*server_time\.zone.*Europe/Atlantis"):
        load_profiles(tmp_path)


def test_load_profiles_names_file_on_invalid_json(tmp_path: Path) -> None:
    write(tmp_path, "garbled.json", "{not json")

    with pytest.raises(ProfileError, match=r"garbled\.json"):
        load_profiles(tmp_path)


def test_load_profiles_rejects_duplicate_server(tmp_path: Path) -> None:
    write(tmp_path, "a.json", profile_dict(id="a", mt5_server="Same-Demo"))
    write(tmp_path, "b.json", profile_dict(id="b", mt5_server="Same-Demo"))

    with pytest.raises(ProfileError, match=r"b\.json.*mt5_server.*a\.json"):
        load_profiles(tmp_path)


def test_find_profile_by_server(tmp_path: Path) -> None:
    write(tmp_path, "a.json", profile_dict(id="a", mt5_server="A-Demo"))
    write(tmp_path, "b.json", profile_dict(id="b", mt5_server="B-Demo"))
    profiles = load_profiles(tmp_path)

    assert find_profile(profiles, "B-Demo").id == "b"


def test_find_profile_missing_server(tmp_path: Path) -> None:
    write(tmp_path, "a.json", profile_dict(id="a", mt5_server="A-Demo"))

    with pytest.raises(ProfileError, match="^no broker profile for server Other-Demo$"):
        find_profile(load_profiles(tmp_path), "Other-Demo")


def test_metaquotes_demo_profile_loads() -> None:
    brokers = Path(__file__).resolve().parent.parent / "brokers"

    profile = find_profile(load_profiles(brokers), "MetaQuotes-Demo")

    assert profile.id == "metaquotes-demo"
    assert profile.server_time == ATHENS
    assert profile.daily_close == DailyClose(zone="America/New_York", time="17:00")
    assert profile.symbols == {"EURUSD": "EURUSD", "GBPUSD": "GBPUSD", "XAUUSD": "XAUUSD"}
    assert "provisional" not in profile.demo_expiry.source


def test_profile_without_daily_close_loads(tmp_path: Path) -> None:
    write(tmp_path, "a.json", profile_dict())

    assert load_profiles(tmp_path)[0].daily_close is None


def test_profile_reads_daily_close(tmp_path: Path) -> None:
    write(
        tmp_path, "a.json", profile_dict(daily_close={"zone": "America/New_York", "time": "17:00"})
    )

    assert load_profiles(tmp_path)[0].daily_close == DailyClose(
        zone="America/New_York", time="17:00"
    )


@pytest.mark.parametrize(
    ("daily_close", "field"),
    [
        ({"zone": "Europe/Atlantis", "time": "17:00"}, r"daily_close\.zone.*Europe/Atlantis"),
        ({"zone": "America/New_York", "time": "25:00"}, r"daily_close\.time.*HH:MM"),
        ({"zone": "America/New_York", "time": "5pm"}, r"daily_close\.time"),
        ({"zone": "America/New_York", "time": "17:00", "extra": 1}, r"daily_close\.extra"),
    ],
)
def test_load_profiles_refuses_a_bad_daily_close(
    tmp_path: Path, daily_close: dict, field: str
) -> None:
    write(tmp_path, "bad.json", profile_dict(daily_close=daily_close))

    with pytest.raises(ProfileError, match=rf"bad\.json.*{field}"):
        load_profiles(tmp_path)
