"""Every registered strategy type meets the parameter, version and id rules, so `./check.sh`
fails on one that does not (B1-strategy-sdk AC-27, AC-28, D-6, D-8)."""

import pytest
from pydantic import Field

from backtester.domain.strategy.checks import registry_problems, type_problems
from backtester.domain.strategy.registry import REGISTERED, STRATEGY_TYPES
from strategies import (
    TEST_TYPES,
    AListParam,
    EmptyCategory,
    FreeText,
    GoodParams,
    LongNames,
    MultiFrame,
    NameLength,
    NoCategory,
    NoDefault,
    NoDescription,
    NoMaximum,
    NoMinimum,
    bad_type,
)


def test_registered_types_meet_every_rule() -> None:
    # Every registered type, before any is keyed by id, so two sharing an id are seen (AC-28).
    assert registry_problems(REGISTERED) == []
    assert STRATEGY_TYPES == {t.type_id: t for t in REGISTERED}


def test_the_registry_check_sees_a_shared_id() -> None:
    twin = type("Twin", (REGISTERED[0],), {})
    assert registry_problems([*REGISTERED, twin]) == [f"{twin.type_id}: type id used by two types"]


def test_a_type_meeting_every_rule() -> None:
    assert type_problems(bad_type("good", GoodParams)) == []
    assert type_problems(MultiFrame) == []  # no parameters at all


# AC-27


@pytest.mark.parametrize(
    ("params", "problem"),
    [
        (NoDescription, "bad: parameter n has no description"),
        (NoCategory, "bad: parameter n has no category"),
        (EmptyCategory, "bad: parameter n has no category"),
        (NoDefault, "bad: parameter n has no default"),
        (NoMaximum, "bad: parameter n has no maximum"),
        (NoMinimum, "bad: parameter n has no minimum"),
        (FreeText, "bad: parameter n is neither a number, a boolean nor a choice"),
        (AListParam, "bad: parameter n is neither a number, a boolean nor a choice"),
    ],
)
def test_a_broken_parameter_is_named(params: type, problem: str) -> None:
    t = bad_type("bad", params)
    assert type_problems(t) == [problem]
    assert registry_problems([t]) == [problem]


# AC-28


@pytest.mark.parametrize("version", [0, -1, "1", 1.0, True, None])
def test_a_version_that_is_not_an_integer_from_1(version: object) -> None:
    t = bad_type("bad", GoodParams, version)
    assert type_problems(t) == [f"bad: version {version!r} is not an integer of at least 1"]


def test_two_types_sharing_an_id() -> None:
    a, b = bad_type("same", GoodParams), bad_type("same", GoodParams)
    assert registry_problems([a, b]) == ["same: type id used by two types"]


# AC-32: the chart elements of the default parameters


def test_test_types_meet_every_rule() -> None:
    assert registry_problems(list(TEST_TYPES.values())) == []


@pytest.mark.parametrize(
    ("n", "problem"),
    [
        (0, "a chart element has an empty name"),
        (41, f"chart element name {'x' * 41!r} is over 40 characters"),
    ],
)
def test_broken_default_elements_are_named(n: int, problem: str) -> None:
    defaults = type(
        "Defaults",
        (NameLength,),
        {
            "__annotations__": {"n": int},
            "n": Field(n, ge=0, le=60, description="n", json_schema_extra={"x-category": "E"}),
        },
    )
    t = type("Broken", (LongNames,), {"type_id": "broken_elements", "Params": defaults})
    assert type_problems(t) == [f"broken_elements: {problem}"]


def test_elements_that_raise_are_named() -> None:
    class Raises(LongNames):
        type_id = "raises"

        @classmethod
        def chart_elements(cls, params):  # type: ignore[override]
            raise RuntimeError("no")

    assert type_problems(Raises) == [
        "raises: chart elements of the default parameters fail: RuntimeError: no"
    ]
