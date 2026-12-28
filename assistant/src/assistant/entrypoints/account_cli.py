"""`asst account list` and `probe` (`A0-account-source`), and `add`, `set-zone` and `remove`,
which keep the accounts linked to traders (`A2-accounts`). Myfxbook is only read."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime, tzinfo
from decimal import Decimal
from pathlib import Path
from typing import TextIO
from zoneinfo import ZoneInfo

from assistant.adapters.store import Store
from assistant.app.accounts import (
    AccountError,
    AccountSourceError,
    by_open_time,
    check_link,
    closed_on,
    connect_account,
    day_range,
    default_days,
)
from assistant.app.ports import StoreError
from assistant.app.profiles import time_zones
from assistant.domain.accounts import (
    HISTORY_CAP,
    AccountInfo,
    AccountRead,
    ClosedTrade,
    LinkedAccount,
    Position,
    SourceAccount,
    Transfer,
    clean,
)
from assistant.entrypoints.account_poll import MakeSource, read_account
from assistant.entrypoints.api import FILES
from assistant.entrypoints.settings import Settings, SettingsError

ZONES_FILE = FILES / "config" / "account-time-zones.json"
NOT_PROVIDED = "not provided"
SOURCE = "Myfxbook"
KEY = "myfxbook"  # its key in `account-time-zones.json` (D-4)


def load_zone(path: Path) -> ZoneInfo | None:
    """Myfxbook's time-zone rule from `account-time-zones.json` (D-4): `None` while unknown.
    Raises `SettingsError` naming the file and what is wrong with it (spec 6.9)."""
    try:
        table = json.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise SettingsError(f"{path} cannot be read: {e.strerror}") from e
    except ValueError as e:
        raise SettingsError(f"{path} is not valid JSON") from e
    if not isinstance(table, dict) or KEY not in table:
        raise SettingsError(f"{path} has no value for {KEY}")
    name = table[KEY]
    if name is None:
        return None
    zone = _zone(name) if isinstance(name, str) else None
    if zone is None:
        raise SettingsError(f"{path}: {KEY} is {name!r}, neither null nor a known time zone")
    return zone


def _zone(name: str) -> ZoneInfo | None:
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        return None


def _text(value: str | None) -> str:
    return (value is not None and clean(value)) or NOT_PROVIDED


def _number(value: Decimal | None) -> str:
    return NOT_PROVIDED if value is None else f"{value:f}"


def _level(value: Decimal | None) -> str:
    """A stop loss or take profit; Myfxbook gives 0 for none (A2-discipline D-6)."""
    return "none" if value == 0 else _number(value)


class _Format:
    """Money in the account's currency; times in the caller's zone (AC-12)."""

    def __init__(self, currency: str | None, zone: tzinfo) -> None:
        self.currency = clean(currency or "")
        self.zone = zone

    def money(self, amount: Decimal | None) -> str:
        if amount is None:
            return NOT_PROVIDED
        return f"{amount:.2f} {self.currency}".rstrip()

    def time(self, at: datetime | None) -> str:
        if at is None:
            return NOT_PROVIDED
        if at.tzinfo is None:
            return f"{at:%Y-%m-%d %H:%M:%S} (not converted)"
        return f"{at.astimezone(self.zone):%Y-%m-%d %H:%M:%S %:z}"


def _account_line(account: SourceAccount) -> str:
    return (
        f"id {_text(account.id)}  login {_text(account.login)}  "
        f"server {_text(account.server)}  name {_text(account.name)}"
    )


def _head(symbol: str | None, side: str | None) -> str:
    name = clean(symbol or "") or f"symbol {NOT_PROVIDED}"
    return f"{name} {side or f'side {NOT_PROVIDED}'}"


def _position_line(p: Position, f: _Format) -> str:
    return "  ".join(
        [
            _head(p.symbol, p.side),
            f"volume {_number(p.volume)}",
            f"opened {f.time(p.opened)}",
            f"open price {_number(p.open_price)}",
            f"stop loss {_level(p.stop_loss)}",
            f"take profit {_level(p.take_profit)}",
            f"swap {f.money(p.swap)}",
            f"profit {f.money(p.profit)}",
        ]
    )


def _history_line(entry: ClosedTrade | Transfer, f: _Format) -> str:
    if isinstance(entry, Transfer):
        kind = entry.kind or f"transfer of kind {NOT_PROVIDED}"
        return f"{kind}  time {f.time(entry.at)}  amount {f.money(entry.amount)}"
    return "  ".join(
        [
            _head(entry.symbol, entry.side),
            f"volume {_number(entry.volume)}",
            f"opened {f.time(entry.opened)}",
            f"closed {f.time(entry.closed)}",
            f"open price {_number(entry.open_price)}",
            f"close price {_number(entry.close_price)}",
            f"profit {f.money(entry.profit)}",
            f"commission {f.money(entry.commission)}",
            f"swap {f.money(entry.swap)}",
        ]
    )


def _probe_lines(
    title: str,
    info: AccountInfo,
    positions: list[Position],
    history: list[ClosedTrade | Transfer],
    days: tuple[date, date],
    zone: tzinfo,
    converted: bool,
    capped: bool,
) -> list[str]:
    """`converted`: the range is in UTC days, else in the days of the times as Myfxbook gave
    them (AC-9). `capped`: Myfxbook returned its cap of history entries (AC-23)."""
    f = _Format(info.currency, zone)
    kind = "UTC" if converted else "not converted"
    cut = (
        f"older entries in the range may be missing: {SOURCE} returns only its last "
        f"{HISTORY_CAP} entries"
    )
    leverage = NOT_PROVIDED if info.leverage is None else f"1:{info.leverage}"
    return [
        title,
        f"currency: {_text(info.currency)}",
        f"leverage: {leverage}",
        f"balance: {f.money(info.balance)}",
        f"equity: {f.money(info.equity)}",
        f"updated: {f.time(info.updated)}",
        f"open positions: {len(positions)}",
        *(f"  {_position_line(p, f)}" for p in positions),
        f"closed trades and transfers, {days[0]} to {days[1]} ({kind}): {len(history)}",
        *(f"  {_history_line(entry, f)}" for entry in history),
        *([cut] if capped else []),
    ]


def _failure(account_id: str, error: AccountSourceError) -> str:
    what = {
        "refused": f"{SOURCE} refused our credentials",
        "unknown_account": f"{SOURCE} does not hold account {account_id}",
        "unavailable": f"{SOURCE} is unavailable",
    }[error.kind]
    detail = clean(error.detail)
    return f"{what}: {detail}" if detail else what


def _fail(message: str) -> int:
    print(f"asst: {message}", file=sys.stderr)
    return 1


def _shown_zone(settings: Settings) -> tzinfo:
    """An unknown or empty `ASST_TIMEZONE` shows UTC; the offset says which it is."""
    return _zone(settings.display_zone) or UTC


def _bad_zone(name: str) -> str:
    return f"{clean(name)!r} is not an IANA time zone name"


def _link_line(linked: LinkedAccount | None) -> str:
    return "not connected" if linked is None else f"trader {linked.trader_id}"


def _list_lines(held: list[SourceAccount], linked: list[LinkedAccount]) -> list[str]:
    """What Myfxbook holds, or that it holds none (`A0-account-source` AC-6), then the
    connected accounts it no longer holds (`A2-accounts` AC-7)."""
    links = {account.id: account for account in linked}
    lines = [f"{_account_line(a)}  {_link_line(links.pop(a.id, None))}" for a in held]
    if not held:
        lines.append(f"no account at {SOURCE} for our login")
    lines += [
        f"{_account_line(SourceAccount(a.id, a.login, a.broker, a.name))}  {_link_line(a)}  "
        f"{SOURCE} no longer holds it"
        for a in links.values()
    ]
    return lines


def _added_lines(trader_id: str, read: AccountRead, entries: int, f: _Format) -> list[str]:
    account, state = read.account, read.state
    return [
        f"connected account {_text(account.id)} to trader {trader_id}",
        f"name {_text(account.name)}  login {_text(account.login)}  broker {_text(account.server)}",
        f"balance: {f.money(state.balance if state else None)}",
        f"equity: {f.money(state.equity if state else None)}",
        f"updated: {f.time(state.updated if state else None)}",
        f"history entries stored: {entries}",
    ]


def _add(args: argparse.Namespace, settings: Settings, make_source: MakeSource) -> list[str]:
    """Everything that needs no request is checked first; nothing is linked unless every read
    succeeded (`A2-accounts` AC-1, AC-2)."""
    if args.zone is not None and args.zone not in time_zones():
        raise AccountError(_bad_zone(args.zone))
    store = Store.open(settings.db_path)
    if store.trader(args.trader_id) is None:
        raise AccountError(f"no trader {args.trader_id!r}")
    settings.check_myfxbook()
    check_link(store, args.trader_id, args.account_id)
    source = make_source(settings, None)  # broker times are stored as given (D-4)
    held = next((a for a in source.accounts() if a.id == args.account_id), None)
    if held is None:
        raise AccountError(f"{SOURCE} does not hold account {clean(args.account_id)}")
    now = datetime.now(UTC)
    read = read_account(source, held, None, now)
    added = connect_account(store, args.trader_id, read, args.zone, now)
    f = _Format(read.currency, _shown_zone(settings))
    return _added_lines(args.trader_id, read, added.entries, f)


def _set_zone(args: argparse.Namespace, settings: Settings) -> list[str]:
    zone = None if args.zone == "none" else args.zone
    if zone is not None and zone not in time_zones():
        raise AccountError(_bad_zone(zone))
    if not Store.open(settings.db_path).set_account_zone(args.account_id, zone):
        raise AccountError(f"account {clean(args.account_id)} is not connected")
    return [f"account {clean(args.account_id)}: broker zone {zone or 'none'}"]


def _remove(args: argparse.Namespace, settings: Settings) -> list[str]:
    removed = Store.open(settings.db_path).remove_account(args.account_id)
    if removed is None:
        raise AccountError(f"account {clean(args.account_id)} is not connected")
    return [
        f"removed account {clean(args.account_id)}: deleted {removed.states} states, "
        f"{removed.positions} positions, {removed.trades} closed trades, "
        f"{removed.transfers} transfers"
    ]


def _list(settings: Settings, make_source: MakeSource) -> list[str]:
    settings.check_myfxbook()
    held = make_source(settings, None).accounts()
    return _list_lines(held, Store.open(settings.db_path).linked_accounts())


def _probe(
    args: argparse.Namespace, settings: Settings, make_source: MakeSource, today: date
) -> list[str]:
    last_day = args.last_day or today
    first_day = args.first_day or default_days(args.last_day or today)[0]
    if last_day < first_day:
        raise AccountError("--to is before --from")
    settings.check_myfxbook()
    zone = load_zone(ZONES_FILE)
    source = make_source(settings, zone)
    start, end = day_range(first_day, last_day)
    info = source.info(args.account_id)
    positions = by_open_time(source.positions(args.account_id))
    history = source.history(args.account_id, start, end)
    return _probe_lines(
        f"account {clean(args.account_id)} at {SOURCE}",
        info,
        positions,
        closed_on(history, first_day, last_day),
        (first_day, last_day),
        _shown_zone(settings),
        converted=zone is not None,
        capped=len(history) >= HISTORY_CAP,
    )


def run(
    args: argparse.Namespace,
    settings: Settings,
    make_source: MakeSource,
    today: date,
    out: TextIO,
) -> int:
    """`args.action` is `list`, `probe`, `add`, `set-zone` or `remove`. Nothing is printed to
    `out` unless all of it succeeded."""
    try:
        match args.action:
            case "list":
                lines = _list(settings, make_source)
            case "probe":
                lines = _probe(args, settings, make_source, today)
            case "add":
                lines = _add(args, settings, make_source)
            case "set-zone":
                lines = _set_zone(args, settings)
            case "remove":
                lines = _remove(args, settings)
    except AccountError as e:
        if not e.linked:
            return _fail(e.message)
        lines = [e.message]
    except (SettingsError, StoreError) as e:
        return _fail(str(e))
    except AccountSourceError as e:
        account_id = clean(getattr(args, "account_id", ""))
        return _fail(_failure(account_id, e))
    print("\n".join(lines), file=out)
    return 0
