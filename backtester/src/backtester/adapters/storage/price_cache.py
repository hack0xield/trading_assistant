"""The Parquet price cache of M1 months: `<root>/<profile>/<symbol>/M1/<month>[.v<n>].parquet`
(B1-walking-skeleton AC-17, AC-21; B1-market-data AC-6, AC-9, AC-14, AC-15, plan 1.3).

Only M1 is cached (B1-market-data D-3). v1 of a month is `<month>.parquet`, the name used before
versions, and v<n> for n >= 2 is `<month>.v<n>.parquet`. A version is
written to a temporary file, then hard-linked to its name, which fails when the name exists, so
no version is ever overwritten; the writer then tries the next number.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from backtester.app.ports import StoredMonth
from backtester.domain.market.broker import Bar, from_ms, to_ms
from backtester.domain.market.timeframe import Timeframe

SCHEMA = pa.schema(
    [
        ("time", pa.timestamp("ms", tz="UTC")),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
        ("tick_volume", pa.int64()),
        ("spread", pa.int64()),
    ]
)
_PART = re.compile(r"^[A-Za-z0-9_.-]+$")
_MONTH_FILE = re.compile(r"([0-9]{4}-(?:0[1-9]|1[0-2]))(?:\.v([2-9]|[1-9][0-9]+))?\.parquet")


def _part(text: str) -> str:
    if not _PART.match(text) or set(text) == {"."}:
        raise ValueError(f"not a cache path part: {text!r}")
    return text


class ParquetPriceCache:
    """Satisfies `app.ports.PriceCache`."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _dir(self, profile_id: str, symbol: str) -> Path:
        parts = [_part(p) for p in (profile_id, symbol)]
        return self.root.joinpath(*parts, str(Timeframe.M1))

    def month_path(self, profile_id: str, symbol: str, month: str, version: int) -> Path:
        name = f"{_part(month)}.parquet" if version == 1 else f"{_part(month)}.v{version}.parquet"
        return self._dir(profile_id, symbol) / name

    def _latest_version(self, profile_id: str, symbol: str, month: str) -> int:
        """The highest stored version of the month, 0 for none."""
        folder = self._dir(profile_id, symbol)
        if not folder.is_dir():
            return 0
        pattern = re.compile(rf"^{re.escape(_part(month))}\.v([0-9]+)\.parquet$")
        found = [int(m.group(1)) for p in folder.iterdir() if (m := pattern.match(p.name))]
        best = max((n for n in found if n >= 2), default=0)
        return best or (1 if self.month_path(profile_id, symbol, month, 1).is_file() else 0)

    def latest(self, profile_id: str, symbol: str, month: str) -> StoredMonth | None:
        version = self._latest_version(profile_id, symbol, month)
        if version == 0:
            return None
        return StoredMonth(version, _read(self.month_path(profile_id, symbol, month, version)))

    def version(self, profile_id: str, symbol: str, month: str, version: int) -> StoredMonth | None:
        if version < 1:
            return None
        path = self.month_path(profile_id, symbol, month, version)
        return StoredMonth(version, _read(path)) if path.is_file() else None

    def profiles(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(p.name for p in self.root.iterdir() if p.is_dir() and _PART.match(p.name))

    def symbols(self, profile_id: str) -> list[str]:
        if not _PART.match(profile_id) or set(profile_id) == {"."}:
            return []
        folder = self.root / profile_id
        if not folder.is_dir():
            return []
        return sorted(
            p.name
            for p in folder.iterdir()
            if _PART.match(p.name) and (p / str(Timeframe.M1)).is_dir()
        )

    def months(self, profile_id: str, symbol: str) -> dict[str, int]:
        if not all(_PART.match(p) and set(p) != {"."} for p in (profile_id, symbol)):
            return {}
        folder = self._dir(profile_id, symbol)
        if not folder.is_dir():
            return {}
        found: dict[str, int] = {}
        for p in folder.iterdir():
            m = _MONTH_FILE.fullmatch(p.name)
            if m and p.is_file():
                version = int(m.group(2) or 1)
                found[m.group(1)] = max(found.get(m.group(1), 0), version)
        return dict(sorted(found.items()))

    def columns(self, profile_id: str, symbol: str, month: str, version: int) -> pa.Table:
        path = self.month_path(profile_id, symbol, month, version)
        return pq.read_table(path, columns=list(SCHEMA.names[:5]), schema=SCHEMA)

    def add(self, profile_id: str, symbol: str, month: str, bars: list[Bar]) -> int:
        if not bars:
            raise ValueError("no bars to cache")
        folder = self._dir(profile_id, symbol)
        folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{_part(month)}.", suffix=".tmp", dir=folder)
        os.close(fd)
        try:
            pq.write_table(_table(bars), tmp)
            version = self._latest_version(profile_id, symbol, month) + 1
            while True:
                try:
                    os.link(tmp, self.month_path(profile_id, symbol, month, version))
                    return version
                except FileExistsError:
                    version += 1
        finally:
            Path(tmp).unlink(missing_ok=True)


def _read(path: Path) -> list[Bar]:
    table = pq.read_table(path, schema=SCHEMA)
    times = table.column("time").cast(pa.int64()).to_pylist()
    cols = [table.column(n).to_pylist() for n in SCHEMA.names[1:]]
    return [
        Bar(from_ms(t), o, h, lo, c, v, s)
        for t, o, h, lo, c, v, s in zip(times, *cols, strict=True)
    ]


def _table(bars: list[Bar]) -> pa.Table:
    return pa.table(
        [
            pa.array([to_ms(b.time_utc) for b in bars], SCHEMA.field("time").type),
            pa.array([b.open for b in bars], pa.float64()),
            pa.array([b.high for b in bars], pa.float64()),
            pa.array([b.low for b in bars], pa.float64()),
            pa.array([b.close for b in bars], pa.float64()),
            pa.array([b.tick_volume for b in bars], pa.int64()),
            pa.array([b.spread for b in bars], pa.int64()),
        ],
        schema=SCHEMA,
    )
