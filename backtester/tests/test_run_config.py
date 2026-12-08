"""The `bt run` config and the `sample_ma_cross` parameters (B1-walking-skeleton AC-2, AC-29)."""

import pytest

from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.config import ConfigError, UnknownType, dataset_ref, parse_config
from backtester.domain.strategy.sample_ma_cross import SampleMaCrossParams

VALID = {
    "type": "sample_ma_cross",
    "symbol": "EURUSD",
    "timeframe": "H1",
    "volume": 0.5,
    "spread_points": 10,
    "params": {"fast": 5, "slow": 20},
}


def without(key: str) -> dict:
    return {k: v for k, v in VALID.items() if k != key}


# AC-2


def test_valid_config() -> None:
    config, params = parse_config(VALID)
    assert config.type == "sample_ma_cross"
    assert config.symbol == "EURUSD"
    assert config.timeframe is Timeframe.H1
    assert config.volume == 0.5
    assert config.spread_points == 10
    assert params == SampleMaCrossParams(fast=5, slow=20)


def test_defaults_volume_1_and_type_params() -> None:
    config, params = parse_config(without("volume") | {"params": {}})
    assert config.volume == 1.0
    assert (params.fast, params.slow) == (10, 30)
    config, params = parse_config(without("params"))
    assert (params.fast, params.slow) == (10, 30)


def test_integer_volume_is_accepted() -> None:
    config, _ = parse_config(VALID | {"volume": 2})
    assert config.volume == 2.0


@pytest.mark.parametrize("tf", ["M1", "M5", "M15", "M30", "H1", "H4", "D1"])
def test_every_timeframe(tf: str) -> None:
    config, _ = parse_config(VALID | {"timeframe": tf})
    assert config.timeframe == tf


def test_timeframe_bar_lengths() -> None:
    assert [tf.bar.total_seconds() / 60 for tf in Timeframe] == [1, 5, 15, 30, 60, 240, 1440]


@pytest.mark.parametrize(
    ("data", "field"),
    [
        (VALID | {"extra": 1}, "extra"),
        (without("type"), "type"),
        (without("symbol"), "symbol"),
        (without("timeframe"), "timeframe"),
        (without("spread_points"), "spread_points"),
        (VALID | {"timeframe": "H2"}, "timeframe"),
        (VALID | {"volume": 0}, "volume"),
        (VALID | {"volume": -1.0}, "volume"),
        (VALID | {"volume": "1"}, "volume"),
        (VALID | {"volume": float("inf")}, "volume"),
        (VALID | {"volume": float("nan")}, "volume"),
        (VALID | {"spread_points": -1}, "spread_points"),
        (VALID | {"spread_points": 1.5}, "spread_points"),
        (VALID | {"spread_points": True}, "spread_points"),
        (VALID | {"symbol": 5}, "symbol"),
        (VALID | {"params": []}, "params"),
        ([VALID], "(root)"),
    ],
)
def test_schema_errors_name_the_field(data: object, field: str) -> None:
    with pytest.raises(ConfigError) as e:
        parse_config(data)
    assert e.value.field == field
    assert e.value.message


def test_unknown_type() -> None:
    with pytest.raises(UnknownType) as e:
        parse_config(VALID | {"type": "nope"})
    assert str(e.value) == "unknown strategy type: nope"


# AC-29


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"fast": 1, "slow": 30}, "params.fast"),
        ({"fast": 201, "slow": 300}, "params.fast"),
        ({"fast": 2, "slow": 501}, "params.slow"),
        ({"fast": 2, "slow": 2}, "params.slow"),
        ({"fast": "5"}, "params.fast"),
        ({"fast": 5.0}, "params.fast"),
        ({"other": 1}, "params.other"),
    ],
)
def test_params_out_of_range(params: dict, field: str) -> None:
    with pytest.raises(ConfigError) as e:
        parse_config(VALID | {"params": params})
    assert e.value.field == field


@pytest.mark.parametrize("params", [{"fast": 30, "slow": 30}, {"fast": 40, "slow": 30}])
def test_fast_must_be_below_slow(params: dict) -> None:
    with pytest.raises(ConfigError) as e:
        parse_config(VALID | {"params": params})
    assert (e.value.field, e.value.message) == ("params", "fast must be below slow")


@pytest.mark.parametrize(("fast", "slow"), [(2, 3), (200, 500), (199, 200)])
def test_params_at_the_bounds(fast: int, slow: int) -> None:
    _, params = parse_config(VALID | {"params": {"fast": fast, "slow": slow}})
    assert (params.fast, params.slow) == (fast, slow)


# B1-reference-data AC-21, AC-50


def test_datasets_default_to_none() -> None:
    config, _ = parse_config(VALID)
    assert config.datasets == []


def test_datasets_by_name_or_pinned() -> None:
    config, _ = parse_config(VALID | {"datasets": ["cme_margins", "vix@3"]})
    assert config.datasets == ["cme_margins", "vix@3"]
    assert dataset_ref("vix@3") == ("vix", 3)
    assert dataset_ref("cme_margins") == ("cme_margins", None)


@pytest.mark.parametrize("ref", ["Vix", "vix@0", "vix@", "vix@x", "a" * 41, "", "vix@01"])
def test_bad_dataset_refs(ref: str) -> None:
    with pytest.raises(ConfigError) as e:
        parse_config(VALID | {"datasets": [ref]})
    assert e.value.field == "datasets.0"


def test_datasets_must_be_a_list() -> None:
    with pytest.raises(ConfigError) as e:
        parse_config(VALID | {"datasets": "vix"})
    assert e.value.field == "datasets"


@pytest.mark.parametrize("refs", [["vix", "vix@2"], ["vix@1", "vix@2"], ["vix", "vix"]])
def test_a_dataset_listed_twice(refs: list[str]) -> None:
    with pytest.raises(ConfigError) as e:
        parse_config(VALID | {"datasets": refs})
    assert (e.value.field, e.value.message) == ("datasets", "vix is listed twice")
