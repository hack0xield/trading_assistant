"""As-of reads: a dataset as it was known at a time (B1-reference-data AC-23–AC-27, ARCH-7.5)."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from datetime import datetime

from backtester.domain.refdata.definition import DatasetDefinition
from backtester.domain.refdata.rows import Row


class DatasetNotListed(Exception):
    """The strategy read a dataset its config does not list (AC-28). The engine shows this text
    without the class name (plan 1.12)."""

    def __init__(self, name: str) -> None:
        super().__init__(f"dataset {name} is not listed in the config")
        self.name = name


class AsOfDataset:
    """One version's rows, read only at or before a given time.

    `earliest_used` turns true once a read returned a key's earliest row for a time before it
    (AC-25).
    """

    def __init__(self, d: DatasetDefinition, rows: Sequence[Row]) -> None:
        self.definition = d
        self.earliest_used = False
        time_column = d.time_column
        if d.kind == "events":
            ordered = sorted(rows, key=lambda r: r[time_column])  # type: ignore[arg-type,return-value]
            self._events = ordered
            self._event_times: list[datetime] = [r[time_column] for r in ordered]  # type: ignore[misc]
            return
        by_key: dict[tuple, list[Row]] = {}
        for r in rows:
            by_key.setdefault(tuple(r[k] for k in d.key), []).append(r)
        self._rows: dict[tuple, list[Row]] = {}
        self._times: dict[tuple, list[datetime]] = {}
        for key, found in by_key.items():
            found.sort(key=lambda r: r[time_column])  # type: ignore[arg-type,return-value]
            self._rows[key] = found
            self._times[key] = [r[time_column] for r in found]  # type: ignore[misc]

    def row(self, key: tuple, t: datetime) -> Row | None:
        """The key's row with the latest time not after `t`, else None; with
        `earliest_applies_before`, the key's earliest row (AC-24, AC-25)."""
        d = self.definition
        if d.kind == "events":
            raise TypeError(f"{d.name} is an events dataset; use events(start, end)")
        if len(key) != len(d.key):
            raise TypeError(f"{d.name} takes {len(d.key)} key values, got {len(key)}")
        times = self._times.get(key)
        if not times:
            return None
        i = bisect_right(times, t)
        if i:
            return dict(self._rows[key][i - 1])
        if d.earliest_applies_before:
            self.earliest_used = True
            return dict(self._rows[key][0])
        return None

    def events(self, start: datetime, end: datetime, known: datetime) -> list[Row]:
        """Events with `start ≤ time < end` whose `published` is empty or not after `known`,
        oldest first (AC-26)."""
        d = self.definition
        if d.kind != "events":
            raise TypeError(f"{d.name} is not an events dataset; use row(*key)")
        lo = bisect_left(self._event_times, start)
        hi = bisect_left(self._event_times, end)
        return [
            dict(r)
            for r in self._events[lo:hi]
            if r.get("published") is None or r["published"] <= known  # type: ignore[operator]
        ]
