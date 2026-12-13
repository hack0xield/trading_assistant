"""`--set` and the version warnings of `bt rerun` (B1-run-store AC-17, AC-22, AC-25)."""

import json
from pathlib import Path

import pytest

from backtester.domain.runs.origin import missing_origin
from backtester.domain.runs.record import SetError, apply_sets, pins_from_record, version_changes
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.entrypoints.cli import _rerun_base

CONFIG = {"type": "t", "params": {"fast": 2, "mode": "a"}, "costs": {"spread_points": 10}}
RID = "01JABCDEFGHJKMNPQRSTVWXYZ0"


def test_a_value_is_read_as_json() -> None:
    out = apply_sets(CONFIG, ["params.fast=12", "costs.spread_points=null"], RID)
    assert out["params"]["fast"] == 12
    assert out["costs"]["spread_points"] is None
    assert apply_sets(CONFIG, ['params.mode="b"'], RID)["params"]["mode"] == "b"


def test_a_value_that_is_not_json_is_a_string() -> None:
    assert apply_sets(CONFIG, ["params.mode=bar"], RID)["params"]["mode"] == "bar"
    assert apply_sets(CONFIG, ["params.mode=a=b"], RID)["params"]["mode"] == "a=b"


def test_the_config_is_not_changed_and_later_sets_win() -> None:
    out = apply_sets(CONFIG, ["params.fast=3", "params.fast=4"], RID)
    assert out["params"]["fast"] == 4
    assert CONFIG["params"]["fast"] == 2


@pytest.mark.parametrize("item", ["params.fast", "=1", "Params.fast=1", "params..fast=1", "a b=1"])
def test_a_malformed_set(item: str) -> None:
    with pytest.raises(SetError, match="^--set must be <field>=<value>$"):
        apply_sets(CONFIG, [item], RID)


@pytest.mark.parametrize("path", ["params.slow", "nope", "params.fast.deeper", "type.x"])
def test_a_field_the_config_lacks(path: str) -> None:
    with pytest.raises(SetError) as e:
        apply_sets(CONFIG, [f"{path}=1"], RID)
    assert str(e.value) == f"--set {path}: no such field in the config of {RID}"


STORED = {
    "engine_version": "3",
    "strategy": {"version": 1},
    "fill_model": {"version": 1},
    "app_version": "abc",
}
NOW = {
    "engine_version": "4",
    "strategy_version": 1,
    "fill_model_version": 1,
    "app_version": "abc",
}


def test_no_change_no_warning() -> None:
    assert version_changes(STORED | {"engine_version": "4"}, NOW) == []


def test_one_line_per_changed_version() -> None:
    now = NOW | {"strategy_version": 2, "fill_model_version": 2, "app_version": "dev"}
    assert version_changes(STORED, now) == [
        "warning: engine version 3, now 4",
        "warning: strategy type version 1, now 2",
        "warning: fill model version 1, now 2",
        "warning: app_version abc, now dev",
    ]


def test_a_version_the_record_lacks_is_none() -> None:
    assert version_changes({}, NOW) == [
        "warning: engine version none, now 4",
        "warning: strategy type version none, now 1",
        "warning: fill model version none, now 1",
        "warning: app_version none, now abc",
    ]


def test_a_malformed_pin_entry_is_skipped_so_the_run_reads_as_bt_run_does() -> None:
    good_month = {"month": "2025-01", "version": 1, "sha256": "aa", "stored": True}
    good_set = {"name": "calendar", "profile": "p", "version": 2, "rows_sha256": "bb"}
    record = {
        "data_snapshot": {
            "months": [
                good_month,
                {"month": "2025-02", "version": 1, "stored": True},  # no sha256
                {"version": 1, "sha256": "x", "stored": True},  # no month
                "junk",
            ]
        },
        "datasets": [good_set, {"name": "x", "profile": "p"}, 7],
    }
    pins = pins_from_record(record)
    assert dict(pins.months) == {"2025-01": (1, "aa")}
    assert dict(pins.datasets) == {"calendar": ("p", 2, "bb")}


def test_a_pin_entry_of_the_wrong_type_is_skipped() -> None:
    """Spec 6.11, 9.2: a hand-edited record never gives a traceback."""
    month = {"month": "2025-01", "version": 1, "sha256": "aa", "stored": True}
    dataset = {"name": "calendar", "profile": "p", "version": 2, "rows_sha256": "bb"}
    record = {
        "data_snapshot": {
            "months": [
                month,
                month | {"month": "2025-02", "version": "2"},
                month | {"month": "2025-03", "version": True},
                month | {"month": "2025-04", "version": 0},
                month | {"month": ["2025-05"]},
                month | {"month": "2025-06", "sha256": 5},
            ]
        },
        "datasets": [
            dataset,
            dataset | {"name": "a", "version": "2"},
            dataset | {"name": ["b"]},
            dataset | {"name": "c", "profile": 1},
            dataset | {"name": "d", "rows_sha256": None},
        ],
    }
    pins = pins_from_record(record)
    assert dict(pins.months) == {"2025-01": (1, "aa")}
    assert dict(pins.datasets) == {"calendar": ("p", 2, "bb")}


@pytest.mark.parametrize(
    "record",
    [
        {"data_snapshot": [1]},
        {"data_snapshot": {"months": "x"}},
        {"datasets": {"a": 1}},
        {"broker_profile": "x", "instrument": ["EURUSD"]},
        {"broker_profile": {"id": 5}, "instrument": {"symbol": None}},
    ],
)
def test_a_container_of_the_wrong_type_gives_no_pins(record: dict) -> None:
    pins = pins_from_record(record)
    assert (dict(pins.months), dict(pins.datasets)) == ({}, {})
    assert isinstance(pins.profile_id, str) and isinstance(pins.symbol, str)


# run-origin-2026-12-13 AC-2, AC-3: the origin `bt rerun` records

STRATEGIES = Path(__file__).resolve().parents[1] / "strategies"


@pytest.fixture
def saved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "saved"
    monkeypatch.setenv("BT_SAVED_STRATEGIES_DIR", str(folder))
    monkeypatch.chdir(Path(__file__).resolve().parents[1])
    return folder


def parent(name: str, origin: dict | None = None) -> dict:
    record: dict = {"strategy": {"type": "margin_zone_e50", "name": name}}
    if origin is not None:
        record["origin"] = origin
    return record


def test_a_rerun_of_a_named_run_records_that_config_as_read_now(saved: Path) -> None:
    origin = _rerun_base(parent("eurusd_a"), STRATEGY_TYPES)
    assert origin is not None
    assert (origin["kind"], origin["name"], origin["found"]) == ("config", "eurusd_a", True)
    assert "params.early_exit" in origin["set"]


def test_a_rerun_reads_a_saved_config(saved: Path) -> None:
    data = json.loads((STRATEGIES / "margin_zone_e50" / "eurusd_a.json").read_text())
    data["costs"]["min_spread_points"] = 9
    (saved / "margin_zone_e50").mkdir(parents=True)
    (saved / "margin_zone_e50" / "test1.json").write_text(json.dumps(data))
    origin = _rerun_base(parent("test1"), STRATEGY_TYPES)
    assert origin is not None and origin["found"] is True
    assert origin["config"]["costs"]["min_spread_points"] == 9


def test_a_rerun_of_a_run_with_an_empty_name_records_the_types_defaults(saved: Path) -> None:
    origin = _rerun_base(parent(""), STRATEGY_TYPES)
    assert origin is not None
    assert origin["kind"] == "defaults"
    assert origin["config"]["costs"]["min_spread_points"] == 0


def test_a_rerun_of_a_run_whose_config_is_gone_keeps_the_parents_base_or_says_not_found(
    saved: Path,
) -> None:
    kept = {"kind": "config", "name": "gone", "found": True, "config": {"x": 1}, "set": []}
    assert _rerun_base(parent("gone", kept), STRATEGY_TYPES) == kept
    assert _rerun_base(parent("gone"), STRATEGY_TYPES) == missing_origin("gone")


def test_a_name_that_is_not_a_config_name_is_not_found(saved: Path) -> None:
    assert _rerun_base(parent("../x"), STRATEGY_TYPES) == missing_origin("../x")
