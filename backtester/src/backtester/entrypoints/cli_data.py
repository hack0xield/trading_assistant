"""`bt data`: import and list dataset versions (B1-reference-data AC-3, AC-5–AC-20), and
re-download M1 months (B1-market-data AC-8, AC-10–AC-13).

No command here changes or deletes a stored dataset version (AC-14) or month version
(B1-market-data AC-14).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, TextIO
from zoneinfo import ZoneInfo

from backtester.adapters.mt5.client import BridgeClient, Mt5, clean
from backtester.adapters.mt5.profiles import load_profiles
from backtester.adapters.mt5.terminal import BadBar, Mt5Terminal
from backtester.adapters.sources.cme_pdf import pdf_lines
from backtester.adapters.storage.catalog import SqliteCatalog
from backtester.adapters.storage.dataset_files import FileFormatError, read_records
from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.adapters.storage.price_cache import ParquetPriceCache
from backtester.app.datasets import (
    GLOBAL,
    ImportOutcome,
    ProfileNotFound,
    account_profile,
    import_rows,
)
from backtester.app.infer_calendar import CALENDAR, infer_calendar
from backtester.app.market_data import is_ended
from backtester.app.ports import VersionInfo
from backtester.app.refetch import refetch
from backtester.app.specs import SPECS, AccountMismatch, check_account, snapshot_specs
from backtester.domain.market.broker import BrokerProfile, format_time
from backtester.domain.market.timeframe import Timeframe, period_bounds
from backtester.domain.refdata.cme_margins import margin_rows
from backtester.domain.refdata.definition import (
    DatasetDefinition,
    DefinitionError,
    parse_definition,
)
from backtester.domain.refdata.rows import RowErrors, check_rows

MAX_BYTES = 200_000_000  # AC-10: 200 MB, 1 MB = 1,000,000 bytes
_MONTH = re.compile(r"^(?!0000)[0-9]{4}-(0[1-9]|1[0-2])$")  # B1-market-data plan 1.13
CHUNK = 1 << 20


class DataError(Exception):
    """A `bt data` command can't go on; each line of the text is printed (AC-8)."""


class TooLarge(Exception):
    def __init__(self, size: int) -> None:
        super().__init__(f"file too large: {megabytes(size)} MB > 200 MB")
        self.size = size


def megabytes(size: int) -> str:
    """Bytes as MB with one decimal, rounded up (AC-10)."""
    tenths = -(-size // 100_000)
    return f"{tenths // 10}.{tenths % 10}"


def read_capped(stream: BinaryIO, limit: int = MAX_BYTES) -> bytes:
    """The stream's bytes; past `limit` it keeps nothing and counts to the end, raising
    `TooLarge` with the exact size (AC-10)."""
    kept = bytearray()
    size = 0
    while chunk := stream.read(CHUNK):
        size += len(chunk)
        if size <= limit:
            kept += chunk
        elif kept:
            kept = bytearray()
    if size > limit:
        raise TooLarge(size)
    return bytes(kept)


def definitions_dir() -> Path:
    return Path(os.environ.get("BT_DEFINITIONS_DIR") or "datasets")


def datasets_dir() -> Path:
    return Path(os.environ.get("BT_DATASETS_DIR") or "data/datasets")


def load_definitions(directory: Path) -> dict[str, DatasetDefinition]:
    """Every `*.json` definition in `directory`, by name; one bad file stops the command (AC-3)."""
    found: dict[str, DatasetDefinition] = {}
    files = sorted(directory.glob("*.json")) if directory.is_dir() else []
    for path in files:
        try:
            data = json.loads(path.read_bytes().decode("utf-8"))
            d = parse_definition(data, path.name)
        except (OSError, UnicodeDecodeError, ValueError) as e:
            reason = f"not a readable JSON file: {e}"
            raise DataError(f"bad dataset definition {clean(path.name)}: {clean(reason)}") from e
        except DefinitionError as e:
            raise DataError(f"bad dataset definition {clean(path.name)}: {clean(e.reason)}") from e
        found[d.name] = d
    return found


def add_parser(groups: argparse._SubParsersAction) -> None:
    data = groups.add_parser("data", help="import and list reference dataset versions")
    commands = data.add_subparsers(dest="command", required=True)
    imp = commands.add_parser(
        "import", help="store a CSV or Parquet file as the dataset's next version"
    )
    imp.add_argument("dataset", help="dataset name, from datasets/<name>.json")
    imp.add_argument("file", help="CSV or Parquet file, or - for stdin")
    imp.add_argument("--profile", help="broker profile ID for a broker dataset")
    lst = commands.add_parser("list", help="show the latest version of each dataset")
    lst.add_argument("dataset", nargs="?", help="show every version of this dataset")
    commands.add_parser(
        "infer-calendar",
        help="build the trading calendar of the account's profile from cached M1 bars",
    )
    commands.add_parser(
        "snapshot-specs",
        help="store the terminal's instrument specs for the account's profile if they changed",
    )
    convert = commands.add_parser(
        "convert", help="turn a source file into a CSV that `bt data import` reads"
    )
    kinds = convert.add_subparsers(dest="kind", required=True)
    cme = kinds.add_parser("cme-margins", help="CME margin PDFs into the cme_margins CSV")
    cme.add_argument("pdfs", nargs="+", metavar="pdf", help="CME margin PDF files")
    refetch_cmd = commands.add_parser(
        "refetch",
        help="<symbol> --from <YYYY-MM> --to <YYYY-MM>: download ended M1 months again and "
        "store a new version of each one that changed",
    )
    refetch_cmd.add_argument("symbol", help="plain symbol of the account's broker profile")
    refetch_cmd.add_argument(
        "--from", dest="from_month", required=True, help="first month, YYYY-MM"
    )
    refetch_cmd.add_argument("--to", dest="to_month", required=True, help="last month, YYYY-MM")


@dataclass(frozen=True)
class DataContext:
    """What `bt data` gets from the composition root in `cli`."""

    now: Callable[[], datetime]
    out: TextIO
    stdin: BinaryIO
    zone: ZoneInfo | None
    brokers: Path
    db_path: Path
    bridge_url: str
    cache_dir: Path


def convert_cme_margins(args: argparse.Namespace, out: TextIO) -> int:
    """`bt data convert cme-margins` (AC-36, AC-38): the CSV is printed only when every file
    gave a row."""
    rows: list[dict] = []
    for path in args.pdfs:
        try:
            found = margin_rows(pdf_lines(path))
        except Exception as e:  # pypdf raises many types on a bad file
            raise DataError(f"{clean(path)}: cannot read: {clean(str(e))}") from e
        if not found:
            raise DataError(f"{clean(path)}: no CME margin rows found")
        rows += found
    rows = sorted({(r["product"], r["valid_from"], r["margin"]) for r in rows})
    print("product,valid_from,margin", file=out)
    for product, valid_from, margin in rows:
        print(f"{product},{valid_from},{margin}", file=out)
    out.flush()
    return 0


def run(args: argparse.Namespace, ctx: DataContext) -> int:
    if args.command == "convert":
        return convert_cme_margins(args, ctx.out)
    definitions = load_definitions(definitions_dir())
    store = FileDatasetStore(datasets_dir())
    if args.command == "import":
        return _import(args, ctx, definitions, store)
    if args.command == "snapshot-specs":
        return _snapshot_specs(ctx, definitions, store)
    if args.command == "infer-calendar":
        return _infer_calendar(ctx, definitions, store)
    if args.command == "refetch":
        return _refetch(args, ctx)
    return _list(args, ctx, definitions, store)


def _definition(definitions: dict[str, DatasetDefinition], name: str) -> DatasetDefinition:
    d = definitions.get(name)
    if d is None:
        known = ", ".join(sorted(definitions)) or "none"
        raise DataError(f"unknown dataset: {clean(name)}; known: {known}")
    return d


def account_from_env() -> tuple[int, str]:
    """The target's account: `MT5_LOGIN` and `MT5_SERVER`."""
    login = os.environ.get("MT5_LOGIN") or ""
    server = os.environ.get("MT5_SERVER") or ""
    if not login or not server:
        raise DataError("MT5_LOGIN and MT5_SERVER must be set")
    if not re.fullmatch(r"[0-9]+", login):
        raise DataError("MT5_LOGIN must be a number")
    return int(login), server


def current_profile(ctx: DataContext) -> BrokerProfile:
    """The profile of the account in MT5_LOGIN and MT5_SERVER, found as `bt run` finds it,
    with no terminal request (AC-16, plan 1.9)."""
    login, server = account_from_env()
    catalog = SqliteCatalog(ctx.db_path)
    try:
        return account_profile(login, server, load_profiles(ctx.brokers), catalog, ctx.now())
    except ProfileNotFound as e:
        raise DataError(clean(str(e))) from e
    finally:
        catalog.close()


def _scope(args: argparse.Namespace, ctx: DataContext, d: DatasetDefinition) -> str:
    if d.scope == "global":
        if args.profile is not None:
            raise DataError(f"{d.name} is global; --profile does not apply")
        return GLOBAL
    if args.profile is not None:
        if args.profile not in {p.id for p in load_profiles(ctx.brokers)}:
            raise DataError(f"unknown broker profile: {clean(args.profile)}")
        return args.profile
    return current_profile(ctx).id


def _read_source(path: str, stdin: BinaryIO) -> tuple[str, bytes]:
    if path == "-":
        return "stdin", read_capped(stdin)
    name = Path(path).name
    try:
        with open(path, "rb") as f:
            return name, read_capped(f)
    except OSError as e:
        raise DataError(f"{clean(path)}: cannot read: {clean(e.strerror or str(e))}") from e


def _import(
    args: argparse.Namespace,
    ctx: DataContext,
    definitions: dict[str, DatasetDefinition],
    store: FileDatasetStore,
) -> int:
    d = _definition(definitions, args.dataset)
    if d.scope == "global" and args.profile is not None:
        raise DataError(f"{d.name} is global; --profile does not apply")
    try:
        source, data = _read_source(args.file, ctx.stdin)
    except TooLarge as e:
        raise DataError(str(e)) from e
    try:
        columns, records = read_records(data, source)
        rows = check_rows(columns, records, d, source)
    except FileFormatError as e:
        raise DataError(clean(str(e))) from e
    except RowErrors as e:
        raise DataError("\n".join(clean(line) for line in e.lines())) from e
    scope = _scope(args, ctx, d)
    outcome = import_rows(
        d, rows, source, hashlib.sha256(data).hexdigest(), scope, ctx.now(), store
    )
    _print_outcome(outcome, ctx)
    return 0


def _print_outcome(outcome: ImportOutcome, ctx: DataContext) -> None:
    """AC-5's line, or AC-11's when nothing changed."""
    info = outcome.info
    d = info.definition
    scope = info.scope
    if outcome.unchanged:
        print(f"unchanged: {d.name} v{info.number}", file=ctx.out, flush=True)
        return
    profile = "" if scope == GLOBAL else f" for {scope}"
    span = f"{_time(info.first_utc, ctx)} – {_time(info.last_utc, ctx)}"
    print(
        f"imported {d.name} v{info.number}{profile}: {info.rows} rows, {span}",
        file=ctx.out,
        flush=True,
    )


def _snapshot_specs(
    ctx: DataContext, definitions: dict[str, DatasetDefinition], store: FileDatasetStore
) -> int:
    """`bt data snapshot-specs`: 1 `account` and 1 `symbols` request (AC-34, spec 7.2)."""
    d = _definition(definitions, SPECS)
    login, server = account_from_env()
    profile = current_profile(ctx)
    terminal = _checked_terminal(ctx, profile, login, server)()
    now = ctx.now()
    try:
        outcome = snapshot_specs(profile, terminal, store, d, now)
    except RowErrors as e:
        raise DataError("\n".join(clean(line) for line in e.lines())) from e
    catalog = SqliteCatalog(ctx.db_path)
    try:
        catalog.snapshot_succeeded(profile.id, now)
    finally:
        catalog.close()
    _print_outcome(outcome, ctx)
    return 0


def _checked_terminal(
    ctx: DataContext, profile: BrokerProfile, login: int, server: str
) -> Callable[[], Mt5Terminal]:
    """The terminal, built and checked against the target's account on first need
    (ARCH-3.10, plan 1.9)."""
    checked: list[Mt5Terminal] = []

    def terminal() -> Mt5Terminal:
        if not checked:
            candidate = Mt5Terminal(Mt5(BridgeClient(ctx.bridge_url), profile))
            try:
                check_account(candidate, login, server)
            except AccountMismatch as e:
                raise DataError(clean(str(e))) from e
            checked.append(candidate)
        return checked[0]

    return terminal


def _progress(line: str) -> None:
    print(clean(line), file=sys.stderr, flush=True)


def _infer_calendar(
    ctx: DataContext, definitions: dict[str, DatasetDefinition], store: FileDatasetStore
) -> int:
    """`bt data infer-calendar` (AC-41, AC-53)."""
    d = _definition(definitions, CALENDAR)
    login, server = account_from_env()
    profile = current_profile(ctx)
    try:
        outcome = infer_calendar(
            profile,
            _checked_terminal(ctx, profile, login, server),
            ParquetPriceCache(ctx.cache_dir),
            store,
            d,
            ctx.now(),
            _progress,
            lambda t: _time(t, ctx),
        )
    except RowErrors as e:
        raise DataError("\n".join(clean(line) for line in e.lines())) from e
    if outcome is None:
        raise DataError(f"no M1 bars for any symbol of broker profile {profile.id}")
    _print_outcome(outcome, ctx)
    return 0


def _months(first: str, last: str, now: datetime) -> list[str]:
    """The ended months from `first` to `last`, oldest first, or DataError with AC-12's text."""
    for value in (first, last):
        if not _MONTH.match(value):
            raise DataError(f"bad month: {clean(value)}")
    if first > last:
        raise DataError("--from is after --to")
    months, key = [], first
    current = f"{now.year:04d}-{now.month:02d}"  # no later month has ended
    while key <= last and key <= current:
        if is_ended(Timeframe.M1, key, now):
            months.append(key)
        end = period_bounds(Timeframe.M1, key)[1]
        key = f"{end.year:04d}-{end.month:02d}"
    if not months:
        raise DataError(f"no ended month from {first} to {last}")
    return months


def _refetch(args: argparse.Namespace, ctx: DataContext) -> int:
    """`bt data refetch` (B1-market-data AC-8, AC-10–AC-13): every check before any bridge
    request; the account is checked before the first `bars`."""
    months = _months(args.from_month, args.to_month, ctx.now())
    login, server = account_from_env()
    profile = current_profile(ctx)
    if args.symbol not in profile.symbols:
        raise DataError(f"{clean(args.symbol)} is not in broker profile {profile.id}")
    try:
        refetch(
            profile.id,
            args.symbol,
            months,
            _checked_terminal(ctx, profile, login, server),
            ParquetPriceCache(ctx.cache_dir),
            lambda line: print(line, file=ctx.out, flush=True),
            _progress,
        )
    except BadBar as e:  # spec 6.11: that month is not stored
        when = format_time(e.time_utc, ctx.zone, seconds=False)
        raise DataError(f"bad bar from MT5: {e.symbol} {e.tf} {when}") from e
    return 0


def _time(t: datetime, ctx: DataContext) -> str:
    return format_time(t, ctx.zone)


def _line(info: VersionInfo, ctx: DataContext) -> str:
    """AC-18's line for one version, read with its own definition copy (AC-48)."""
    return (
        f"{info.name} {info.definition.kind} {info.scope} v{info.number}: {info.rows} rows, "
        f"{_time(info.first_utc, ctx)} – {_time(info.last_utc, ctx)}, "
        f"imported {_time(info.imported_utc, ctx)}"
    )


def _scopes(d: DatasetDefinition, ctx: DataContext, store: FileDatasetStore) -> list[str]:
    """`global`, or each profile with a version plus the current account's profile (AC-18)."""
    if d.scope == "global":
        return [GLOBAL]
    scopes = set(store.scopes(d.name))
    try:
        scopes.add(current_profile(ctx).id)
    except DataError:
        if not scopes:
            scopes.add("broker")
    return sorted(scopes)


def _list(
    args: argparse.Namespace,
    ctx: DataContext,
    definitions: dict[str, DatasetDefinition],
    store: FileDatasetStore,
) -> int:
    names = [_definition(definitions, args.dataset).name] if args.dataset else sorted(definitions)
    lines: list[str] = []
    for name in names:
        d = definitions[name]
        for scope in _scopes(d, ctx, store):
            versions = store.versions(name, scope)
            if not versions:
                lines.append(f"{name} {d.kind} {scope}: no versions")
            elif args.dataset:
                lines += [f"{_line(v, ctx)}, source {clean(v.source)}" for v in versions]
            else:
                lines.append(_line(versions[0], ctx))
    for line in lines:
        print(line, file=ctx.out, flush=True)
    return 0
