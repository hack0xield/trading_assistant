"""Reading imported files: CSV or Parquet by their first bytes (B1-reference-data AC-7, AC-47)."""

import io
from datetime import UTC, date, datetime

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from backtester.adapters.storage.dataset_files import FileFormatError, read_records
from backtester.domain.refdata.definition import parse_definition
from backtester.domain.refdata.rows import RowErrors, check_rows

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
        },
    },
    "margins.json",
)


def parquet(table: pa.Table) -> bytes:
    sink = io.BytesIO()
    pq.write_table(table, sink)
    return sink.getvalue()


def read(data: bytes, source: str = "f") -> tuple[list[str], list[dict]]:
    columns, records = read_records(data, source)
    return columns, list(records)


# AC-7


def test_csv_with_quoting() -> None:
    data = b'product,valid_from,initial\n"G,C","2024-10-04T00:00Z",1.5\n"say ""hi""",x,2\n'
    columns, records = read(data)
    assert columns == ["product", "valid_from", "initial"]
    assert records == [
        {"product": "G,C", "valid_from": "2024-10-04T00:00Z", "initial": "1.5"},
        {"product": 'say "hi"', "valid_from": "x", "initial": "2"},
    ]


def test_csv_with_bom_and_crlf() -> None:
    data = "﻿product,initial\r\nGC,1.5\r\n".encode()
    assert read(data) == (["product", "initial"], [{"product": "GC", "initial": "1.5"}])


def test_csv_quoted_newline_and_blank_lines() -> None:
    data = b'product,initial\n"a\nb",1\n\nc,2\n'
    _, records = read(data)
    assert [r["product"] for r in records] == ["a\nb", "c"]


def test_empty_csv() -> None:
    assert read(b"") == ([], [])


def test_csv_not_utf8() -> None:
    with pytest.raises(FileFormatError, match="not UTF-8"):
        read(b"product\n\xff\n")


def test_csv_row_with_wrong_field_count() -> None:
    with pytest.raises(FileFormatError, match=r"f:2: 3 fields, the header has 2"):
        read(b"product,initial\nGC,1\nCL,2,3\n")


def test_csv_duplicate_header() -> None:
    with pytest.raises(FileFormatError, match="product appears twice"):
        read(b"product,product\nGC,CL\n")


def test_parquet_by_magic_bytes() -> None:
    table = pa.table({"product": ["GC"], "initial": [1.5]})
    assert read(parquet(table)) == (["product", "initial"], [{"product": "GC", "initial": 1.5}])


def test_broken_parquet() -> None:
    with pytest.raises(FileFormatError, match="not a readable Parquet file"):
        read(b"PAR1 this is not parquet")


# AC-47: native Parquet types pass the row checks; text forms too


def test_parquet_native_types_are_accepted() -> None:
    table = pa.table(
        {
            "product": ["GC", "CL"],
            "valid_from": pa.array(
                [datetime(2024, 10, 4, tzinfo=UTC), datetime(2024, 10, 5, tzinfo=UTC)],
                pa.timestamp("ms", tz="Europe/Kyiv"),
            ),
            "initial": pa.array([1500.5, 7.0], pa.float64()),
            "tier": pa.array([2, None], pa.int32()),
            "active": [True, None],
        }
    )
    columns, records = read_records(parquet(table), "stdin")
    rows = check_rows(columns, records, D, "stdin")
    assert rows[0] == {
        "product": "GC",
        "valid_from": datetime(2024, 10, 4, tzinfo=UTC),
        "initial": 1500.5,
        "tier": 2,
        "active": True,
    }
    assert rows[1]["tier"] is None and rows[1]["active"] is None


def test_parquet_text_forms_are_accepted() -> None:
    table = pa.table(
        {"product": ["GC"], "valid_from": ["2024-10-04T03:00+03:00"], "initial": ["1e3"]}
    )
    columns, records = read_records(parquet(table), "stdin")
    [row] = check_rows(columns, records, D, "stdin")
    assert row["valid_from"] == datetime(2024, 10, 4, tzinfo=UTC)
    assert row["initial"] == 1000.0


@pytest.mark.parametrize(
    ("column", "array"),
    [
        ("valid_from", pa.array([datetime(2024, 10, 4)], pa.timestamp("ms"))),
        ("valid_from", pa.array([date(2024, 10, 4)], pa.date32())),
        ("tier", pa.array([3.0], pa.float64())),
        ("initial", pa.array([float("nan")], pa.float64())),
    ],
)
def test_parquet_wrong_native_types_are_refused(column: str, array: pa.Array) -> None:
    base = {
        "product": pa.array(["GC"]),
        "valid_from": pa.array([datetime(2024, 10, 4, tzinfo=UTC)], pa.timestamp("ms", tz="UTC")),
        "initial": pa.array([1.0]),
    }
    columns, records = read_records(parquet(pa.table(base | {column: array})), "stdin")
    with pytest.raises(RowErrors) as e:
        check_rows(columns, records, D, "stdin")
    assert [(x.row, x.column) for x in e.value.errors] == [(1, column)]
