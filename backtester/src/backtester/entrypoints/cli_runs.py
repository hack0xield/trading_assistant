"""`bt runs` (list, `reindex`) and `bt tiers` (B1-run-store AC-28–AC-39, AC-51–AC-55).

No command here deletes a run folder (AC-51): `reindex` writes only the `runs` table.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import TextIO
from zoneinfo import ZoneInfo

from backtester.adapters.mt5.client import clean
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.market.broker import format_time
from backtester.domain.runs.index import DEFAULT_TIER_N, IndexRow, NotIndexable, index_row, tier

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_STRATEGY = re.compile(r"^[^/\s]+/[^/\s]+$")
_TIER_N = re.compile(r"^[1-9][0-9]*$")
MAX_LIMIT = 500


class UsageError(Exception):
    """A command-line value or env var that is wrong; `bt` exits 2 with this one line."""


@dataclass(frozen=True)
class RunsContext:
    out: TextIO
    zone: ZoneInfo | None
    db_path: Path
    runs_dir: Path
    strategies_dir: Path
    base_url: str | None = None


def add_parser(groups: argparse._SubParsersAction) -> None:
    runs = groups.add_parser("runs", help="list the indexed runs, or rebuild the index")
    commands = runs.add_subparsers(dest="command")
    commands.add_parser("reindex", help="make the index match the run folders")
    runs.add_argument("--type", dest="type", help="strategy type")
    runs.add_argument("--strategy", help="<type>/<name>, name - for none")
    runs.add_argument("--symbol")
    runs.add_argument("--requester")
    runs.add_argument("--from", dest="from_day", help="runs whose period reaches this day")
    runs.add_argument("--to", dest="to_day", help="runs whose period starts by this day")
    runs.add_argument("--limit", type=int, default=50, help="at most 500 (default 50)")
    groups.add_parser("tiers", help="list each strategy with its run count and tier")


def _day(option: str, value: str | None) -> str | None:
    if value is None:
        return None
    try:
        if not _DAY.match(value):
            raise ValueError
        date.fromisoformat(value)
    except ValueError:
        raise UsageError(f"{option} must be YYYY-MM-DD") from None
    return value


def _line(row: IndexRow, ctx: RunsContext) -> str:
    try:
        created = format_time(datetime.fromisoformat(row.created_utc), ctx.zone)
    except ValueError:
        created = clean(row.created_utc)
    link = f"  {ctx.base_url}/runs/{row.run_id}" if ctx.base_url else ""
    return (
        f"{row.run_id}  {created}  {clean(row.type)}/{clean(row.name) or '-'}  "
        f"{clean(row.symbol)} {clean(row.timeframe)}  "
        f"{clean(row.first_day)}..{clean(row.last_day)}  "
        f"{clean(row.requester)}  trades {row.trades}  net {row.net_usd:.2f} USD{link}"
    )


def _check_limit(limit: int) -> None:
    if not 1 <= limit <= MAX_LIMIT:
        raise UsageError(f"--limit must be 1..{MAX_LIMIT}")


def _list(args: argparse.Namespace, ctx: RunsContext) -> int:
    from_day, to_day = _day("--from", args.from_day), _day("--to", args.to_day)
    type_, name = args.type, None
    if args.strategy is not None:
        if not _STRATEGY.match(args.strategy):
            raise UsageError("--strategy must be <type>/<name>")
        strategy_type, name = args.strategy.split("/")
        name = "" if name == "-" else name
        if type_ is not None and type_ != strategy_type:  # AC-30: every filter must match
            _check_limit(args.limit)
            print("no runs", file=ctx.out)
            return 0
        type_ = strategy_type
    _check_limit(args.limit)
    index = SqliteRunIndex(ctx.db_path)
    try:
        rows = index.find(type_, name, args.symbol, args.requester, from_day, to_day, args.limit)
    finally:
        index.close()
    if not rows:
        print("no runs", file=ctx.out)
        return 0
    if ctx.base_url is None:
        print("WEB_BASE_URL not set; no run links", file=sys.stderr, flush=True)
    for row in rows:
        print(_line(row, ctx), file=ctx.out)
    return 0


def _reindex(ctx: RunsContext) -> int:
    reader = RunReader(ctx.runs_dir)
    on_disk = set(reader.ids())
    index = SqliteRunIndex(ctx.db_path)
    try:
        known = index.ids()
        gone = known - on_disk
        index.drop(gone)
        added = skipped = 0
        for run_id in sorted(on_disk - known):
            try:
                index.add(index_row(run_id, reader.record(run_id), reader.metrics(run_id)))
                added += 1
            except (OSError, ValueError, TypeError, AttributeError, NotIndexable) as e:
                skipped += 1
                print(f"skipped {run_id}: {clean(str(e))}", file=sys.stderr, flush=True)
        total = len(index.ids())
    finally:
        index.close()
    print(f"indexed {total}, added {added}, dropped {len(gone)}, skipped {skipped}", file=ctx.out)
    return 0


def tier_n() -> int:
    value = os.environ.get("BT_TIER_N")
    if not value:
        return DEFAULT_TIER_N
    if not _TIER_N.fullmatch(value):
        raise UsageError("BT_TIER_N must be a positive integer")
    return int(value)


def config_names(root: Path) -> set[tuple[str, str]]:
    """(type, name) of every `<root>/<type>/<name>.json`."""
    found = set()
    if root.is_dir():
        for path in root.glob("*/*.json"):
            found.add((path.parent.name, path.stem))
    return found


def _tiers(ctx: RunsContext) -> int:
    n = tier_n()
    index = SqliteRunIndex(ctx.db_path)
    try:
        counts = index.counts()
    finally:
        index.close()
    for type_, name in sorted(config_names(ctx.strategies_dir) | set(counts)):
        count = counts.get((type_, name), 0)
        valid = "validated" if count >= 1 else "not validated"
        print(
            f"{clean(type_)}/{clean(name) or '-'}  runs {count}  {tier(count, n)}  {valid}",
            file=ctx.out,
        )
    return 0


def run(args: argparse.Namespace, ctx: RunsContext) -> int:
    if args.group == "tiers":
        return _tiers(ctx)
    if args.command == "reindex":
        return _reindex(ctx)
    return _list(args, ctx)
