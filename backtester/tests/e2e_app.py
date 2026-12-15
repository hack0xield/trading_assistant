"""Serves the built web UI with fixture runs, for the Playwright tests in `web/e2e/`
(B1-minimal-chart plan 2.7).

`uv run python tests/e2e_app.py --port 8765` writes the runs into a temporary folder, then serves
`web/dist` and the API with uvicorn. The runs come from the real engine and `sample_ma_cross` on
made-up hourly bars, so their trades hold reversals and an `end_of_run` exit (6.4, 6.5).
"""

from __future__ import annotations

import argparse
import math
import random
import socket
import tempfile
import threading
import time as time_module
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import uvicorn
from fakes import calendar_rows, store_calendar

from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.adapters.storage.price_cache import ParquetPriceCache
from backtester.adapters.storage.run_files import LiveRunFiles, RunFiles
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.app.datasets import import_rows
from backtester.app.engine import run_engine
from backtester.domain.execution.broker import OrderEvent, Trade
from backtester.domain.execution.costs import CostSettings
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar, ServerTimeRule, bars_sha256, iso_utc, run_range
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.m1 import M1Columns
from backtester.domain.market.steps import steps
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import equity_curve, metrics
from backtester.domain.runs.index import index_row
from backtester.domain.runs.log import LogRow
from backtester.domain.strategy.elements import ElementRow
from backtester.domain.strategy.parts.sizing import Sizing
from backtester.domain.strategy.sample_ma_cross import SampleMaCross, SampleMaCrossParams
from backtester.domain.strategy.signals import Signal
from backtester.entrypoints.api import create_app
from backtester.entrypoints.cli_data import load_definitions

PROJECT = Path(__file__).resolve().parent.parent
WITH_TRADES = "01JFZ00000000000000000E2E1"
NO_TRADES = "01JFZ00000000000000000E2E2"
RICH = "01JFZ00000000000000000E2E3"  # zones, levels, markers, final values, orders and equity
PANELS = "01JFZ00000000000000000E2E5"  # 60 trades, a log and gaps (B2-run-panels)
DELETE_DESKTOP = "01JFZ00000000000000000E2E6"  # runs the panels spec deletes, one per project
DELETE_PHONE = "01JFZ00000000000000000E2E7"
CROWDED = "01JFZ00000000000000000E2E8"  # 48 H1 bars, crowded entries, refused orders (B6)
LONG = "01JFZ00000000000000000E2E4"  # 86,400 M1 bars and sparse elements, for the zoom tests
ONE_PAINT = "01JFZ00000000000000000E2E9"  # LONG's M1 bars, M1 and H4, 3 trades (B6-one-paint)
LIVE = "01JFZ00000000000000000E2EA"  # a running live run that grows by a bar every 2 s (B3)
REPLAY = "01JFZ00000000000000000E2EB"  # the stored replay of LIVE's first bars (B3-drift-check)
EURUSD = Instrument("EURUSD", 5, 100_000.0, "USD")
QUALITY = {  # B1-market-data plan 1.9
    "range": {"start_utc": "2025-01-01T22:00:00Z", "end_utc": "2025-01-02T22:00:00Z"},
    "trading_calendar": {"profile": "metaquotes-demo", "version": 1},
    "days": {"open": 1, "closed": 0, "unknown": 0, "after_calendar": 0},
    "gaps": [],
    "missing_sessions": [],
    "outliers": [],
    "short_history": None,
}
START = datetime(2025, 3, 3, tzinfo=UTC)  # a Monday
# Between `hourly`'s last bar of that Friday (23:00) and the next Monday's first.
FRIDAY_LATE = datetime(2025, 3, 7, 23, 30, tzinfo=UTC)
LONG_START = datetime(2025, 1, 6, tzinfo=UTC)  # a Monday; 12 weeks of M1 to 2025-03-28
LONG_PERIOD = {
    "from": "2025-01-06",
    "to": "2025-03-28",
    "start_utc": "2025-01-06T00:00:00Z",
    "end_utc": "2025-03-29T00:00:00Z",
}


def hourly(n: int) -> list[Bar]:
    """Weekday hours only, so the axis skips weekends (6.3); a wave the averages cross."""
    bars: list[Bar] = []
    t = START
    while len(bars) < n:
        if t.weekday() < 5:
            i = len(bars)
            mid = 1.08 + 0.004 * math.sin(i / 9) + 0.0015 * math.sin(i / 2.3)
            o = round(mid, 5)
            c = round(mid + 0.0004 * math.sin(i), 5)
            high, low = round(max(o, c) + 0.0006, 5), round(min(o, c) - 0.0006, 5)
            bars.append(Bar(t, o, high, low, c, 50, 7))
        t += timedelta(hours=1)
    return bars


# What `rich` adds to the run's declared elements, in declaration order (names and kinds).
RICH_ELEMENTS = [
    {"name": "Band", "kind": "zone"},
    {"name": "Pivot", "kind": "level"},
    {"name": "Peak", "kind": "marker"},
]


def rich_elements(bars: list[Bar]) -> list[ElementRow]:
    """A zone every 12 bars (with a final value on every other), a level that is removed once,
    and a marker every 37 bars; a value's time is its bar's close (B1-strategy-sdk AC-41)."""
    h = Timeframe.H1.bar
    out: list[ElementRow] = []
    for i in range(0, len(bars), 12):
        b, close = bars[i], bars[i].time_utc + h
        used = ElementRow("Band", "zone", close, "used", low=b.low - 0.002, high=b.high + 0.002)
        out.append(used)
        if i % 24 == 0:
            out.append(
                ElementRow("Band", "zone", close, "final", low=b.low - 0.003, high=b.high + 0.001)
            )
    for i in range(0, len(bars), 24):
        close = bars[i].time_utc + h
        out.append(ElementRow("Pivot", "level", close, "used", value=bars[i].close))
        out.append(
            ElementRow(
                "Pivot", "level", close, "final", value=None if i == 96 else bars[i].close + 0.001
            )
        )
    for i in range(5, len(bars), 37):
        close, high = bars[i].time_utc + h, bars[i].high
        out.append(ElementRow("Peak", "marker", close, "used", value=high, text=f"peak {i}"))
    return out


def rich_orders(bars: list[Bar]) -> list[OrderEvent]:
    """Two limit orders (one filled, one with a changed price then cancelled) and a stop order
    that expires."""
    t = [b.time_utc for b in bars]
    off = timedelta(minutes=7)
    low = bars[40].low - 0.001
    return [
        OrderEvent(1, t[40] + off, "placed", "limit", "buy", 1.0, price=low),
        OrderEvent(1, t[48] + off, "filled", "limit", "buy", 1.0, price=low, fill_price=low),
        OrderEvent(2, t[100] + off, "placed", "limit", "sell", 1.0, price=bars[100].high + 0.002),
        OrderEvent(2, t[110] + off, "changed", "limit", "sell", 1.0, price=bars[100].high + 0.001),
        OrderEvent(2, t[130] + off, "cancelled", "limit", "sell", 1.0, reason="cancel"),
        OrderEvent(3, t[200] + off, "placed", "stop", "buy", 1.0, price=bars[200].high + 0.002),
        OrderEvent(3, t[240] + off, "expired", "stop", "buy", 1.0, reason="expired"),
    ]


def record(
    run_id: str,
    bars: list[Bar],
    params: SampleMaCrossParams,
    extra: list[dict],
    long: bool = False,
) -> dict:
    out = {
        "run_id": run_id,
        "created_utc": "2026-12-06T10:00:00Z" if long else "2026-12-07T10:00:00Z",
        "strategy": {"type": SampleMaCross.type_id, "version": SampleMaCross.version},
        "engine_version": "1",
        "app_version": "e2e",
        "account": {"login": 5012345, "server": "MetaQuotes-Demo"},
        "broker_profile": {"id": "metaquotes-demo", "sha256": "0" * 64},
        "instrument": {
            "symbol": EURUSD.symbol,
            "digits": EURUSD.digits,
            "contract_size": EURUSD.contract_size,
            "currency_profit": EURUSD.currency_profit,
        },
        "timeframe": "M1" if long else "H1",
        "period": LONG_PERIOD
        if long
        else {
            "from": "2025-03-03",
            "to": "2025-03-31",
            "start_utc": "2025-03-02T22:00:00Z",
            "end_utc": "2025-03-31T21:00:00Z",
        },
        "config": {"type": SampleMaCross.type_id, "params": params.model_dump()},
        "config_sha256": "0" * 64,
        "seed": 0,
        "bars": {
            "count": len(bars),
            "first_utc": iso_utc(bars[0].time_utc),
            "last_utc": iso_utc(bars[-1].time_utc),
            "sha256": bars_sha256(bars),
        },
    }
    out["timeframes"] = [out["bars"] | {"timeframe": "M1" if long else "H1"}]
    out["chart_elements"] = [
        {"name": e.name, "kind": e.kind} for e in SampleMaCross.chart_elements(params)
    ] + extra
    out["requester"] = "admin"
    out["strategy"]["name"] = "e2e"
    return out


def write_run(
    root: Path,
    run_id: str,
    bars: list[Bar],
    params: SampleMaCrossParams,
    index: SqliteRunIndex,
    rich: bool = False,
) -> None:
    h1 = Timeframe.H1
    closed = [ClosedBar(h1, b, b.time_utc + h1.bar) for b in bars]
    kept, run_steps = steps({h1: closed}, closed[-1].close_utc)
    elements = SampleMaCross.chart_elements(params)
    strategy = SampleMaCross(params)
    rule = ServerTimeRule(zone="UTC")
    m1 = M1Columns(rule)
    m1.add(bars)
    last_day = rule.to_server(bars[-1].time_utc).date()
    period_end = run_range(rule, last_day, last_day)[1]
    result = run_engine(
        strategy,
        kept,
        run_steps,
        EURUSD,
        Sizing(),
        CostSettings(10),
        0,
        random.Random,
        {},
        elements,
        m1=m1,
        period_end=period_end,
    )
    rec = record(run_id, bars, params, RICH_ELEMENTS if rich else [])
    stats = metrics(result.trades, 100_000.0, EURUSD.point, lambda t: t.date()).as_dict()
    RunFiles(root).write(
        run_id,
        rec,
        stats,
        result.trades,
        {h1: bars},
        [*result.elements, *(rich_elements(bars) if rich else [])],
        QUALITY,
        [*result.orders, *(rich_orders(bars) if rich else [])],
        result.signals,
        equity_curve(result.trades, bars[0].time_utc) if rich else (),
    )
    index.add(index_row(run_id, rec, stats))


LONG_ELEMENTS = [
    {"name": "ZigZag", "kind": "line"},
    {"name": "E50", "kind": "line"},
    {"name": "Margin zone", "kind": "zone"},
    {"name": "Daily close", "kind": "marker"},
]


def long_bars() -> list[Bar]:
    """Monday to Friday M1 bars from 2025-01-06 to 2025-03-28: 86,400 of them."""
    bars: list[Bar] = []
    for day in range(12 * 7):
        d = LONG_START + timedelta(days=day)
        if d.weekday() >= 5:
            continue
        for minute in range(1440):
            i = len(bars)
            mid = 1.08 + 0.02 * math.sin(i / 9000) + 0.002 * math.sin(i / 300)
            o = round(mid, 5)
            c = round(mid + 0.0003 * math.sin(i), 5)
            high, low = round(max(o, c) + 0.0002, 5), round(min(o, c) - 0.0002, 5)
            bars.append(Bar(d + timedelta(minutes=minute), o, high, low, c, 50, 7))
    return bars


def long_elements(bars: list[Bar]) -> list[ElementRow]:
    """margin_zone_e50's shapes (B1-mz-e50-core): a ZigZag value every 3 days (a final value on
    every 2nd), an E50 line and a zone each H4 bar, a daily close marker with its text on every
    5th (`True` or `False`) and a final ring on every 3rd."""
    m = Timeframe.M1.bar
    out: list[ElementRow] = []
    per_day = 1440
    for k, i in enumerate(range(0, len(bars), 3 * per_day)):
        close = bars[i].time_utc + m
        out.append(ElementRow("ZigZag", "line", close, "used", value=bars[i].close))
        if k % 2 == 1:
            out.append(ElementRow("ZigZag", "line", close, "final", value=bars[i].close + 0.002))
    for i in range(0, len(bars), 240):
        close = bars[i].time_utc + m
        e50 = bars[i].close - 0.011  # about 110 pips from the price, as on a real run
        out.append(ElementRow("E50", "line", close, "used", value=e50))
        out.append(ElementRow("Margin zone", "zone", close, "used", low=e50 - 0.002, high=e50))
    for k, i in enumerate(range(per_day - 1, len(bars), per_day)):
        close = bars[i].time_utc + m
        text = ("True" if k % 2 == 0 else "False") if k % 5 == 4 else None
        value = bars[i].close
        out.append(ElementRow("Daily close", "marker", close, "used", value=value, text=text))
        if k % 3 == 0:
            out.append(
                ElementRow("Daily close", "marker", close, "final", value=bars[i].close + 0.001)
            )
    order = {e["name"]: n for n, e in enumerate(LONG_ELEMENTS)}
    out.sort(key=lambda r: (order[r.name], r.time, r.view))
    return out


def write_long(root: Path, index: SqliteRunIndex) -> None:
    """A run with no trades, so it needs no engine: only the bars and the elements."""
    bars = long_bars()
    rec = record(LONG, bars, SampleMaCrossParams(fast=10, slow=30), LONG_ELEMENTS, long=True)
    rec["chart_elements"] = LONG_ELEMENTS
    stats = metrics([], 100_000.0, EURUSD.point, lambda t: t.date()).as_dict()
    RunFiles(root).write(
        LONG, rec, stats, [], {Timeframe.M1: bars}, long_elements(bars), QUALITY, [], []
    )
    index.add(index_row(LONG, rec, stats))


# Entry and exit of ONE_PAINT's trades, days apart. With 10 H4 bars of padding, trade 1's jump
# range (about 19 days) answers M5, trade 2's (about 11 days) M1 and the whole run's M30
# (B2-run-viewer AC-9: at most 20,000 bars), so trade 2 lands on a timeframe of its own.
ONE_PAINT_TRADES = [
    (datetime(2025, 2, 4, 10, tzinfo=UTC), datetime(2025, 2, 7, 10, tzinfo=UTC)),
    (datetime(2025, 2, 12, 10, tzinfo=UTC), datetime(2025, 2, 12, 11, tzinfo=UTC)),
    (datetime(2025, 2, 26, 10, tzinfo=UTC), datetime(2025, 2, 26, 12, tzinfo=UTC)),
]


def write_one_paint(root: Path, index: SqliteRunIndex) -> None:
    """The run of the B6-one-paint frame checks: LONG's M1 bars, the record's timeframes M1 and
    H4, a period equal to its bars and 3 hand-made long trades; no engine, no elements."""
    bars = long_bars()
    at = {b.time_utc: b for b in bars}
    trades = []
    for entry, exit_ in ONE_PAINT_TRADES:
        a, b = at[entry].open, at[exit_].close
        points = round((b - a) / EURUSD.point, 1)
        trades.append(Trade(1, entry, a, exit_, b, 1.0, points, round(points * 0.1, 2), "signal"))
    rec = record(ONE_PAINT, bars, SampleMaCrossParams(fast=10, slow=30), [], long=True)
    h4 = rec["bars"] | {"timeframe": "H4", "count": len(bars) // 240, "sha256": "0" * 64}
    rec["timeframes"] = [rec["bars"] | {"timeframe": "M1"}, h4]
    rec["chart_elements"] = []
    stats = metrics(trades, 100_000.0, EURUSD.point, lambda t: t.date()).as_dict()
    RunFiles(root).write(ONE_PAINT, rec, stats, trades, {Timeframe.M1: bars}, [], QUALITY, [], [])
    index.add(index_row(ONE_PAINT, rec, stats))


def panels_trades(bars: list[Bar]) -> list[Trade]:
    """60 trades, one every 6 bars, 3 bars long; the ninth is ambiguous (B2-run-panels AC-13)."""
    out = []
    for n in range(60):
        i = 6 * n + 2
        d = 1 if n % 2 == 0 else -1
        entry, exit_ = bars[i].open, bars[i + 3].close
        points = round(d * (exit_ - entry) / EURUSD.point, 1)
        out.append(
            Trade(
                d,
                bars[i].time_utc,
                entry,
                bars[i + 3].time_utc,
                exit_,
                1.0,
                points,
                round(points * 0.1, 2),
                "stop_loss" if points < 0 else "take_profit",
                initial_sl=None if n % 7 == 3 else round(entry - d * 0.002, 5),
                ambiguous=n == 8,
            )
        )
    return out


def write_panels(root: Path, index: SqliteRunIndex) -> None:
    """The run the panels spec reads: 60 trades over 2 pages, orders, signals, a data-quality
    file with two gaps and a 7-row log with every level."""
    bars = hourly(400)
    params = SampleMaCrossParams(fast=10, slow=30)
    trades = panels_trades(bars)
    rec = record(PANELS, bars, params, [])
    # Edited from a config that has since gone, with one changed key (run-origin-2026-12-13).
    base = rec["config"] | {"params": params.model_dump() | {"slow": 20}}
    rec["origin"] = {
        "kind": "config",
        "name": "e2e_base",
        "found": True,
        "config": base,
        "set": ["params.fast", "params.slow"],
        "period": {"from": "2025-03-03", "to": "2025-03-21"},
    }
    stats = metrics(trades, 100_000.0, EURUSD.point, lambda t: t.date()).as_dict()
    quality = QUALITY | {
        "gaps": [
            {"start_utc": "2025-03-05T10:12:00Z", "end_utc": "2025-03-05T10:58:00Z", "minutes": 46},
            {
                "start_utc": "2025-03-10T14:20:00Z",
                "end_utc": "2025-03-10T16:25:00Z",
                "minutes": 125,
            },
        ]
    }
    t = [b.time_utc for b in bars]
    signals = [
        Signal(t[10 * k + 1], "cross", bars[10 * k + 1].close, f"cross {k}") for k in range(8)
    ]
    spread = "The bar spread was below 4 points on 1,912 bars."
    both = "Stop loss and take profit were both inside one M1 bar."
    log = [
        LogRow(t[0], "info", "costs", spread, None, None, None),
        LogRow(t[24], "warning", "price_data", "No EURUSD M1 bars for 46 m.", None, None, None),
        LogRow(t[30], "warning", "price_data", "No EURUSD M1 bars for 2 h 05 m.", None, None, None),
        LogRow(t[40], "warning", "execution", both, 9, None, None),
        LogRow(t[60], "info", "run", "Signal fired", None, None, 3),
        LogRow(t[100], "error", "execution", "Order rejected by the broker.", None, 2, None),
        # In the weekend gap, for B6-chart-jumps AC-5.
        LogRow(FRIDAY_LATE, "info", "run", "Late on Friday", None, None, None),
    ]
    RunFiles(root).write(
        PANELS,
        rec,
        stats,
        trades,
        {Timeframe.H1: bars},
        [],
        quality,
        rich_orders(bars),
        signals,
        equity_curve(trades, bars[0].time_utc),
        log,
    )
    index.add(index_row(PANELS, rec, stats))


def crowded_trades(bars: list[Bar]) -> list[Trade]:
    """Bar 10 holds 3 long and 2 short entries (in the order buy, short, buy, short, buy), all
    exiting on bar 12 at different prices; bar 30 holds 12 zero-length longs; bar 46 one zero-length
    short, for a tooltip at the chart's right edge (B6)."""
    out: list[Trade] = []
    a, c = bars[10].time_utc, bars[30].time_utc
    for k in range(5):
        d = 1 if k % 2 == 0 else -1
        entry, exit_ = bars[10].open, round(bars[12].low + 0.0001 * k, 5)
        points = round(d * (exit_ - entry) / EURUSD.point, 1)
        out.append(
            Trade(
                d,
                a + timedelta(minutes=5 + 10 * k),
                entry,
                bars[12].time_utc + timedelta(minutes=5 + 10 * k),
                exit_,
                1.0,
                points,
                round(points * 0.1, 2),
                "signal",
            )
        )
    for k in range(12):
        when = c + timedelta(minutes=k)
        px = round(bars[30].open + 0.0001 * k, 5)
        out.append(Trade(1, when, px, when, px, 1.0, 0.0, 0.0, "signal"))
    when, px = bars[46].time_utc + timedelta(minutes=7), bars[46].open
    out.append(Trade(-1, when, px, when, px, 1.0, 0.0, 0.0, "signal"))
    return out


def write_crowded(root: Path, index: SqliteRunIndex) -> None:
    """The run of the B6 spec: merged markers, the trade tooltip, and the refused-orders strip
    (3 insufficient_margin, 1 invalid_stops, 1 null reason) under a warning strip."""
    bars = hourly(48)
    params = SampleMaCrossParams(fast=10, slow=30)
    trades = crowded_trades(bars)
    rec = record(CROWDED, bars, params, [])
    # The period is the 48 bars: the whole-period view fills the chart, bar 46 at its right edge.
    rec["period"] = {
        "from": "2025-03-03",
        "to": "2025-03-04",
        "start_utc": iso_utc(bars[0].time_utc),
        "end_utc": iso_utc(bars[-1].time_utc + timedelta(hours=1)),
    }
    stats = metrics(trades, 100_000.0, EURUSD.point, lambda t: t.date()).as_dict()
    t = [b.time_utc for b in bars]
    off = timedelta(minutes=3)
    orders = [
        OrderEvent(1, t[5] + off, "rejected", "market", "buy", 1.0, reason="insufficient_margin"),
        OrderEvent(2, t[6] + off, "rejected", "market", "buy", 1.0, reason="insufficient_margin"),
        OrderEvent(3, t[7] + off, "rejected", "market", "sell", 1.0, reason="insufficient_margin"),
        OrderEvent(None, t[8] + off, "rejected", "position", "buy", None, reason="invalid_stops"),
        OrderEvent(4, t[9] + off, "rejected", "market", "buy", 1.0),
    ]
    log = [LogRow(t[20], "warning", "execution", "Orders were refused.", None, None, None)]
    RunFiles(root).write(
        CROWDED,
        rec,
        stats,
        trades,
        {Timeframe.H1: bars},
        [],
        QUALITY,
        orders,
        [],
        equity_curve(trades, bars[0].time_utc),
        log,
    )
    index.add(index_row(CROWDED, rec, stats))


LIVE_FIRST_BARS = 48  # the live run's bars when the app starts; it never grows past LIVE_MAX_BARS
LIVE_MAX_BARS = 400
LIVE_TICK_S = 2.0


def live_record(bars: list[Bar]) -> dict:
    """The `record.json` of the running live run `LIVE` with `bars`; its period ends at the last
    bar's close, as the live runner stamps it."""
    rec = record(LIVE, bars, SampleMaCrossParams(fast=10, slow=30), [])
    end = iso_utc(bars[-1].time_utc + Timeframe.H1.bar)
    rec["period"] = rec["period"] | {"to": end[:10], "end_utc": end}
    rec["mode"], rec["status"] = "live", "running"
    rec["live"] = {
        "warmup_from": "2025-02-01",
        "started_utc": rec["period"]["start_utc"],
        "ended_utc": None,
        "ended": None,
        "error": None,
        "magic": 7,
        "position": None,
    }
    return rec


def drift_trades(bars: list[Bar], replay: bool) -> tuple[list[Trade], list[OrderEvent]]:
    """The live run's one closed trade, and the replay's: the same trade filled 1.5 points
    better, and one more the live run missed; each trade has its entry order (B3-drift-check)."""
    t = [b.time_utc for b in bars]
    off = timedelta(minutes=7)
    spec = [(20, 23, 0.0)] + ([(30, 33, 0.0)] if replay else [])
    trades, orders = [], []
    for k, (i, j, _) in enumerate(spec):
        entry = round(bars[i].open - (0.000015 if replay and k == 0 else 0.0), 5)
        points = round((bars[j].close - entry) / EURUSD.point, 1)
        trades.append(
            Trade(1, t[i] + off, entry, t[j] + off, bars[j].close, 1.0, points,
                  round(points * 0.1, 2), "take_profit")
        )  # fmt: skip
        oid = 900 + k
        orders.append(OrderEvent(oid, t[i] + off, "placed", "market", "buy", 1.0))
        orders.append(OrderEvent(oid, t[i] + off, "filled", "market", "buy", 1.0, fill_price=entry))
    return trades, orders


def live_write(files: LiveRunFiles, bars: list[Bar], n: int) -> None:
    """One folder write of the live run at tick `n`: bars up to `len(bars)`, an order event every
    5th tick and a log row every 3rd (B3-live-view AC-2, AC-3)."""
    t = [b.time_utc for b in bars]
    off = timedelta(minutes=7)
    orders = [
        OrderEvent(k, t[LIVE_FIRST_BARS - 1 + k] + off, "placed", "limit", "buy", 1.0, price=1.07)
        for k in range(1, n // 5 + 1)
    ]
    log = [
        LogRow(t[LIVE_FIRST_BARS - 1 + k] + off, "info", "run", f"Tick {k}", None, None, None)
        for k in range(1, n // 3 + 1)
    ]
    trades, entries = drift_trades(bars, replay=False)
    stats = metrics(trades, 100_000.0, EURUSD.point, lambda d: d.date()).as_dict()
    files.update(
        LIVE,
        record=live_record(bars),
        metrics=stats,
        trades=trades,
        bars={Timeframe.H1: bars},
        elements=[],
        orders=[*orders, *entries],
        signals=[],
        equity=[],
        log=log,
    )


def start_live(root: Path, index: SqliteRunIndex) -> threading.Thread:
    """Makes the running live run `LIVE` with `LIVE_FIRST_BARS` bars and starts the thread that
    adds one bar every `LIVE_TICK_S` through `LiveRunFiles.update`, up to `LIVE_MAX_BARS`."""
    all_bars = hourly(LIVE_MAX_BARS)
    files = LiveRunFiles(root)
    rec = live_record(all_bars[:LIVE_FIRST_BARS])
    files.create(LIVE, rec)
    live_write(files, all_bars[:LIVE_FIRST_BARS], 0)
    stats = metrics([], 100_000.0, EURUSD.point, lambda d: d.date()).as_dict()
    index.add(index_row(LIVE, rec, stats))

    def grow() -> None:
        for n in range(1, LIVE_MAX_BARS - LIVE_FIRST_BARS + 1):
            time_module.sleep(LIVE_TICK_S)
            live_write(files, all_bars[: LIVE_FIRST_BARS + n], n)

    thread = threading.Thread(target=grow, daemon=True)
    thread.start()
    return thread


def write_replay(root: Path, index: SqliteRunIndex) -> None:
    """The stored replay of `LIVE`'s first bars with the Costs the Drift tab shows, so the tab has
    a comparison with a paired and a missed trade (B3-drift-check AC-33)."""
    bars = hourly(LIVE_MAX_BARS)[:LIVE_FIRST_BARS]
    rec = record(REPLAY, bars, SampleMaCrossParams(fast=10, slow=30), [])
    end = iso_utc(bars[-1].time_utc + Timeframe.H1.bar)
    rec["period"] = rec["period"] | {"to": end[:10], "end_utc": end}
    rec["config"] |= {
        "costs": {
            "spread_points": 12,
            "min_spread_points": 5,
            "commission_per_lot": 3.5,
            "slippage_points": 0,
        }
    }
    rec["replay"] = {"run_id": LIVE, "cutoff_utc": end}
    trades, orders = drift_trades(bars, replay=True)
    stats = metrics(trades, 100_000.0, EURUSD.point, lambda d: d.date()).as_dict()
    RunFiles(root).write(
        REPLAY, rec, stats, trades, {Timeframe.H1: bars}, [], QUALITY, orders, [], ()
    )
    index.add(index_row(REPLAY, rec, stats))


def write_runs(root: Path, db: Path) -> SqliteRunIndex:
    index = SqliteRunIndex(db)
    params = SampleMaCrossParams(fast=10, slow=30)
    write_run(root, WITH_TRADES, hourly(400), params, index)
    write_run(root, NO_TRADES, hourly(20), params, index)
    write_run(root, RICH, hourly(400), params, index, rich=True)
    write_long(root, index)
    write_one_paint(root, index)
    write_panels(root, index)
    write_crowded(root, index)
    for run_id in (DELETE_DESKTOP, DELETE_PHONE):
        write_run(root, run_id, hourly(20), params, index)
    return index


PROFILE = "metaquotes-demo"  # `brokers/metaquotes-demo.json`: EURUSD, GBPUSD and XAUUSD
ATHENS = ServerTimeRule(zone="Europe/Athens", shift_hours=0)


def weekday_bars(since: datetime, until: datetime, holes=(), spiky=()) -> list[Bar]:
    """M1 bars of every broker weekday from `since` (UTC) to `until`, less the UTC `holes`; a
    `spiky` bar is a range outlier. Broker days are in `ATHENS`, so a month's file holds the
    broker days' parts that fall inside its UTC month."""
    bars: list[Bar] = []
    day = since.date() - timedelta(days=1)
    while day <= until.date():
        if day.weekday() < 5:
            start = ATHENS.to_utc(datetime.combine(day, time()))
            for i in range(1440):
                t = start + timedelta(minutes=i)
                if since <= t < until and not any(a <= t < b for a, b in holes):
                    high = 2.0 if t in spiky else 1.1001
                    bars.append(Bar(t, 1.1, high, 1.1, 1.1, 1, 0))
        day += timedelta(days=1)
    return bars


def write_data(cache_dir: Path, datasets_dir: Path) -> None:
    """The Data page's fixtures (B2-data-view 2.8): EURUSD cached in 2026-03 and 2026-04 with a
    2 h gap across the month end and one outlier bar, GBPUSD in 2026-03 and 2026-05 (April not
    cached), XAUUSD only in the profile's symbol map; `trading_calendar` in two scopes."""
    cache = ParquetPriceCache(cache_dir)
    hole = (datetime(2026, 3, 31, 23, tzinfo=UTC), datetime(2026, 4, 1, 1, tzinfo=UTC))
    spike = datetime(2026, 4, 8, 10, tzinfo=UTC)
    month = lambda y, m: datetime(y, m, 1, tzinfo=UTC)  # noqa: E731
    holiday = (datetime(2026, 4, 9, 21, tzinfo=UTC), datetime(2026, 4, 10, 21, tzinfo=UTC))
    eur = weekday_bars(month(2026, 3), month(2026, 5), [hole, holiday], [spike])
    gbp = weekday_bars(month(2026, 3), month(2026, 4)) + weekday_bars(
        month(2026, 5), month(2026, 6)
    )
    for symbol, bars in (("EURUSD", eur), ("GBPUSD", gbp)):
        months: dict[str, list[Bar]] = {}
        for b in bars:
            months.setdefault(b.time_utc.strftime("%Y-%m"), []).append(b)
        for month, found in months.items():
            cache.add(PROFILE, symbol, month, found)
    store = FileDatasetStore(datasets_dir)
    closed = {
        d: "closed"
        for d in (date(2026, 3, 1) + timedelta(days=i) for i in range(122))
        if d.weekday() >= 5
    }
    closed[date(2026, 4, 10)] = "closed"  # a weekday with no bars: a holiday, not a gap
    symbols = ["EURUSD", "GBPUSD", "XAUUSD"]
    first, last = date(2026, 3, 1), date(2026, 6, 30)
    rows = calendar_rows(symbols, ATHENS, first, last, closed)
    now = datetime(2026, 12, 1, 3, tzinfo=UTC)
    store_calendar(store, PROFILE, rows[:-3], now - timedelta(days=30))
    store_calendar(store, PROFILE, rows, now)
    store_calendar(store, "other-broker", rows[:30], now)
    defs = load_definitions(PROJECT / "datasets")
    margins = [
        {"product": "EC", "valid_from": datetime(2026, 1, 2, 23, tzinfo=UTC), "margin": 2100.0}
    ]
    sha = "9f3c1e0a" + "0" * 52 + "41d2"
    import_rows(defs["cme_margins"], margins, "stdin", sha, "global", now, store)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    base = Path(tempfile.mkdtemp(prefix="bt-e2e-"))
    runs = base / "runs"
    db = base / "db" / "backtester.sqlite3"
    index = write_runs(runs, db)
    start_live(runs, index)
    write_replay(runs, index)
    index.close()
    cache, datasets = base / "cache", base / "datasets"
    write_data(cache, datasets)
    with socket.socket() as s:  # a bridge URL nobody listens at: the UI never needs it
        s.bind(("127.0.0.1", 0))
        bridge = f"http://127.0.0.1:{s.getsockname()[1]}"
    app = create_app(
        bridge_url=bridge,
        brokers_dir=PROJECT / "brokers",
        runs_dir=runs,
        db_path=db,
        strategies_dir=PROJECT / "strategies",
        web_dist=PROJECT / "web" / "dist",
        cache_dir=cache,
        datasets_dir=datasets,
        version="e2e",
    )
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
