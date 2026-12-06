"""The bridge and `bt mt5` on the `local` target, with the real demo account (B0-mt5-bridge).

These tests start the local stack and never delete its volume. `smoke` places and closes
one demo order, so it is skipped while the market is closed.
"""

import socket
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.mt5

PROJECT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT / "deploy" / "targets" / "local.env"
COMPOSE = ("docker", "compose", "--env-file", str(ENV_FILE))
CONTAINER = "backtester-mt5"

LARGEST_M1_REQUEST = """
import time
from datetime import UTC, datetime, timedelta
from backtester.adapters.mt5.client import BridgeClient

c = BridgeClient("http://mt5:8100")
end = datetime.now(UTC).replace(tzinfo=None)
ts = lambda d: int(d.replace(tzinfo=UTC).timestamp())
def rows(start):
    return c.call("bars", {"symbol": "EURUSD", "timeframe": "M1", "from": ts(start), "to": ts(end)})
# A range that starts before the terminal's M1 history returns nothing, so search for its start.
lo, hi = end - timedelta(days=75), end - timedelta(days=7)
while hi - lo > timedelta(hours=6):
    mid = lo + (hi - lo) / 2
    if rows(mid):
        hi = mid
    else:
        lo = mid
t0 = time.monotonic()
n = len(rows(hi))
print(n, round(time.monotonic() - t0, 3))
"""


def run(*args: str, timeout: float = 300, stdin: str | None = None) -> subprocess.CompletedProcess:
    assert ENV_FILE.name == "local.env", "container tests run only against the local target"
    return subprocess.run(
        args, cwd=PROJECT, input=stdin, capture_output=True, text=True, timeout=timeout
    )


def bt(*args: str) -> subprocess.CompletedProcess:
    return run(*COMPOSE, "run", "--rm", "-T", "app", "bt", "mt5", *args)


@pytest.fixture(scope="module", autouse=True)
def stack() -> None:
    result = run(*COMPOSE, "up", "-d", "--build", "--wait", timeout=900)
    assert result.returncode == 0, "local stack did not start"
    build = run(*COMPOSE, "--profile", "cli", "build", "app", timeout=900)
    assert build.returncode == 0, "app image did not build"


def health() -> str:
    return run("docker", "inspect", "-f", "{{.State.Health.Status}}", CONTAINER).stdout.strip()


def test_info_exits_0() -> None:
    result = bt("info")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "profile=metaquotes-demo" in result.stdout
    assert "server time rule mismatch" not in result.stdout


def test_smoke_while_market_open_and_mt5_stays_healthy() -> None:
    proc = subprocess.Popen(
        [*COMPOSE, "run", "--rm", "-T", "app", "bt", "mt5", "smoke"],
        cwd=PROJECT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    states = set()
    while proc.poll() is None:
        states.add(health())
        time.sleep(2)
    out, err = proc.communicate()

    assert states == {"healthy"}, f"mt5 health during smoke: {states}"
    if "market closed for EURUSD, no order placed" in out:
        pytest.skip("EURUSD market closed: smoke placed no order")
    assert proc.returncode == 0, out + err
    assert "opened: ticket=" in out
    assert "closed: ticket=" in out


def test_bridge_port_not_on_the_host() -> None:
    with socket.socket() as s:
        s.settimeout(2)
        assert s.connect_ex(("127.0.0.1", 8100)) != 0
    ports = run("docker", "port", CONTAINER).stdout
    assert "8100" not in ports


def test_largest_m1_request_within_10_s() -> None:
    """Spec 7.4. The terminal holds fewer than 100,000 M1 bars, so this times all it has."""
    result = run(*COMPOSE, "run", "--rm", "-T", "app", "python", "-", stdin=LARGEST_M1_REQUEST)

    assert result.returncode == 0, result.stderr[-2000:]
    count, seconds = result.stdout.split()
    assert 0 < int(count) <= 100_000
    assert float(seconds) < 10, f"{count} M1 bars took {seconds} s"
