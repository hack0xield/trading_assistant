"""The parameters of the shared parts and the session and volatility filters (B1-shared-parts
AC-5–AC-12, 6.1, 6.2, 6.16)."""

from datetime import UTC, datetime, timedelta

import pytest
from test_engine import run_full

from backtester.domain.market.broker import Bar
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.config import ConfigError, config_schema, parse_config
from strategies import TYPES, PartsProbe, PartsProbeParams

M1 = Timeframe.M1
MINUTE = timedelta(minutes=1)


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def flat(start: datetime, n: int, spread: float = 0.0) -> list[Bar]:
    """`n` M1 bars from `start`, each `spread` high to low (100 points at 0.001)."""
    return [
        Bar(start + i * MINUTE, 1.1, 1.1 + spread / 2, 1.1 - spread / 2, 1.1, 1, 0)
        for i in range(n)
    ]


def probe(params: dict, bars: list[Bar], step: datetime, side: str = "buy"):
    strategy = PartsProbe(PartsProbeParams(**params), {step: side})
    return run_full(strategy, bars, tf=M1).signals


def names(signals) -> list[tuple[str, str | None]]:
    return [(s.name, s.text) for s in signals]


def allowed(session: str, step: str) -> bool:
    """Whether the filter lets an entry at the step time (the close of the bar before it)."""
    when = at(step)
    signals = probe({"session": session}, flat(when - MINUTE, 2), when)
    return names(signals) == [("probe entry", None)]


# AC-8, 6.1: windows in each city's local time, start included and end excluded
# (winter: 2025-01-15, summer: 2025-07-15; the step is the close of the bar before)
SESSION_EDGES = [
    # asia 09:00-18:00 Tokyo = 00:00-09:00 UTC all year
    ("asia", "2025-01-15T00:00", True),
    ("asia", "2025-01-14T23:59", False),
    ("asia", "2025-01-15T08:59", True),
    ("asia", "2025-01-15T09:00", False),
    ("asia", "2025-07-15T00:00", True),
    ("asia", "2025-07-15T09:00", False),
    # london 08:00-17:00: UTC in winter, UTC+1 in summer
    ("london", "2025-01-15T07:59", False),
    ("london", "2025-01-15T08:00", True),
    ("london", "2025-01-15T16:59", True),
    ("london", "2025-01-15T17:00", False),
    ("london", "2025-07-15T06:59", False),
    ("london", "2025-07-15T07:00", True),
    ("london", "2025-07-15T15:59", True),
    ("london", "2025-07-15T16:00", False),
    # new_york 08:00-17:00: UTC-5 in winter, UTC-4 in summer
    ("new_york", "2025-01-15T12:59", False),
    ("new_york", "2025-01-15T13:00", True),
    ("new_york", "2025-01-15T21:59", True),
    ("new_york", "2025-01-15T22:00", False),
    ("new_york", "2025-07-15T11:59", False),
    ("new_york", "2025-07-15T12:00", True),
    ("new_york", "2025-07-15T20:59", True),
    ("new_york", "2025-07-15T21:00", False),
    # london_new_york is the overlap: 13:00-17:00 UTC in winter, 12:00-16:00 in summer
    ("london_new_york", "2025-01-15T12:59", False),
    ("london_new_york", "2025-01-15T13:00", True),
    ("london_new_york", "2025-01-15T16:59", True),
    ("london_new_york", "2025-01-15T17:00", False),
    ("london_new_york", "2025-07-15T11:59", False),
    ("london_new_york", "2025-07-15T12:00", True),
    ("london_new_york", "2025-07-15T15:59", True),
    ("london_new_york", "2025-07-15T16:00", False),
    ("london_new_york", "2025-07-15T07:00", False),  # London only
    ("london_new_york", "2025-07-15T20:00", False),  # New York only
]


@pytest.mark.parametrize(("session", "step", "expected"), SESSION_EDGES)
def test_session_bounds_in_winter_and_summer(session: str, step: str, expected: bool) -> None:
    assert allowed(session, step) is expected


# 6.1: both DST edges of London (2025-03-30, 2025-10-26) and New York (2025-03-09, 2025-11-02);
# the window follows local time, the weekday is not read (6.2)
DST_EDGES = [
    ("london", "2025-03-29T07:00", False),  # 07:00 GMT, the day before
    ("london", "2025-03-30T07:00", True),  # 08:00 BST
    ("london", "2025-03-30T06:59", False),
    ("london", "2025-10-25T07:00", True),  # 08:00 BST, the day before the end
    ("london", "2025-10-26T07:00", False),  # 07:00 GMT
    ("london", "2025-10-26T08:00", True),
    ("new_york", "2025-03-08T12:00", False),  # 07:00 EST
    ("new_york", "2025-03-08T13:00", True),
    ("new_york", "2025-03-09T12:00", True),  # 08:00 EDT
    ("new_york", "2025-03-09T11:59", False),
    ("new_york", "2025-11-01T12:00", True),  # 08:00 EDT
    ("new_york", "2025-11-02T12:00", False),  # 07:00 EST
    ("new_york", "2025-11-02T13:00", True),
    # between the two changes in spring (2025-03-10..29) the overlap is 12:00-17:00 UTC
    ("london_new_york", "2025-03-12T12:00", True),
    ("london_new_york", "2025-03-12T11:59", False),
    ("london_new_york", "2025-03-12T16:59", True),
    ("london_new_york", "2025-03-12T17:00", False),
    # and in autumn (2025-10-27..11-01) New York is still on summer time: 12:00-17:00 UTC
    ("london_new_york", "2025-10-29T12:00", True),
    ("london_new_york", "2025-10-29T11:59", False),
    ("london_new_york", "2025-10-29T17:00", False),
]


@pytest.mark.parametrize(("session", "step", "expected"), DST_EDGES)
def test_session_bounds_at_the_dst_edges(session: str, step: str, expected: bool) -> None:
    assert allowed(session, step) is expected


def test_session_all_allows_every_hour() -> None:
    assert all(allowed("all", f"2025-01-15T{h:02d}:00") for h in range(24))


# AC-11: one signal per refusal


def test_a_refused_entry_records_one_signal_with_the_text_and_the_close() -> None:
    when = at("2025-01-15T03:00")  # 03:00 UTC: not London
    signals = probe({"session": "london"}, flat(when - MINUTE, 2), when)
    assert [(s.time, s.name, s.price, s.text) for s in signals] == [
        (when, "entry blocked", 1.1, "session")
    ]


def test_a_filter_writes_nothing_when_no_entry_is_asked() -> None:
    bars = flat(at("2025-01-15T03:00"), 5, 0.001)
    strategy = PartsProbe(PartsProbeParams(session="london", min_atr_points=50), {})
    assert run_full(strategy, bars, tf=M1).signals == []


# AC-9, AC-10: the volatility filter reads the ATR of the lowest timeframe, in points.
# Every bar is 0.0010 high to low with the close inside it, so its true range and the ATR are
# 100 points (EURUSD: 5 digits).

START = at("2025-01-15T10:00")
RANGE_BARS = flat(START, 8, 0.001)


def volatility(params: dict, bar: int = 5) -> list[tuple[str, str | None]]:
    """Signals when entering at the close of bar index `bar`."""
    step = START + (bar + 1) * MINUTE
    return names(probe({"atr_bars": 3} | params, RANGE_BARS, step))


@pytest.mark.parametrize(
    "params",
    [
        {"min_atr_points": 100},  # at the minimum
        {"max_atr_points": 100},  # at the maximum
        {"min_atr_points": 50, "max_atr_points": 150},
        {"min_atr_points": 100, "max_atr_points": 100},
    ],
)
def test_the_atr_in_range_allows(params: dict) -> None:
    assert volatility(params) == [("probe entry", None)]


@pytest.mark.parametrize(
    "params",
    [
        {"min_atr_points": 101},
        {"max_atr_points": 99},
        {"min_atr_points": 120, "max_atr_points": 150},
    ],
)
def test_the_atr_below_or_above_refuses(params: dict) -> None:
    assert volatility(params) == [("entry blocked", "volatility")]


def test_no_atr_value_yet_refuses() -> None:
    # atr_bars 3 needs 4 bars: the value exists at bar index 3, not at 2
    assert volatility({"min_atr_points": 1}, bar=2) == [("entry blocked", "volatility")]
    assert volatility({"min_atr_points": 1}, bar=3) == [("probe entry", None)]
    assert volatility({"max_atr_points": 1000}, bar=2) == [("entry blocked", "volatility")]


def test_the_atr_is_measured_in_the_instrument_points() -> None:
    # 0.001 / 0.00001 = 100 points, not 1000 and not 0.1
    assert volatility({"min_atr_points": 100, "max_atr_points": 100}) == [("probe entry", None)]


def test_the_session_is_checked_before_the_volatility() -> None:
    step = START + 6 * MINUTE  # 10:05 UTC: London in winter, not Asia
    got = names(probe({"session": "asia", "atr_bars": 3, "min_atr_points": 1000}, RANGE_BARS, step))
    assert got == [("entry blocked", "session")]


def test_both_filters_pass() -> None:
    step = START + 6 * MINUTE
    got = names(
        probe({"session": "london", "atr_bars": 3, "min_atr_points": 100}, RANGE_BARS, step)
    )
    assert got == [("probe entry", None)]


def test_the_atr_follows_the_bars_it_has_seen() -> None:
    bars = flat(START, 5, 0.001) + flat(START + 5 * MINUTE, 5, 0.004)
    step = START + 10 * MINUTE  # after bar index 9: three bars of 400 points
    params = {"atr_bars": 3, "min_atr_points": 400, "max_atr_points": 400}
    assert names(probe(params, bars, step)) == [("probe entry", None)]
    # at the close of bar 5, 4 bars: true ranges 100, 100, 100, 400 -> 175 points
    mixed = names(probe(params | {"atr_bars": 4}, bars, START + 6 * MINUTE))
    assert mixed == [("entry blocked", "volatility")]


# AC-12: the config error


def config(params: dict) -> dict:
    return {
        "type": "parts_probe",
        "instruments": ["EURUSD"],
        "timeframes": ["H1"],
        "costs": {"spread_points": 10},
        "params": params,
    }


def test_min_above_max_is_a_config_error() -> None:
    with pytest.raises(ConfigError) as e:
        parse_config(config({"min_atr_points": 200, "max_atr_points": 100}), TYPES)
    assert (e.value.field, e.value.message) == (
        "params",
        "min_atr_points must not be above max_atr_points",
    )


@pytest.mark.parametrize(
    "params", [{"min_atr_points": 100, "max_atr_points": 100}, {"min_atr_points": 200}, {}]
)
def test_other_atr_limits_are_valid(params: dict) -> None:
    assert parse_config(config(params), TYPES).params.min_atr_points == params.get(  # type: ignore[attr-defined]
        "min_atr_points", 0
    )


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"session": "tokyo"}, "params.session"),
        ({"atr_bars": 1}, "params.atr_bars"),
        ({"atr_bars": 501}, "params.atr_bars"),
        ({"min_atr_points": -1}, "params.min_atr_points"),
        ({"trail_points": 100_001}, "params.trail_points"),
        ({"breakeven_offset_points": -100_001}, "params.breakeven_offset_points"),
        ({"partial_percent": 0}, "params.partial_percent"),
        ({"partial_percent": 100}, "params.partial_percent"),
        ({"max_bars": -1}, "params.max_bars"),
    ],
)
def test_part_parameters_are_range_checked(params: dict, field: str) -> None:
    with pytest.raises(ConfigError) as e:
        parse_config(config(params), TYPES)
    assert e.value.field == field


def test_the_part_defaults() -> None:
    p = parse_config(config({}), TYPES).params
    assert (p.session, p.atr_bars, p.partial_percent, p.breakeven_offset_points) == (
        "all",
        14,
        50,
        0,
    )  # type: ignore[attr-defined]
    assert (p.min_atr_points, p.max_atr_points, p.trail_points, p.max_bars) == (0, 0, 0, 0)  # type: ignore[attr-defined]


# AC-5, AC-6, AC-7: the schema lists each part parameter with its category

FILTER = ["session", "atr_bars", "min_atr_points", "max_atr_points"]
EXIT = [
    "trail_points",
    "trail_start_points",
    "breakeven_at_points",
    "breakeven_offset_points",
    "partial_at_points",
    "partial_percent",
    "max_bars",
]


def params_schema() -> dict:
    schema = config_schema(PartsProbe)
    node = schema["properties"]["params"]
    return schema["$defs"][node["$ref"].split("/")[-1]] if "$ref" in node else node


@pytest.mark.parametrize(("category", "fields"), [("Filter", FILTER), ("Exit", EXIT)])
def test_the_schema_lists_each_part_parameter_with_its_category(
    category: str, fields: list[str]
) -> None:
    props = params_schema()["properties"]
    for name in fields:
        assert props[name]["x-category"] == category, name
        assert props[name]["description"], name
        assert "default" in props[name], name


def test_the_schema_ranges_and_defaults() -> None:
    props = params_schema()["properties"]
    assert props["session"]["enum"] == ["all", "asia", "london", "new_york", "london_new_york"]
    assert props["session"]["default"] == "all"
    assert (props["atr_bars"]["minimum"], props["atr_bars"]["maximum"]) == (2, 500)
    assert (props["atr_bars"]["default"], props["partial_percent"]["default"]) == (14, 50)
    assert (props["partial_percent"]["minimum"], props["partial_percent"]["maximum"]) == (1, 99)
    assert (
        props["breakeven_offset_points"]["minimum"],
        props["breakeven_offset_points"]["maximum"],
    ) == (
        -100_000,
        100_000,
    )
    for name in ("min_atr_points", "max_atr_points", "trail_points", "max_bars"):
        assert (props[name]["minimum"], props[name]["maximum"]) == (0, 100_000), name
