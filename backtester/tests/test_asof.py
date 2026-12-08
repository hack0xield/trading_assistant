"""As-of reads, hand cases (B1-reference-data AC-24–AC-27)."""

from datetime import UTC, datetime

import pytest

from backtester.domain.refdata.asof import AsOfDataset
from backtester.domain.refdata.definition import parse_definition


def definition(kind: str = "effective_dated", earliest: bool = False, key=("symbol",)):
    time_column = {"effective_dated": "valid_from", "series": "time", "events": "time"}[kind]
    columns = {"symbol": "text", time_column: "time", "value": "number"}
    if kind == "events":
        columns["published"] = "time?"
    return parse_definition(
        {
            "name": "d",
            "kind": kind,
            "scope": "global",
            "description": "test",
            "key": list(key),
            "columns": columns,
            "earliest_applies_before": earliest,
        },
        "d.json",
    )


def day(m: int, d: int, y: int = 2024, h: int = 0) -> datetime:
    return datetime(y, m, d, h, tzinfo=UTC)


ROWS = [
    {"symbol": "A", "valid_from": day(1, 10), "value": 2.0},
    {"symbol": "A", "valid_from": day(1, 1), "value": 1.0},
    {"symbol": "B", "valid_from": day(1, 5), "value": 9.0},
]


# AC-24


def test_latest_row_not_after_t() -> None:
    data = AsOfDataset(definition(), ROWS)
    assert data.row(("A",), day(1, 5))["value"] == 1.0  # type: ignore[index]
    assert data.row(("A",), day(1, 10))["value"] == 2.0  # type: ignore[index]
    assert data.row(("A",), day(2, 1))["value"] == 2.0  # type: ignore[index]
    assert data.row(("B",), day(1, 4)) is None
    assert data.row(("C",), day(1, 5)) is None
    assert not data.earliest_used


def test_row_values_are_a_copy() -> None:
    data = AsOfDataset(definition(), ROWS)
    row = data.row(("A",), day(1, 5))
    assert row == {"symbol": "A", "valid_from": day(1, 1), "value": 1.0}
    row["value"] = 5.0  # type: ignore[index]
    assert data.row(("A",), day(1, 5))["value"] == 1.0  # type: ignore[index]


def test_series_and_empty_key() -> None:
    d = definition("series", key=())
    data = AsOfDataset(d, [{"symbol": "x", "time": day(1, 2), "value": 3.0}])
    assert data.row((), day(1, 3))["value"] == 3.0  # type: ignore[index]
    assert data.row((), day(1, 1)) is None


def test_wrong_key_length() -> None:
    with pytest.raises(TypeError, match="takes 1 key values, got 2"):
        AsOfDataset(definition(), ROWS).row(("A", "B"), day(1, 5))


# AC-25


def test_earliest_row_applies_before_when_the_definition_says_so() -> None:
    data = AsOfDataset(definition(earliest=True), ROWS)
    assert data.row(("A",), day(1, 5))["value"] == 1.0  # type: ignore[index]
    assert not data.earliest_used
    assert data.row(("A",), day(12, 31, 2023))["value"] == 1.0  # type: ignore[index]
    assert data.earliest_used
    assert data.row(("C",), day(12, 31, 2023)) is None


def test_without_the_flag_there_is_no_value_before_the_first_row() -> None:
    data = AsOfDataset(definition(), ROWS)
    assert data.row(("A",), day(12, 31, 2023)) is None
    assert not data.earliest_used


# AC-26


EVENTS = [
    {"symbol": "x", "time": day(1, 2), "value": 1.0, "published": None},
    {"symbol": "x", "time": day(1, 8), "value": 2.0, "published": day(1, 3)},
    {"symbol": "x", "time": day(1, 4), "value": 3.0, "published": day(1, 6)},
    {"symbol": "x", "time": day(1, 9), "value": 4.0, "published": None},
]


def values(rows: list) -> list[float]:
    return [r["value"] for r in rows]


def test_events_hidden_until_published_and_later_times_shown() -> None:
    data = AsOfDataset(definition("events", key=()), EVENTS)
    # Known on 01-05: the event at 01-08 was published on 01-03; the one at 01-04 only on 01-06.
    assert values(data.events(day(1, 1), day(1, 9), day(1, 5))) == [1.0, 2.0]
    assert values(data.events(day(1, 1), day(1, 9), day(1, 6))) == [1.0, 3.0, 2.0]


def test_events_end_is_excluded_and_start_included() -> None:
    data = AsOfDataset(definition("events", key=()), EVENTS)
    assert values(data.events(day(1, 2), day(1, 9), day(2, 1))) == [1.0, 3.0, 2.0]
    assert values(data.events(day(1, 2), day(1, 9, h=1), day(2, 1))) == [1.0, 3.0, 2.0, 4.0]


def test_kinds_offer_their_own_read() -> None:
    with pytest.raises(TypeError):
        AsOfDataset(definition("events", key=()), EVENTS).row((), day(1, 1))
    with pytest.raises(TypeError):
        AsOfDataset(definition(), ROWS).events(day(1, 1), day(1, 2), day(1, 2))


# AC-27


def test_a_newer_version_with_later_rows_reads_the_same_up_to_t() -> None:
    t = day(1, 15)
    older = AsOfDataset(definition(earliest=True), ROWS)
    newer = AsOfDataset(
        definition(earliest=True),
        [*ROWS, {"symbol": "A", "valid_from": day(1, 20), "value": 7.0},
         {"symbol": "B", "valid_from": day(2, 1), "value": 8.0}],
    )  # fmt: skip
    for when in [day(12, 1, 2023), day(1, 1), day(1, 9), day(1, 10), t]:
        for key in [("A",), ("B",)]:
            assert newer.row(key, when) == older.row(key, when)
    assert newer.row(("A",), day(1, 20))["value"] == 7.0  # type: ignore[index]
