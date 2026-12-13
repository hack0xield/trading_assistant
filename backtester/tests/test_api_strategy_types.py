"""`GET /api/v1/strategy-types` (B1-strategy-sdk AC-29–AC-31, AC-43, D-7)."""

import socket

import jsonschema
import pytest
from api_server import api_client
from conftest import RunningBridge
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backtester.domain.strategy.config import (
    ConfigError,
    UnknownType,
    config_dict,
    config_schema,
    parse_config,
)
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.domain.strategy.sample_ma_cross import SampleMaCross
from backtester.entrypoints.api_types import types_router
from strategies import TYPES, GoodParams, MixedChoices, NoParams, bad_type

PATH = "/api/v1/strategy-types"
GOOD = bad_type("good", GoodParams)
MIXED = bad_type("mixed", MixedChoices)


def client(types: dict) -> TestClient:
    app = FastAPI()
    app.include_router(types_router(types))
    return TestClient(app)


# AC-29


def test_lists_every_type_sorted_by_id() -> None:
    types = dict(reversed(list((TYPES | {"good": GOOD}).items())))
    r = client(types).get(PATH)
    assert r.status_code == 200
    body = r.json()
    assert list(body) == ["types"]
    assert [t["type"] for t in body["types"]] == sorted(types)
    for entry in body["types"]:
        assert set(entry) == {"type", "version", "description", "config_schema"}
        assert entry["config_schema"] == config_schema(types[entry["type"]])


def test_the_sample_type_with_its_version_and_description() -> None:
    types = client(STRATEGY_TYPES).get(PATH).json()["types"]
    entry = next(t for t in types if t["type"] == "sample_ma_cross")
    assert (entry["type"], entry["version"]) == ("sample_ma_cross", 1)
    assert entry["description"] == SampleMaCross.description != ""
    schema = entry["config_schema"]
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    jsonschema.Draft202012Validator.check_schema(schema)
    assert schema["properties"]["type"]["const"] == "sample_ma_cross"
    assert set(schema["required"]) == {"type", "instruments", "timeframes", "costs", "params"}
    optional = set(schema["properties"]) - set(schema["required"])
    assert optional == {"risk", "account", "period", "datasets"}


# AC-30


def params_of(schema: dict) -> dict:
    ref = schema["properties"]["params"]["$ref"].removeprefix("#/$defs/")
    return schema["$defs"][ref]["properties"]


def test_sample_parameters_carry_description_default_category_and_range() -> None:
    params = params_of(config_schema(SampleMaCross))
    assert set(params) == {
        "fast",
        "slow",
        "stop_points",
        "target_points",
        "session",
        "atr_bars",
        "min_atr_points",
        "max_atr_points",
        "trail_points",
        "trail_start_points",
        "breakeven_at_points",
        "breakeven_offset_points",
        "partial_at_points",
        "partial_percent",
        "max_bars",
    }
    # The part parameters: category per AC-7 (ranges and defaults in test_parts_filters)
    categories = {"session": "Filter", "atr_bars": "Filter", "min_atr_points": "Filter"}
    categories |= {n: "Exit" for n in ("trail_points", "breakeven_at_points", "max_bars")}
    categories |= {"partial_at_points": "Exit", "partial_percent": "Exit"}
    for name, category in categories.items():
        assert params[name]["x-category"] == category
        assert params[name]["description"]
    for name, (default, low, high, category) in {
        "fast": (10, 2, 200, "Entry"),
        "slow": (30, 3, 500, "Entry"),
        # B1-execution AC-42
        "stop_points": (0, 0, 100_000, "Exit"),
        "target_points": (0, 0, 100_000, "Exit"),
    }.items():
        p = params[name]
        assert (p["default"], p["minimum"], p["maximum"]) == (default, low, high)
        assert p["x-category"] == category
        assert p["description"]
        assert p["type"] == "integer"


def test_cost_and_account_fields_carry_description_default_and_range() -> None:
    # B1-costs-margin AC-30
    schema = config_schema(SampleMaCross)
    defs = schema["$defs"]
    costs = defs[schema["properties"]["costs"]["$ref"].removeprefix("#/$defs/")]["properties"]
    account = defs[schema["properties"]["account"]["$ref"].removeprefix("#/$defs/")]["properties"]
    assert set(costs) == {
        "spread_points",
        "min_spread_points",
        "commission_per_lot",
        "slippage_points",
    }
    assert "default" not in costs["spread_points"]
    assert {"type": "integer", "minimum": 0} in costs["spread_points"]["anyOf"]
    assert {"type": "string", "const": "bar"} in costs["spread_points"]["anyOf"]
    for name, (default, low) in {
        "min_spread_points": (0, 0),
        "commission_per_lot": (0.0, 0),
        "slippage_points": (0, 0),
    }.items():
        assert (costs[name]["default"], costs[name]["minimum"]) == (default, low)
    assert (account["balance"]["default"], account["balance"]["exclusiveMinimum"]) == (100_000, 0)
    assert (account["leverage"]["default"], account["leverage"]["minimum"]) == (100, 1)
    assert account["leverage"]["maximum"] == 1000
    for field in [*costs.values(), *account.values()]:
        assert field["description"]


def test_every_kind_of_parameter() -> None:
    params = params_of(config_schema(GOOD))
    n = params["n"]
    assert (n["minimum"], n["maximum"], n["default"], n["x-category"]) == (1, 5, 3, "Entry")
    assert params["x"]["exclusiveMinimum"] == 0 and params["x"]["exclusiveMaximum"] == 1
    assert params["on"]["type"] == "boolean" and params["on"]["x-category"] == "Risk"
    assert params["mode"]["enum"] == ["a", "b"] and params["mode"]["default"] == "a"
    assert params["step"]["enum"] == [1, 2, 4]
    for p in params.values():
        assert p["description"] and p["x-category"] and "default" in p


# AC-31: the schema accepts and refuses exactly what `bt run` does


BASE = {
    "type": "sample_ma_cross",
    "instruments": ["EURUSD"],
    "timeframes": ["H1"],
    "costs": {"spread_points": 10},
    "params": {},
}


def without(key: str) -> dict:
    return {k: v for k, v in BASE.items() if k != key}


SAMPLE_CASES = [
    ("minimal", BASE, True),
    ("everything", BASE | {
        "risk": {"volume": 0.5},
        "period": {"from": "2025-01-01", "to": "2025-12-31"},
        "datasets": ["vix", "cme_margins@2"],
        "params": {"fast": 5, "slow": 20},
    }, True),
    ("zero fraction", BASE | {"costs": {"spread_points": 10.0}, "params": {"fast": 5.0}}, True),
    ("empty risk", BASE | {"risk": {}}, True),
    ("integer volume", BASE | {"risk": {"volume": 2}}, True),
    ("at the bounds", BASE | {"params": {"fast": 2, "slow": 500}}, True),
    ("unknown key", BASE | {"x": 1}, False),
    ("old key", BASE | {"symbol": "EURUSD"}, False),
    ("unknown nested key", BASE | {"costs": {"spread_points": 1, "x": 1}}, False),
    ("unknown param", BASE | {"params": {"other": 1}}, False),
    ("unknown period key", BASE | {"period": {"from": "2025-01-01", "to": "2025-01-02", "x": 1}},
     False),
    ("no instruments", without("instruments"), False),
    ("no timeframes", without("timeframes"), False),
    ("no costs", without("costs"), False),
    ("no params", without("params"), False),
    ("no spread", BASE | {"costs": {}}, False),
    ("no period end", BASE | {"period": {"from": "2025-01-01"}}, False),
    ("other type", BASE | {"type": "multi_frame"}, False),
    ("instruments not a list", BASE | {"instruments": "EURUSD"}, False),
    ("two instruments", BASE | {"instruments": ["EURUSD", "GBPUSD"]}, False),
    ("no instrument", BASE | {"instruments": []}, False),
    ("no timeframe", BASE | {"timeframes": []}, False),
    ("two timeframes", BASE | {"timeframes": ["H1", "D1"]}, False),
    ("unknown timeframe", BASE | {"timeframes": ["H2"]}, False),
    ("spread as text", BASE | {"costs": {"spread_points": "10"}}, False),
    ("spread fraction", BASE | {"costs": {"spread_points": 2.5}}, False),
    ("spread bool", BASE | {"costs": {"spread_points": True}}, False),
    ("negative spread", BASE | {"costs": {"spread_points": -1}}, False),
    ("zero volume", BASE | {"risk": {"volume": 0}}, False),
    ("volume as text", BASE | {"risk": {"volume": "1"}}, False),
    ("fast fraction", BASE | {"params": {"fast": 10.5}}, False),
    ("fast below range", BASE | {"params": {"fast": 1}}, False),
    ("slow above range", BASE | {"params": {"fast": 2, "slow": 501}}, False),
    ("fast bool", BASE | {"params": {"fast": True}}, False),
    ("period date format", BASE | {"period": {"from": "2025-1-1", "to": "2025-01-02"}}, False),
    ("period null", BASE | {"period": None}, False),
    ("bad dataset", BASE | {"datasets": ["Vix"]}, False),
    ("not an object", [BASE], False),
]  # fmt: skip

GOOD_BASE = BASE | {"type": "good", "timeframes": ["H1", "H4"]}
GOOD_CASES = [
    ("choices", GOOD_BASE | {"params": {"mode": "b", "step": 4, "on": False, "x": 0.25}}, True),
    ("int choice as 4.0", GOOD_BASE | {"params": {"step": 4.0}}, True),
    ("three timeframes", GOOD_BASE | {"timeframes": ["H1", "H4", "D1"]}, True),
    ("four timeframes", GOOD_BASE | {"timeframes": ["M1", "H1", "H4", "D1"]}, False),
    ("a timeframe twice", GOOD_BASE | {"timeframes": ["H1", "H1"]}, False),
    ("unknown choice", GOOD_BASE | {"params": {"mode": "c"}}, False),
    ("choice by number", GOOD_BASE | {"params": {"step": 3}}, False),
    ("bool as number", GOOD_BASE | {"params": {"on": 1}}, False),
    ("int choice as true", GOOD_BASE | {"params": {"step": True}}, False),
    ("int choice as false", GOOD_BASE | {"params": {"step": False}}, False),
    ("int as true", GOOD_BASE | {"params": {"n": True}}, False),
    ("float as true", GOOD_BASE | {"params": {"x": True}}, False),
    ("open range edge", GOOD_BASE | {"params": {"x": 1.0}}, False),
]


SIZER = type("Sizer", (bad_type("sizer", NoParams),), {"sizes_by_risk": True})
SIZER_BASE = BASE | {"type": "sizer"}
RISK_CASES = [
    ("fixed mode", SIZER_BASE | {"risk": {"mode": "fixed", "volume": 2}}, True),
    ("fixed mode alone", SIZER_BASE | {"risk": {"mode": "fixed"}}, True),
    ("percent", SIZER_BASE | {"risk": {"mode": "percent", "percent": 1}}, True),
    ("percent at 10", SIZER_BASE | {"risk": {"mode": "percent", "percent": 10}}, True),
    ("money", SIZER_BASE | {"risk": {"mode": "money", "money": 1000}}, True),
    ("money at 1,000,000", SIZER_BASE | {"risk": {"mode": "money", "money": 1_000_000}}, True),
    ("no risk", SIZER_BASE, True),
    ("percent 0", SIZER_BASE | {"risk": {"mode": "percent", "percent": 0}}, False),
    ("percent 10.5", SIZER_BASE | {"risk": {"mode": "percent", "percent": 10.5}}, False),
    ("money 0", SIZER_BASE | {"risk": {"mode": "money", "money": 0}}, False),
    ("money above", SIZER_BASE | {"risk": {"mode": "money", "money": 1_000_001}}, False),
    ("percent text", SIZER_BASE | {"risk": {"mode": "percent", "percent": "1"}}, False),
    ("percent without percent", SIZER_BASE | {"risk": {"mode": "percent"}}, False),
    ("money without money", SIZER_BASE | {"risk": {"mode": "money"}}, False),
    ("volume with percent", SIZER_BASE | {"risk": {"mode": "percent", "volume": 1}}, False),
    ("volume with money", SIZER_BASE | {"risk": {"mode": "money", "volume": 1}}, False),
    ("percent with fixed", SIZER_BASE | {"risk": {"mode": "fixed", "percent": 1}}, False),
    ("percent without mode", SIZER_BASE | {"risk": {"percent": 1}}, False),
    ("money with fixed", SIZER_BASE | {"risk": {"mode": "fixed", "money": 1}}, False),
    ("both amounts", SIZER_BASE | {"risk": {"mode": "money", "money": 1, "percent": 1}}, False),
    ("unknown mode", SIZER_BASE | {"risk": {"mode": "kelly", "volume": 1}}, False),
    ("mode as number", SIZER_BASE | {"risk": {"mode": 1}}, False),
    (
        "null volume with percent",
        SIZER_BASE | {"risk": {"mode": "percent", "percent": 1, "volume": None}},
        False,
    ),
    (
        "null percent with money",
        SIZER_BASE | {"risk": {"mode": "money", "money": 1, "percent": None}},
        False,
    ),
    ("null percent with fixed", SIZER_BASE | {"risk": {"mode": "fixed", "percent": None}}, False),
    ("null own amount", SIZER_BASE | {"risk": {"mode": "percent", "percent": None}}, False),
    ("null volume", SIZER_BASE | {"risk": {"mode": "fixed", "volume": None}}, False),
    ("unknown risk key", SIZER_BASE | {"risk": {"mode": "fixed", "lots": 1}}, False),
]


MIXED_BASE = BASE | {"type": "mixed", "timeframes": ["H1"]}
MIXED_CASES = [
    ("mixed choices", MIXED_BASE | {"params": {"c": "a", "d": 2.5, "flag": False}}, True),
    ("number choice as 1.0", MIXED_BASE | {"params": {"d": 1.0}}, True),
    ("int or text choice as true", MIXED_BASE | {"params": {"c": True}}, False),
    ("int or float choice as true", MIXED_BASE | {"params": {"d": True}}, False),
    ("bool choice as 1", MIXED_BASE | {"params": {"flag": 1}}, False),
    ("bool choice as 0", MIXED_BASE | {"params": {"flag": 0}}, False),
    ("bool choice as 1.0", MIXED_BASE | {"params": {"flag": 1.0}}, False),
    ("number choice off the list", MIXED_BASE | {"params": {"d": 2}}, False),
    ("text enum choice", MIXED_BASE | {"params": {"colour": "blue"}}, True),
    ("text enum choice off the list", MIXED_BASE | {"params": {"colour": "green"}}, False),
]


def accepted_by_bt_run(data: object, types: dict) -> bool:
    try:
        parse_config(data, types)
    except (ConfigError, UnknownType):
        return False
    return True


@pytest.mark.parametrize(
    ("type_id", "data", "accepted"),
    [("sample_ma_cross", d, a) for _, d, a in SAMPLE_CASES]
    + [("good", d, a) for _, d, a in GOOD_CASES]
    + [("mixed", d, a) for _, d, a in MIXED_CASES]
    + [("sizer", d, a) for _, d, a in RISK_CASES],
    ids=[c[0] for c in SAMPLE_CASES + GOOD_CASES + MIXED_CASES + RISK_CASES],
)
def test_schema_and_bt_run_agree(type_id: str, data: object, accepted: bool) -> None:
    types = TYPES | {"good": GOOD, "mixed": MIXED, "sizer": SIZER}
    # The schema is of one type; a config naming another fails it, and runs as that type.
    in_bt_run = accepted_by_bt_run(data, {type_id: types[type_id]})
    validator = jsonschema.Draft202012Validator(config_schema(types[type_id]))
    assert (in_bt_run, validator.is_valid(data)) == (accepted, accepted)


# AC-43


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def down() -> TestClient:
    return api_client(bridge_url=f"http://127.0.0.1:{free_port()}", version="abc1234")


@pytest.mark.slow
def test_answers_the_same_with_the_bridge_up_and_down(
    down: TestClient, bridge: RunningBridge
) -> None:
    assert down.get("/api/v1/health").status_code == 503  # the bridge is down
    up = api_client(bridge_url=bridge.url, version="abc1234")
    a, b = up.get(PATH), down.get(PATH)
    assert (a.status_code, a.json()) == (b.status_code, b.json())
    assert a.status_code == 200
    assert [t["type"] for t in a.json()["types"]] == sorted(STRATEGY_TYPES)


def test_an_int_choice_given_as_4_0_is_stored_as_4() -> None:
    # AC-45, D-14: an integer choice is `type: integer` in the schema, so it is stored so too.
    parsed = parse_config(GOOD_BASE | {"params": {"step": 4.0}}, {"good": GOOD})
    assert type(parsed.params.step) is int
    stored = config_dict(parsed.config)["params"]["step"]
    assert (type(stored), stored) == (int, 4)


def test_the_risk_schema_has_one_closed_object_per_mode() -> None:
    risk = config_schema(SIZER)["$defs"]["Risk"]
    modes = {o["properties"]["mode"]["const"]: o for o in risk["oneOf"]}
    assert list(modes) == ["fixed", "percent", "money"]
    assert all(o["additionalProperties"] is False for o in modes.values())
    assert set(modes["fixed"]["properties"]) == {"mode", "volume"}
    assert modes["fixed"]["properties"]["volume"]["default"] == 1.0
    assert modes["percent"]["required"] == ["mode", "percent"]
    assert modes["percent"]["properties"]["percent"]["maximum"] == 10
    assert modes["money"]["properties"]["money"]["maximum"] == 1_000_000
    for o in modes.values():
        assert all(p["description"] for p in o["properties"].values())


# fixes-2026-12-13 AC-22, D-7


def test_ac22_the_schema_gives_each_type_its_default_datasets() -> None:
    types = client(STRATEGY_TYPES).get(PATH).json()["types"]
    default = {t["type"]: t["config_schema"]["properties"]["datasets"]["default"] for t in types}
    assert default["margin_zone_e50"] == ["cme_margins", "trading_calendar"]
    assert default["sample_ma_cross"] == []
