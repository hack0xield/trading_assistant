"""The record hash and the pins read from a record (B1-run-store AC-13, 6.16)."""

from backtester.domain.runs.record import (
    HASH_EXCLUDED,
    Pins,
    candidate_sha256s,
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
        "origin": {"kind": "defaults"},
        "record_sha256": "zzz",
    }
    assert record_sha256(other) == base
    assert set(HASH_EXCLUDED) == {
        "run_id",
        "created_utc",
        "requester",
        "app_version",
        "rerun_of",
        "origin",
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


# B4-jobs AC-29, D-4


def with_flags(*flags: bool) -> dict:
    return RECORD | {
        "datasets": [
            {"name": n, "version": 1, "earliest_used": f}
            for n, f in zip("abc", flags, strict=False)
        ]
    }


def test_no_varying_entry_gives_the_one_hash() -> None:
    record = with_flags(True, False)
    assert candidate_sha256s(record, []) == [record_sha256(record)]
    assert candidate_sha256s(record, ["zzz"]) == [record_sha256(record)]


def test_one_varying_entry_gives_both_flags() -> None:
    record = with_flags(False, True)
    got = candidate_sha256s(record, ["a"])
    assert sorted(got) == sorted(record_sha256(with_flags(a, True)) for a in (False, True))
    assert len(set(got)) == 2


def test_two_varying_entries_give_four_hashes_and_others_keep_their_flag() -> None:
    record = with_flags(False, False, True)
    got = candidate_sha256s(record, ["a", "b"])
    assert sorted(got) == sorted(
        record_sha256(with_flags(a, b, True)) for a in (False, True) for b in (False, True)
    )
    assert len(set(got)) == 4
    assert record_sha256(with_flags(False, False, False)) not in got  # "c" stays true
    assert record == with_flags(False, False, True)  # the argument is not changed
