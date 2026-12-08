"""Bars built from M1 equal the broker's own H1, H4 and D1 bars (B1-market-data AC-5, D-2).

Runs a script in the `app` container on the `local` stack, with the real demo account, over the
broker days of the last ended UTC month. It never deletes a volume.
"""

import json
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.mt5

PROJECT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT / "deploy" / "targets" / "local.env"
COMPOSE = ("docker", "compose", "--env-file", str(ENV_FILE))

COMPARE = """
import json
from datetime import UTC, datetime, time, timedelta

from backtester.adapters.mt5.client import BridgeClient, Mt5
from backtester.adapters.mt5.profiles import find_profile, load_profiles
from backtester.adapters.mt5.terminal import Mt5Terminal
from backtester.domain.market.bars import BarBuilder
from backtester.domain.market.timeframe import Timeframe, period_bounds
from backtester.entrypoints.cli import settings

url, brokers = settings()
client = BridgeClient(url)
profile = find_profile(load_profiles(brokers), str(client.call("account")["server"]))
rule = profile.server_time
terminal = Mt5Terminal(Mt5(client, profile))

now = datetime.now(UTC)
this_month = f"{now.year:04d}-{now.month:02d}"
first_of_month = period_bounds(Timeframe.M1, this_month)[0]
last_month = f"{(first_of_month - timedelta(days=1)):%Y-%m}"
month_start, month_end = period_bounds(Timeframe.M1, last_month)
# The broker days that lie wholly inside the month.
day = rule.to_server(month_start).date()
if rule.to_utc(datetime.combine(day, time())) < month_start:
    day += timedelta(days=1)
start = rule.to_utc(datetime.combine(day, time()))
end = start
while rule.to_utc(datetime.combine(day + timedelta(days=1), time())) <= month_end:
    day += timedelta(days=1)
    end = rule.to_utc(datetime.combine(day, time()))

def fetch(symbol, tf):
    return [b for b in terminal.bars(symbol, tf, start, end) if start <= b.time_utc < end]

out = {}
for symbol in ("EURUSD", "GBPUSD", "XAUUSD"):
    m1 = fetch(symbol, Timeframe.M1)
    for tf in (Timeframe.H1, Timeframe.H4, Timeframe.D1):
        builder = BarBuilder(tf, rule)
        builder.add(m1)
        built = {b.time_utc: b for b in builder.bars()}
        broker = {b.time_utc: b for b in fetch(symbol, tf)}
        key = lambda b: (b.open, b.high, b.low, b.close, b.tick_volume)
        out[f"{symbol} {tf}"] = {
            "built": len(built),
            "broker": len(broker),
            "unmatched_built": sorted(
                t.isoformat() for t, b in built.items()
                if t not in broker or key(broker[t]) != key(b)
            )[:5],
            "missing_built": sorted(t.isoformat() for t in broker if t not in built)[:5],
            "spread_equal": sum(
                1 for t, b in built.items() if t in broker and broker[t].spread == b.spread
            ),
        }
print(json.dumps({"range": [start.isoformat(), end.isoformat()], "pairs": out}))
"""


def run(*args: str, timeout: float = 600, stdin: str | None = None) -> subprocess.CompletedProcess:
    assert ENV_FILE.name == "local.env", "container tests run only against the local target"
    return subprocess.run(
        args, cwd=PROJECT, input=stdin, capture_output=True, text=True, timeout=timeout
    )


@pytest.fixture(scope="module")
def comparison() -> dict:
    result = run(*COMPOSE, "up", "-d", "--build", "--wait", timeout=900)
    assert result.returncode == 0, "local stack did not start"
    build = run(*COMPOSE, "--profile", "cli", "build", "app", timeout=900)
    assert build.returncode == 0, "app image did not build"
    result = run(*COMPOSE, "run", "--rm", "-T", "app", "python", "-", stdin=COMPARE)
    assert result.returncode == 0, result.stdout + result.stderr
    found = json.loads(result.stdout.strip().splitlines()[-1])
    print(json.dumps(found, indent=1))  # the spread match counts, for D-2's INSIGHTS entry
    return found


@pytest.mark.parametrize("symbol", ["EURUSD", "GBPUSD", "XAUUSD"])
@pytest.mark.parametrize("tf", ["H1", "H4", "D1"])
def test_built_bars_equal_the_broker_bars(comparison: dict, symbol: str, tf: str) -> None:
    pair = comparison["pairs"][f"{symbol} {tf}"]

    assert pair["broker"] > 0
    assert pair["unmatched_built"] == []
    assert pair["missing_built"] == []
    assert pair["built"] == pair["broker"]
