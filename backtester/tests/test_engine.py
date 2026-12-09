"""The engine and simulated fills, hand-calculated (B1-walking-skeleton AC-23–AC-27, AC-30, AC-32;
B1-strategy-sdk AC-9, AC-11–AC-13, AC-16, AC-19–AC-22).

Instrument: 5 digits (point 0.00001), contract size 100,000; spread 10 points (0.00010). On one
timeframe, step `i` is the close of bar `i`: `t(i + 1)`.
"""

import random
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta

import pytest

from backtester.app.engine import EngineResult, StrategyFailed, run_engine
from backtester.domain.execution.simulated import Trade
from backtester.domain.market.bars import BarBuilder, ClosedBar
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.steps import steps
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.refdata.asof import AsOfDataset
from backtester.domain.refdata.definition import parse_definition
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.elements import ChartElement, ElementRow, Marker, Zone
from strategies import NoParams, StepScript

EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
M1, H1, H4, D1 = Timeframe.M1, Timeframe.H1, Timeframe.H4, Timeframe.D1
T0 = datetime(2025, 1, 6, tzinfo=UTC)
FAR = datetime(2030, 1, 1, tzinfo=UTC)
OPENS = [1.10000, 1.10050, 1.10100, 1.10200, 1.10150]
CLOSES = [1.10040, 1.10090, 1.10180, 1.10160, 1.10300]


def t(i: int) -> datetime:
    return T0 + timedelta(hours=i)


def series(n: int = len(OPENS)) -> list[Bar]:
    return [Bar(t(i), OPENS[i], 1.2, 1.0, CLOSES[i], 1, 0) for i in range(n)]


def closed(tf: Timeframe, bars: list[Bar]) -> list[ClosedBar]:
    return [ClosedBar(tf, b, b.time_utc + tf.bar) for b in bars]


def engine(
    strategy: Strategy,
    bars: Mapping[Timeframe, Sequence[ClosedBar]],
    *,
    volume: float = 1.0,
    seed: int = 0,
    make_rng=random.Random,
    datasets: Mapping[str, AsOfDataset] | None = None,
    elements: Sequence[ChartElement] = (),
) -> EngineResult:
    kept, run_steps = steps(bars, FAR)
    return run_engine(
        strategy, kept, run_steps, EURUSD, volume, 10, seed, make_rng, datasets or {}, elements
    )


def run_full(
    strategy: Strategy,
    bars: list[Bar] | None = None,
    volume: float = 1.0,
    tf: Timeframe = H1,
    **kwargs: object,
) -> EngineResult:
    bars = series() if bars is None else bars
    return engine(strategy, {tf: closed(tf, bars)}, volume=volume, **kwargs)  # type: ignore[arg-type]


def run(strategy: Strategy, bars: list[Bar] | None = None, volume: float = 1.0) -> list[Trade]:
    return run_full(strategy, bars, volume).trades


class Scripted(Strategy):
    """Places the orders of `script[i]` at the step where bar i closes."""

    type_id = "scripted"
    version = 1
    Params = NoParams

    def __init__(self, script: dict[int, list[str]]) -> None:
        super().__init__(NoParams())
        self.script = script
        self.seen: list[tuple[int, str | None]] = []

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        i = len(ctx.bars(H1)) - 1
        self.seen.append((i, ctx.position))
        for order in self.script.get(i, []):
            getattr(ctx, order)()


# AC-24, AC-30


def test_long_fills_at_next_open_plus_spread_and_closes_at_bid() -> None:
    [trade] = run(Scripted({0: ["buy"], 2: ["close"]}))
    # Buy on bar 0: bar 1 open 1.10050 + 0.00010. Close on bar 2: bar 3 open 1.10200.
    assert trade == Trade(1, t(1), 1.10060, t(3), 1.10200, 1.0, 140.0, 140.0, "signal")


def test_short_fills_at_next_open_and_closes_at_bid_plus_spread() -> None:
    [trade] = run(Scripted({0: ["sell"], 2: ["close"]}))
    # (1.10210 - 1.10050) x -1 = -0.00160: -160 points, -160 USD per lot.
    assert trade == Trade(-1, t(1), 1.10050, t(3), 1.10210, 1.0, -160.0, -160.0, "signal")


def test_usd_scales_with_volume() -> None:
    [trade] = run(Scripted({0: ["buy"], 2: ["close"]}), volume=0.5)
    assert (trade.points, trade.usd, trade.volume) == (140.0, 70.0, 0.5)


def test_position_is_seen_from_the_bar_after_the_order() -> None:
    strategy = Scripted({0: ["buy"], 2: ["close"]})
    run(strategy)
    assert strategy.seen == [(0, None), (1, "long"), (2, "long"), (3, None), (4, None)]


# AC-25


def test_order_on_the_last_bar_is_not_filled() -> None:
    assert run(Scripted({4: ["buy"]})) == []


def test_close_on_the_last_bar_leaves_end_of_run() -> None:
    [trade] = run(Scripted({3: ["sell"], 4: ["close"]}))
    assert trade.exit_reason == "end_of_run"


# AC-26


def test_open_long_closes_at_the_last_close_at_bid() -> None:
    [trade] = run(Scripted({0: ["buy"]}))
    # 1.10300 - 1.10060 = 0.00240.
    assert trade == Trade(1, t(1), 1.10060, t(4), 1.10300, 1.0, 240.0, 240.0, "end_of_run")


def test_open_short_closes_at_the_last_close_plus_spread() -> None:
    [trade] = run(Scripted({0: ["sell"]}))
    # (1.10310 - 1.10050) x -1 = -0.00260.
    assert trade == Trade(-1, t(1), 1.10050, t(4), 1.10310, 1.0, -260.0, -260.0, "end_of_run")


# AC-27


def test_second_open_while_a_position_is_open_fails_the_run() -> None:
    with pytest.raises(StrategyFailed) as e:
        run(Scripted({0: ["buy"], 1: ["buy"]}))
    assert e.value.type_id == "scripted"
    assert e.value.time_utc == t(2)
    assert "OrderRefused" in e.value.error


def test_two_opens_on_one_bar_fail_the_run() -> None:
    with pytest.raises(StrategyFailed) as e:
        run(Scripted({0: ["buy", "sell"]}))
    assert e.value.time_utc == t(1)


def test_close_then_buy_on_one_bar_reverses() -> None:
    trades = run(Scripted({0: ["sell"], 2: ["close", "buy"]}))
    assert trades == [
        Trade(-1, t(1), 1.10050, t(3), 1.10210, 1.0, -160.0, -160.0, "signal"),
        # Long from bar 3 open 1.10200 + spread; end of run at bar 4 close 1.10300.
        Trade(1, t(3), 1.10210, t(4), 1.10300, 1.0, 90.0, 90.0, "end_of_run"),
    ]


def test_close_without_a_position_does_nothing() -> None:
    assert run(Scripted({0: ["close"], 1: ["close"]})) == []


# AC-23


class Peeker(Strategy):
    type_id = "peeker"
    version = 1
    Params = NoParams

    def __init__(self, index: int) -> None:
        super().__init__(NoParams())
        self.index = index
        self.read: list[float] = []

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        i = len(ctx.bars(H1)) - 1
        self.read.append(ctx.bars(H1)[i + self.index].close)


def test_reading_the_next_bar_fails_the_run() -> None:
    with pytest.raises(StrategyFailed) as e:
        run(Peeker(1))
    assert e.value.time_utc == t(1)
    assert "IndexError" in e.value.error


def test_bars_hold_0_to_i_only() -> None:
    seen: list[tuple[int, float, list[float], list[float]]] = []

    class Reader(Peeker):
        def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
            sliced = [b.close for b in ctx.bars(H1)[:]]
            iterated = [b.close for b in ctx.bars(H1)]
            seen.append((len(ctx.bars(H1)), ctx.bars(H1)[-1].close, sliced, iterated))

    run(Reader(0))
    assert [n for n, _, _, _ in seen] == [1, 2, 3, 4, 5]
    assert [last for _, last, _, _ in seen] == CLOSES
    assert all(s == it == CLOSES[:n] for n, _, s, it in seen)


# AC-8


def test_any_strategy_error_names_the_type_and_bar() -> None:
    class Broken(Peeker):
        def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
            if len(ctx.bars(H1)) == 3:
                raise ValueError("boom")

    with pytest.raises(StrategyFailed) as e:
        run(Broken(0))
    assert (e.value.type_id, e.value.time_utc, e.value.error) == (
        "peeker",
        t(3),
        "ValueError: boom",
    )
    assert str(e.value) == f"strategy peeker failed at {t(3).isoformat()}: ValueError: boom"


# AC-32


class Drawer(Peeker):
    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        self.read.append(ctx.rng.random())


def draws(seed: int) -> list[float]:
    strategy = Drawer(0)
    run_full(strategy, seed=seed)
    return strategy.read


def test_same_seed_same_draws() -> None:
    first = draws(7)
    assert len(first) == 5
    assert draws(7) == first
    assert first[0] == random.Random(7).random()
    assert draws(8) != first


def test_rng_is_made_from_the_run_seed_once() -> None:
    seeds: list[int] = []

    def make_rng(seed: int) -> random.Random:
        seeds.append(seed)
        return random.Random(seed)

    run_full(Drawer(0), seed=42, make_rng=make_rng)
    assert seeds == [42]


def test_no_bars_no_trades() -> None:
    assert run_full(Scripted({}), bars=[]) == EngineResult(trades=[], elements=[])


# B1-strategy-sdk AC-34–AC-38: used and final element values, keyed by step time

LINES = [ChartElement("a", "line"), ChartElement("b", "level")]
ALL_KINDS = LINES + [ChartElement("z", "zone"), ChartElement("m", "marker")]


class Recorder(Strategy):
    """At the step where bar i closes, `record(name, value)` for each pair of `script[i]`, and
    `revise(name, time, value)` for each triple of `revisions[i]`."""

    type_id = "recorder"
    version = 1
    Params = NoParams

    def __init__(
        self,
        script: dict[int, list[tuple[object, object]]],
        revisions: dict[int, list[tuple[str, datetime, object]]] | None = None,
    ) -> None:
        super().__init__(NoParams())
        self.script = script
        self.revisions = revisions or {}

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        i = len(ctx.bars(H1)) - 1
        for name, value in self.script.get(i, []):
            ctx.record(name, value)  # type: ignore[arg-type]
        for name, time, value in self.revisions.get(i, []):
            ctx.revise(name, time, value)  # type: ignore[arg-type]


def rows(strategy: Strategy, elements=ALL_KINDS) -> list[ElementRow]:
    return run_full(strategy, elements=elements).elements


def fails(strategy: Strategy, elements=ALL_KINDS) -> StrategyFailed:
    with pytest.raises(StrategyFailed) as e:
        run_full(strategy, elements=elements)
    return e.value


def test_record_stores_the_used_value_at_the_step_time() -> None:
    out = rows(Recorder({0: [("a", 1.5)], 2: [("a", 2.0), ("b", -3)], 4: [("a", 0.0)]}))
    assert out == [
        ElementRow("a", "line", t(1), "used", value=1.5),
        ElementRow("a", "line", t(3), "used", value=2.0),
        ElementRow("a", "line", t(5), "used", value=0.0),
        ElementRow("b", "level", t(3), "used", value=-3.0),
    ]
    assert all(type(r.value) is float for r in out)


def test_zones_and_markers_fill_their_columns() -> None:
    out = rows(
        Recorder({1: [("z", Zone(1.1, 1.2)), ("m", Marker(1.15, "True"))], 2: [("m", Marker(1))]})
    )
    assert out == [
        ElementRow("m", "marker", t(2), "used", value=1.15, text="True"),
        ElementRow("m", "marker", t(3), "used", value=1.0),
        ElementRow("z", "zone", t(2), "used", low=1.1, high=1.2),
    ]


def test_no_record_no_elements() -> None:
    assert run_full(Scripted({})).elements == []


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (float("nan"), "nan"),
        (float("inf"), "inf"),
        (float("-inf"), "-inf"),
        (True, "True"),
        ("1.5", "1.5"),
        (None, "None"),
    ],
)
def test_record_of_a_non_finite_or_non_number_fails_the_run(value: object, shown: str) -> None:
    e = fails(Recorder({3: [("a", value)]}))
    assert (e.time_utc, e.error) == (
        t(4),
        f"ValueError: record: a = {shown} is not a finite number",
    )


@pytest.mark.parametrize(
    ("name", "value", "problem"),
    [
        ("z", 1.0, "is not a Zone"),
        ("z", Zone(1.2, 1.1), "has its low above its high"),
        ("z", Zone(float("nan"), 1.1), "has a low or high that is not a finite number"),
        ("m", 1.0, "is not a Marker"),
        ("m", Marker(float("inf")), "has a price that is not a finite number"),
        ("m", Marker(1.0, "x" * 41), "has a text that is over 40 characters"),
        ("m", Marker(1.0, "a\nb"), "has a text that has a control character"),
        ("a", Zone(1.0, 2.0), "is not a finite number"),
    ],
)
def test_record_of_the_wrong_shape_fails_the_run(name: str, value: object, problem: str) -> None:
    e = fails(Recorder({1: [(name, value)]}))
    assert e.time_utc == t(2)
    assert e.error == f"ValueError: record: {name} = {value} {problem}"


def test_a_marker_text_of_40_characters_is_fine() -> None:
    [row] = rows(Recorder({1: [("m", Marker(1.0, "x" * 40))]}))
    assert row.text == "x" * 40


def test_record_of_an_undeclared_name_fails_the_run() -> None:
    e = fails(Recorder({1: [("SMA 2", 1.0)]}))
    assert e.error == "ValueError: record: 'SMA 2' is not a declared chart element"


def test_record_of_one_name_twice_in_one_step_fails_the_run() -> None:
    e = fails(Recorder({1: [("a", 1.0), ("b", 2.0), ("a", 1.0)]}))
    assert (e.time_utc, e.error) == (t(2), "ValueError: record: a recorded twice in one step")


def test_one_name_at_two_steps_is_fine() -> None:
    assert [r.time for r in rows(Recorder({1: [("a", 1.0)], 2: [("a", 1.0)]}))] == [t(2), t(3)]


def test_a_revision_stores_a_final_row_where_it_differs() -> None:
    out = rows(
        Recorder(
            {0: [("a", 1.0)], 1: [("a", 2.0)], 2: [("z", Zone(1.0, 2.0))]},
            {
                2: [("a", t(1), 1.5), ("a", t(2), 2.0), ("z", t(3), Zone(0.5, 2.0))],
                3: [("a", t(1), 1.25)],  # the last revision counts
            },
        )
    )
    assert out == [
        ElementRow("a", "line", t(1), "final", value=1.25),
        ElementRow("a", "line", t(1), "used", value=1.0),
        ElementRow("a", "line", t(2), "used", value=2.0),  # 6.6: revised to its used value
        ElementRow("z", "zone", t(3), "final", low=0.5, high=2.0),
        ElementRow("z", "zone", t(3), "used", low=1.0, high=2.0),
    ]


def test_a_removed_value_and_a_value_where_none_was_used() -> None:
    out = rows(
        Recorder({0: [("a", 1.0)]}, {2: [("a", t(1), None), ("b", t(2), 7.0), ("b", t(3), None)]})
    )
    assert out == [
        ElementRow("a", "line", t(1), "final"),
        ElementRow("a", "line", t(1), "used", value=1.0),
        ElementRow("b", "level", t(2), "final", value=7.0),
    ]


def test_a_value_removed_then_restored_gives_no_final_row() -> None:
    out = rows(Recorder({0: [("a", 1.0)]}, {1: [("a", t(1), None)], 2: [("a", t(1), 1.0)]}))
    assert [r.view for r in out] == ["used"]


def test_a_declared_element_never_recorded_has_no_rows() -> None:
    # 6.5
    assert rows(Recorder({1: [("a", 1.0)]})) == [ElementRow("a", "line", t(2), "used", value=1.0)]


@pytest.mark.parametrize(
    ("revision", "error"),
    [
        (("x", t(1), 1.0), "ValueError: revise: 'x' is not a declared chart element"),
        (("a", t(4), 1.0), f"ValueError: revise: a at {t(4).isoformat()}: after the current step"),
        (
            ("a", t(0), 1.0),  # 6.7: before the first step
            f"ValueError: revise: a at {t(0).isoformat()}: not a step time of the run",
        ),
        (
            ("a", t(1) + timedelta(minutes=1), 1.0),
            f"ValueError: revise: a at {(t(1) + timedelta(minutes=1)).isoformat()}: "
            "not a step time of the run",
        ),
        (("a", t(1), float("nan")), "ValueError: revise: a = nan is not a finite number"),
        (
            ("z", t(1), Zone(2, 1)),
            "ValueError: revise: z = Zone(low=2, high=1) has its low above its high",
        ),
    ],
)
def test_a_bad_revision_fails_the_run(revision: tuple, error: str) -> None:
    e = fails(Recorder({}, {2: [revision]}))
    assert (e.time_utc, e.error) == (t(3), error)


# B1-reference-data AC-23, AC-28, AC-49

MARGINS = parse_definition(
    {
        "name": "margins",
        "kind": "effective_dated",
        "scope": "global",
        "description": "test",
        "key": ["product"],
        "columns": {"product": "text", "valid_from": "time", "initial": "number"},
    },
    "margins.json",
)
NEWS = parse_definition(
    {
        "name": "news",
        "kind": "events",
        "scope": "global",
        "description": "test",
        "key": [],
        "columns": {"time": "time", "published": "time?", "title": "text"},
    },
    "news.json",
)


class Reader(Strategy):
    """Reads `margins` and `news` on every bar."""

    type_id = "reader"
    version = 1
    Params = NoParams

    def __init__(self, name: str = "margins") -> None:
        super().__init__(NoParams())
        self.name = name
        self.rows: list[object] = []
        self.events: list[list[str]] = []

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        row = ctx.dataset(self.name).row("GC")
        self.rows.append(None if row is None else row["initial"])
        found = ctx.dataset("news").events(T0, T0 + timedelta(days=1))
        self.events.append([str(e["title"]) for e in found])


def data() -> dict[str, AsOfDataset]:
    margins = [
        {
            "product": "GC",
            "valid_from": t(1),
            "initial": 100.0,
        },  # known from bar 0 on (10:00 + 1 h)
        {"product": "GC", "valid_from": t(3), "initial": 200.0},
    ]
    news = [
        {"time": t(1), "published": None, "title": "always"},
        {"time": t(9), "published": t(2), "title": "scheduled at bar 1"},
        {"time": t(2), "published": t(3) + timedelta(seconds=1), "title": "late"},
    ]
    return {"margins": AsOfDataset(MARGINS, margins), "news": AsOfDataset(NEWS, news)}


def test_datasets_are_read_at_the_bar_known_time() -> None:
    reader = Reader()
    run_full(reader, datasets=data())
    # Bar i opens at t(i) and closes at its step, t(i + 1), the known time (AC-22).
    assert reader.rows == [100.0, 100.0, 200.0, 200.0, 200.0]
    assert reader.events[0] == ["always"]
    assert reader.events[1] == ["always", "scheduled at bar 1"]
    assert reader.events[3] == ["always", "late", "scheduled at bar 1"]


def test_a_known_time_follows_the_timeframe() -> None:
    reader = Reader()
    bars = [Bar(t(0), 1.1, 1.2, 1.0, 1.1, 1, 0)]
    run_full(reader, bars, tf=M1, datasets=data())
    assert reader.rows == [None]  # 00:01 is before the first row at 01:00


def test_reading_an_unlisted_dataset_fails_the_run() -> None:
    with pytest.raises(StrategyFailed) as e:
        run_full(Reader("cme"), datasets=data())
    assert e.value.error == "dataset cme is not listed in the config"
    assert e.value.time_utc == t(1)


# B1-strategy-sdk AC-9: setup once, then on_step once per step, and nothing else


class Spy(Strategy):
    type_id = "spy"
    version = 1
    Params = NoParams

    def __init__(self) -> None:
        super().__init__(NoParams())
        self.calls: list[str] = []
        self.ctx: Context | None = None

    def __getattribute__(self, name: str) -> object:
        value = object.__getattribute__(self, name)
        if callable(value) and not name.startswith("__"):
            object.__getattribute__(self, "calls").append(name)
        return value

    def setup(self, ctx: Context) -> None:
        self.ctx = ctx

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        pass

    def on_bar(self, ctx: Context) -> None:
        raise AssertionError("never called")


def test_setup_once_then_one_on_step_per_step() -> None:
    spy = Spy()
    run_full(spy)
    assert spy.calls == ["setup"] + ["on_step"] * len(OPENS)


# AC-11


def test_the_context_offers_exactly_its_members() -> None:
    spy = Spy()
    run_full(spy)
    names = {n for n in dir(spy.ctx) if not n.startswith("_")}
    assert names == {
        "params",
        "instrument",
        "timeframes",
        "time",
        "bars",
        "position",
        "buy",
        "sell",
        "close",
        "dataset",
        "rng",
        "record",
        "revise",
    }
    # Nothing public tells the run kind (D-2).
    assert not any(w in n for n in names for w in ("kind", "mode", "live", "backtest", "signal"))


# AC-12


class SetupUser(Strategy):
    """Runs `use(ctx)` in setup."""

    type_id = "setup_user"
    version = 1
    Params = NoParams

    def __init__(self, use) -> None:
        super().__init__(NoParams())
        self.use = use
        self.steps = 0

    def setup(self, ctx: Context) -> None:
        self.use(ctx)

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        self.steps += 1


@pytest.mark.parametrize(
    "use",
    [
        lambda ctx: ctx.bars(H1),
        lambda ctx: ctx.position,
        lambda ctx: ctx.dataset("news"),
        lambda ctx: ctx.buy(),
        lambda ctx: ctx.sell(),
        lambda ctx: ctx.close(),
        lambda ctx: ctx.record("x", 1.0),
        lambda ctx: ctx.revise("x", T0, 1.0),
    ],
    ids=["bars", "position", "dataset", "buy", "sell", "close", "record", "revise"],
)
def test_run_reads_or_orders_in_setup_fail_the_run(use) -> None:
    strategy = SetupUser(use)
    with pytest.raises(StrategyFailed) as e:
        run_full(strategy, datasets=data())
    assert e.value.time_utc is None
    assert str(e.value).startswith("strategy setup_user failed in setup: NotInSetup: ")
    assert strategy.steps == 0


def test_setup_may_read_params_instrument_timeframes_time_and_rng() -> None:
    seen = []
    strategy = SetupUser(
        lambda ctx: seen.append(
            (ctx.params, ctx.instrument, ctx.timeframes, ctx.time, ctx.rng.random())
        )
    )
    run_full(strategy, seed=3)
    assert seen == [(NoParams(), EURUSD, (H1,), None, random.Random(3).random())]
    assert strategy.steps == len(OPENS)


def test_an_error_in_setup_names_no_time() -> None:
    def boom(ctx: Context) -> None:
        raise RuntimeError("no state")

    with pytest.raises(StrategyFailed) as e:
        run_full(SetupUser(boom))
    assert str(e.value) == "strategy setup_user failed in setup: RuntimeError: no state"


# AC-16, AC-19–AC-21 on several timeframes, built from M1 in server time (Europe/Athens)

RULE = ServerTimeRule(zone="Europe/Athens")


def m1(start: datetime, minutes: int, skip: range = range(0)) -> list[Bar]:
    """Flat M1 bars whose price is 1.1 plus the minute's index in points."""
    out = []
    for i in range(minutes):
        if i in skip:
            continue
        p = round(1.1 + i * 0.00001, 5)
        out.append(Bar(start + timedelta(minutes=i), p, p, p, p, 1, 0))
    return out


def built(tfs: list[Timeframe], bars: list[Bar]) -> dict[Timeframe, list[ClosedBar]]:
    out = {}
    for tf in tfs:
        builder = BarBuilder(tf, RULE)
        builder.add(bars)
        out[tf] = builder.closed()
    return out


# Wed 2025-01-15 00:00 server (2025-01-14 22:00Z) to Fri 2025-01-17 00:00 server.
TWO_DAYS = m1(datetime(2025, 1, 14, 22, tzinfo=UTC), 48 * 60)
MIDNIGHT = datetime(2025, 1, 15, 22, tzinfo=UTC)  # 00:00 server on Thursday


def test_bars_of_each_timeframe_up_to_the_step_time() -> None:
    seen = {}

    class Looker(StepScript):
        def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
            h4, d1 = ctx.bars(H4), ctx.bars(D1)
            seen[ctx.time] = (len(h4), len(d1), h4[-1].time_utc if h4 else None)
            if ctx.time == MIDNIGHT:
                with pytest.raises(IndexError):
                    h4[len(h4)]
                with pytest.raises(IndexError):
                    d1[1]
                assert d1[-1].time_utc == datetime(2025, 1, 14, 22, tzinfo=UTC)
            with pytest.raises(KeyError):
                ctx.bars(H1)

    engine(Looker(), built([H4, D1], TWO_DAYS))
    # The H4 bar closing at 00:00 server opened at 20:00 server (18:00Z); D1 holds Wednesday.
    assert seen[MIDNIGHT] == (6, 1, datetime(2025, 1, 15, 18, tzinfo=UTC))
    assert seen[MIDNIGHT - timedelta(hours=4)] == (5, 0, datetime(2025, 1, 15, 14, tzinfo=UTC))


def test_an_order_at_the_h4_and_d1_close_fills_at_the_next_h4_open() -> None:
    bars = built([H4, D1], TWO_DAYS)
    strategy = StepScript(script={MIDNIGHT: ["buy"], MIDNIGHT + timedelta(hours=8): ["close"]})
    [trade] = engine(strategy, bars).trades
    h4 = {c.bar.time_utc: c.bar for c in bars[H4]}
    entry, exit_ = h4[MIDNIGHT], h4[MIDNIGHT + timedelta(hours=8)]
    assert (trade.entry_time, trade.entry_price) == (MIDNIGHT, round(entry.open + 0.0001, 5))
    assert (trade.exit_time, trade.exit_price) == (exit_.time_utc, exit_.open)
    # The position shows at the step where the filling bar closes.
    at = {time: position for time, _, position in strategy.seen}
    assert at[MIDNIGHT + timedelta(hours=4)] == "long"
    assert at[MIDNIGHT] is None


def test_an_order_at_a_d1_only_step_fills_at_the_next_h1_open() -> None:
    # 6.1: no M1 from 23:00 to 01:00 server on Wednesday night (21:00Z–23:00Z).
    bars = m1(datetime(2025, 1, 14, 22, tzinfo=UTC), 48 * 60, skip=range(23 * 60, 25 * 60))
    strategy = StepScript(script={datetime(2025, 1, 15, 22, tzinfo=UTC): ["sell"]})
    [trade] = engine(strategy, built([H1, D1], bars)).trades
    assert ("D1",) in [kinds for _, kinds, _ in strategy.seen]
    # The next H1 bar opens at 01:00 server = 23:00Z, at minute 25 * 60 of the series.
    assert trade.entry_time == datetime(2025, 1, 15, 23, tzinfo=UTC)
    assert trade.entry_price == round(1.1 + 25 * 60 * 0.00001, 5)


def test_an_order_before_a_weekend_fills_at_mondays_first_open() -> None:
    # 6.11: Friday 2025-01-17 22:00–23:59 server, then Monday 2025-01-20 00:00–01:59 server.
    friday = m1(datetime(2025, 1, 17, 20, tzinfo=UTC), 120)
    monday = m1(datetime(2025, 1, 19, 22, tzinfo=UTC), 120)
    friday_close = datetime(2025, 1, 17, 22, tzinfo=UTC)  # 00:00 server on Saturday
    strategy = StepScript(script={friday_close: ["buy"]})
    [trade] = engine(strategy, built([H1], friday + monday)).trades
    assert trade.entry_time == datetime(2025, 1, 19, 22, tzinfo=UTC)
    assert trade.entry_price == round(monday[0].open + 0.0001, 5)
    assert trade.exit_reason == "end_of_run"


def test_an_order_at_the_last_step_is_never_filled() -> None:
    bars = built([H4, D1], TWO_DAYS)
    last = max(c.close_utc for v in bars.values() for c in v)
    assert engine(StepScript(script={last: ["buy"]}), bars).trades == []


def test_an_open_position_closes_at_the_lowest_timeframes_last_close() -> None:
    bars = built([H4, D1], TWO_DAYS)
    [trade] = engine(StepScript(script={MIDNIGHT: ["sell"]}), bars).trades
    last = bars[H4][-1].bar
    assert (trade.exit_time, trade.exit_reason) == (last.time_utc, "end_of_run")
    assert trade.exit_price == round(last.close + 0.0001, 5)
