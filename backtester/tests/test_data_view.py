"""The data-view use case with fakes (B2-data-view AC-2–AC-11, 6.1–6.9)."""

from datetime import UTC, date, datetime, timedelta

import pytest
from fakes import FakeCache, FakeDatasetStore, calendar_rows, store_calendar

from backtester.app.data_view import DataView, NotFound
from backtester.domain.market.broker import Bar, BrokerProfile, ServerTimeRule
from backtester.domain.market.quality import QualityCheck

P = "metaquotes-demo"
RULE = ServerTimeRule(zone="UTC", shift_hours=0)
NOW = datetime(2025, 6, 15, 12, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
STEP = timedelta(minutes=29)  # 28 minutes with no bar between two bars: never a gap


def profile(*symbols: str) -> BrokerProfile:
    return BrokerProfile.model_validate(
        {
            "id": P,
            "mt5_server": "MetaQuotes-Demo",
            "server_time": {"zone": "UTC", "shift_hours": 0},
            "symbols": {s: s for s in symbols},
            "demo_expiry": {"rule": "r", "source": "s"},
        }
    )


def series(start: datetime, end: datetime, holes=(), spiky=()) -> list[Bar]:
    """M1 bars over `[start, end)` without the minutes of `holes` (pairs `[a, b)`); a bar at a
    time in `spiky` has a huge range. One bar every `STEP` keeps the tests fast and finds no gap:
    a hole under 30 minutes is never one (B1-market-data AC-26). A bar stands on each boundary
    the tests name: the minute before each hole, its end, and each spiky time."""
    times = set(spiky)
    t = start
    while t < end:
        times.add(t)
        t += STEP
    times |= {a - MINUTE for a, _ in holes} | {b for _, b in holes}
    return [
        Bar(t, 1.1, 2.0 if t in spiky else 1.1001, 1.1, 1.1, 1, 0)
        for t in sorted(times)
        if start <= t < end and not any(a <= t < b for a, b in holes)
    ]


def fill(cache: FakeCache, symbol: str, bars: list[Bar]) -> None:
    """Stores the bars month by month as the cache does."""
    by_month: dict[str, list[Bar]] = {}
    for b in bars:
        by_month.setdefault(f"{b.time_utc.year:04d}-{b.time_utc.month:02d}", []).append(b)
    for month, found in by_month.items():
        cache.add(P, symbol, month, found)


def env(*, symbols=("EURUSD", "XAUUSD"), calendar=True, with_profile=True, status=None):
    cache, store = FakeCache(), FakeDatasetStore()
    if calendar:
        rows = calendar_rows(list(symbols), RULE, date(2025, 1, 1), date(2025, 4, 30), status)
        store_calendar(store, P, rows, NOW)
    found = {P: profile(*symbols)} if with_profile else {}
    return DataView(cache, store, found), cache, store


def day(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def columns_read(cache: FakeCache) -> list[tuple]:
    return [r for r in cache.reads if r[0] == "columns"]


# AC-2, AC-3, 6.2


def test_summary_counts_a_gap_across_a_month_end_once() -> None:
    view, cache, _ = env()
    hole = (day(2025, 2, 28, 23), day(2025, 3, 1, 1))
    fill(cache, "EURUSD", series(day(2025, 2, 1), day(2025, 4, 1), [hole]))
    summary = view.summary(P, NOW)
    assert summary.calendar is not None
    assert (summary.calendar.version, summary.calendar.last_day) == (1, date(2025, 4, 30))
    eur, xau = summary.symbols
    assert (eur.symbol, eur.cached_from, eur.cached_to, eur.months) == (
        "EURUSD",
        "2025-02",
        "2025-03",
        2,
    )
    assert (eur.gaps, eur.closed_weekdays, eur.outliers) == (1, 0, 0)
    assert eur.history_from == "2025-01-01"
    assert eur.longest_gap is not None
    assert (eur.longest_gap.start, eur.longest_gap.end, eur.longest_gap.minutes) == (
        "2025-02-28T23:00:00Z",
        "2025-03-01T01:00:00Z",
        120,
    )
    assert (xau.months, xau.cached_from, xau.gaps, xau.longest_gap) == (0, None, None, None)


def test_columns_check_equals_the_bar_check() -> None:
    view, cache, _ = env()
    holes = [(day(2025, 2, 10, 4), day(2025, 2, 10, 6)), (day(2025, 3, 3), day(2025, 3, 3, 1))]
    spiky = [day(2025, 3, 5, 12)]
    bars = series(day(2025, 2, 1), day(2025, 4, 1), holes, spiky)
    fill(cache, "EURUSD", bars)
    rows = calendar_rows(["EURUSD"], RULE, date(2025, 1, 1), date(2025, 4, 30))
    direct = QualityCheck(RULE, rows, date(2025, 4, 30), day(2025, 2, 1), day(2025, 4, 1))
    direct.add(bars)
    expected = direct.result(None)
    gaps, total = view.gaps(P, "EURUSD", 500, 0)
    assert total == len(expected["gaps"]) == 2
    assert sorted((g.start, g.end, g.minutes) for g in gaps) == sorted(
        (g["start_utc"], g["end_utc"], g["minutes"]) for g in expected["gaps"]
    )
    found, count = view.outliers(P, "EURUSD", 500, 0)
    assert count == len(expected["outliers"]) == 1
    assert [(o.time, o.reason) for o in found] == [("2025-03-05T12:00:00Z", "range")]


# AC-4, AC-5, 6.1, 6.3


def test_months_cover_the_years_with_statuses() -> None:
    status = {date(2025, 1, d): "unknown" for d in range(1, 32)}
    view, cache, _ = env(status=status)
    fill(cache, "EURUSD", series(day(2025, 2, 1), day(2025, 3, 1)))
    fill(cache, "EURUSD", series(day(2025, 4, 1), day(2025, 4, 3)))
    entries = view.months(P, "EURUSD", NOW).months
    assert [e.month for e in entries] == [f"2025-{m:02d}" for m in range(1, 7)]
    assert [e.status for e in entries] == [
        "before_history",
        "cached",
        "not_cached",
        "cached",
        "not_cached",
        "current",
    ]
    assert [e.version for e in entries] == [None, 1, None, 1, None, None]


def test_months_start_in_january_of_the_earlier_year() -> None:
    view, cache, _ = env(symbols=("EURUSD",))
    fill(cache, "EURUSD", series(day(2025, 2, 1), day(2025, 2, 2)))
    first = view.months(P, "EURUSD", day(2026, 1, 20)).months
    assert (first[0].month, first[-1].month, len(first)) == ("2025-01", "2026-01", 13)
    empty = DataView(FakeCache(), FakeDatasetStore(), {P: profile("EURUSD")})
    only = empty.months(P, "EURUSD", day(2026, 3, 1)).months
    assert (only[0].month, only[-1].month, only[-1].status) == ("2026-01", "2026-03", "current")


def test_months_of_an_uncached_symbol_start_at_its_calendar_history() -> None:
    status = {date(2025, 1, d): "unknown" for d in range(1, 32)}
    view, _, _ = env(status=status)
    xau = view.summary(P, NOW).symbols[1]
    assert (xau.symbol, xau.months, xau.history_from) == ("XAUUSD", 0, "2025-02-01")
    assert (xau.gaps, xau.longest_gap, xau.closed_weekdays, xau.outliers) == (None,) * 4
    result = view.months(P, "XAUUSD", day(2026, 3, 1))
    entries = result.months
    assert (entries[0].month, entries[-1].month, len(entries)) == ("2025-01", "2026-03", 15)
    assert [e.status for e in entries[:2]] == ["before_history", "not_cached"]
    assert all(e.gaps is None for e in entries) and result.closed_weekdays is None


def test_status_not_cached_month_splits_the_runs() -> None:
    view, cache, _ = env()
    hole = (day(2025, 2, 28, 22), day(2025, 3, 1))  # the last 2 h of the cached February
    fill(cache, "EURUSD", series(day(2025, 2, 1), day(2025, 3, 1), [hole]))
    fill(cache, "EURUSD", series(day(2025, 4, 1), day(2025, 4, 5)))
    gaps, total = view.gaps(P, "EURUSD", 10, 0)
    assert total == 1 and (gaps[0].start, gaps[0].minutes) == ("2025-02-28T22:00:00Z", 120)
    entries = {e.month: e for e in view.months(P, "EURUSD", NOW).months}
    assert (entries["2025-03"].status, entries["2025-03"].gaps) == ("not_cached", 0)
    assert entries["2025-02"].gaps == 1


def test_months_use_the_latest_version_and_count_gaps_where_they_start() -> None:
    view, cache, _ = env()
    full = series(day(2025, 2, 1), day(2025, 3, 1))
    hole = [(day(2025, 2, 3), day(2025, 2, 3, 2))]
    cache.add(P, "EURUSD", "2025-02", full)
    cache.add(P, "EURUSD", "2025-02", series(day(2025, 2, 1), day(2025, 3, 1), hole))
    assert view.gaps(P, "EURUSD", 10, 0)[1] == 1
    cache.add(P, "EURUSD", "2025-02", full)
    assert view.gaps(P, "EURUSD", 10, 0)[1] == 0
    entry = next(e for e in view.months(P, "EURUSD", NOW).months if e.month == "2025-02")
    assert (entry.version, entry.gaps) == (3, 0)


# AC-6, AC-7


def test_gaps_longest_first_earlier_on_ties_and_paged() -> None:
    view, cache, _ = env()
    holes = [
        (day(2025, 2, 3, 1), day(2025, 2, 3, 2)),
        (day(2025, 2, 5, 1), day(2025, 2, 5, 2, 30)),
        (day(2025, 2, 7, 1), day(2025, 2, 7, 2)),
    ]
    fill(cache, "EURUSD", series(day(2025, 2, 1), day(2025, 3, 1), holes))
    page, total = view.gaps(P, "EURUSD", 2, 0)
    assert total == 3
    assert [(g.start[:10], g.minutes) for g in page] == [("2025-02-05", 90), ("2025-02-03", 60)]
    rest, _ = view.gaps(P, "EURUSD", 2, 2)
    assert [(g.start[:10], g.minutes) for g in rest] == [("2025-02-07", 60)]
    assert view.gaps(P, "EURUSD", 2, 5) == ([], 3)


def test_outliers_in_time_order_and_paged() -> None:
    view, cache, _ = env()
    spiky = [day(2025, 2, 9, 3), day(2025, 2, 2, 3), day(2025, 2, 20, 3)]
    fill(cache, "EURUSD", series(day(2025, 2, 1), day(2025, 3, 1), spiky=spiky))
    found, total = view.outliers(P, "EURUSD", 2, 0)
    assert total == 3 and [o.time[:10] for o in found] == ["2025-02-02", "2025-02-09"]
    assert {o.reason for o in found} == {"range"}
    assert [o.time[:10] for o in view.outliers(P, "EURUSD", 2, 2)[0]] == ["2025-02-20"]
    assert view.summary(P, NOW).symbols[0].outliers == 3


# AC-2, 6.5


def test_summary_lists_a_cache_only_symbol() -> None:
    view, cache, _ = env()
    fill(cache, "GBPUSD", series(day(2025, 2, 1), day(2025, 2, 2)))
    symbols = view.summary(P, NOW).symbols
    assert [s.symbol for s in symbols] == ["EURUSD", "GBPUSD", "XAUUSD"]
    gbp = symbols[1]
    assert (gbp.months, gbp.gaps, gbp.history_from) == (1, 0, None)
    assert view.months(P, "GBPUSD", NOW).months[1].status == "cached"


# AC-8, 6.6


def test_no_profile_file_reads_as_nulls() -> None:
    view, cache, _ = env(with_profile=False)
    fill(cache, "EURUSD", series(day(2025, 2, 1), day(2025, 2, 2)))
    assert view.profile_ids() == [P]
    summary = view.summary(P, NOW)
    assert (summary.calendar, summary.profile_file) == (None, False)
    [eur] = summary.symbols
    assert (eur.months, eur.history_from, eur.gaps, eur.longest_gap) == (1, None, None, None)
    assert (eur.closed_weekdays, eur.outliers) == (None, None)
    result = view.months(P, "EURUSD", NOW)
    assert result.closed_weekdays is None
    statuses = [e.status for e in result.months]
    assert statuses == ["not_cached", "cached"] + ["not_cached"] * 3 + ["current"]
    assert view.gaps(P, "EURUSD", 10, 0) == ([], 0)
    assert view.outliers(P, "EURUSD", 10, 0) == ([], 0)


def test_no_calendar_reads_as_nulls() -> None:
    view, cache, _ = env(calendar=False)
    fill(cache, "EURUSD", series(day(2025, 2, 1), day(2025, 2, 2)))
    summary = view.summary(P, NOW)
    assert summary.calendar is None
    eur, xau = summary.symbols
    assert (eur.months, eur.history_from, eur.gaps, eur.outliers) == (1, None, None, None)
    assert (xau.months, xau.gaps) == (0, None)
    assert view.gaps(P, "EURUSD", 10, 0) == ([], 0)
    assert all(e.gaps is None for e in view.months(P, "EURUSD", NOW).months)


def test_unknown_profile_or_symbol_is_not_found() -> None:
    view, _, _ = env()
    with pytest.raises(NotFound):
        view.summary("nothing", NOW)
    with pytest.raises(NotFound):
        view.months(P, "NOPE", NOW)
    with pytest.raises(NotFound):
        view.gaps("../x", "EURUSD", 10, 0)


# AC-9, AC-10, 6.9


def test_datasets_two_scopes_of_one_dataset_are_two_rows() -> None:
    view, _, store = env()
    rows = calendar_rows(["EURUSD"], RULE, date(2025, 1, 1), date(2025, 1, 3))
    store_calendar(store, "other-broker", rows, NOW)
    store_calendar(store, P, rows[:2], NOW + timedelta(days=1))
    listed = view.datasets()
    assert [(d.name, d.scope, d.latest) for d in listed] == [
        ("trading_calendar", P, 2),
        ("trading_calendar", "other-broker", 1),
    ]
    first = listed[0]
    assert (first.kind, first.rows, first.source) == ("effective_dated", 2, "test")
    assert first.description
    versions = view.versions("trading_calendar", P)
    assert versions is not None and [v.number for v in versions] == [2, 1]
    assert view.versions("trading_calendar", "nothing") is None


# D-1, AC-3


def test_a_second_call_reads_no_month_and_a_change_rechecks_one_symbol() -> None:
    view, cache, _ = env()
    for symbol in ("EURUSD", "XAUUSD"):
        fill(cache, symbol, series(day(2025, 2, 1), day(2025, 2, 3)))
    view.summary(P, NOW)
    assert len(columns_read(cache)) == 2
    view.summary(P, NOW)
    view.months(P, "EURUSD", NOW)
    view.gaps(P, "XAUUSD", 10, 0)
    assert len(columns_read(cache)) == 2
    cache.add(P, "EURUSD", "2025-02", series(day(2025, 2, 1), day(2025, 2, 4)))
    view.summary(P, NOW)
    assert columns_read(cache)[2:] == [("columns", P, "EURUSD", "2025-02", 2)]


def test_warm_checks_every_symbol_once() -> None:
    view, cache, _ = env()
    fill(cache, "EURUSD", series(day(2025, 2, 1), day(2025, 2, 3)))
    view.warm(NOW)
    reads = len(columns_read(cache))
    assert reads == 1
    view.summary(P, NOW)
    assert len(columns_read(cache)) == reads
