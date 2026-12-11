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
from datetime import UTC, datetime, timedelta
from pathlib import Path

import uvicorn

from backtester.adapters.storage.run_files import RunFiles
from backtester.app.engine import run_engine
from backtester.domain.execution.costs import CostSettings
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import Bar, ServerTimeRule, bars_sha256, iso_utc, run_range
from backtester.domain.market.instrument import Instrument
from backtester.domain.market.m1 import M1Columns
from backtester.domain.market.steps import steps
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.metrics.metrics import metrics
from backtester.domain.strategy.parts.sizing import Sizing
from backtester.domain.strategy.sample_ma_cross import SampleMaCross, SampleMaCrossParams
from backtester.entrypoints.api import create_app

PROJECT = Path(__file__).resolve().parent.parent
WITH_TRADES = "01JFZ00000000000000000E2E1"
NO_TRADES = "01JFZ00000000000000000E2E2"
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


def record(run_id: str, bars: list[Bar], params: SampleMaCrossParams) -> dict:
    out = {
        "run_id": run_id,
        "created_utc": "2026-12-07T10:00:00Z",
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
        "timeframe": "H1",
        "period": {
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
    out["timeframes"] = [out["bars"] | {"timeframe": "H1"}]
    out["chart_elements"] = [
        {"name": e.name, "kind": e.kind} for e in SampleMaCross.chart_elements(params)
    ]
    return out


def write_run(root: Path, run_id: str, bars: list[Bar], params: SampleMaCrossParams) -> None:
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
    RunFiles(root).write(
        run_id,
        record(run_id, bars, params),
        metrics(result.trades, 100_000.0, EURUSD.point, lambda t: t.date()).as_dict(),
        result.trades,
        {h1: bars},
        result.elements,
        QUALITY,
        result.orders,
        result.signals,
    )


def write_runs(root: Path) -> None:
    write_run(root, WITH_TRADES, hourly(400), SampleMaCrossParams(fast=10, slow=30))
    write_run(root, NO_TRADES, hourly(20), SampleMaCrossParams(fast=10, slow=30))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    runs = Path(tempfile.mkdtemp(prefix="bt-e2e-")) / "runs"
    write_runs(runs)
    with socket.socket() as s:  # a bridge URL nobody listens at: the UI never needs it
        s.bind(("127.0.0.1", 0))
        bridge = f"http://127.0.0.1:{s.getsockname()[1]}"
    app = create_app(
        bridge_url=bridge,
        brokers_dir=PROJECT / "brokers",
        runs_dir=runs,
        web_dist=PROJECT / "web" / "dist",
        version="e2e",
    )
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
