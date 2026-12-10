"""The broker profile and its server time rule (B0-mt5-bridge D-3, D-4)."""

from __future__ import annotations

import hashlib
import re
import struct
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cached_property
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, field_validator


class ServerTimeRule(BaseModel):
    """Server time is the wall time in the IANA `zone` plus `shift_hours`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    zone: str
    shift_hours: int = 0

    @field_validator("zone")
    @classmethod
    def _known_zone(cls, zone: str) -> str:
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError(f"unknown time zone: {zone}") from e
        return zone

    @cached_property
    def _tz(self) -> ZoneInfo:
        return ZoneInfo(self.zone)

    def to_utc(self, server: datetime) -> datetime:
        """Naive server time to aware UTC.

        A repeated wall time takes its first occurrence; a skipped one lands after the gap,
        which zoneinfo gives for `fold=0` (spec 6.3).
        """
        wall = server - timedelta(hours=self.shift_hours)
        return wall.replace(tzinfo=self._tz, fold=0).astimezone(UTC)

    def to_server(self, utc: datetime) -> datetime:
        """Aware UTC to naive server time."""
        wall = utc.astimezone(self._tz).replace(tzinfo=None)
        return wall + timedelta(hours=self.shift_hours)

    def offset(self, utc: datetime) -> timedelta:
        """Server time minus UTC at the instant `utc`."""
        return self.to_server(utc) - utc.astimezone(UTC).replace(tzinfo=None)


class DailyClose(BaseModel):
    """The broker's rollover: `time` (`HH:MM`) wall time in the IANA `zone` (B1-mz-e50-core D-2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    zone: str
    time: str

    @field_validator("zone")
    @classmethod
    def _known_zone(cls, zone: str) -> str:
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError(f"unknown time zone: {zone}") from e
        return zone

    @field_validator("time")
    @classmethod
    def _clock_time(cls, text: str) -> str:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", text):
            raise ValueError(f"time must be HH:MM, got {text!r}")
        return text

    @cached_property
    def _tz(self) -> ZoneInfo:
        return ZoneInfo(self.zone)

    def instant(self, day: date) -> datetime:
        """The UTC instant of this time on the date `day` in `zone`."""
        hour, minute = int(self.time[:2]), int(self.time[3:])
        return datetime(day.year, day.month, day.day, hour, minute, tzinfo=self._tz).astimezone(UTC)


class DemoExpiry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule: str
    source: str


class BrokerProfile(BaseModel):
    """Broker-specific settings, picked by the account's server name (D-3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    mt5_server: str
    server_time: ServerTimeRule
    symbols: dict[str, str]
    demo_expiry: DemoExpiry
    daily_close: DailyClose | None = None


def run_range(rule: ServerTimeRule, first: date, last: date) -> tuple[datetime, datetime]:
    """Broker days `first`…`last` as the UTC range `[first 00:00, last + 1 day 00:00)` in server
    time (B1-walking-skeleton AC-42, D-2). A bound on a DST change follows the rule (6.5)."""
    start = datetime(first.year, first.month, first.day)
    end = datetime(last.year, last.month, last.day) + timedelta(days=1)
    return rule.to_utc(start), rule.to_utc(end)


@dataclass(frozen=True)
class Bar:
    """One bar; `spread` is in points (AC-12)."""

    time_utc: datetime
    open: float
    high: float
    low: float
    close: float
    tick_volume: int
    spread: int


@dataclass(frozen=True)
class Tick:
    """One tick, timed to the millisecond (AC-13). A missing side is 0."""

    time_utc: datetime
    bid: float
    ask: float


EPOCH_UTC = datetime(1970, 1, 1, tzinfo=UTC)
MS = timedelta(milliseconds=1)


def to_ms(utc: datetime) -> int:
    """Unix milliseconds of an aware time."""
    return (utc - EPOCH_UTC) // MS


def from_ms(ms: int) -> datetime:
    return EPOCH_UTC + ms * MS


_BAR_BYTES = struct.Struct("<qddddqq")


def bars_sha256(bars: Iterable[Bar]) -> str:
    """SHA-256 over each bar's open time (ms), prices, tick volume and spread (AC-35)."""
    digest = hashlib.sha256()
    for b in bars:
        digest.update(
            _BAR_BYTES.pack(
                to_ms(b.time_utc), b.open, b.high, b.low, b.close, b.tick_volume, b.spread
            )
        )
    return digest.hexdigest()


def iso_utc(utc: datetime) -> str:
    """A stored time: ISO 8601 in UTC with `Z`, to the second or the millisecond (plan 1.6)."""
    t = utc.astimezone(UTC)
    text = t.strftime("%Y-%m-%dT%H:%M:%S")
    if t.microsecond:
        text += f".{t.microsecond // 1000:03d}"
    return text + "Z"


def format_time(utc: datetime, zone: ZoneInfo | None, seconds: bool = True) -> str:
    """A time for people: `YYYY-MM-DD HH:MM[:SS] ±HH:MM` in `zone`, or in UTC without one.

    The offset is the one valid at that instant, so one output can show two (B1-walking-skeleton
    AC-40, D-1).
    """
    local = utc.astimezone(zone or UTC)
    offset = local.utcoffset() or timedelta(0)
    minutes = round(offset.total_seconds() / 60)
    sign = "-" if minutes < 0 else "+"
    label = f"{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"
    pattern = "%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M"
    return f"{local.strftime(pattern)} {label}"
