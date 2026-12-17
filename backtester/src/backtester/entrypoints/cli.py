"""The `bt` command line. Composition root: settings, adapters and commands are wired here."""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sys
import time
import unicodedata
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import BinaryIO, TextIO
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from backtester.adapters.mt5 import checks, depth
from backtester.adapters.mt5.client import BridgeClient, Mt5, Mt5Error, clean
from backtester.adapters.mt5.profiles import (
    ProfileError,
    find_profile,
    load_profiles,
)
from backtester.adapters.mt5.terminal import BadBar
from backtester.adapters.storage.configs import ConfigStore
from backtester.adapters.storage.memory_holds import SqliteMemoryBudget
from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.ulid import is_run_id, new_run_id
from backtester.app.backtest import FILL_MODEL, RunError, RunRequest, RunResult, ShortHistory
from backtester.app.engine import ENGINE_VERSION, StrategyFailed
from backtester.domain.market.broker import format_time
from backtester.domain.market.quality import quality_line
from backtester.domain.runs.memory import memory_warning
from backtester.domain.runs.origin import config_origin, rerun_origin
from backtester.domain.runs.record import SetError, apply_sets, pins_from_record, version_changes
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import (
    CONFIG_NAME,
    ConfigError,
    ParsedConfig,
    UnknownType,
    parse_config,
    rerun_config,
)
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.entrypoints import cli_data, cli_live, cli_runs, new_type, run_exec
from backtester.entrypoints.cli_runs import UsageError

SIGTERM_EXIT = 143
SHORT_HISTORY_EXIT = 3


settings = run_exec.settings
_env_path = run_exec.env_path
_db_path = run_exec.db_path


class SettingsError(Exception):
    """An env var or argument `bt` reads is unusable. One line of text."""


def display_zone() -> ZoneInfo | None:
    """The zone of `BT_TIMEZONE` for times shown to people; None (UTC) when unset (AC-40, AC-41)."""
    name = os.environ.get("BT_TIMEZONE") or ""
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as e:
        raise SettingsError(f"unknown time zone in BT_TIMEZONE: {clean(name)}") from e


def _error_zone() -> ZoneInfo | None:
    try:
        return display_zone()
    except SettingsError:
        return None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bt", description="Trading assistant backtester.")
    groups = parser.add_subparsers(dest="group", required=True)
    run = groups.add_parser("run", help="run a strategy config on cached bars and store the run")
    run.add_argument("config", help="strategy config, strategies/<type>/<name>.json")
    run.add_argument(
        "--from",
        dest="from_day",
        help="first broker day, YYYY-MM-DD (default: the config's period)",
    )
    run.add_argument(
        "--to", dest="to_day", help="last broker day, YYYY-MM-DD (default: the config's period)"
    )
    run.add_argument("--seed", type=int, default=0, help="seed of the strategy's rng (default 0)")
    run.add_argument(
        "--accept-short-history",
        action="store_true",
        help="run from the symbol's history start when --from is before it, instead of "
        "stopping with exit code 3",
    )
    run.add_argument(
        "--requester",
        default="admin",
        help="who asked for the run, [a-z0-9_-]{1,64} (default admin)",
    )
    rerun = groups.add_parser("rerun", help="run a stored run's config again and store the result")
    rerun.add_argument("run_id", help="the run to repeat")
    rerun.add_argument(
        "--set",
        dest="sets",
        action="append",
        default=[],
        metavar="FIELD=VALUE",
        help="change a field of the stored config, a.b.c=<JSON or text>; repeatable",
    )
    rerun.add_argument("--from", dest="from_day", help="first broker day (default: the run's)")
    rerun.add_argument("--to", dest="to_day", help="last broker day (default: the run's)")
    rerun.add_argument("--seed", type=int, help="seed of the strategy's rng (default: the run's)")
    rerun.add_argument("--accept-short-history", action="store_true", help="as for bt run")
    rerun.add_argument("--requester", default="admin", help="who asked, [a-z0-9_-]{1,64}")
    cli_runs.add_parser(groups)
    mt5 = groups.add_parser("mt5", help="check the MT5 terminal, bridge and broker")
    commands = mt5.add_subparsers(dest="command", required=True)
    smoke = commands.add_parser(
        "smoke", help="read account, bars and ticks, open and close a demo order"
    )
    smoke.add_argument("--symbol", default="EURUSD", help="plain symbol (default EURUSD)")
    commands.add_parser("info", help="show the account and check the broker profile")
    commands.add_parser(
        "depth", help="show how far back each symbol and timeframe goes, and its gaps"
    )
    cli_data.add_parser(groups)
    cli_live.add_parser(groups)
    created = groups.add_parser(
        "new-type", help="write a strategy type built from the shared parts, in a source checkout"
    )
    created.add_argument("name", help="type id, ^[a-z][a-z0-9_]*$, at most 40 characters")
    return parser


# bt run


_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REQUESTER = re.compile(r"^[a-z0-9_-]{1,64}$")


def _day(value: str) -> date:
    try:
        if not _DAY.match(value):
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        raise SettingsError(f"bad date: {clean(value)}") from None


def _read_config(
    path: str, types: Mapping[str, type[Strategy]], *, live: bool = False
) -> tuple[object, ParsedConfig]:
    """The file's JSON and its config, params and type, or SettingsError naming the file and
    the field (B1-strategy-sdk AC-2–AC-4); `live` as `parse_config` takes it."""
    name = clean(path)
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise SettingsError(f"{name}: not a readable JSON file: {e}") from e
    try:
        return data, parse_config(data, types, live=live)
    except ConfigError as e:
        raise SettingsError(f"{name}: {e.field}: {e.message}") from e
    except UnknownType as e:
        raise SettingsError(str(e)) from e


def _account() -> tuple[int, str]:
    return cli_data.account_from_env()


def _web_base_url() -> str | None:
    """`WEB_BASE_URL` without trailing `/`, or None when unset or empty (B1-minimal-chart AC-8,
    AC-9)."""
    value = os.environ.get("WEB_BASE_URL") or ""
    if not value:
        return None
    bad = not value.startswith(("http://", "https://")) or any(
        ch.isspace() or unicodedata.category(ch).startswith("C") for ch in value
    )
    if bad:
        raise SettingsError(f"bad WEB_BASE_URL: {clean(value)}")
    return value.rstrip("/")


def _escape(ch: str) -> str:
    code = ord(ch)
    return f"\\x{code:02x}" if code <= 0xFF else f"\\u{code:04x}"


def _memory_limit() -> int | None:
    """`RUN_MEMORY_MIB` as a whole number, or None with a notice when unset or empty
    (B1-run-memory-warning AC-4, AC-5)."""
    value = os.environ.get("RUN_MEMORY_MIB") or ""
    if not value:
        print("RUN_MEMORY_MIB not set; no memory check", file=sys.stderr, flush=True)
        return None
    if not re.fullmatch(r"[1-9][0-9]*", value):
        # Every `C*` character, since `clean` drops them all and `1<U+200B>2` would show as `12`.
        escaped = "".join(_escape(ch) if unicodedata.category(ch)[0] == "C" else ch for ch in value)
        raise SettingsError(f"bad RUN_MEMORY_MIB: {escaped}")
    return int(value)


@contextmanager
def _sigterm_exits() -> Iterator[None]:
    """SIGTERM ends the run like Ctrl-C, so a half-written run is removed (AC-38)."""

    def stop(signum: int, frame: object) -> None:
        raise SystemExit(SIGTERM_EXIT)

    old = signal.signal(signal.SIGTERM, stop)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, old)


def _summary(result: RunResult, zone: ZoneInfo | None, rerun_of: str | None = None) -> list[str]:
    """The run summary in the order of AC-39; times by plan 1.6."""

    def local(t: datetime) -> str:
        return format_time(t, zone, seconds=False)

    m, c = result.metrics, result.counts

    def num(value: float | None, digits: int = 2) -> str:
        return "-" if value is None else f"{value:.{digits}f}"

    win_rate = "-" if m.win_rate is None else f"{m.win_rate * 100:.2f} %"
    worst = "-" if m.worst_day is None else f"{m.worst_day['day']} {m.worst_day['usd']:.2f} USD"
    after = result.to_day + timedelta(days=1)
    again = [] if rerun_of is None else [f"rerun of: {rerun_of}"]
    held = []
    if result.positions is not None:  # hedging runs only (B1-independent-positions AC-29)
        count, risk = result.positions
        peak = "—" if risk is None else f"{risk:.2f}"
        held = [f"positions: max open {count}, peak open risk {peak} USD"]
    return [
        f"times: {zone.key if zone else 'UTC'}",
        f"run: {result.run_id}",
        *again,
        f"strategy: {result.strategy_type} {result.strategy_version}",
        f"symbol: {result.symbol} {' '.join(result.timeframes)}",  # B1-strategy-sdk AC-26
        f"period: {result.from_day.isoformat()} 00:00 server .. {after.isoformat()} 00:00 server",
        f"period: {local(result.start_utc)} .. {local(result.end_utc)}",
        f"bars: {result.bar_count}, first {local(result.first_bar_utc)}, "
        f"last {local(result.last_bar_utc)}",
        f"trades: {m.trades}, wins {m.wins}, losses {m.losses}, win rate {win_rate}",
        f"net: {m.net_points:.1f} points, {m.net_usd:.2f} USD; "
        f"gross profit {m.gross_profit_usd:.2f} USD, gross loss {m.gross_loss_usd:.2f} USD",
        f"profit factor: {num(m.profit_factor)}; expectancy: {num(m.expectancy_usd)} USD, "
        f"{num(m.expectancy_points, 1)} points per trade",
        f"average R: {num(m.avg_r)} over {m.r_trades} trades",
        f"balance: {m.starting_balance:.2f} -> {m.final_balance:.2f} USD",
        f"max drawdown: {m.max_drawdown_points:.1f} points, {m.max_drawdown_usd:.2f} USD, "
        f"{m.max_drawdown_pct:.2f} %",
        f"max consecutive losses: {m.max_consecutive_losses}",
        f"worst day: {worst}",
        f"orders: {c.placed} placed, {c.filled} filled, {c.cancelled} cancelled, "
        f"{c.expired} expired, {c.rejected} rejected; signals: {c.signals}; "
        f"ambiguous trades: {c.ambiguous}",  # B1-execution AC-57
        f"costs: commission {m.commission_usd:.2f} USD, swap {m.swap_usd:.2f} USD",
        *held,
        f"folder: {result.folder}",
    ]


def _bound(value: str | None, period: date | None, option: str) -> date:
    """A command-line bound, else the config's period (B1-strategy-sdk AC-5, AC-6)."""
    if value is not None:
        return _day(value)
    if period is None:
        raise SettingsError(f"no {option}: give it on the command line or in the config's period")
    return period


def _run(
    args: argparse.Namespace,
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    out: TextIO,
    types: Mapping[str, type[Strategy]],
) -> int:
    """`bt run`: every check that needs no bridge first (AC-3, AC-4, AC-6, AC-9, AC-41)."""
    if not _REQUESTER.fullmatch(args.requester):
        raise UsageError("--requester must match [a-z0-9_-]{1,64}")
    zone = display_zone()
    data, parsed = _read_config(args.config, types)
    name = Path(args.config).name.removesuffix(".json")
    period = parsed.config.period
    first = _bound(args.from_day, period.first if period else None, "--from")
    last = _bound(args.to_day, period.last if period else None, "--to")
    if first > last:
        raise SettingsError("--from is after --to")
    login, server = _account()
    request = RunRequest(
        parsed.config,
        parsed.params,
        parsed.strategy,
        first,
        last,
        args.seed,
        login,
        server,
        args.accept_short_history,
        name=name,
        requester=args.requester,
        origin=config_origin(name, data, types),
    )
    return _execute(request, now, sleep, out, zone)


def _execute(
    request: RunRequest,
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    out: TextIO,
    zone: ZoneInfo | None,
) -> int:
    """The part `bt run` and `bt rerun` share: run, store, index and print. `bt` always computes;
    it passes no `reuse` (B4-jobs spec 3.6)."""
    memory_limit = _memory_limit()
    base_url = _web_base_url()
    run_id = new_run_id()

    def progress(line: str) -> None:
        print(clean(line), file=sys.stderr, flush=True)

    budget = None if memory_limit is None else SqliteMemoryBudget(_db_path(), now, sleep)
    hold_id = f"bt-{run_id}"

    def admit(estimate: int, n: int) -> None:
        assert memory_limit is not None and budget is not None
        warning = memory_warning(estimate, n, memory_limit)
        if warning is not None:  # B1-run-memory-warning AC-8
            progress(warning)
        budget.acquire(hold_id, estimate, memory_limit, progress)  # B4-jobs AC-17, AC-21

    try:
        with _sigterm_exits():
            result = run_exec.execute(
                request,
                admit=None if budget is None else admit,
                loaded=None,
                reuse=None,
                progress=progress,
                zone=zone,
                now=now,
                run_id=run_id,
            )
    finally:
        if budget is not None:  # also on SIGTERM and errors (AC-18)
            budget.release(hold_id)
            budget.close()
    if not isinstance(result, RunResult):
        raise AssertionError("bt never reuses a run")
    run_exec.add_to_index(result.run_id)
    line = quality_line(result.quality, lambda t: format_time(t, zone, seconds=False))
    if line is not None:  # B1-market-data AC-31
        print(line, file=sys.stderr, flush=True)
    for line in _summary(result, zone, request.rerun_of):
        print(line, file=out, flush=True)
    if base_url is None:
        print("WEB_BASE_URL not set; no run link", file=sys.stderr, flush=True)
    else:
        print(f"link: {base_url}/runs/{result.run_id}", file=out, flush=True)
    return 0


def _rerun_base(record: dict, types: Mapping[str, type[Strategy]]) -> dict | None:
    """The origin of a rerun of `record`: its strategy's config as the image's `strategies/` and
    the saved ones give it now (run-origin-2026-12-13 AC-2, AC-3, 1.4). None when the record
    names no known type: the run is still made from the record."""
    strategy = record.get("strategy")
    if not isinstance(strategy, dict) or strategy.get("type") not in types:
        return None
    store = ConfigStore(
        Path("strategies"), _env_path("BT_SAVED_STRATEGIES_DIR", "data/saved-strategies")
    )

    def read(name: str) -> object | None:
        path = store.path(strategy["type"], name) if re.fullmatch(CONFIG_NAME, name) else None
        try:
            return None if path is None else json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            return None

    return rerun_origin(record, read, types)


def _rerun(
    args: argparse.Namespace,
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    out: TextIO,
    types: Mapping[str, type[Strategy]],
) -> int:
    """`bt rerun`: the stored run's config, period, seed and name, with the changes named, on
    the versions it read where they are still stored (B1-run-store AC-16–AC-27, D-3)."""
    if not _REQUESTER.fullmatch(args.requester):
        raise UsageError("--requester must match [a-z0-9_-]{1,64}")
    run_id = args.run_id
    reader = RunReader(_env_path("BT_RUNS_DIR", "runs"))
    if not is_run_id(run_id) or not reader.exists(run_id):
        raise UsageError(f"no run {clean(run_id)}")
    try:
        record = reader.record(run_id)
        config = rerun_config(record)  # before --set, so it can name a bar Costs field (AC-53)
        period = record["period"]
        stored_from, stored_to = period["from"], period["to"]
        seed = record["seed"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise SettingsError(f"run {run_id}: record.json is not usable: {clean(str(e))}") from e
    if type(seed) is not int:  # 6.11: a hand-edited record fails in one line
        raise SettingsError(f"run {run_id}: record.json is not usable: seed is not an integer")
    try:
        config = apply_sets(config, args.sets, run_id)
    except SetError as e:
        raise UsageError(str(e)) from e
    zone = display_zone()
    try:
        parsed = parse_config(config, types)
    except ConfigError as e:
        raise SettingsError(f"run {run_id} config: {e.field}: {e.message}") from e
    except UnknownType as e:
        raise SettingsError(f"run {run_id} config: {e}") from e
    try:
        first = (
            _day(args.from_day) if args.from_day is not None else date.fromisoformat(stored_from)
        )
        last = _day(args.to_day) if args.to_day is not None else date.fromisoformat(stored_to)
    except (ValueError, TypeError) as e:
        raise SettingsError(
            f"run {run_id}: record.json is not usable: period: {clean(str(e))}"
        ) from e
    if first > last:
        raise SettingsError("--from is after --to")
    login, server = _account()
    current = {
        "engine_version": ENGINE_VERSION,
        "strategy_version": parsed.strategy.version,
        "fill_model_version": FILL_MODEL["version"],
        "app_version": os.environ.get("APP_VERSION") or "dev",
    }
    changes = version_changes(record, current)
    for line in changes:
        print(clean(line), file=sys.stderr, flush=True)
    strategy = record.get("strategy")
    request = RunRequest(
        parsed.config,
        parsed.params,
        parsed.strategy,
        first,
        last,
        seed if args.seed is None else args.seed,
        login,
        server,
        args.accept_short_history,
        name=(strategy.get("name") or "") if isinstance(strategy, dict) else "",
        requester=args.requester,
        rerun_of=run_id,
        pins=pins_from_record(record),
        warnings=tuple(changes),
        origin=_rerun_base(record, types),
    )
    return _execute(request, now, sleep, out, zone)


# bt mt5


def _mt5(
    args: argparse.Namespace,
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
    out: TextIO,
) -> int:
    url, brokers = settings()
    zone = display_zone()
    profiles = load_profiles(brokers)
    client = BridgeClient(url)
    server = str(client.call("account")["server"])
    profile = find_profile(profiles, server)
    mt5 = Mt5(client, profile)
    if args.command == "smoke":
        return checks.smoke(mt5, args.symbol, now, sleep, monotonic, out, zone)
    if args.command == "depth":
        return depth.depth(mt5, profile, now(), out, zone)
    return checks.info(mt5, profile, now, sleep, monotonic, out, zone)


def main(
    argv: list[str] | None = None,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    out: TextIO | None = None,
    stdin: BinaryIO | None = None,
    types: Mapping[str, type[Strategy]] = STRATEGY_TYPES,
) -> int:
    args = _parser().parse_args(argv)
    out = out or sys.stdout
    try:
        if args.group == "run":
            return _run(args, now, sleep, out, types)
        if args.group == "rerun":
            return _rerun(args, now, sleep, out, types)
        if args.group in ("runs", "tiers"):
            ctx = cli_runs.RunsContext(
                out=out,
                zone=display_zone(),
                db_path=_db_path(),
                runs_dir=_env_path("BT_RUNS_DIR", "runs"),
                strategies_dir=Path("strategies"),
                base_url=_web_base_url() if args.group == "runs" else None,
            )
            return cli_runs.run(args, ctx)
        if args.group == "data":
            url, brokers = settings()
            ctx = cli_data.DataContext(
                now=now,
                out=out,
                stdin=stdin or sys.stdin.buffer,
                zone=display_zone(),
                brokers=brokers,
                db_path=_db_path(),
                bridge_url=url,
                cache_dir=_env_path("BT_CACHE_DIR", "data/price-cache"),
            )
            return cli_data.run(args, ctx)
        if args.group == "live":
            url, brokers = settings()
            live_ctx = cli_live.LiveContext(
                now=now,
                sleep=sleep,
                monotonic=monotonic,
                out=out,
                zone=display_zone(),
                db_path=_db_path(),
                runs_dir=_env_path("BT_RUNS_DIR", "runs"),
                bridge_url=url,
                brokers=brokers,
                base_url=_web_base_url(),
                read_config=lambda path, live: _read_config(path, types, live=live),
                account=_account,
            )
            return cli_live.run(args, live_ctx)
        if args.group == "new-type":
            print(
                new_type.new_type(args.name, Path(new_type.__file__).resolve().parents[3]), file=out
            )
            return 0
        return _mt5(args, now, sleep, monotonic, out)
    except ShortHistory as e:  # B1-market-data AC-22, plan 1.7
        print(clean(str(e)), file=sys.stderr)
        return SHORT_HISTORY_EXIT
    except UsageError as e:
        print(clean(str(e)), file=sys.stderr)
        return 2
    except (
        Mt5Error,
        ProfileError,
        SettingsError,
        RunError,
        StrategyFailed,
        BadBar,
        cli_data.DataError,
        cli_live.LiveError,
        new_type.NewTypeError,
    ) as e:
        for line in (run_exec.error_text(e, _error_zone()) or str(e)).splitlines() or [""]:
            print(clean(line), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
