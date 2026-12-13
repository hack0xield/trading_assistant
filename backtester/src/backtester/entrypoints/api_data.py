"""`GET /api/v1/data/...`: the price cache's coverage and quality per broker profile and symbol,
and the reference datasets with their versions (B2-data-view AC-1–AC-13).

View only: no route writes, and none reaches the MT5 bridge (AC-11, D-2). Handlers are plain
`def`, so a first check of a symbol runs in the thread pool, not on the event loop.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backtester.app.data_view import DataView, NotFound
from backtester.domain.jobs.jobs import escape_controls

Now = Callable[[], datetime]

PAGE = 10  # AC-6, AC-7
MAX_PAGE = 500


class CalendarOut(BaseModel):
    version: int
    last_day: str


class LongestGapOut(BaseModel):
    start: str
    end: str
    minutes: int


class SymbolOut(BaseModel):
    symbol: str
    cached_from: str | None
    cached_to: str | None
    months: int
    history_from: str | None
    gaps: int | None
    longest_gap: LongestGapOut | None
    closed_weekdays: int | None
    outliers: int | None


class ServerTimeOut(BaseModel):
    zone: str
    shift_hours: int


class PricesOut(BaseModel):
    profiles: list[str]
    profile: str | None
    profile_file: bool
    calendar: CalendarOut | None
    symbols: list[SymbolOut]
    server_time: ServerTimeOut | None


class MonthOut(BaseModel):
    month: str
    status: Literal["cached", "not_cached", "current", "before_history"]
    version: int | None
    gaps: int | None


class MonthsOut(BaseModel):
    months: list[MonthOut]
    closed_weekdays: list[str] | None


class PriceGapOut(BaseModel):
    start: str
    end: str
    minutes: int


class GapsOut(BaseModel):
    gaps: list[PriceGapOut]
    total: int


class PriceOutlierOut(BaseModel):
    time: str
    reason: Literal["invalid", "range"]


class OutliersOut(BaseModel):
    outliers: list[PriceOutlierOut]
    total: int


class ReferenceDatasetOut(BaseModel):
    name: str
    kind: str
    scope: str
    description: str
    latest: int
    rows: int
    first_utc: str
    last_utc: str
    imported_utc: str
    source: str


class DatasetsOut(BaseModel):
    datasets: list[ReferenceDatasetOut]


class VersionOut(BaseModel):
    version: int
    rows: int
    first_utc: str
    last_utc: str
    imported_utc: str
    source: str
    rows_sha256: str


class VersionsOut(BaseModel):
    versions: list[VersionOut]


def _utc(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _not_found(what: str) -> HTTPException:
    return HTTPException(404, f"{what} not found")


def data_router(view: DataView, now: Now) -> APIRouter:
    router = APIRouter()
    base = "/api/v1/data/prices/{profile}/{symbol}"
    limit_q = Query(PAGE, ge=1, le=MAX_PAGE)
    offset_q = Query(0, ge=0)

    @router.get("/api/v1/data/prices")
    def prices(profile: str | None = None) -> PricesOut:
        """The broker profiles, and one row per symbol of the given profile or else the first."""
        profiles = view.profile_ids()
        chosen = profile if profile is not None else (profiles[0] if profiles else None)
        if chosen is None:
            return PricesOut(
                profiles=profiles,
                profile=None,
                profile_file=False,
                calendar=None,
                symbols=[],
                server_time=None,
            )
        try:
            summary = view.summary(chosen, now())
        except NotFound as e:
            raise _not_found("profile") from e
        calendar = summary.calendar
        rule = view.profiles[chosen].server_time if chosen in view.profiles else None
        return PricesOut(
            profiles=profiles,
            profile=chosen,
            server_time=None
            if rule is None
            else ServerTimeOut(zone=rule.zone, shift_hours=rule.shift_hours),
            profile_file=summary.profile_file,
            calendar=None
            if calendar is None
            else CalendarOut(version=calendar.version, last_day=calendar.last_day.isoformat()),
            symbols=[
                SymbolOut(
                    symbol=s.symbol,
                    cached_from=s.cached_from,
                    cached_to=s.cached_to,
                    months=s.months,
                    history_from=s.history_from,
                    gaps=s.gaps,
                    longest_gap=None
                    if s.longest_gap is None
                    else LongestGapOut(
                        start=s.longest_gap.start,
                        end=s.longest_gap.end,
                        minutes=s.longest_gap.minutes,
                    ),
                    closed_weekdays=s.closed_weekdays,
                    outliers=s.outliers,
                )
                for s in summary.symbols
            ],
        )

    @router.get(base)
    def months(profile: str, symbol: str) -> MonthsOut:
        """The symbol's months from January of its first year to the current UTC month."""
        try:
            found = view.months(profile, symbol, now())
        except NotFound as e:
            raise _not_found("profile or symbol") from e
        return MonthsOut(
            months=[
                MonthOut(month=m.month, status=m.status, version=m.version, gaps=m.gaps)
                for m in found.months
            ],
            closed_weekdays=found.closed_weekdays,
        )

    @router.get(base + "/gaps")
    def gaps(profile: str, symbol: str, limit: int = limit_q, offset: int = offset_q) -> GapsOut:
        """The symbol's gaps, longest first and the earlier of equal ones first."""
        try:
            page, total = view.gaps(profile, symbol, limit, offset)
        except NotFound as e:
            raise _not_found("profile or symbol") from e
        return GapsOut(
            gaps=[PriceGapOut(start=g.start, end=g.end, minutes=g.minutes) for g in page],
            total=total,
        )

    @router.get(base + "/outliers")
    def outliers(
        profile: str, symbol: str, limit: int = limit_q, offset: int = offset_q
    ) -> OutliersOut:
        """The symbol's outlier bars in time order."""
        try:
            page, total = view.outliers(profile, symbol, limit, offset)
        except NotFound as e:
            raise _not_found("profile or symbol") from e
        return OutliersOut(
            outliers=[PriceOutlierOut(time=o.time, reason=o.reason) for o in page],
            total=total,
        )

    @router.get("/api/v1/data/datasets")
    def datasets() -> DatasetsOut:
        """Every stored dataset name and scope with its latest version."""
        return DatasetsOut(
            datasets=[
                ReferenceDatasetOut(
                    name=d.name,
                    kind=d.kind,
                    scope=d.scope,
                    description=d.description,
                    latest=d.latest,
                    rows=d.rows,
                    first_utc=_utc(d.first_utc),
                    last_utc=_utc(d.last_utc),
                    imported_utc=_utc(d.imported_utc),
                    source=d.source,
                )
                for d in view.datasets()
            ]
        )

    @router.get("/api/v1/data/datasets/{name}/{scope}")
    def versions(name: str, scope: str) -> VersionsOut:
        """Every version of the dataset, newest first."""
        found = view.versions(name, scope)
        if found is None:
            raise HTTPException(404, escape_controls(f"dataset {name}/{scope} not found"))
        return VersionsOut(
            versions=[
                VersionOut(
                    version=v.number,
                    rows=v.rows,
                    first_utc=_utc(v.first_utc),
                    last_utc=_utc(v.last_utc),
                    imported_utc=_utc(v.imported_utc),
                    source=v.source,
                    rows_sha256=v.rows_sha256,
                )
                for v in found
            ]
        )

    return router
