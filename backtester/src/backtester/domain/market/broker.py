"""The broker profile and its server time rule (B0-mt5-bridge D-3, D-4)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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


KYIV = ZoneInfo("Europe/Kyiv")


def format_kyiv(utc: datetime, seconds: bool = True) -> str:
    """A time for people: `YYYY-MM-DD HH:MM:SS Kyiv`, or without seconds (main-spec D-12)."""
    pattern = "%Y-%m-%d %H:%M:%S Kyiv" if seconds else "%Y-%m-%d %H:%M Kyiv"
    return utc.astimezone(KYIV).strftime(pattern)
