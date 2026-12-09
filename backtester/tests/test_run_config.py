"""The `bt run` config and the `sample_ma_cross` parameters (B1-strategy-sdk AC-1–AC-4, AC-45,
spec 6.9, 6.14; B1-walking-skeleton AC-29; B1-reference-data AC-21, AC-50)."""

import pytest

from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.config import (
    ConfigError,
    UnknownType,
    config_dict,
    dataset_ref,
    parse_config,
)
from backtester.domain.strategy.sample_ma_cross import SampleMaCross, SampleMaCrossParams
from strategies import TYPES

VALID = {
    "type": "sample_ma_cross",
    "instruments": ["EURUSD"],
    "timeframes": ["H1"],
    "risk": {"volume": 0.5},
    "costs": {"spread_points": 10},
    "params": {"fast": 5, "slow": 20},
}


def parse(data: object):
    return parse_config(data, TYPES)


def without(key: str) -> dict:
    return {k: v for k, v in VALID.items() if k != key}


def field_of(data: object) -> tuple[str, str]:
    with pytest.raises(ConfigError) as e:
        parse(data)
    return e.value.field, e.value.message


# AC-1


def test_valid_config() -> None:
    parsed = parse(VALID)
    config = parsed.config
    assert parsed.strategy is SampleMaCross
    assert config.type == "sample_ma_cross"
    assert (config.instruments, config.symbol) == (["EURUSD"], "EURUSD")
    assert config.timeframes == [Timeframe.H1] and config.lowest is Timeframe.H1
    assert config.risk.volume == 0.5
    assert config.costs.spread_points == 10
    assert config.period is None
    assert parsed.params == SampleMaCrossParams(fast=5, slow=20)
    assert config.params is parsed.params


def test_defaults_volume_1_and_type_params() -> None:
    parsed = parse(without("risk") | {"params": {}})
    assert parsed.config.risk.volume == 1.0
    assert (parsed.params.fast, parsed.params.slow) == (10, 30)
    assert parse(VALID | {"risk": {}}).config.risk.volume == 1.0


def test_the_stored_config_has_every_default() -> None:
    assert config_dict(parse(without("risk") | {"params": {}}).config) == {
        "type": "sample_ma_cross",
        "instruments": ["EURUSD"],
        "timeframes": ["H1"],
        "risk": {"volume": 1.0},
        "costs": {"spread_points": 10},
        "params": {"fast": 10, "slow": 30, "stop_points": 0, "target_points": 0},
        "datasets": [],
    }


def test_a_period_is_stored_by_its_json_names() -> None:
    parsed = parse(VALID | {"period": {"from": "2025-01-01", "to": "2025-12-31"}})
    assert config_dict(parsed.config)["period"] == {"from": "2025-01-01", "to": "2025-12-31"}
    period = parsed.config.period
    assert (period.first.isoformat(), period.last.isoformat()) == ("2025-01-01", "2025-12-31")


def test_integer_volume_is_accepted() -> None:
    assert parse(VALID | {"risk": {"volume": 2}}).config.risk.volume == 2.0


@pytest.mark.parametrize("tf", ["M1", "M5", "M15", "M30", "H1", "H4", "D1"])
def test_every_timeframe(tf: str) -> None:
    assert parse(VALID | {"timeframes": [tf]}).config.timeframes == [Timeframe(tf)]


def test_timeframe_bar_lengths() -> None:
    assert [tf.bar.total_seconds() / 60 for tf in Timeframe] == [1, 5, 15, 30, 60, 240, 1440]


# AC-2, spec 6.9


@pytest.mark.parametrize(
    ("data", "field"),
    [
        (VALID | {"extra": 1}, "extra"),
        (VALID | {"symbol": "EURUSD"}, "symbol"),
        (VALID | {"timeframe": "H1"}, "timeframe"),
        (VALID | {"volume": 1.0}, "volume"),
        (VALID | {"spread_points": 10}, "spread_points"),
        (VALID | {"costs": {"spread_points": 1, "commission": 2}}, "costs.commission"),
        (VALID | {"risk": {"lots": 1}}, "risk.lots"),
        (VALID | {"period": {"from": "2025-01-01", "to": "2025-01-02", "x": 1}}, "period.x"),
        (without("type"), "type"),
        (without("instruments"), "instruments"),
        (without("timeframes"), "timeframes"),
        (without("costs"), "costs"),
        (without("params"), "params"),
        (VALID | {"costs": {}}, "costs.spread_points"),
        (VALID | {"timeframes": ["H2"]}, "timeframes.0"),
        (VALID | {"timeframes": "H1"}, "timeframes"),
        (VALID | {"instruments": "EURUSD"}, "instruments"),
        (VALID | {"instruments": [5]}, "instruments.0"),
        (VALID | {"risk": {"volume": 0}}, "risk.volume"),
        (VALID | {"risk": {"volume": -1.0}}, "risk.volume"),
        (VALID | {"risk": {"volume": "1"}}, "risk.volume"),
        (VALID | {"risk": {"volume": float("inf")}}, "risk.volume"),
        (VALID | {"risk": {"volume": float("nan")}}, "risk.volume"),
        (VALID | {"risk": 1}, "risk"),
        (VALID | {"costs": {"spread_points": -1}}, "costs.spread_points"),
        (VALID | {"costs": {"spread_points": 1.5}}, "costs.spread_points"),
        (VALID | {"costs": {"spread_points": True}}, "costs.spread_points"),
        (VALID | {"costs": {"spread_points": "1"}}, "costs.spread_points"),
        (VALID | {"params": []}, "params"),
        (VALID | {"period": {"from": "2025-01-01"}}, "period.to"),
        (VALID | {"period": {"from": "2025-1-1", "to": "2025-01-02"}}, "period.from"),
        (VALID | {"period": {"from": "2025-02-30", "to": "2025-03-02"}}, "period.from"),
        (VALID | {"period": None}, "period"),
        (VALID | {"type": 5}, "type"),
        ([VALID], "(root)"),
    ],
)
def test_schema_errors_name_the_field(data: object, field: str) -> None:
    found, message = field_of(data)
    assert found == field
    assert message


def test_the_old_flat_config_names_its_first_unknown_key() -> None:
    # 6.9
    old = {
        "type": "sample_ma_cross",
        "symbol": "EURUSD",
        "timeframe": "H1",
        "volume": 1.0,
        "spread_points": 10,
        "params": {"fast": 10, "slow": 30},
    }
    assert field_of(old) == ("symbol", "Extra inputs are not permitted")


def test_a_period_whose_from_is_after_its_to() -> None:
    data = VALID | {"period": {"from": "2025-02-01", "to": "2025-01-31"}}
    assert field_of(data) == ("period", "from is after to")


def test_unknown_type() -> None:
    with pytest.raises(UnknownType) as e:
        parse(VALID | {"type": "nope"})
    assert str(e.value) == "unknown strategy type: nope"


# AC-3


@pytest.mark.parametrize("instruments", [[], ["EURUSD", "GBPUSD"]])
def test_one_instrument_per_run(instruments: list[str]) -> None:
    assert field_of(VALID | {"instruments": instruments}) == (
        "instruments",
        "one instrument per run; multi-symbol runs come with B5.8",
    )


# AC-4


@pytest.mark.parametrize(
    ("type_id", "timeframes", "message"),
    [
        ("sample_ma_cross", [], "at least one timeframe is needed"),
        ("sample_ma_cross", ["H1", "H4"], "sample_ma_cross takes exactly 1 timeframe"),
        ("multi_frame", ["H1", "H4", "D1", "M1"], "multi_frame takes 1 to 3 timeframes"),
        ("multi_frame", ["H1", "H4", "H1"], "H1 is listed twice"),
        ("two_frames", ["H1"], "two_frames takes exactly 2 timeframes"),
    ],
)
def test_timeframe_rules(type_id: str, timeframes: list[str], message: str) -> None:
    data = VALID | {"type": type_id, "timeframes": timeframes, "params": {}}
    assert field_of(data) == ("timeframes", message)


def test_timeframes_in_any_order() -> None:
    # 6.2
    data = VALID | {"type": "multi_frame", "timeframes": ["D1", "H4"], "params": {}}
    config = parse(data).config
    assert config.timeframes == [Timeframe.D1, Timeframe.H4]
    assert config.lowest is Timeframe.H4


# AC-45, D-14, spec 6.14


def test_a_zero_fraction_counts_as_an_integer() -> None:
    parsed = parse(VALID | {"costs": {"spread_points": 10.0}, "params": {"fast": 5.0, "slow": 20}})
    assert parsed.config.costs.spread_points == 10
    assert type(parsed.config.costs.spread_points) is int
    assert type(parsed.params.fast) is int
    stored = config_dict(parsed.config)
    assert type(stored["costs"]["spread_points"]) is int
    assert type(stored["params"]["fast"]) is int


@pytest.mark.parametrize(
    ("data", "field"),
    [
        (VALID | {"costs": {"spread_points": 2.5}}, "costs.spread_points"),
        (VALID | {"params": {"fast": 10.5}}, "params.fast"),
        (VALID | {"params": {"fast": True}}, "params.fast"),
        (VALID | {"costs": {"spread_points": float("inf")}}, "costs.spread_points"),
    ],
)
def test_other_fractions_are_still_the_wrong_type(data: dict, field: str) -> None:
    assert field_of(data)[0] == field


# B1-walking-skeleton AC-29


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"fast": 1, "slow": 30}, "params.fast"),
        ({"fast": 201, "slow": 300}, "params.fast"),
        ({"fast": 2, "slow": 501}, "params.slow"),
        ({"fast": 2, "slow": 2}, "params.slow"),
        ({"fast": "5"}, "params.fast"),
        ({"other": 1}, "params.other"),
    ],
)
def test_params_out_of_range(params: dict, field: str) -> None:
    assert field_of(VALID | {"params": params})[0] == field


@pytest.mark.parametrize("params", [{"fast": 30, "slow": 30}, {"fast": 40, "slow": 30}])
def test_fast_must_be_below_slow(params: dict) -> None:
    assert field_of(VALID | {"params": params}) == ("params", "fast must be below slow")


@pytest.mark.parametrize(("fast", "slow"), [(2, 3), (200, 500), (199, 200)])
def test_params_at_the_bounds(fast: int, slow: int) -> None:
    params = parse(VALID | {"params": {"fast": fast, "slow": slow}}).params
    assert (params.fast, params.slow) == (fast, slow)


# B1-reference-data AC-21, AC-50


def test_datasets_default_to_none() -> None:
    assert parse(VALID).config.datasets == []


def test_datasets_by_name_or_pinned() -> None:
    config = parse(VALID | {"datasets": ["cme_margins", "vix@3"]}).config
    assert config.datasets == ["cme_margins", "vix@3"]
    assert dataset_ref("vix@3") == ("vix", 3)
    assert dataset_ref("cme_margins") == ("cme_margins", None)


@pytest.mark.parametrize("ref", ["Vix", "vix@0", "vix@", "vix@x", "a" * 41, "", "vix@01"])
def test_bad_dataset_refs(ref: str) -> None:
    assert field_of(VALID | {"datasets": [ref]})[0] == "datasets.0"


def test_datasets_must_be_a_list() -> None:
    assert field_of(VALID | {"datasets": "vix"})[0] == "datasets"


@pytest.mark.parametrize("refs", [["vix", "vix@2"], ["vix@1", "vix@2"], ["vix", "vix"]])
def test_a_dataset_listed_twice(refs: list[str]) -> None:
    assert field_of(VALID | {"datasets": refs}) == ("datasets", "vix is listed twice")
