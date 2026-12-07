"""Run folders: `<root>/<run_id>/` with `record.json`, `metrics.json` and `trades.parquet` (AC-34).

A run is written into `<root>/.partial/<run_id>/` and renamed into place, so a folder under
`<root>` is always whole. On any error, Ctrl-C or SIGTERM the staging folder is removed
(plan 1.4); nothing reads `.partial/`.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from backtester.domain.execution.simulated import Trade
from backtester.domain.market.broker import to_ms

STAGING = ".partial"
TIME = pa.timestamp("ms", tz="UTC")
TRADES_SCHEMA = pa.schema(
    [
        ("direction", pa.string()),
        ("entry_time", TIME),
        ("entry_price", pa.float64()),
        ("exit_time", TIME),
        ("exit_price", pa.float64()),
        ("volume", pa.float64()),
        ("points", pa.float64()),
        ("usd", pa.float64()),
        ("exit_reason", pa.string()),
    ]
)


class RunExists(Exception):
    """A run folder with this ID already exists; it is never written into (AC-38)."""


def json_text(obj: object) -> str:
    """The one JSON form for run files, so equal content gives equal bytes (plan 1.7)."""
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def trades_table(trades: list[Trade]) -> pa.Table:
    return pa.table(
        [
            pa.array(["long" if t.direction == 1 else "short" for t in trades], pa.string()),
            pa.array([to_ms(t.entry_time) for t in trades], TIME),
            pa.array([t.entry_price for t in trades], pa.float64()),
            pa.array([to_ms(t.exit_time) for t in trades], TIME),
            pa.array([t.exit_price for t in trades], pa.float64()),
            pa.array([t.volume for t in trades], pa.float64()),
            pa.array([t.points for t in trades], pa.float64()),
            pa.array([t.usd for t in trades], pa.float64()),
            pa.array([t.exit_reason for t in trades], pa.string()),
        ],
        schema=TRADES_SCHEMA,
    )


class RunFiles:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write(self, run_id: str, record: dict, metrics: dict, trades: list[Trade]) -> str:
        final = self.root / run_id
        if final.exists():
            raise RunExists(f"run folder {final} already exists")
        staging = self.root / STAGING / run_id
        staging.parent.mkdir(parents=True, exist_ok=True)
        staging.mkdir()
        try:
            (staging / "record.json").write_text(json_text(record), encoding="utf-8")
            (staging / "metrics.json").write_text(json_text(metrics), encoding="utf-8")
            pq.write_table(trades_table(trades), staging / "trades.parquet")
            if final.exists():
                raise RunExists(f"run folder {final} already exists")
            os.rename(staging, final)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return str(final)
