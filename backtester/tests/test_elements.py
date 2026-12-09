"""Chart element declarations and values (B1-strategy-sdk AC-32, AC-35, D-9, D-10)."""

import pytest

from backtester.domain.strategy.elements import (
    ChartElement,
    Marker,
    Zone,
    check_value,
    declared_problems,
)

GOOD = [
    ChartElement("ZigZag", "line"),
    ChartElement("E50", "level"),
    ChartElement("Margin zone", "zone"),
    ChartElement("Rollover", "marker"),
]


def test_every_kind_declared_once_is_fine() -> None:
    assert declared_problems(GOOD) == []
    assert declared_problems([]) == []
    assert declared_problems([ChartElement("x" * 40, "line")]) == []


@pytest.mark.parametrize(
    ("elements", "problem"),
    [
        ([ChartElement("", "line")], "a chart element has an empty name"),
        (
            [ChartElement("a", "line"), ChartElement("a", "level")],
            "chart element 'a' is declared twice",
        ),
        ([ChartElement("x" * 41, "line")], f"chart element name {'x' * 41!r} is over 40"),
        ([ChartElement("a\tb", "line")], "chart element name 'a\\tb' has a control character"),
        ([ChartElement("a‎b", "line")], "has a control character"),
        ([ChartElement("a", "pending_order")], "chart element 'a' has kind 'pending_order'"),
        ([ChartElement("a", "Line")], "chart element 'a' has kind 'Line'"),
        ([("a", "line")], "is not a ChartElement"),
    ],
)
def test_a_broken_declaration_is_named(elements: list, problem: str) -> None:
    [found] = declared_problems(elements)
    assert problem in found


@pytest.mark.parametrize(
    ("kind", "value", "stored"),
    [
        ("line", 1, 1.0),
        ("level", -2.5, -2.5),
        ("zone", Zone(1, 1), Zone(1.0, 1.0)),
        ("marker", Marker(1.5), Marker(1.5, None)),
        ("marker", Marker(1.5, "False"), Marker(1.5, "False")),
    ],
)
def test_values_of_the_right_shape(kind: str, value: object, stored: object) -> None:
    assert check_value(kind, value) == stored


@pytest.mark.parametrize(
    ("kind", "value"),
    [
        ("line", float("nan")),
        ("level", True),
        ("line", Marker(1.0)),
        ("zone", (1.0, 2.0)),
        ("zone", Zone(2.0, 1.0)),
        ("zone", Zone(1.0, float("inf"))),
        ("marker", 1.0),
        ("marker", Marker(1.0, "x" * 41)),
        ("marker", Marker(1.0, "\x1b[31m")),
        ("marker", Marker(1.0, 5)),  # type: ignore[arg-type]
    ],
)
def test_values_of_the_wrong_shape(kind: str, value: object) -> None:
    with pytest.raises(ValueError):
        check_value(kind, value)
