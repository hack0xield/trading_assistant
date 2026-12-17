"""The replay of the founder's tester: `xauusd_v2`'s parameters on the founder's XAUUSDb M1 bars
give the source's 163 signals with their zone values, and its trades closely
(B1-atr-zone-e50 AC-31, AC-32, D-6).

The CSVs are read in place (spec 7.3), their columns parsed strictly as times and numbers (9.2).
Their clock is the server time, taken as UTC (README 6.1).
"""

import csv
import json
import random
import re
from bisect import bisect_right
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

import pytest

from backtester.app.engine import EngineResult, run_engine
from backtester.domain.execution.costs import AccountSettings, CostSettings
from backtester.domain.indicators.atr_zigzag import AtrZigZag
from backtester.domain.market.bars import BarBuilder, ClosedBar
from backtester.domain.market.broker import Bar, ServerTimeRule
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.m1 import M1Columns
from backtester.domain.market.steps import steps
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import position_metrics
from backtester.domain.strategy.atr_zone_e50.strategy import AtrZoneE50, AtrZoneE50Params
from backtester.domain.strategy.config import parse_config
from backtester.domain.strategy.parts.sizing import Sizing
from backtester.domain.strategy.registry import STRATEGY_TYPES

pytestmark = pytest.mark.slow

SOURCE = (
    Path(__file__).resolve().parents[2] / "docs/strategies/atr_zone_e50/source/E50_H1_MZ50_SL70_v2"
)
M1_PART1 = SOURCE / "XAUUSDb_M1_20260102_20261214_backtester.csv"
M1_PART2 = SOURCE / "XAUUSDb_M1_202612150101_202612152358.csv"
SIGNALS = SOURCE / "E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_signals.csv"
TRADES = SOURCE / "E50_H1_SHORT_ONLY_EXPERIMENTAL_v2_MZ50_SL70_2026_trades.csv"

D_SOURCE = (
    Path(__file__).resolve().parents[2]
    / "docs/strategies/atr_zone_e50/source/E50_GOLD_VARIANT_D_BROWSER/runs/validation_reference"
)
STRATEGIES = Path(__file__).resolve().parents[1] / "strategies" / "atr_zone_e50"

RULE = ServerTimeRule(zone="UTC")
XAUUSDB = Instrument("XAUUSDb", 2, 100.0, "USD")
PARAMS = AtrZoneE50Params(
    atr_period=14,
    zz_mult=2.0,
    near_atr=2.0,
    far_atr=2.5,
    direction="short",
    take_profit="mz50",
    sl_fraction=0.70,
)
COSTS = CostSettings(None, slippage_points=5)  # spread "bar", slippage 5 points
PERIOD_END = datetime(2026, 12, 16, tzinfo=UTC)
FAR = datetime(2030, 1, 1, tzinfo=UTC)
REASONS = {"TP": "take_profit", "SL": "stop_loss"}
NET = 1021.81
VERSION = re.compile(r"v(\d+) u\d+: ")


def _time(text: str, fmt: str = "%Y-%m-%d %H:%M:%S") -> datetime:
    return datetime.strptime(text, fmt).replace(tzinfo=UTC)


def _rows(path: Path, columns: list[str], delimiter: str = ",") -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        missing = set(columns) - set(reader.fieldnames or [])
        assert not missing, f"{path.name}: missing columns {sorted(missing)}"
        return list(reader)


def read_m1() -> list[Bar]:
    """Both parts, sorted by time, a repeated time kept once, as the source does (README 5.5)."""
    bars: dict[datetime, Bar] = {}
    part1 = _rows(M1_PART1, ["timestamp", "open", "high", "low", "close", "spread_points"])
    part2 = _rows(
        M1_PART2,
        ["<DATE>", "<TIME>", "<OPEN>", "<HIGH>", "<LOW>", "<CLOSE>", "<TICKVOL>", "<SPREAD>"],
        delimiter="\t",
    )
    for r in part1:
        t = _time(r["timestamp"])
        prices = (float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]))
        bars.setdefault(t, Bar(t, *prices, 0, int(r["spread_points"])))
    for r in part2:
        t = _time(f"{r['<DATE>']} {r['<TIME>']}", "%Y.%m.%d %H:%M:%S")
        prices = (float(r["<OPEN>"]), float(r["<HIGH>"]), float(r["<LOW>"]), float(r["<CLOSE>"]))
        bars.setdefault(t, Bar(t, *prices, int(r["<TICKVOL>"]), int(r["<SPREAD>"])))
    return [bars[t] for t in sorted(bars)]


@cache
def _prepared() -> tuple[list[Bar], dict[Timeframe, list[ClosedBar]], M1Columns]:
    """The founder's M1 bars, the bars built from them and the run's M1 columns, read once for
    every replay of this file."""
    m1 = read_m1()
    bars: dict[Timeframe, list[ClosedBar]] = {}
    for tf in (Timeframe.M1, Timeframe.H1, Timeframe.H4):
        builder = BarBuilder(tf, RULE)
        builder.add(m1)
        bars[tf] = builder.closed()
    columns = M1Columns(RULE)
    columns.add(m1)
    return m1, bars, columns


def _run(params: AtrZoneE50Params, account: AccountSettings) -> EngineResult:
    _, bars, columns = _prepared()
    kept, run_steps = steps(bars, FAR)
    return run_engine(
        AtrZoneE50(params),
        kept,
        run_steps,
        XAUUSDB,
        Sizing("fixed", 1.0),
        COSTS,
        0,
        random.Random,
        {},
        AtrZoneE50.chart_elements(params),
        m1=columns,
        period_end=PERIOD_END,
        rule=RULE,
        account=account,
    )


@cache
def replay() -> tuple[EngineResult, dict[int, tuple[float, float]], float]:
    """The run, each candidate version's anchor and ATR from the same H4 bars, and the run's
    time in seconds."""
    started = datetime.now(UTC)
    _, bars, _ = _prepared()
    result = _run(PARAMS, AccountSettings())
    zz = AtrZigZag(PARAMS.atr_period, PARAMS.zz_mult)
    versions: dict[int, tuple[float, float]] = {}
    for c in bars[Timeframe.H4]:
        for cand in zz.update(c.bar.high, c.bar.low, c.bar.close):
            versions[cand.version] = (cand.price, cand.atr)
    return result, versions, (datetime.now(UTC) - started).total_seconds()


def _first_difference(ours: list, theirs: list) -> str:
    for i, (a, b) in enumerate(zip(ours, theirs, strict=False)):
        if a != b:
            return f"#{i}: run {a} != source {b}"
    return f"run has {len(ours)}, source {len(theirs)}"


def _line(result: EngineResult, name: str) -> tuple[list[datetime], list[float]]:
    used = sorted((x.time, x.value) for x in result.elements if x.name == name and x.view == "used")
    return [t for t, _ in used], [v for _, v in used]


def test_ac_31_the_run_gives_the_sources_163_signals_and_zone_values() -> None:
    result, versions, seconds = replay()
    print(f"replay run: {seconds:.1f} s")
    source = _rows(
        SIGNALS, ["signal_time", "zone_version", "h1_close", "e50", "mz0", "mz100", "anchor", "atr"]
    )
    crosses = [s for s in result.signals if s.name == "E50 cross"]
    ours = []
    for s in crosses:
        found = VERSION.match(s.text or "")
        assert found, f"{s.time}: no version in {s.text!r}"
        ours.append((s.time, s.price, int(found.group(1))))
    theirs = [
        (_time(r["signal_time"]), float(r["h1_close"]), int(r["zone_version"])) for r in source
    ]
    assert len(theirs) == 163
    assert ours == theirs, _first_difference(ours, theirs)
    lines = {name: _line(result, name) for name in ("E50", "MZ0", "MZ100")}
    for s, r in zip(crosses, source, strict=True):
        version = int(r["zone_version"])
        values = {"anchor": versions[version][0], "atr": versions[version][1]}
        for name, (times, used) in lines.items():
            values[name.lower()] = used[bisect_right(times, s.time) - 1]  # the zone active then
        for name, value in values.items():
            assert value == pytest.approx(float(r[name]), abs=1e-6), (s.time, name, value, r[name])


def test_ac_32_the_runs_trades_match_the_sources_closely() -> None:
    result, _, _ = replay()
    source = _rows(TRADES, ["entry_time", "exit_time", "exit_reason"])
    assert len(source) == 62
    ours = {(t.entry_time, t.exit_time, t.exit_reason) for t in result.trades}
    theirs = [
        (_time(r["entry_time"]), _time(r["exit_time"]), REASONS[r["exit_reason"]]) for r in source
    ]
    missing = [t for t in theirs if t not in ours]
    assert len(theirs) - len(missing) >= 58, (
        f"{len(missing)} source trades unmatched; first: {missing[0]}; run trades nearby: "
        + str(sorted(t for t in ours if abs((t[0] - missing[0][0]).days) <= 2))
    )
    net = sum((t.exit_price - t.entry_price) * t.direction for t in result.trades)
    assert net == pytest.approx(NET, rel=0.02), f"net {net:.2f} price units"


# Variant D (B1-atr-zone-e50-variant-d AC-17-AC-20): the parameters come from the committed configs.
D_SIGNAL = re.compile(r"v(\d+) u(\d+): (.*)")
D_BLOCKED = "blocked_first4_anchor"


def _d_params(name: str) -> AtrZoneE50Params:
    data = json.loads((STRATEGIES / f"{name}.json").read_text(encoding="utf-8"))
    params = parse_config(data, STRATEGY_TYPES).params
    assert isinstance(params, AtrZoneE50Params)
    return params


@cache
def replay_d(name: str) -> EngineResult:
    return _run(_d_params(name), AccountSettings(mode="hedging"))


def _d_signals(name: str) -> list[tuple[datetime, str, int, str]]:
    result = replay_d(name)
    out = []
    for s in result.signals:
        if s.name != "E50 cross":
            continue
        found = D_SIGNAL.fullmatch(s.text or "")
        assert found, f"{s.time}: unexpected text {s.text!r}"
        out.append((s.time, str(s.price), int(found.group(2)), found.group(3)))
    return out


def _d_reference(name: str) -> list[dict[str, str]]:
    return _rows(
        D_SOURCE / f"{name}_signals.csv",
        ["signal_time", "h1_close", "anchor_update", "status"],
    )


def _d_trades(
    config: str, name: str, source_trades: int, matched: int, net: float, peak: float
) -> None:
    result = replay_d(config)
    source = _rows(D_SOURCE / f"{name}_trades.csv", ["entry_time", "exit_time", "exit_reason"])
    assert len(source) == source_trades
    ours = {(t.entry_time, t.exit_time, t.exit_reason) for t in result.trades}
    theirs = [
        (_time(r["entry_time"]), _time(r["exit_time"]), REASONS[r["exit_reason"]]) for r in source
    ]
    missing = [t for t in theirs if t not in ours]
    assert len(theirs) - len(missing) >= matched, (
        f"{len(missing)} source trades unmatched; first: {missing[:3]}"
    )
    run_net = sum((t.exit_price - t.entry_price) * t.direction for t in result.trades)
    assert run_net == pytest.approx(net, rel=0.02), f"net {run_net:.2f} price units"
    last_m1 = _prepared()[0][-1].time_utc
    most, run_peak = position_metrics(result.trades, result.orders, last_m1, XAUUSDB.contract_size)
    assert 8 <= most <= 10, f"max open positions {most}"
    assert run_peak == pytest.approx(peak, rel=0.05), f"peak open risk {run_peak}"


def test_vd_ac17_baseline_gives_the_163_limit_placed_signals_with_update_numbers() -> None:
    source = _d_reference("D_baseline")
    assert len(source) == 163
    theirs = [
        (
            _time(r["signal_time"]),
            str(float(r["h1_close"])),
            int(r["anchor_update"]),
            "limit placed",
        )
        for r in source
    ]
    ours = _d_signals("xauusd_d")
    assert len(ours) == 163
    assert [(t, p, u, o) for t, p, u, o in ours] == theirs, _first_difference(ours, theirs)


def test_vd_ac18_no_first4_blocks_96_and_places_67() -> None:
    source = _d_reference("D_no_first4")
    assert len(source) == 163
    theirs = [
        (
            _time(r["signal_time"]),
            str(float(r["h1_close"])),
            int(r["anchor_update"]),
            f"blocked: anchor update {r['anchor_update']}"
            if r["status"] == D_BLOCKED
            else "limit placed",
        )
        for r in source
    ]
    assert sum(1 for r in source if r["status"] == D_BLOCKED) == 96
    ours = _d_signals("xauusd_d_no_first4")
    assert ours == theirs, _first_difference(ours, theirs)
    assert sum(1 for *_, o in ours if o == "limit placed") == 67


def test_vd_ac19_baseline_trades_net_and_open_positions_match() -> None:
    _d_trades("xauusd_d", "D_baseline", 121, 113, 1904.83, 31570.70)


def test_vd_ac20_no_first4_trades_net_and_open_positions_match() -> None:
    _d_trades("xauusd_d_no_first4", "D_no_first4", 49, 45, 1865.72, 27923.34)
