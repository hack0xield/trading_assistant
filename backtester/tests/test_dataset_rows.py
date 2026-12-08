"""Row checks, canonical order and the rows hash (B1-reference-data AC-8, AC-12, AC-47)."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from backtester.domain.refdata.definition import parse_definition
from backtester.domain.refdata.rows import RowErrors, canonical, check_rows, rows_sha256

D = parse_definition(
    {
        "name": "margins",
        "kind": "effective_dated",
        "scope": "global",
        "description": "test",
        "key": ["product"],
        "columns": {
            "product": "text",
            "valid_from": "time",
            "initial": "number",
            "tier": "integer?",
            "active": "bool?",
            "side": {"type": "text?", "values": ["buy", "sell"]},
        },
    },
    "margins.json",
)
COLUMNS = ["product", "valid_from", "initial", "tier", "active", "side"]


def row(**values: object) -> dict:
    base: dict = {
        "product": "GC",
        "valid_from": "2024-10-04T00:00:00Z",
        "initial": "1500.5",
        "tier": "",
        "active": "",
        "side": "",
    }
    return base | values


def errors(records: list[dict], columns: list[str] = COLUMNS) -> list[tuple[int, str, str]]:
    with pytest.raises(RowErrors) as e:
        check_rows(columns, records, D, "f.csv")
    return [(x.row, x.column, x.message) for x in e.value.errors]


# AC-47


def test_csv_text_values_are_typed() -> None:
    [r] = check_rows(
        COLUMNS,
        [
            row(
                initial="-1e-5",
                tier="+3",
                active="true",
                side="buy",
                valid_from="2024-10-04T03:00+02:00",
            )
        ],
        D,
        "f.csv",
    )
    assert r == {
        "product": "GC",
        "valid_from": datetime(2024, 10, 4, 1, tzinfo=UTC),
        "initial": -1e-5,
        "tier": 3,
        "active": True,
        "side": "buy",
    }


def test_empty_fields_are_no_value() -> None:
    [r] = check_rows(COLUMNS, [row()], D, "f.csv")
    assert (r["tier"], r["active"], r["side"]) == (None, None, None)


def test_optional_columns_may_be_absent() -> None:
    records = [{"product": "GC", "valid_from": "2024-10-04T00:00:00.123456Z", "initial": "2"}]
    [r] = check_rows(["product", "valid_from", "initial"], records, D, "f.csv")
    assert r["tier"] is None and r["side"] is None
    assert r["valid_from"] == datetime(2024, 10, 4, 0, 0, 0, 123456, tzinfo=UTC)
    assert r["initial"] == 2.0 and isinstance(r["initial"], float)


def test_native_parquet_values() -> None:
    t = datetime(2024, 10, 4, 3, tzinfo=timezone(timedelta(hours=2)))
    [r] = check_rows(
        COLUMNS,
        [
            {
                "product": "GC",
                "valid_from": t,
                "initial": 7,
                "tier": 2,
                "active": False,
                "side": None,
            }
        ],
        D,
        "stdin",
    )
    assert r["valid_from"] == datetime(2024, 10, 4, 1, tzinfo=UTC)
    assert r["initial"] == 7.0 and isinstance(r["initial"], float)
    assert (r["tier"], r["active"], r["side"]) == (2, False, None)


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("valid_from", "2024-10-04"),
        ("valid_from", "2024-10-04T00:00:00"),
        ("valid_from", "2024-10-04 00:00:00Z"),
        ("valid_from", datetime(2024, 10, 4)),
        ("tier", "3.0"),
        ("tier", "1e3"),
        ("tier", 3.0),
        ("tier", True),
        ("tier", str(2**63)),
        ("initial", "nan"),
        ("initial", "inf"),
        ("initial", "1e999"),
        ("initial", "1,5"),
        ("initial", float("nan")),
        ("initial", float("-inf")),
        ("initial", True),
        ("active", "True"),
        ("active", "1"),
        ("active", 1),
        ("side", "hold"),
        ("product", 3),
    ],
)
def test_refused_values(column: str, value: object) -> None:
    [(n, col, _)] = errors([row(**{column: value})])
    assert (n, col) == (1, column)


# AC-8


def test_unknown_and_missing_columns() -> None:
    found = errors(
        [{"product": "GC", "valid_from": "2024-10-04T00:00Z", "zzz": "1"}],
        ["product", "valid_from", "zzz"],
    )
    assert (1, "zzz", "not in the definition") in found
    assert (1, "initial", "missing column") in found


def test_empty_required_value() -> None:
    assert errors([row(product="")]) == [(1, "product", "empty value")]


def test_duplicate_key_and_time() -> None:
    found = errors([row(), row(valid_from="2024-10-04T02:00+02:00")])
    assert found == [(2, "valid_from", "same key and time as row 1")]


def test_no_rows() -> None:
    with pytest.raises(RowErrors) as e:
        check_rows(COLUMNS, [], D, "stdin")
    assert e.value.lines() == ["stdin: no rows"]


def test_every_error_is_collected_and_lines_stop_at_10() -> None:
    records = [row(initial="x") for _ in range(12)]
    with pytest.raises(RowErrors) as e:
        check_rows(COLUMNS, records, D, "f.csv")
    lines = e.value.lines()
    assert len(e.value.errors) == 12 + 11  # bad numbers, then 11 duplicates of row 1
    assert len(lines) == 11
    assert lines[0].startswith("f.csv:1: initial: ")
    assert lines[-1] == "… and 13 more"


# AC-12


def test_same_rows_in_any_order_and_offset_hash_the_same() -> None:
    a = check_rows(
        COLUMNS,
        [
            row(valid_from="2024-10-04T00:00:00Z"),
            row(product="CL", valid_from="2024-10-05T02:00:00+02:00"),
        ],
        D,
        "a.csv",
    )
    b = check_rows(
        COLUMNS,
        [
            row(product="CL", valid_from="2024-10-05T00:00:00Z"),
            row(valid_from="2024-10-04T03:00:00+03:00"),
        ],
        D,
        "b.csv",
    )
    assert canonical(a, D) == canonical(b, D)
    assert [r["product"] for r in canonical(b, D)] == ["CL", "GC"]
    assert rows_sha256(a, D) == rows_sha256(b, D)


def test_hash_changes_with_a_value() -> None:
    a = check_rows(COLUMNS, [row()], D, "a.csv")
    b = check_rows(COLUMNS, [row(initial="1500.50001")], D, "a.csv")
    assert rows_sha256(a, D) != rows_sha256(b, D)


def test_canonical_sorts_by_key_then_time() -> None:
    rows = check_rows(
        COLUMNS,
        [
            row(valid_from="2024-10-06T00:00Z"),
            row(product="CL", valid_from="2024-10-05T00:00Z"),
            row(valid_from="2024-10-04T00:00Z"),
        ],
        D,
        "a.csv",
    )
    assert [(r["product"], r["valid_from"].day) for r in canonical(rows, D)] == [
        ("CL", 5),
        ("GC", 4),
        ("GC", 6),
    ]


def test_an_empty_file_says_only_no_rows() -> None:
    with pytest.raises(RowErrors) as e:
        check_rows([], [], D, "stdin")
    assert e.value.lines() == ["stdin: no rows"]
