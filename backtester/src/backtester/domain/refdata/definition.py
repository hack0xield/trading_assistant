"""A dataset's definition: `backtester/datasets/<name>.json` (B1-reference-data AC-1, AC-2, D-2)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Literal

Kind = Literal["effective_dated", "events", "series"]
Scope = Literal["global", "broker"]

KINDS = ("effective_dated", "events", "series")
SCOPES = ("global", "broker")
TYPES = ("number", "integer", "text", "bool", "time")
NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
_FIELDS = {"name", "kind", "scope", "description", "key", "columns", "earliest_applies_before"}
_TIME_COLUMN = {"effective_dated": "valid_from", "series": "time", "events": "time"}


class DefinitionError(Exception):
    """The definition breaks AC-1 or AC-2; `reason` says where."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Column:
    type: str
    optional: bool = False
    values: tuple[str, ...] | None = None


@dataclass(frozen=True)
class DatasetDefinition:
    name: str
    kind: Kind
    scope: Scope
    description: str
    key: tuple[str, ...]
    columns: dict[str, Column] = field(hash=False)
    earliest_applies_before: bool = False

    @property
    def time_column(self) -> str:
        """`valid_from` for `effective_dated`, `time` otherwise (AC-2)."""
        return _TIME_COLUMN[self.kind]


def _column(name: object, spec: object) -> Column:
    if not isinstance(name, str) or not name:
        raise DefinitionError("columns: a column name must be a non-empty string")
    values: tuple[str, ...] | None = None
    if isinstance(spec, dict):
        if set(spec) - {"type", "values"} or "type" not in spec or "values" not in spec:
            raise DefinitionError(f"columns.{name}: an object needs exactly type and values")
        raw_values = spec["values"]
        if (
            not isinstance(raw_values, list)
            or not raw_values
            or not all(isinstance(v, str) for v in raw_values)
            or len(set(raw_values)) != len(raw_values)
        ):
            raise DefinitionError(f"columns.{name}: values must be distinct strings, at least one")
        values = tuple(raw_values)
        spec = spec["type"]
    if not isinstance(spec, str):
        raise DefinitionError(f"columns.{name}: a type must be a string")
    optional = spec.endswith("?")
    type_ = spec.removesuffix("?")
    if type_ not in TYPES:
        raise DefinitionError(f"columns.{name}: unknown type {spec!r}; known: {', '.join(TYPES)}")
    if values is not None and type_ != "text":
        raise DefinitionError(f"columns.{name}: values apply only to text")
    return Column(type_, optional, values)


def parse_definition(data: object, file_name: str) -> DatasetDefinition:
    """The definition in `data`, read from the file `file_name` (AC-1, AC-2)."""
    if not isinstance(data, dict):
        raise DefinitionError("not a JSON object")
    for name in ("name", "kind", "scope", "description", "key", "columns"):
        if name not in data:
            raise DefinitionError(f"{name}: missing")
    extra = sorted(set(data) - _FIELDS)
    if extra:
        raise DefinitionError(f"{extra[0]}: unknown field")
    name = data["name"]
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise DefinitionError("name: must match ^[a-z][a-z0-9_]{0,39}$")
    if file_name != f"{name}.json":
        raise DefinitionError(f"name: {name} does not match the file name")
    kind = data["kind"]
    if kind not in KINDS:
        raise DefinitionError(f"kind: must be one of {', '.join(KINDS)}")
    scope = data["scope"]
    if scope not in SCOPES:
        raise DefinitionError(f"scope: must be one of {', '.join(SCOPES)}")
    if not isinstance(data["description"], str):
        raise DefinitionError("description: must be a string")
    earliest = data.get("earliest_applies_before", False)
    if not isinstance(earliest, bool):
        raise DefinitionError("earliest_applies_before: must be true or false")
    raw_columns = data["columns"]
    if not isinstance(raw_columns, dict):
        raise DefinitionError("columns: must be an object")
    columns = {n: _column(n, spec) for n, spec in raw_columns.items()}

    time_column = _TIME_COLUMN[kind]
    c = columns.get(time_column)
    if c is None or c.type != "time" or c.optional:
        raise DefinitionError(
            f"columns: a {kind} dataset needs a non-empty time column {time_column}"
        )
    if kind == "events" and "published" in columns and columns["published"].type != "time":
        raise DefinitionError("columns.published: must be a time column")

    key = data["key"]
    if not isinstance(key, list) or not all(isinstance(k, str) for k in key):
        raise DefinitionError("key: must be a list of column names")
    for k in key:
        if k not in columns:
            raise DefinitionError(f"key: {k} is not a declared column")
        if columns[k].optional:
            raise DefinitionError(f"key: {k} may be empty")
        if columns[k].type == "time":
            raise DefinitionError(f"key: {k} is a time column")
    if len(set(key)) != len(key):
        raise DefinitionError(f"key: {next(k for k in key if key.count(k) > 1)} is listed twice")
    return DatasetDefinition(name, kind, scope, data["description"], tuple(key), columns, earliest)


def definition_json(d: DatasetDefinition) -> dict:
    """The definition as its file would hold it, every default written out."""
    columns: dict[str, object] = {}
    for name, c in d.columns.items():
        type_ = c.type + ("?" if c.optional else "")
        columns[name] = type_ if c.values is None else {"type": type_, "values": list(c.values)}
    return {
        "name": d.name,
        "kind": d.kind,
        "scope": d.scope,
        "description": d.description,
        "key": list(d.key),
        "columns": columns,
        "earliest_applies_before": d.earliest_applies_before,
    }


def definition_sha256(d: DatasetDefinition) -> str:
    """The definition's identity: SHA-256 of its canonical JSON (plan 1.5)."""
    text = json.dumps(definition_json(d), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
