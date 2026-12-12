"""Dataset versions as files: `<root>/<name>/<global or profile>/v<n>/` with `rows.parquet` and
`meta.json` (B1-reference-data AC-13, AC-15, D-3, plan 1.3).

A version is written whole into `<root>/.partial/<random>/` and renamed to `v<n>`. The rename
fails onto an existing version folder, so two writers at once get `n` and `n + 1`. Nothing here
rewrites or deletes a version.
"""

from __future__ import annotations

import errno
import json
import os
import re
import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from backtester.app.ports import VersionInfo
from backtester.domain.market.broker import iso_utc
from backtester.domain.refdata.definition import (
    NAME,
    DatasetDefinition,
    definition_json,
    parse_definition,
)
from backtester.domain.refdata.rows import Row

STAGING = ".partial"
_VERSION = re.compile(r"v([1-9][0-9]*)")
_SCOPE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
_TYPES = {
    "number": pa.float64(),
    "integer": pa.int64(),
    "text": pa.string(),
    "bool": pa.bool_(),
    "time": pa.timestamp("us", tz="UTC"),
}
_RENAME_CLASHES = (errno.ENOTEMPTY, errno.EEXIST)


def schema(d: DatasetDefinition) -> pa.Schema:
    """Stored column types by definition type (plan 1.5)."""
    return pa.schema([(name, _TYPES[c.type]) for name, c in d.columns.items()])


def _json_text(obj: object) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


class FileDatasetStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _folder(self, name: str, scope: str) -> Path:
        if not NAME.fullmatch(name) or not _SCOPE.fullmatch(scope):
            raise ValueError(f"not a dataset path: {name!r} {scope!r}")
        return self.root / name / scope

    def versions(self, name: str, scope: str) -> list[VersionInfo]:
        if not NAME.fullmatch(name) or not _SCOPE.fullmatch(scope):
            return []
        folder = self._folder(name, scope)
        if not folder.is_dir():
            return []
        found = []
        for child in folder.iterdir():
            match = _VERSION.fullmatch(child.name)
            if match and (child / "meta.json").is_file():
                found.append(self._info(name, scope, int(match.group(1)), child))
        return sorted(found, key=lambda v: v.number, reverse=True)

    def _info(self, name: str, scope: str, number: int, folder: Path) -> VersionInfo:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        return VersionInfo(
            name=name,
            scope=scope,
            number=number,
            definition=parse_definition(meta["definition"], f"{name}.json"),
            source=meta["source"],
            source_sha256=meta["source_sha256"],
            rows_sha256=meta["rows_sha256"],
            rows=meta["rows"],
            first_utc=_time(meta["first_utc"]),
            last_utc=_time(meta["last_utc"]),
            imported_utc=_time(meta["imported_utc"]),
        )

    def scopes(self, name: str) -> list[str]:
        folder = self.root / name
        if not NAME.fullmatch(name) or not folder.is_dir():
            return []
        return sorted(
            c.name
            for c in folder.iterdir()
            if c.is_dir() and _SCOPE.fullmatch(c.name) and self.versions(name, c.name)
        )

    def datasets(self) -> list[tuple[str, str]]:
        if not self.root.is_dir():
            return []
        found = []
        for folder in self.root.iterdir():
            if folder.name == STAGING or not NAME.fullmatch(folder.name) or not folder.is_dir():
                continue
            found += [(folder.name, scope) for scope in self.scopes(folder.name)]
        return sorted(found)

    def rows(self, info: VersionInfo) -> list[Row]:
        path = self._folder(info.name, info.scope) / f"v{info.number}" / "rows.parquet"
        table = pq.read_table(path, schema=schema(info.definition))
        return table.to_pylist()

    def add(self, info: VersionInfo, rows: list[Row]) -> VersionInfo:
        d = info.definition
        folder = self._folder(info.name, info.scope)
        staging = self.root / STAGING / secrets.token_hex(8)
        staging.mkdir(parents=True)
        try:
            meta = {
                "definition": definition_json(d),
                "source": info.source,
                "source_sha256": info.source_sha256,
                "rows_sha256": info.rows_sha256,
                "rows": info.rows,
                "first_utc": iso_utc(info.first_utc),
                "last_utc": iso_utc(info.last_utc),
                "imported_utc": iso_utc(info.imported_utc),
                "profile": None if d.scope == "global" else info.scope,
            }
            s = schema(d)
            table = pa.table(
                [pa.array([r[name] for r in rows], s.field(name).type) for name in s.names],
                schema=s,
            )
            pq.write_table(table, staging / "rows.parquet")
            (staging / "meta.json").write_text(_json_text(meta), encoding="utf-8")
            folder.mkdir(parents=True, exist_ok=True)
            existing = [v.number for v in self.versions(info.name, info.scope)]
            number = max(existing, default=0) + 1
            while True:
                try:
                    os.rename(staging, folder / f"v{number}")
                    break
                except OSError as e:
                    if e.errno not in _RENAME_CLASHES:
                        raise
                    number += 1
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return self._info(info.name, info.scope, number, folder / f"v{number}")
