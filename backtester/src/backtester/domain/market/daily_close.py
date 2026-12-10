"""The broker's daily close: the last M1 close before the rollover (B1-mz-e50-core AC-8–AC-10, D-2).

`T_roll(D)` is the instant of the profile's `daily_close` that falls in `(D 00:00, D+1 00:00]`
server time. The close of broker day D is the close of its last M1 bar that opens before
`T_roll(D)`; it becomes known at the first step at or after `T_roll(D)`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from backtester.domain.market.broker import Bar, DailyClose, ServerTimeRule

MAX_BAR_AGE = timedelta(minutes=120)  # AC-9 **[P]**: older than this, the day's last bar is stale
_DAY = timedelta(days=1)


def t_roll(rule: ServerTimeRule, daily_close: DailyClose, day: date) -> datetime:
    """The UTC instant of `daily_close` that falls in `(day 00:00, day + 1 00:00]` server time."""
    start = datetime(day.year, day.month, day.day)
    found = []
    for d in (day - _DAY, day, day + _DAY):
        utc = daily_close.instant(d)
        if start < rule.to_server(utc) <= start + _DAY:
            found.append(utc)
    if not found:
        raise ValueError(f"daily close {daily_close.time} {daily_close.zone} never falls in {day}")
    return min(found)


@dataclass(frozen=True)
class Close:
    """The daily close of broker day `day`, known at `known` (UTC).

    `price` is None when the day had no M1 bar before `T_roll`. `valid` is false for a day the
    calendar does not mark `open` and for a stale last bar (AC-9). `consecutive` says that this
    close and the previous one are both valid and no open day lies between them (AC-10).
    """

    day: date
    known: datetime
    price: float | None
    valid: bool
    consecutive: bool


class DailyCloses:
    """Builds the daily closes of a run, one `step` call per step in time order."""

    def __init__(self, rule: ServerTimeRule, daily_close: DailyClose) -> None:
        self._rule = rule
        self._daily_close = daily_close
        self._status: dict[date, str | None] = {}  # days seen at a step, not yet closed
        self._last: dict[date, Bar] = {}  # a day's last M1 bar that opens before its T_roll
        self._roll: dict[date, datetime] = {}
        self._next: datetime | None = None  # the earliest T_roll of a seen day
        self._previous: Close | None = None
        self._closed_through = date.min  # days up to this one have their close
        self._lo = self._hi = datetime.min.replace(tzinfo=UTC)  # cached server day [lo, hi)
        self._cur: date = date.min

    def _day(self, utc: datetime) -> date:
        if self._lo <= utc < self._hi:
            return self._cur
        server = self._rule.to_server(utc)
        day = server.date()
        midnight = datetime(day.year, day.month, day.day)
        lo, hi = self._rule.to_utc(midnight), self._rule.to_utc(midnight + _DAY)
        if lo <= utc < hi:
            self._lo, self._hi, self._cur = lo, hi, day
        return day

    def _roll_of(self, day: date) -> datetime:
        roll = self._roll.get(day)
        if roll is None:
            roll = self._roll[day] = t_roll(self._rule, self._daily_close, day)
        return roll

    def step(self, time: datetime, m1: Sequence[Bar], status: str | None) -> list[Close]:
        """The closes that become known at this step (UTC `time`).

        `m1` are the M1 bars closed at this step and `status` is the calendar status of the
        step's server day. Days that no step brought a bar of (weekends, holidays) get no close.
        """
        day = self._day(time)
        for bar in m1:
            d = self._day(bar.time_utc)
            if d > self._closed_through and d == day and d not in self._status:
                self._status[d] = status  # a day is seen once a step in it brings one of its bars
                self._next = min(self._roll_of(x) for x in self._status)
            if d in self._status and bar.time_utc < self._roll_of(d):
                self._last[d] = bar
        if self._next is None or time < self._next:
            return []
        closes = []
        for d in sorted(d for d in self._status if self._roll_of(d) <= time):
            closes.append(self._close(d, time))
        self._next = min((self._roll_of(d) for d in self._status), default=None)
        return closes

    def _close(self, day: date, time: datetime) -> Close:
        self._closed_through = day
        roll = self._roll.pop(day)
        status = self._status.pop(day)
        bar = self._last.pop(day, None)
        valid = status == "open" and bar is not None and roll - bar.time_utc <= MAX_BAR_AGE
        previous = self._previous
        consecutive = valid and previous is not None and previous.valid
        close = Close(day, time, bar.close if bar else None, valid, consecutive)
        self._previous = close
        return close
