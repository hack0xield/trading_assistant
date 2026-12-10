"""The record hash and the pins read from a record (B1-run-store AC-13, 6.16)."""

from backtester.domain.runs.record import (
    HASH_EXCLUDED,
    Pins,
    pins_from_record,
    record_sha256,
    sha256_json,
)

RECORD = {
    "run_id": "A",
    "created_utc": "2026-12-10T10:00:00Z",
    "requester": "admin",
    "app_version": "dev",
    "strategy": {"type": "t", "version": 1, "name": "n"},
    "seed": 0,
}


def test_sha256_json_is_canonical() -> None:
    assert sha256_json({"b": 1, "a": [1, 2]}) == sha256_json({"a": [1, 2], "b": 1})
    # sha256 of '{"a":1}'
    assert sha256_json({"a": 1}) == (
        "015abd7f5cc57a2dd94b7590f04ad8084273905ee33ec5cebeae62276a97f862"
    )


def test_excluded_keys_do_not_change_the_hash() -> None:
    base = record_sha256(RECORD)
    other = RECORD | {
        "run_id": "B",
        "created_utc": "x",
        "requester": "ann",
        "app_version": "abc",
        "rerun_of": "A",
        "record_sha256": "zzz",
    }
    assert record_sha256(other) == base
    assert set(HASH_EXCLUDED) == {
        "run_id",
        "created_utc",
        "requester",
        "app_version",
        "rerun_of",
        "record_sha256",
    }


def test_any_other_key_changes_the_hash() -> None:
    assert record_sha256(RECORD | {"seed": 1}) != record_sha256(RECORD)
    assert record_sha256(RECORD | {"strategy": {"type": "t", "version": 1, "name": "m"}}) != (
        record_sha256(RECORD)
    )


def test_pins_from_record() -> None:
    record = {
        "broker_profile": {"id": "p"},
        "instrument": {"symbol": "EURUSD"},
        "data_snapshot": {
            "months": [
                {"month": "2025-01", "version": 2, "sha256": "h1", "stored": True},
                {"month": "2025-02", "version": None, "sha256": "h2", "stored": False},
            ]
        },
        "datasets": [{"name": "d", "profile": "global", "version": 3, "rows_sha256": "r"}],
    }
    assert pins_from_record(record) == Pins(
        "p", "EURUSD", {"2025-01": (2, "h1")}, {"d": ("global", 3, "r")}
    )


def test_an_old_record_gives_empty_pins() -> None:
    pins = pins_from_record({})
    assert pins.months == {} and pins.datasets == {}
