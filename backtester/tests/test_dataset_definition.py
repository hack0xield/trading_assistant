"""Dataset definitions (B1-reference-data AC-1, AC-2, AC-4, AC-32, AC-40)."""

import json
from pathlib import Path

import pytest

from backtester.domain.refdata.definition import (
    DefinitionError,
    definition_json,
    definition_sha256,
    parse_definition,
)

DATASETS = Path(__file__).resolve().parents[1] / "datasets"

VALID = {
    "name": "cme_margins",
    "kind": "effective_dated",
    "scope": "global",
    "description": "CME margins",
    "key": ["product"],
    "columns": {
        "product": "text",
        "valid_from": "time",
        "initial": "number",
        "note": "text?",
        "tier": {"type": "text", "values": ["a", "b"]},
    },
}


def reason(data: dict, file_name: str = "cme_margins.json") -> str:
    with pytest.raises(DefinitionError) as e:
        parse_definition(data, file_name)
    return e.value.reason


# AC-1


def test_valid_definition() -> None:
    d = parse_definition(VALID, "cme_margins.json")
    assert (d.name, d.kind, d.scope, d.key) == (
        "cme_margins",
        "effective_dated",
        "global",
        ("product",),
    )
    assert d.time_column == "valid_from"
    assert d.earliest_applies_before is False
    assert d.columns["note"].optional
    assert d.columns["tier"].values == ("a", "b")
    assert not d.columns["initial"].optional


def test_empty_key_is_allowed() -> None:
    d = parse_definition(
        VALID | {"key": [], "columns": {"valid_from": "time", "x": "number"}}, "cme_margins.json"
    )
    assert d.key == ()


@pytest.mark.parametrize(
    ("change", "file_name", "expected"),
    [
        ({"name": "Bad-Name"}, "Bad-Name.json", "name"),
        ({"name": "a" * 41}, "a" * 41 + ".json", "name"),
        ({"name": "other"}, "cme_margins.json", "file name"),
        ({"kind": "table"}, "cme_margins.json", "kind"),
        ({"scope": "user"}, "cme_margins.json", "scope"),
        ({"description": 3}, "cme_margins.json", "description"),
        ({"key": "product"}, "cme_margins.json", "key"),
        ({"key": ["nope"]}, "cme_margins.json", "nope"),
        ({"key": ["note"]}, "cme_margins.json", "note"),
        ({"key": ["valid_from"]}, "cme_margins.json", "valid_from"),
        ({"key": ["product", "product"]}, "cme_margins.json", "product"),
        ({"earliest_applies_before": "yes"}, "cme_margins.json", "earliest_applies_before"),
        ({"extra": 1}, "cme_margins.json", "extra"),
        ({"columns": VALID["columns"] | {"x": "float"}}, "cme_margins.json", "x"),
        (
            {"columns": VALID["columns"] | {"x": {"type": "text", "values": []}}},
            "cme_margins.json",
            "x",
        ),
        (
            {"columns": VALID["columns"] | {"x": {"type": "number", "values": ["1"]}}},
            "cme_margins.json",
            "x",
        ),
        (
            {"columns": VALID["columns"] | {"x": {"type": "text", "values": [1]}}},
            "cme_margins.json",
            "x",
        ),
        ({"columns": VALID["columns"] | {"": "text"}}, "cme_margins.json", "column"),
    ],
)
def test_bad_definitions(change: dict, file_name: str, expected: str) -> None:
    assert expected in reason(VALID | change, file_name)


@pytest.mark.parametrize("field", ["name", "kind", "scope", "description", "key", "columns"])
def test_required_fields(field: str) -> None:
    assert field in reason({k: v for k, v in VALID.items() if k != field})


def test_not_an_object() -> None:
    assert "object" in reason([])  # type: ignore[arg-type]


# AC-2


@pytest.mark.parametrize(
    ("kind", "columns", "expected"),
    [
        ("effective_dated", {"product": "text", "initial": "number"}, "valid_from"),
        ("effective_dated", {"product": "text", "valid_from": "time?"}, "valid_from"),
        ("effective_dated", {"product": "text", "valid_from": "number"}, "valid_from"),
        ("series", {"product": "text", "valid_from": "time"}, "time"),
        ("series", {"product": "text", "time": "time?"}, "time"),
        ("events", {"product": "text", "x": "number"}, "time"),
        ("events", {"product": "text", "time": "time", "published": "text?"}, "published"),
    ],
)
def test_time_columns_by_kind(kind: str, columns: dict, expected: str) -> None:
    assert expected in reason(VALID | {"kind": kind, "columns": columns})


def test_events_with_and_without_published() -> None:
    base = VALID | {"kind": "events", "columns": {"product": "text", "time": "time"}}
    assert parse_definition(base, "cme_margins.json").time_column == "time"
    with_published = base | {"columns": {"product": "text", "time": "time", "published": "time?"}}
    assert "published" in parse_definition(with_published, "cme_margins.json").columns


def test_series_time_column() -> None:
    d = parse_definition(
        VALID | {"kind": "series", "columns": {"product": "text", "time": "time", "v": "number"}},
        "cme_margins.json",
    )
    assert d.time_column == "time"


# Identity (plan 1.5)


def test_definition_round_trips_and_hashes_by_content() -> None:
    d = parse_definition(VALID, "cme_margins.json")
    again = parse_definition(definition_json(d), "cme_margins.json")
    assert again == d
    reordered = dict(reversed(list(VALID.items())))
    assert definition_sha256(parse_definition(reordered, "cme_margins.json")) == definition_sha256(
        d
    )
    changed = parse_definition(VALID | {"description": "other"}, "cme_margins.json")
    assert definition_sha256(changed) != definition_sha256(d)


# AC-4: every committed definition parses


COMMITTED = sorted(DATASETS.glob("*.json"))


def test_committed_definitions_exist() -> None:
    assert {p.name for p in COMMITTED} >= {"instrument_specs.json", "trading_calendar.json"}


@pytest.mark.parametrize("path", COMMITTED, ids=lambda p: p.name)
def test_committed_definition_parses(path: Path) -> None:
    parse_definition(json.loads(path.read_text(encoding="utf-8")), path.name)


def committed(name: str):
    path = DATASETS / f"{name}.json"
    return parse_definition(json.loads(path.read_text(encoding="utf-8")), path.name)


# AC-32


def test_instrument_specs_definition() -> None:
    d = committed("instrument_specs")
    assert (d.kind, d.scope, d.key, d.earliest_applies_before) == (
        "effective_dated",
        "broker",
        ("symbol",),
        True,
    )
    assert list(d.columns) == [
        "symbol",
        "valid_from",
        "digits",
        "contract_size",
        "currency_base",
        "currency_profit",
        "currency_margin",
        "calc_mode",
        "margin_initial",
        "margin_maintenance",
        "margin_hedged",
        "tick_size",
        "tick_value",
        "swap_mode",
        "swap_long",
        "swap_short",
        "swap_rollover3days",
        "volume_min",
        "volume_step",
    ]
    types = {name: c.type for name, c in d.columns.items()}
    assert types["digits"] == "integer"
    assert types["contract_size"] == "number"
    assert types["currency_profit"] == "text"
    assert types["valid_from"] == "time"


# AC-40


def test_trading_calendar_definition() -> None:
    d = committed("trading_calendar")
    assert (d.kind, d.scope, d.key, d.earliest_applies_before) == (
        "effective_dated",
        "broker",
        ("symbol",),
        False,
    )
    assert list(d.columns) == ["symbol", "valid_from", "status", "break_start", "break_end"]
    assert d.columns["status"].values == ("open", "closed", "unknown")
    assert d.columns["break_start"].type == "time" and d.columns["break_start"].optional
    assert d.columns["break_end"].type == "time" and d.columns["break_end"].optional
