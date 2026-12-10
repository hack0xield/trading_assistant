"""`cme_margins` rows from the text lines of CME's margin files (B1-mz-e50-core AC-36, D-4).

Only the front month, the roll product code ending in `-01`, counts; every other line is skipped.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

_ROW = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2}) .+ ([0-9]+) (EC|BP|GC)-01$")
_CHICAGO = ZoneInfo("America/Chicago")
_ROLLOVER = time(17)  # D-4: a margin applies from 17:00 Chicago on its business date


def valid_from(day: date) -> str:
    """17:00 America/Chicago on `day`, as UTC with `Z`."""
    local = datetime.combine(day, _ROLLOVER, tzinfo=_CHICAGO)
    return local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def margin_rows(lines: Iterable[str]) -> list[dict]:
    """The `-01` rows as `product`, `valid_from`, `margin`, sorted by product then `valid_from`.

    Identical duplicates collapse. Rows that disagree on one product and time all stay, so the
    import refuses them (B1-reference-data).
    """
    found: set[tuple[str, str, int]] = set()
    for line in lines:
        m = _ROW.match(line.strip())
        if m is None:
            continue
        try:
            day = date.fromisoformat(m.group(1))
        except ValueError:
            continue
        found.add((m.group(3), valid_from(day), int(m.group(2))))
    return [{"product": p, "valid_from": t, "margin": v} for p, t, v in sorted(found)]
