"""The run's calendar view after the version's last day, and the missing-dataset texts
(B1-market-data AC-40, AC-41, AC-44, D-9, D-11). Server time `Europe/Athens`: UTC+2 in winter;
2026-11-30 is a Monday."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fakes import FakeDatasetStore, spec_values

from backtester.app.datasets import DatasetUnavailable, import_rows, resolve
from backtester.domain.market.broker import ServerTimeRule
from backtester.domain.refdata.asof import AsOfDataset
from backtester.domain.refdata.calendar import CalendarAsOf
from backtester.domain.refdata.definition import parse_definition

RULE = ServerTimeRule(zone="Europe/Athens")
P = "metaquotes-demo"
NOW = datetime(2026, 12, 2, tzinfo=UTC)
DATASETS = Path(__file__).resolve().parents[1] / "datasets"


def definition(name: str):
    return parse_definition(json.loads((DATASETS / f"{name}.json").read_text()), f"{name}.json")


DEFS = {n: definition(n) for n in ("trading_calendar", "instrument_specs")}


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def server(*args: int) -> datetime:
    return RULE.to_utc(datetime(*args))


def calendar_row(day: date, status: str = "open") -> dict:
    start = server(day.year, day.month, day.day)
    brk = (start + timedelta(hours=23), start + timedelta(hours=25)) if status == "open" else None
    return {
        "symbol": "EURUSD",
        "valid_from": start,
        "status": status,
        "break_start": brk[0] if brk else None,
        "break_end": brk[1] if brk else None,
    }


ROWS = [calendar_row(date(2026, 11, 27)), calendar_row(date(2026, 11, 28), "closed")] + [
    calendar_row(date(2026, 11, 29), "closed"),
    calendar_row(date(2026, 11, 30)),
]


@pytest.fixture
def store() -> FakeDatasetStore:
    s = FakeDatasetStore()
    import_rows(DEFS["trading_calendar"], ROWS, "test", "x", P, NOW, s)
    return s


def calendar(store: FakeDatasetStore) -> CalendarAsOf:
    data = resolve("trading_calendar", None, DEFS, store, P, RULE).data
    assert isinstance(data, CalendarAsOf)
    return data


# AC-40


def test_a_read_after_the_last_day_is_unknown(store: FakeDatasetStore) -> None:
    found = calendar(store).row(("EURUSD",), server(2026, 12, 1, 0))
    assert found == {
        "symbol": "EURUSD",
        "valid_from": utc(2026, 11, 30, 22),
        "status": "unknown",
        "break_start": None,
        "break_end": None,
    }


def test_a_read_on_the_last_day_is_its_row(store: FakeDatasetStore) -> None:
    found = calendar(store).row(("EURUSD",), server(2026, 11, 30, 23))
    assert found == ROWS[-1]


def test_a_weekend_after_the_last_day_is_unknown_not_open(store: FakeDatasetStore) -> None:
    found = calendar(store).row(("EURUSD",), server(2026, 12, 5, 12))
    assert found is not None
    assert (found["status"], found["valid_from"]) == ("unknown", utc(2026, 12, 4, 22))


def test_the_last_days_d1_bar_reads_unknown(store: FakeDatasetStore) -> None:
    # Spec 6.15: a D1 bar's known time is its open plus one day, the next broker day's start.
    known = server(2026, 11, 30) + timedelta(days=1)
    assert calendar(store).row(("EURUSD",), known)["status"] == "unknown"  # type: ignore[index]


def test_an_unknown_symbol_still_reads_nothing(store: FakeDatasetStore) -> None:
    assert calendar(store).row(("GBPUSD",), server(2026, 12, 1, 0)) is None


def test_a_summer_last_day_starts_its_next_day_at_21_utc() -> None:
    s = FakeDatasetStore()
    import_rows(DEFS["trading_calendar"], [calendar_row(date(2025, 7, 14))], "t", "x", P, NOW, s)
    view = resolve("trading_calendar", None, DEFS, s, P, RULE).data
    assert view.row(("EURUSD",), utc(2025, 7, 14, 20, 59))["status"] == "open"  # type: ignore[index]
    assert view.row(("EURUSD",), utc(2025, 7, 14, 21))["status"] == "unknown"  # type: ignore[index]


# AC-41


def test_a_pinned_calendar_uses_its_own_last_day(store: FakeDatasetStore) -> None:
    more = [*ROWS, calendar_row(date(2026, 12, 1))]
    import_rows(DEFS["trading_calendar"], more, "test", "y", P, NOW, store)
    pinned = resolve("trading_calendar", 1, DEFS, store, P, RULE).data
    latest = resolve("trading_calendar", None, DEFS, store, P, RULE).data
    t = server(2026, 12, 1, 12)
    assert pinned.row(("EURUSD",), t)["status"] == "unknown"  # type: ignore[index]
    assert latest.row(("EURUSD",), t)["status"] == "open"  # type: ignore[index]


def test_instrument_specs_reads_are_unchanged() -> None:
    s = FakeDatasetStore()
    row = {"symbol": "EURUSD", "valid_from": utc(2026, 11, 1), **spec_values()}
    import_rows(DEFS["instrument_specs"], [row], "t", "x", P, NOW, s)
    view = resolve("instrument_specs", None, DEFS, s, P, RULE).data
    assert type(view) is AsOfDataset
    assert view.row(("EURUSD",), utc(2027, 6, 1)) == row


# AC-42


def test_reads_are_the_same_every_time_and_store_nothing(store: FakeDatasetStore) -> None:
    before = {k: list(v) for k, v in store.stored.items()}
    t = server(2026, 12, 3, 9)
    first = calendar(store).row(("EURUSD",), t)
    assert calendar(store).row(("EURUSD",), t) == first
    assert store.stored == before


# AC-43, AC-44


def test_a_profile_with_no_calendar_names_infer_calendar() -> None:
    with pytest.raises(DatasetUnavailable) as e:
        resolve("trading_calendar", None, DEFS, FakeDatasetStore(), P, RULE)
    assert str(e.value) == (
        f"dataset trading_calendar has no version for broker profile {P}; "
        "run bt data infer-calendar"
    )


def test_a_calendar_of_another_profile_only_names_infer_calendar(store: FakeDatasetStore) -> None:
    with pytest.raises(DatasetUnavailable) as e:
        resolve("trading_calendar", None, DEFS, store, "other", RULE)
    assert str(e.value) == (
        "dataset trading_calendar has no version for broker profile other; "
        "run bt data infer-calendar"
    )


@pytest.mark.parametrize("other", [False, True])
def test_instrument_specs_with_no_version_has_no_hint(other: bool) -> None:
    s = FakeDatasetStore()
    if other:
        row = {"symbol": "EURUSD", "valid_from": utc(2026, 11, 1), **spec_values()}
        import_rows(DEFS["instrument_specs"], [row], "t", "x", "other", NOW, s)
    with pytest.raises(DatasetUnavailable) as e:
        resolve("instrument_specs", None, DEFS, s, P, RULE)
    expected = (
        f"dataset instrument_specs has no version for broker profile {P}"
        if other
        else "dataset instrument_specs has no versions"
    )
    assert str(e.value) == expected
