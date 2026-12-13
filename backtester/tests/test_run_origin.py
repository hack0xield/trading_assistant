"""The run origin and the rename (run-origin-2026-12-13 AC-1–AC-4, AC-14, D-3)."""

import json
from pathlib import Path

import pytest

from backtester.domain.runs.origin import (
    config_origin,
    defaults_origin,
    leaf_paths,
    missing_origin,
    renamed_record,
    rerun_origin,
    type_defaults,
)
from backtester.domain.runs.record import record_sha256
from backtester.domain.strategy.config import ConfigError, UnknownType
from backtester.domain.strategy.registry import STRATEGY_TYPES

STRATEGIES = Path(__file__).resolve().parents[1] / "strategies"
MZ = STRATEGY_TYPES["margin_zone_e50"]


def eurusd_a() -> dict:
    return json.loads((STRATEGIES / "margin_zone_e50" / "eurusd_a.json").read_text())


def test_leaf_paths_take_lists_and_empty_objects_as_one_leaf() -> None:
    data = {"a": {"b": 1, "c": {"d": [1, 2]}}, "e": {}, "f": "x"}
    assert leaf_paths(data) == ["a.b", "a.c.d", "e", "f"]


def test_config_origin_of_a_file() -> None:
    origin = config_origin("eurusd_a", eurusd_a(), STRATEGY_TYPES)
    assert origin["kind"] == "config"
    assert origin["name"] == "eurusd_a"
    assert origin["found"] is True
    assert origin["period"] == {"from": "2020-10-01", "to": "2026-09-30"}
    assert "params.early_exit" in origin["set"]
    assert "params.take_profit" in origin["set"]
    assert "params.zigzag_depth" not in origin["set"]  # a default the file leaves out
    assert [p for p in origin["set"] if p.startswith("params.")] == [
        "params.early_exit",
        "params.take_profit",
    ]
    assert origin["config"]["params"]["early_exit"] is False
    assert origin["config"]["costs"]["min_spread_points"] == 4
    assert origin["set"] == sorted(origin["set"])


def test_config_origin_without_period_has_none() -> None:
    data = eurusd_a()
    del data["period"]
    assert config_origin("x", data, STRATEGY_TYPES)["period"] is None


def test_config_origin_refuses_what_parse_config_refuses() -> None:
    with pytest.raises(UnknownType):
        config_origin("x", {"type": "nope"}, STRATEGY_TYPES)
    with pytest.raises(ConfigError):
        config_origin("x", eurusd_a() | {"nope": 1}, STRATEGY_TYPES)


def test_type_defaults_leave_out_what_the_type_gives_no_default_for() -> None:
    defaults = type_defaults(MZ)
    assert defaults["type"] == "margin_zone_e50"
    assert "instruments" not in defaults
    assert "spread_points" not in defaults["costs"]
    assert defaults["costs"]["min_spread_points"] == 0
    assert defaults["risk"] == {"mode": "fixed", "volume": 1.0}
    assert defaults["account"] == {"balance": 100_000.0, "leverage": 100}
    assert "period" not in defaults
    assert defaults["datasets"] == list(MZ.default_datasets)
    assert defaults["params"]["early_exit"] is True


def test_defaults_origin_shape() -> None:
    origin = defaults_origin(MZ)
    assert origin == {
        "kind": "defaults",
        "name": "margin_zone_e50",
        "found": True,
        "config": type_defaults(MZ),
        "set": [],
        "period": None,
    }


def test_missing_origin_shape() -> None:
    assert missing_origin("gone") == {
        "kind": "config",
        "name": "gone",
        "found": False,
        "config": None,
        "set": [],
        "period": None,
    }


def parent(name: str, origin: dict | None = None) -> dict:
    record: dict = {"strategy": {"type": "margin_zone_e50", "name": name}}
    if origin is not None:
        record["origin"] = origin
    return record


def test_rerun_reads_the_named_config_as_it_is_now() -> None:
    old = config_origin("eurusd_a", eurusd_a(), STRATEGY_TYPES)
    now = eurusd_a()
    now["costs"]["min_spread_points"] = 6
    origin = rerun_origin(parent("eurusd_a", old), lambda _: now, STRATEGY_TYPES)
    assert origin["config"]["costs"]["min_spread_points"] == 6


def test_rerun_of_an_empty_name_is_the_types_defaults() -> None:
    assert rerun_origin(parent(""), lambda _: None, STRATEGY_TYPES) == defaults_origin(MZ)


def test_rerun_of_a_gone_config_keeps_the_parents_found_base() -> None:
    old = config_origin("eurusd_a", eurusd_a(), STRATEGY_TYPES)
    assert rerun_origin(parent("eurusd_a", old), lambda _: None, STRATEGY_TYPES) == old


def test_rerun_of_an_invalid_config_counts_as_gone() -> None:
    old = config_origin("eurusd_a", eurusd_a(), STRATEGY_TYPES)
    bad = {"type": "margin_zone_e50"}
    assert rerun_origin(parent("eurusd_a", old), lambda _: bad, STRATEGY_TYPES) == old
    assert rerun_origin(parent("eurusd_a"), lambda _: bad, STRATEGY_TYPES) == missing_origin(
        "eurusd_a"
    )


@pytest.mark.parametrize(
    "before",
    [
        None,
        {"kind": "defaults", "name": "margin_zone_e50", "found": True},
        {"kind": "config", "name": "other", "found": True},
        {"kind": "config", "name": "eurusd_a", "found": False},
    ],
)
def test_rerun_of_a_gone_config_without_a_matching_base_is_missing(before: dict | None) -> None:
    out = rerun_origin(parent("eurusd_a", before), lambda _: None, STRATEGY_TYPES)
    assert out == missing_origin("eurusd_a")


RECORD = {
    "run_id": "R",
    "strategy": {"type": "t", "version": 1, "name": "eurusd_a"},
    "period": {"from": "2021-01-01", "to": "2021-02-01", "start_utc": "s", "end_utc": "e"},
    "config": {"type": "t", "period": {"from": "2020-01-01", "to": "2026-01-01"}, "x": 1},
    "config_sha256": "old",
    "seed": 1,
    "record_sha256": "old",
}


def test_the_origin_stays_out_of_the_hash() -> None:
    origin = config_origin("eurusd_a", eurusd_a(), STRATEGY_TYPES)
    assert record_sha256(RECORD | {"origin": origin}) == record_sha256(RECORD)


def test_renamed_record_changes_only_four_fields() -> None:
    out = renamed_record(RECORD, "test1")
    assert out["strategy"] == {"type": "t", "version": 1, "name": "test1"}
    assert out["config"]["period"] == {"from": "2021-01-01", "to": "2021-02-01"}
    assert out["config_sha256"] != "old"
    assert out["record_sha256"] == record_sha256(out) != "old"
    for key in out:
        if key not in ("strategy", "config", "config_sha256", "record_sha256"):
            assert out[key] == RECORD[key]
    assert out["config"]["x"] == 1
    assert RECORD["strategy"]["name"] == "eurusd_a"  # the input is not changed
