"""`asst`, the admin command line."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import secrets
import sys
import uuid
from datetime import UTC, date, datetime
from typing import get_args

from assistant.adapters.store import Store
from assistant.app.chat import MAX_TEXT, ChatError, add_notice
from assistant.app.ports import StoreError
from assistant.app.traders import (
    TraderError,
    UsageSum,
    add_trader,
    check_new_trader,
    check_trader,
    set_budget,
    set_password,
    set_user_profile,
    usage_report,
)
from assistant.domain.budget import month_start, usd
from assistant.domain.calendar import Impact
from assistant.domain.passwords import SALT_BYTES, Scrypt
from assistant.entrypoints import account_cli, account_poll, evals
from assistant.entrypoints import calendar as calendar_cli
from assistant.entrypoints.auth import origin_of
from assistant.entrypoints.isolation import IsolationError, check_isolation
from assistant.entrypoints.settings import Settings, SettingsError

USAGE_COLUMNS = (
    "trader purpose calls incomplete input output cache_read cache_write cost_usd".split()
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="asst")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("version", help="the deployed version")

    trader = commands.add_parser("trader", help="create and change traders")
    actions = trader.add_subparsers(dest="action", required=True)
    for name, help_text in [
        ("add", "create a trader; asks for the password"),
        ("set-password", "replace the password and end the trader's sessions"),
        ("set-user-profile", "store the trader's Anthropic user profile ID"),
        ("set-budget", "set the trader's monthly budget, or go back to the default"),
    ]:
        action = actions.add_parser(name, help=help_text)
        action.add_argument("trader_id")
        if name == "set-user-profile":
            action.add_argument("user_profile_id")
        if name == "set-budget":
            action.add_argument("amount", metavar="usd|default")

    usage = commands.add_parser("usage", help="model calls and cost per trader and purpose")
    for flag, dest in [("--from", "first_day"), ("--to", "last_day")]:
        usage.add_argument(
            flag, dest=dest, type=date.fromisoformat, required=True, help="UTC day, YYYY-MM-DD"
        )

    account = commands.add_parser(
        "account", help="trading accounts read from Myfxbook, and the traders they belong to"
    )
    reads = account.add_subparsers(dest="action", required=True)
    reads.add_parser("list", help="the accounts Myfxbook holds for our login")
    probe = reads.add_parser("probe", help="an account's state, open positions and history")
    probe.add_argument("account_id", help="Myfxbook's ID, as `account list` shows it")
    for flag, dest in [("--from", "first_day"), ("--to", "last_day")]:
        probe.add_argument(
            flag, dest=dest, type=date.fromisoformat, help="UTC day; by default the last 30 days"
        )
    link = reads.add_parser("add", help="link an account to a trader and read it once")
    link.add_argument("trader_id")
    link.add_argument("account_id", help="Myfxbook's ID, as `account list` shows it")
    link.add_argument("--zone", help="the broker's IANA time zone, such as Europe/Athens")
    zone = reads.add_parser("set-zone", help="set or clear a connected account's broker zone")
    zone.add_argument("account_id")
    zone.add_argument("zone", metavar="iana|none")
    drop = reads.add_parser("remove", help="unlink an account and delete everything stored of it")
    drop.add_argument("account_id")

    calendar = commands.add_parser("calendar", help="the stored economic calendar")
    uses = calendar.add_subparsers(dest="action", required=True)
    uses.add_parser("fetch", help="fetch the calendar from its source now")
    events = uses.add_parser("list", help="the stored events, by default of the next 7 days")
    for flag, dest in [("--from", "first_day"), ("--to", "last_day")]:
        events.add_argument(flag, dest=dest, help="day in your time zone, YYYY-MM-DD")
    events.add_argument("--impact", choices=get_args(Impact))

    notify = commands.add_parser(
        "notify", help="add a message to the trader's most recent chat, or to a new one"
    )
    notify.add_argument("trader_id")
    notify.add_argument("text")

    isolation = commands.add_parser(
        "isolation-check", help="try each of two test traders on the other's chat"
    )
    isolation.add_argument("--url", default="http://127.0.0.1:8000", help="the running service")

    run = commands.add_parser("eval", help="run the behaviour evals and grade the replies")
    run.add_argument("--only", metavar="name", help="only the conversation in <name>.json")
    run.add_argument("--url", default="http://127.0.0.1:8000", help="the running service")
    return parser


def _new_password() -> str:
    """Asked twice, without echo."""
    password = getpass.getpass("Password: ")
    if getpass.getpass("Repeat password: ") != password:
        raise TraderError("the two passwords differ")
    return password


def _set_budget(args: argparse.Namespace, settings: Settings, store: Store) -> None:
    now = datetime.now(UTC)
    state, own = set_budget(store, args.trader_id, args.amount, settings.budget_default(), now)
    print(
        f"{args.trader_id}: spent {usd(state.spend)} of {usd(state.budget)} USD in "
        f"{month_start(now):%Y-%m} (UTC), {'own' if own else 'default'} budget"
    )


def _trader(args: argparse.Namespace, store: Store, passwords: Scrypt) -> None:
    # The ID is checked before the prompts, so nobody types a password for nothing.
    if args.action == "add":
        check_new_trader(store, args.trader_id)
        add_trader(store, passwords, args.trader_id, _new_password(), _salt(), datetime.now(UTC))
    elif args.action == "set-password":
        check_trader(store, args.trader_id)
        set_password(store, passwords, args.trader_id, _new_password(), _salt())
    else:
        set_user_profile(store, args.trader_id, args.user_profile_id)


def _salt() -> bytes:
    return secrets.token_bytes(SALT_BYTES)


def _notify(args: argparse.Namespace, store: Store) -> None:
    """Stores only: the running service sees it and shows it in open chat apps (AC-25)."""
    try:
        add_notice(store, args.trader_id, args.text, datetime.now(UTC), lambda: uuid.uuid4().hex)
    except ChatError as e:
        why = {
            "unknown_trader": f"no trader {args.trader_id!r}",
            "empty": "the text is empty",
            "too_long": f"the text is longer than {MAX_TEXT} characters",
        }.get(e.code, e.code)
        raise TraderError(why) from e


def _isolation_check(url: str, settings: Settings, store: Store, passwords: Scrypt) -> None:
    origin = origin_of(settings.chat_base_url)
    if origin is None:
        raise IsolationError("CHAT_BASE_URL is not set to an HTTP address")
    check_isolation(store, passwords, url, origin)


def _eval(args: argparse.Namespace, settings: Settings, passwords: Scrypt) -> int:
    """Exit 1 says that a check failed (`A1-evals` AC-25), so what stops the run exits 2."""
    try:
        store = Store.open(settings.db_path)
        return asyncio.run(
            evals.run_command(
                settings,
                store,
                args.url,
                args.only,
                lambda: datetime.now(UTC),
                asyncio.sleep,
                passwords,
            )
        )
    except (StoreError, SettingsError) as e:
        print(f"asst: eval not run: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nasst: eval stopped", file=sys.stderr)
        return 2


def _usage_row(trader: str, purpose: str, total: UsageSum) -> list[str]:
    cost = f"{total.cost_usd:.4f}"
    return [
        trader,
        purpose,
        str(total.calls),
        str(total.incomplete),
        str(total.input),
        str(total.output),
        str(total.cache_read),
        str(total.cache_write),
        f">={cost}" if total.incomplete else cost,  # not exact
    ]


def _usage(args: argparse.Namespace, store: Store) -> None:
    lines, total = usage_report(store, args.first_day, args.last_day)
    rows = [USAGE_COLUMNS, *(_usage_row(*line) for line in lines)]
    rows.append(_usage_row("total", "-", total))
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    for row in rows:
        names = [cell.ljust(w) for cell, w in zip(row[:2], widths[:2], strict=True)]
        numbers = [cell.rjust(w) for cell, w in zip(row[2:], widths[2:], strict=True)]
        print("  ".join(names + numbers))


def main(
    argv: list[str] | None = None,
    *,
    passwords: Scrypt | None = None,
    make_source: account_poll.MakeSource | None = None,
    make_calendar: calendar_cli.MakeSource | None = None,
) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    if args.command == "version":
        print(settings.version)
        return 0
    if args.command == "account":
        build = make_source or account_poll.build_source
        return account_cli.run(args, settings, build, datetime.now(UTC).date(), sys.stdout)
    if args.command == "calendar":
        make = make_calendar or calendar_cli.build_source
        now = datetime.now(UTC)
        return calendar_cli.run(args, settings, make, settings.db_path, now, sys.stdout)
    if args.command == "eval":
        return _eval(args, settings, passwords or Scrypt())
    if args.command == "usage" and args.last_day < args.first_day:
        print("asst: --to is before --from", file=sys.stderr)
        return 1
    try:
        store = Store.open(settings.db_path)
        if args.command == "usage":
            _usage(args, store)
        elif args.command == "notify":
            _notify(args, store)
        elif args.command == "isolation-check":
            _isolation_check(args.url, settings, store, passwords or Scrypt())
        elif args.command == "trader" and args.action == "set-budget":
            _set_budget(args, settings, store)
        else:
            _trader(args, store, passwords or Scrypt())
    except IsolationError as e:
        print(f"asst: isolation check failed: {e}", file=sys.stderr)
        return 1
    except (TraderError, StoreError, SettingsError) as e:
        print(f"asst: {e}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nasst: no password given", file=sys.stderr)
        return 1
    return 0
