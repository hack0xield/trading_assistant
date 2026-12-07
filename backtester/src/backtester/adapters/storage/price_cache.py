"""The Parquet price cache: `<root>/<profile>/<symbol>/<tf>/<period>.parquet` (AC-17, AC-21)."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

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


def _part(text: str) -> str:
    if not _PART.match(text) or set(text) == {"."}:
        raise ValueError(f"not a cache path part: {text!r}")
    return text


class ParquetPriceCache:
    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, profile_id: str, symbol: str, tf: Timeframe, period: str) -> Path:
        parts = [_part(p) for p in (profile_id, symbol, str(tf), period)]
        return self.root.joinpath(*parts[:3], f"{parts[3]}.parquet")

    def read(self, profile_id: str, symbol: str, tf: Timeframe, period: str) -> list[Bar] | None:
        path = self.path(profile_id, symbol, tf, period)
        if not path.is_file():
            return None
        table = pq.read_table(path, schema=SCHEMA)
        times = table.column("time").cast(pa.int64()).to_pylist()
        cols = [table.column(n).to_pylist() for n in SCHEMA.names[1:]]
        return [
            Bar(from_ms(t), o, h, lo, c, v, s)
            for t, o, h, lo, c, v, s in zip(times, *cols, strict=True)
        ]

    def write(
        self, profile_id: str, symbol: str, tf: Timeframe, period: str, bars: list[Bar]
    ) -> None:
        """Writes a temporary file in the same folder, then renames it into place."""
        if not bars:
            raise ValueError("no bars to cache")
        path = self.path(profile_id, symbol, tf, period)
        path.parent.mkdir(parents=True, exist_ok=True)
        table = pa.table(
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
        fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        os.close(fd)
        try:
            pq.write_table(table, tmp)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
