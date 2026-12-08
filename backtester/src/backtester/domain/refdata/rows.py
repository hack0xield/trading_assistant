"""Rows of a dataset: checked against the definition, in canonical order, hashed
(B1-reference-data AC-8, AC-12, AC-47, plan 1.5)."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from backtester.domain.refdata.definition import Column, DatasetDefinition

Row = dict[str, object]
"""Column → value: float, int, str, bool, UTC datetime, or None for no value."""

MAX_LINES = 10
_INT64 = (-(2**63), 2**63 - 1)
_INTEGER = re.compile(r"[+-]?[0-9]+")
_NUMBER = re.compile(r"[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?")
_TIME = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,6})?)?(Z|[+-][0-9]{2}:[0-9]{2})"
)
_NO_OFFSET = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}([T ][0-9:.]*)?")


@dataclass(frozen=True)
class RowError:
    """`row` counts data rows from 1; 0 with no column means the file as a whole."""

    row: int
    column: str
    message: str


class RowErrors(Exception):
    """Every error found in one file (AC-8)."""

    def __init__(self, source: str, errors: list[RowError]) -> None:
        super().__init__(f"{source}: {len(errors)} errors")
        self.source = source
        self.errors = errors

    def lines(self) -> list[str]:
        """Up to 10 lines `<source>:<row>: <column>: <message>`, then `… and <n> more`."""
        out = []
        for e in self.errors[:MAX_LINES]:
            if e.row == 0:
                out.append(f"{self.source}: {e.message}")
            else:
                out.append(f"{self.source}:{e.row}: {e.column}: {e.message}")
        if len(self.errors) > MAX_LINES:
            out.append(f"… and {len(self.errors) - MAX_LINES} more")
        return out


class _Bad(Exception):
    pass


def _time(value: object) -> datetime:
    if isinstance(value, str):
        if not _TIME.fullmatch(value):
            if _NO_OFFSET.fullmatch(value):
                raise _Bad("time without a UTC offset or Z")
            raise _Bad("not an ISO 8601 time")
        try:
            t = datetime.fromisoformat(value)
        except ValueError:
            raise _Bad("not an ISO 8601 time") from None
    elif isinstance(value, datetime):
        t = value
    else:
        raise _Bad("expected a time")
    if t.tzinfo is None or t.utcoffset() is None:
        raise _Bad("time without a UTC offset or Z")
    return t.astimezone(UTC)


def _number(value: object) -> float:
    if isinstance(value, str):
        if not _NUMBER.fullmatch(value):
            raise _Bad("not a number")
        number = float(value)
    elif isinstance(value, int | float) and not isinstance(value, bool):
        number = float(value)
    else:
        raise _Bad("expected a number")
    if not math.isfinite(number):
        raise _Bad("not a finite number")
    return number


def _integer(value: object) -> int:
    if isinstance(value, str):
        if not _INTEGER.fullmatch(value):
            raise _Bad("not an integer")
        number = int(value)
    elif isinstance(value, int) and not isinstance(value, bool):
        number = value
    else:
        raise _Bad("expected an integer")
    if not _INT64[0] <= number <= _INT64[1]:
        raise _Bad("integer out of range")
    return number


def _bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if value == "true":
        return True
    if value == "false":
        return False
    raise _Bad("expected true or false")


def _text(value: object, c: Column) -> str:
    if not isinstance(value, str):
        raise _Bad("expected text")
    if c.values is not None and value not in c.values:
        raise _Bad(f"not one of {', '.join(c.values)}")
    return value


def _value(value: object, c: Column) -> object:
    if value is None or value == "":
        if not c.optional:
            raise _Bad("empty value")
        return None
    if c.type == "time":
        return _time(value)
    if c.type == "number":
        return _number(value)
    if c.type == "integer":
        return _integer(value)
    if c.type == "bool":
        return _bool(value)
    return _text(value, c)


def check_rows(
    columns: list[str],
    records: Iterable[Mapping[str, object]],
    d: DatasetDefinition,
    source: str,
) -> list[Row]:
    """The file's records as typed rows, every definition column present; raises `RowErrors`
    with every error found (AC-8, AC-47)."""
    errors: list[RowError] = []
    if not columns:  # an empty file: no header, no rows (spec 6.12)
        raise RowErrors(source, [RowError(0, "", "no rows")])
    for name in columns:
        if name not in d.columns:
            errors.append(RowError(1, name, "not in the definition"))
    for name, c in d.columns.items():
        if name not in columns and not c.optional:
            errors.append(RowError(1, name, "missing column"))
    present = [(name, c) for name, c in d.columns.items() if name in columns]
    absent = [name for name in d.columns if name not in columns]
    identity_columns = (*d.key, d.time_column)
    seen: dict[tuple, int] = {}
    rows: list[Row] = []
    n = 0
    for n, record in enumerate(records, start=1):
        row: Row = dict.fromkeys(absent)
        bad: set[str] = set()
        for name, c in present:
            try:
                row[name] = _value(record.get(name), c)
            except _Bad as e:
                errors.append(RowError(n, name, str(e)))
                bad.add(name)
        if all(name in row and name not in bad for name in identity_columns):
            identity = tuple(row[name] for name in identity_columns)
            if identity in seen:
                message = f"same key and time as row {seen[identity]}"
                errors.append(RowError(n, d.time_column, message))
                bad.add(d.time_column)
            else:
                seen[identity] = n
        if not bad:
            rows.append({name: row[name] for name in d.columns})
    if n == 0:
        errors.append(RowError(0, "", "no rows"))
    if errors:
        raise RowErrors(source, errors)
    return rows


def canonical(rows: Iterable[Row], d: DatasetDefinition) -> list[Row]:
    """The rows sorted by key, then time (AC-12)."""
    time_column = d.time_column
    return sorted(rows, key=lambda r: (*(r[k] for k in d.key), r[time_column]))


def _json_value(value: object) -> object:
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return value


def rows_sha256(rows: Iterable[Row], d: DatasetDefinition) -> str:
    """SHA-256 of one compact JSON array per row, in canonical order and definition column order;
    times as ISO `Z` with microseconds, floats by `repr` (plan 1.5)."""
    digest = hashlib.sha256()
    names = list(d.columns)
    for row in canonical(rows, d):
        line = json.dumps([_json_value(row[n]) for n in names], separators=(",", ":"))
        digest.update(line.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()
