"""The probe rules for a trading account read from Myfxbook (`A0-account-source` AC-8, AC-9,
AC-13 to AC-15). Plain functions: Myfxbook is the one source, so there is no port (ARCH-4.3)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from assistant.domain.accounts import ClosedTrade, Position, Transfer

DEFAULT_DAYS = 30  # AC-9


class AccountSourceError(Exception):
    """Myfxbook could not be read. `detail` is fixed text or Myfxbook's own message passed
    through `clean`: never a credential, session ID or request URL (spec 7.1)."""

    def __init__(
        self, kind: Literal["refused", "unknown_account", "unavailable"], detail: str
    ) -> None:
        super().__init__(kind, detail)
        self.kind = kind
        self.detail = detail


def _utc(at: datetime) -> datetime:
    """A naive time is compared as if it were UTC."""
    return at.replace(tzinfo=UTC) if at.tzinfo is None else at.astimezone(UTC)


def _ended(entry: ClosedTrade | Transfer) -> datetime | None:
    return entry.closed if isinstance(entry, ClosedTrade) else entry.at


def default_days(today: date) -> tuple[date, date]:
    return today - timedelta(days=DEFAULT_DAYS - 1), today


def day_range(first_day: date, last_day: date) -> tuple[datetime, datetime]:
    """The UTC days `first_day` to `last_day` as times, both ends inclusive."""
    return datetime.combine(first_day, time.min, UTC), datetime.combine(last_day, time.max, UTC)


def by_open_time(positions: list[Position]) -> list[Position]:
    """Oldest first; a position without its open time comes last (AC-8)."""
    return sorted(positions, key=lambda p: (p.opened is None, _utc(p.opened) if p.opened else None))


def closed_on(
    history: list[ClosedTrade | Transfer], first_day: date, last_day: date
) -> list[ClosedTrade | Transfer]:
    """What closed on the UTC days `first_day` to `last_day`, oldest first (AC-9). An entry
    without its time cannot be placed in the range and is left out."""
    dated = [(_utc(at), entry) for entry in history if (at := _ended(entry)) is not None]
    return [
        entry
        for at, entry in sorted(dated, key=lambda pair: pair[0])
        if first_day <= at.date() <= last_day
    ]
