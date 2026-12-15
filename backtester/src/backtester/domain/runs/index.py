"""What the run index holds about a run, and a strategy's tier (B1-run-store AC-28, AC-35,
AC-37, AC-54, AC-55)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from backtester.domain.runs.record import record_sha256
from backtester.domain.runs.summary import run_mode, run_status

DEFAULT_TIER_N = 10


class NotIndexable(Exception):
    """The record lacks a key the index row needs (AC-54); the text names it."""


@dataclass(frozen=True)
class IndexRow:
    run_id: str
    created_utc: str
    type: str
    name: str
    symbol: str
    timeframe: str
    first_day: str
    last_day: str
    requester: str
    record_sha256: str
    trades: int
    net_usd: float
    run_mode: str = "backtest"
    run_status: str = "done"
    replay_of: str | None = None  # the run a replay replays (B3-drift-check AC-19)


def _need(source: object, file: str, *path: str) -> object:
    node = source
    for key in path:
        if not isinstance(node, dict) or key not in node:
            raise NotIndexable(f"{file} lacks {'.'.join(path)}")
        node = node[key]
    return node


_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _day(record: dict, *path: str) -> str:
    value = str(_need(record, "record.json", *path))
    try:
        if not _DAY.match(value):
            raise ValueError
        date.fromisoformat(value)
    except ValueError:
        raise NotIndexable(f"record.json {'.'.join(path)} is not a YYYY-MM-DD day") from None
    return value


def _created(record: dict) -> str:
    value = str(_need(record, "record.json", "created_utc"))
    try:
        datetime.fromisoformat(value)
    except ValueError:
        raise NotIndexable("record.json created_utc is not a time") from None
    return value


def _replay_of(record: dict) -> str | None:
    replay = record.get("replay")
    run_id = replay.get("run_id") if isinstance(replay, dict) else None
    return run_id if isinstance(run_id, str) else None


def index_row(run_id: str, record: dict, metrics: dict) -> IndexRow:
    """The row of a run; requester `admin` and name `""` when a record from before B1-run-store
    lacks them, and the hash AC-13 gives for the record."""
    strategy = record.get("strategy")
    name = strategy.get("name") if isinstance(strategy, dict) else None
    return IndexRow(
        run_id=run_id,
        created_utc=_created(record),
        type=str(_need(record, "record.json", "strategy", "type")),
        name=name or "",
        symbol=str(_need(record, "record.json", "instrument", "symbol")),
        timeframe=str(_need(record, "record.json", "timeframe")),
        first_day=_day(record, "period", "from"),
        last_day=_day(record, "period", "to"),
        requester=str(record.get("requester") or "admin"),
        record_sha256=record_sha256(record),
        trades=int(_need(metrics, "metrics.json", "trades")),  # type: ignore[call-overload]
        net_usd=float(_need(metrics, "metrics.json", "net_usd")),  # type: ignore[arg-type]
        run_mode=run_mode(record),
        run_status=run_status(record),
        replay_of=_replay_of(record),
    )


def tier(count: int, n: int) -> Literal["untested", "rare", "popular"]:
    """`untested` at 0, `rare` from 1 to `n`, `popular` above (AC-37)."""
    if count <= 0:
        return "untested"
    return "rare" if count <= n else "popular"
