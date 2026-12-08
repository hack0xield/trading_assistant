"""Imported dataset files: Parquet when they start with `PAR1`, UTF-8 CSV otherwise
(B1-reference-data AC-7, AC-47, D-10)."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator

import pyarrow as pa
import pyarrow.parquet as pq

PARQUET_MAGIC = b"PAR1"


class FileFormatError(Exception):
    """The file can't be read as CSV or Parquet; the text names the source and row."""


def read_records(data: bytes, source: str) -> tuple[list[str], Iterator[dict[str, object]]]:
    """The file's column names and its records, oldest row first.

    CSV values are the field text; Parquet values are the column's native values. Records are
    read lazily; a broken CSV row raises `FileFormatError` when it is reached.
    """
    if data.startswith(PARQUET_MAGIC):
        return _parquet(data, source)
    return _csv(data, source)


def _parquet(data: bytes, source: str) -> tuple[list[str], Iterator[dict[str, object]]]:
    try:
        table = pq.read_table(pa.BufferReader(data))
    except (pa.ArrowException, OSError, ValueError) as e:
        raise FileFormatError(f"{source}: not a readable Parquet file: {e}") from None
    names = list(table.column_names)
    _unique(names, source)

    def records() -> Iterator[dict[str, object]]:
        for batch in table.to_batches(max_chunksize=10_000):
            try:
                rows = batch.to_pylist()
            except (pa.ArrowException, ValueError) as e:
                raise FileFormatError(f"{source}: unreadable Parquet values: {e}") from None
            yield from rows

    return names, records()


def _csv(data: bytes, source: str) -> tuple[list[str], Iterator[dict[str, object]]]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise FileFormatError(f"{source}: not UTF-8 text (byte {e.start})") from None
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader, [])
    except csv.Error as e:
        raise FileFormatError(f"{source}: header: {e}") from None
    _unique(header, source)

    def records() -> Iterator[dict[str, object]]:
        n = 0
        while True:
            try:
                fields = next(reader)
            except StopIteration:
                return
            except csv.Error as e:
                raise FileFormatError(f"{source}:{n + 1}: {e}") from None
            if not fields:  # a blank line is no row
                continue
            n += 1
            if len(fields) != len(header):
                raise FileFormatError(
                    f"{source}:{n}: {len(fields)} fields, the header has {len(header)}"
                )
            yield dict(zip(header, fields, strict=True))

    return header, records()


def _unique(names: list[str], source: str) -> None:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise FileFormatError(f"{source}: column {name} appears twice")
        seen.add(name)
