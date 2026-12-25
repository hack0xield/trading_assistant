"""`asst account list` and `asst account probe` (`A0-account-source`): read-only."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, tzinfo
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, TextIO
from zoneinfo import ZoneInfo

from assistant.app.accounts import (
    AccountSourceError,
    by_open_time,
    closed_on,
    day_range,
    default_days,
)
from assistant.domain.accounts import (
    AccountInfo,
    ClosedTrade,
    Position,
    SourceAccount,
    Transfer,
    clean,
)
from assistant.entrypoints.api import FILES
from assistant.entrypoints.settings import Settings, SettingsError

if TYPE_CHECKING:
    from assistant.adapters.myfxbook import Myfxbook

ZONES_FILE = FILES / "config" / "account-time-zones.json"
NOT_PROVIDED = "not provided"
SOURCE = "Myfxbook"
KEY = "myfxbook"  # its key in `account-time-zones.json` (D-4)
HISTORY_CAP = 50  # Myfxbook returns at most its last 50 history entries (AC-23)

# Builds the Myfxbook client from the settings and Myfxbook's zone; tests pass a fake.
MakeSource = Callable[[Settings, ZoneInfo | None], "Myfxbook"]


def build_source(settings: Settings, zone: ZoneInfo | None) -> Myfxbook:
    """Imported here: only the account commands need the client."""
    from assistant.adapters.myfxbook import Myfxbook

    return Myfxbook(settings.myfxbook_email, settings.myfxbook_password, zone)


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
            f"stop loss {_number(p.stop_loss)}",
            f"take profit {_number(p.take_profit)}",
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


def run(
    args: argparse.Namespace,
    settings: Settings,
    make_source: MakeSource,
    today: date,
    out: TextIO,
) -> int:
    """`args.action` is `list` or `probe`. Nothing is printed to `out` unless every read
    succeeded."""
    probing = args.action == "probe"
    account_id = clean(args.account_id) if probing else ""
    if probing:
        last_day = args.last_day or today
        first_day = args.first_day or default_days(args.last_day or today)[0]
        if last_day < first_day:
            return _fail("--to is before --from")
    try:
        settings.check_myfxbook()
        zone = load_zone(ZONES_FILE) if probing else None
    except SettingsError as e:
        return _fail(str(e))
    source = make_source(settings, zone)
    try:
        if probing:
            start, end = day_range(first_day, last_day)
            info = source.info(args.account_id)
            positions = by_open_time(source.positions(args.account_id))
            history = source.history(args.account_id, start, end)
            # An unknown or empty `ASST_TIMEZONE` shows UTC; the offset says which it is.
            shown = _zone(settings.display_zone) or UTC
            lines = _probe_lines(
                f"account {account_id} at {SOURCE}",
                info,
                positions,
                closed_on(history, first_day, last_day),
                (first_day, last_day),
                shown,
                converted=zone is not None,
                capped=len(history) >= HISTORY_CAP,
            )
        else:
            lines = [_account_line(a) for a in source.accounts()]
            lines = lines or [f"no account at {SOURCE} for our login"]
    except AccountSourceError as e:
        return _fail(_failure(account_id, e))
    print("\n".join(lines), file=out)
    return 0
