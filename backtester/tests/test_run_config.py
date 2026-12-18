"""The `bt run` config and the `sample_ma_cross` parameters (B1-strategy-sdk AC-1–AC-4, AC-45,
spec 6.9, 6.14; B1-walking-skeleton AC-29; B1-reference-data AC-21, AC-50)."""

import json

import pytest

from backtester.domain.execution.costs import AccountSettings, CostSettings
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import (
    ConfigError,
    UnknownType,
    config_dict,
    config_file_problem,
    dataset_ref,
    merge_overrides,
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


DEFAULT_PARAMS = {
    "fast": 10,
    "slow": 30,
    "stop_points": 0,
    "target_points": 0,
    "session": "all",
    "atr_bars": 14,
    "min_atr_points": 0,
    "max_atr_points": 0,
    "trail_points": 0,
    "trail_start_points": 0,
    "breakeven_at_points": 0,
    "breakeven_offset_points": 0,
    "partial_at_points": 0,
    "partial_percent": 50,
    "max_bars": 0,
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
        "risk": {"mode": "fixed", "volume": 1.0},
        "costs": {
            "spread_points": 10,
            "min_spread_points": 0,
            "commission_per_lot": 0.0,
            "slippage_points": 0,
        },
        "account": {"balance": 100_000.0, "leverage": 100},
        "params": DEFAULT_PARAMS,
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


# B1-mz-e50-core D-10: required timeframes, the type's own config check

NEEDS = VALID | {
    "type": "needs_frames",
    "timeframes": ["M1", "H4"],
    "datasets": ["trading_calendar@2"],
    "params": {},
}


@pytest.mark.parametrize("timeframes", [["M1", "H4"], ["H4", "M1"]])
def test_required_timeframes_in_any_order(timeframes: list[str]) -> None:
    config = parse(NEEDS | {"timeframes": timeframes}).config
    assert set(config.timeframes) == {Timeframe.M1, Timeframe.H4}


@pytest.mark.parametrize(
    "timeframes",
    [
        ["M1"],
        ["H4"],
        ["M1", "H1"],
        ["M1", "H4", "D1"],
        ["M1", "M1"],
        ["H4", "H4"],
        ["M1", "H4", "H4"],
        [],
    ],
)
def test_other_timeframes_give_the_needs_message(timeframes: list[str]) -> None:
    assert field_of(NEEDS | {"timeframes": timeframes}) == (
        "timeframes",
        "needs_frames needs timeframes M1 and H4",
    )


def test_required_timeframes_in_the_schema() -> None:
    from backtester.domain.strategy.config import config_schema

    prop = config_schema(TYPES["needs_frames"])["properties"]["timeframes"]
    assert prop["items"]["enum"] == ["M1", "H4"]
    assert prop["minItems"] == prop["maxItems"] == 2


def test_config_schema_hands_each_caller_its_own_copy() -> None:
    from backtester.domain.strategy.config import config_schema

    first = config_schema(TYPES["needs_frames"])
    first["properties"]["timeframes"]["items"]["enum"].append("D1")
    first["$schema"] = "changed"
    second = config_schema(TYPES["needs_frames"])
    assert second["properties"]["timeframes"]["items"]["enum"] == ["M1", "H4"]
    assert second["$schema"] != "changed"


def test_config_problem_runs_after_the_generic_checks() -> None:
    assert parse(NEEDS).strategy.type_id == "needs_frames"
    assert field_of(NEEDS | {"instruments": ["GBPUSD"]}) == (
        "instruments",
        "needs_frames supports EURUSD",
    )
    assert field_of(NEEDS | {"datasets": []}) == (
        "datasets",
        "needs_frames needs dataset trading_calendar",
    )
    # A generic error comes first.
    assert field_of(NEEDS | {"instruments": ["GBPUSD", "EURUSD"]})[0] == "instruments"


def test_a_type_without_rules_has_no_problem() -> None:
    assert parse(VALID).config.instruments == ["EURUSD"]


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


# B1-costs-margin AC-1–AC-3

COSTS = {
    "spread_points": 3,
    "commission_per_lot": 3.5,
    "slippage_points": 2,
}


def test_the_cost_and_account_fields_are_read() -> None:
    config = parse(VALID | {"costs": COSTS, "account": {"balance": 5000.5, "leverage": 30}}).config
    assert config.cost_settings() == CostSettings(3, 0, 3.5, 2)
    assert config.account_settings() == AccountSettings(5000.5, 30)


def test_bar_spread_with_a_floor() -> None:
    config = parse(VALID | {"costs": {"spread_points": "bar", "min_spread_points": 4}}).config
    assert config.cost_settings() == CostSettings(None, 4, 0.0, 0)


def test_the_defaults_of_the_costs_and_the_account() -> None:
    config = parse(VALID).config
    assert config.cost_settings() == CostSettings(10, 0, 0.0, 0)
    assert config.account_settings() == AccountSettings(100_000.0, 100)


@pytest.mark.parametrize(
    ("costs", "field"),
    [
        ({"spread_points": "wide"}, "costs.spread_points"),
        ({"spread_points": 1, "min_spread_points": -1}, "costs.min_spread_points"),
        ({"spread_points": 1, "min_spread_points": 1.5}, "costs.min_spread_points"),
        ({"spread_points": 1, "commission_per_lot": -0.1}, "costs.commission_per_lot"),
        ({"spread_points": 1, "commission_per_lot": float("inf")}, "costs.commission_per_lot"),
        ({"spread_points": 1, "commission_per_lot": float("nan")}, "costs.commission_per_lot"),
        ({"spread_points": 1, "slippage_points": -1}, "costs.slippage_points"),
        ({"spread_points": 1, "slippage_points": 0.5}, "costs.slippage_points"),
    ],
)
def test_bad_cost_fields(costs: dict, field: str) -> None:
    assert field_of(VALID | {"costs": costs})[0] == field


@pytest.mark.parametrize(
    ("account", "field"),
    [
        ({"balance": 0}, "account.balance"),
        ({"balance": -5}, "account.balance"),
        ({"balance": float("inf")}, "account.balance"),
        ({"balance": float("nan")}, "account.balance"),
        ({"leverage": 0}, "account.leverage"),
        ({"leverage": 1001}, "account.leverage"),
        ({"leverage": 10.5}, "account.leverage"),
        ({"x": 1}, "account.x"),
    ],
)
def test_bad_account_fields(account: dict, field: str) -> None:
    assert field_of(VALID | {"account": account})[0] == field


def test_the_account_limits_are_accepted() -> None:
    config = parse(VALID | {"account": {"balance": 0.01, "leverage": 1000}}).config
    assert config.account_settings() == AccountSettings(0.01, 1000)
    assert parse(VALID | {"account": {"leverage": 1}}).config.account.leverage == 1


@pytest.mark.parametrize("floor", [5])
def test_a_floor_with_a_fixed_spread_is_refused(floor: int) -> None:
    data = VALID | {"costs": {"spread_points": 10, "min_spread_points": floor}}
    assert field_of(data) == (
        "costs.min_spread_points",
        'applies only when spread_points is "bar"',
    )


def test_a_floor_of_zero_with_a_fixed_spread_is_the_same_as_none() -> None:  # AC-57
    a = parse(VALID | {"costs": {"spread_points": 10, "min_spread_points": 0}}).config
    b = parse(VALID | {"costs": {"spread_points": 10}}).config
    assert a.cost_settings() == b.cost_settings()


def test_a_floor_of_zero_with_bar_is_accepted() -> None:
    assert parse(VALID | {"costs": {"spread_points": "bar", "min_spread_points": 0}})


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


# fixes-2026-12-13 AC-23, D-7, spec 6.16, 6.17: a type's default datasets

MZ = {
    "type": "margin_zone_e50",
    "instruments": ["EURUSD"],
    "timeframes": ["M1", "H4"],
    "costs": {"spread_points": 10},
    "params": {},
}
MZ_DATASETS = "margin_zone_e50 needs datasets cme_margins and trading_calendar"


def test_ac23_a_mz_config_without_datasets_reads_both() -> None:
    config = parse(MZ).config
    assert config.datasets == ["cme_margins", "trading_calendar"]
    assert config_dict(config)["datasets"] == ["cme_margins", "trading_calendar"]


@pytest.mark.parametrize("datasets", [[], ["cme_margins"], ["trading_calendar"]])
def test_a_listed_mz_datasets_without_both_is_refused(datasets: list[str]) -> None:
    assert field_of(MZ | {"datasets": datasets}) == ("datasets", MZ_DATASETS)


def test_a_pinned_mz_dataset_is_read_as_listed() -> None:
    config = parse(MZ | {"datasets": ["cme_margins@3", "trading_calendar"]}).config
    assert config.datasets == ["cme_margins@3", "trading_calendar"]
    assert config_dict(config)["datasets"] == ["cme_margins@3", "trading_calendar"]


def test_a_type_without_default_datasets_still_gets_none() -> None:
    config = parse(VALID).config
    assert config.datasets == []
    assert config_dict(config)["datasets"] == []


def test_an_unknown_key_with_a_bracket_is_named() -> None:
    assert field_of(VALID | {"costs": {"spread_points": 10, "a[1]": 1}}) == (
        "costs.a[1]",
        "Extra inputs are not permitted",
    )


# B1-shared-parts AC-13, AC-14, AC-18, plan 1.6

SIZER = type("Sizer", (TYPES["multi_frame"],), {"type_id": "sizer", "sizes_by_risk": True})
SIZED = VALID | {"type": "sizer", "params": {}}


def parse_sized(risk: object):
    return parse_config(SIZED | {"risk": risk}, {"sizer": SIZER})


def test_a_config_without_a_mode_keeps_its_meaning() -> None:
    risk = parse(VALID).config.risk
    assert (risk.mode, risk.volume, risk.percent, risk.money) == ("fixed", 0.5, None, None)
    assert parse(VALID | {"risk": {"mode": "fixed"}}).config.risk.volume == 1.0


@pytest.mark.parametrize(
    ("risk", "stored"),
    [
        ({"mode": "fixed", "volume": 0.2}, {"mode": "fixed", "volume": 0.2}),
        ({"mode": "percent", "percent": 1.5}, {"mode": "percent", "percent": 1.5}),
        ({"mode": "percent", "percent": 10}, {"mode": "percent", "percent": 10}),
        ({"mode": "money", "money": 1000}, {"mode": "money", "money": 1000}),
        ({"mode": "money", "money": 1_000_000}, {"mode": "money", "money": 1_000_000}),
    ],
)
def test_each_mode_is_stored_with_its_own_key_only(risk: dict, stored: dict) -> None:
    parsed = parse_sized(risk)
    assert config_dict(parsed.config)["risk"] == stored
    assert parsed.config.sizing().mode == risk["mode"]


def test_sizing_of_each_mode() -> None:
    from backtester.domain.strategy.parts.sizing import Sizing

    assert parse(VALID).config.sizing() == Sizing("fixed", 0.5, None, None)
    assert parse_sized({"mode": "percent", "percent": 2}).config.sizing() == Sizing(
        "percent", None, 2.0, None
    )
    assert parse_sized({"mode": "money", "money": 500}).config.sizing() == Sizing(
        "money", None, None, 500.0
    )


RISK_REFUSED = [
    ({"mode": "percent", "volume": 1}, "volume does not apply to mode percent"),
    ({"mode": "money", "volume": 1}, "volume does not apply to mode money"),
    ({"mode": "fixed", "percent": 1}, "percent does not apply to mode fixed"),
    ({"mode": "fixed", "money": 1}, "money does not apply to mode fixed"),
    ({"percent": 1}, "percent does not apply to mode fixed"),
    ({"mode": "percent", "money": 5, "percent": 1}, "money does not apply to mode percent"),
    ({"mode": "money", "percent": 1, "money": 5}, "percent does not apply to mode money"),
    ({"mode": "percent"}, "mode percent needs percent"),
    ({"mode": "money"}, "mode money needs money"),
    ({"mode": "percent", "money": 5}, "money does not apply to mode percent"),
    ({"mode": "money", "percent": 5}, "percent does not apply to mode money"),
    ({"mode": "percent", "percent": 1, "volume": None}, "volume does not apply to mode percent"),
    ({"mode": "money", "money": 1, "percent": None}, "percent does not apply to mode money"),
    ({"mode": "fixed", "percent": None}, "percent does not apply to mode fixed"),
    ({"mode": "percent", "percent": None}, "mode percent needs percent"),
    ({"mode": "money", "money": None}, "mode money needs money"),
    ({"mode": "fixed", "volume": None}, "mode fixed needs volume"),
]


@pytest.mark.parametrize(("risk", "message"), RISK_REFUSED)
def test_ac14_a_key_the_mode_does_not_take_or_a_missing_amount(risk: dict, message: str) -> None:
    with pytest.raises(ConfigError) as e:
        parse_sized(risk)
    assert (e.value.field, e.value.message) == ("risk", message)


@pytest.mark.parametrize(
    ("risk", "field"),
    [
        ({"mode": "percent", "percent": 0}, "risk.percent"),
        ({"mode": "percent", "percent": 10.5}, "risk.percent"),
        ({"mode": "percent", "percent": "1"}, "risk.percent"),
        ({"mode": "money", "money": 0}, "risk.money"),
        ({"mode": "money", "money": 1_000_001}, "risk.money"),
        ({"mode": "money", "money": float("nan")}, "risk.money"),
        ({"mode": "other", "volume": 1}, "risk.mode"),
        ({"mode": 1}, "risk.mode"),
    ],
)
def test_the_amounts_are_ranged(risk: dict, field: str) -> None:
    with pytest.raises(ConfigError) as e:
        parse_sized(risk)
    assert e.value.field == field


def test_ac18_a_type_that_does_not_size_by_risk_takes_fixed_only() -> None:
    fixed = VALID | {"type": "multi_frame", "params": {}}
    assert parse(fixed | {"risk": {"mode": "fixed", "volume": 2}}).config.risk.volume == 2.0
    for risk in ({"mode": "percent", "percent": 1}, {"mode": "money", "money": 100}):
        assert field_of(fixed | {"risk": risk}) == (
            "risk",
            "multi_frame sizes by fixed volume only",
        )


def test_ac31_sample_ma_cross_sized_by_risk_needs_a_stop() -> None:
    for mode, risk in (("percent", {"percent": 1}), ("money", {"money": 100})):
        data = VALID | {"risk": {"mode": mode, **risk}}
        assert field_of(data) == ("risk", f"{mode} needs stop_points above 0")
        data["params"] = VALID["params"] | {"stop_points": 50}
        assert parse(data).config.risk.mode == mode


def test_config_problem_gets_the_risk_mode_and_the_params() -> None:
    seen: list[tuple[str, object]] = []

    class Spy(SIZER):
        type_id = "spy"

        @classmethod
        def config_problem(cls, instruments, datasets, *, risk_mode, account_mode, params):
            seen.append((risk_mode, params))
            return None

    data = SIZED | {"type": "spy", "risk": {"mode": "money", "money": 5}}
    parsed = parse_config(data, {"spy": Spy})
    assert seen == [("money", parsed.params)]


def test_merge_overrides() -> None:
    base = {"a": 1, "o": {"x": 1, "y": {"p": 1, "q": 2}}, "l": [1, 2], "n": None}
    before = json.dumps(base)
    assert merge_overrides(base, {"o": {"y": {"q": 9}}, "l": [3], "z": 0}) == {
        "a": 1, "o": {"x": 1, "y": {"p": 1, "q": 9}}, "l": [3], "n": None, "z": 0,
    }  # fmt: skip
    assert merge_overrides(base, {"o": 5})["o"] == 5  # a non-object replaces whole
    assert merge_overrides(base, {"a": {"k": 1}})["a"] == {"k": 1}
    assert merge_overrides(base, {"n": {"k": 1}})["n"] == {"k": 1}
    assert merge_overrides(base, {"o": {"y": {"p": 2}}})["o"]["x"] == 1
    assert merge_overrides(base, {}) == base
    # B4-launcher D-6, AC-50: a null deletes the key, at any depth
    assert "a" not in merge_overrides(base, {"a": None})
    assert merge_overrides(base, {"o": {"y": {"p": None}}})["o"] == {"x": 1, "y": {"q": 2}}
    assert merge_overrides(base, {"o": {"x": None, "y": None}})["o"] == {}
    assert merge_overrides(base, {"gone": None}) == base  # a key the base lacks: no change
    # 6.18: a null inside an object for a missing or non-object key is left out (RFC 7386)
    assert merge_overrides(base, {"z": {"k": None, "m": 1}})["z"] == {"m": 1}
    assert merge_overrides(base, {"a": {"k": None}})["a"] == {}
    assert merge_overrides(base, {"l": [None]})["l"] == [None]  # a list replaces whole
    assert json.dumps(base) == before


def test_merged_overrides_are_validated_by_the_schema() -> None:
    merged = merge_overrides(VALID, {"params": {"fast": 3}})
    assert parse(merged).params.fast == 3
    assert (
        field_of(merge_overrides(VALID, {"account": {"leverage": 5000}}))[0] == "account.leverage"
    )


# B3-live-launcher AC-48, AC-49, AC-50 (D-8): live mode neither checks nor stores Costs

LIVE_COSTS = [
    None,
    {},
    {"spread_points": -1},
    {"spread_points": "abc"},
    {"spread_points": 1, "min_spread_points": 5},
    {"spread_points": 1, "unknown": 2},
    "abc",
]


def with_costs(costs: object) -> dict:
    return without("costs") if costs is None else VALID | {"costs": costs}


@pytest.mark.parametrize("costs", LIVE_COSTS)
def test_ac_48_live_mode_leaves_any_costs_unchecked(costs: object) -> None:
    data = with_costs(costs)
    before = json.dumps(data)
    config = parse_config(data, TYPES, live=True).config
    assert config.cost_settings() == CostSettings(0, 0, 0.0, 0)  # neutral, read by no order
    assert json.dumps(data) == before
    assert config_file_problem("strategies/sample_ma_cross/x.json", data, TYPES, live=True) is None


@pytest.mark.parametrize("costs", LIVE_COSTS)
def test_ac_50_outside_live_mode_the_costs_are_checked(costs: object) -> None:
    assert field_of(with_costs(costs))[0].startswith("costs")
    problem = config_file_problem("strategies/sample_ma_cross/x.json", with_costs(costs), TYPES)
    assert problem is not None and ": costs" in problem


def test_ac_48_live_mode_still_checks_every_other_field() -> None:
    data = VALID | {"costs": {"spread_points": -1}, "risk": {"volume": -1}}
    with pytest.raises(ConfigError) as e:
        parse_config(data, TYPES, live=True)
    assert e.value.field == "risk.volume"


def test_ac_49_a_live_config_is_stored_without_costs() -> None:
    config = parse_config(VALID, TYPES, live=True).config
    assert "costs" not in config_dict(config, live=True)
    assert config_dict(config, live=True)["params"]["fast"] == 5
    assert config_dict(parse(VALID).config)["costs"]["spread_points"] == 10


# B1-independent-positions AC-1, AC-3, D-4, D-6, plan 1.3


class Hedger(SampleMaCross):
    """`sample_ma_cross` that declares hedging support."""

    type_id = "hedger"
    supports_hedging = True


def test_ip_ac1_the_account_mode_defaults_to_netting_and_takes_two_values() -> None:
    assert parse(VALID).config.account.mode == "netting"
    assert parse(VALID).config.account_settings().mode == "netting"
    data = VALID | {"type": "hedger", "account": {"mode": "hedging"}}
    parsed = parse_config(data, {"hedger": Hedger})
    assert parsed.config.account_settings() == AccountSettings(100_000.0, 100, "hedging")
    assert field_of(VALID | {"account": {"mode": "net"}})[0] == "account.mode"


def test_ip_ac1_the_schema_describes_the_mode_default_and_values() -> None:
    from backtester.domain.strategy.config import config_schema

    for type_id in ("sample_ma_cross", "needs_frames"):
        schema = config_schema(TYPES[type_id])
        mode = schema["$defs"]["Account"]["properties"]["mode"]
        assert mode["default"] == "netting"
        assert mode["enum"] == ["netting", "hedging"]
        assert "hedging" in mode["description"] and "netting" in mode["description"]


class Netter(SampleMaCross):
    """`sample_ma_cross` that keeps the default: no hedging support."""

    type_id = "netter"
    supports_hedging = False


def test_ip_ac3_hedging_for_a_type_that_does_not_declare_it_is_refused() -> None:
    with pytest.raises(ConfigError) as e:
        parse_config(VALID | {"type": "netter", "account": {"mode": "hedging"}}, {"netter": Netter})
    assert (e.value.field, e.value.message) == ("account.mode", "netter does not support hedging")
    assert Strategy.supports_hedging is False  # the default a type keeps unless it declares hedging


def test_ip_ac1_the_stored_config_leaves_out_a_netting_mode_only() -> None:
    netting = config_dict(parse(VALID | {"account": {"mode": "netting"}}).config)
    assert netting["account"] == {"balance": 100_000.0, "leverage": 100}
    assert netting == config_dict(parse(VALID).config)
    hedging = parse_config(
        VALID | {"type": "hedger", "account": {"mode": "hedging"}}, {"hedger": Hedger}
    )
    assert config_dict(hedging.config)["account"] == {
        "balance": 100_000.0,
        "leverage": 100,
        "mode": "hedging",
    }
