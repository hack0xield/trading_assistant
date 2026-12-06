"""The `bt` command line. Composition root: settings, adapters and commands are wired here."""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from backtester.adapters.mt5 import checks, depth
from backtester.adapters.mt5.client import BridgeClient, Mt5, Mt5Error, clean
from backtester.adapters.mt5.profiles import ProfileError, find_profile, load_profiles


def settings() -> tuple[str, Path]:
    """`MT5_BRIDGE_URL` and `BT_BROKERS_DIR`, with their defaults (plan 1.11)."""
    url = os.environ.get("MT5_BRIDGE_URL") or "http://mt5:8100"
    brokers = Path(os.environ.get("BT_BROKERS_DIR") or "brokers")
    return url, brokers


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bt", description="Trading assistant backtester.")
    groups = parser.add_subparsers(dest="group", required=True)
    mt5 = groups.add_parser("mt5", help="check the MT5 terminal, bridge and broker")
    commands = mt5.add_subparsers(dest="command", required=True)
    smoke = commands.add_parser(
        "smoke", help="read account, bars and ticks, open and close a demo order"
    )
    smoke.add_argument("--symbol", default="EURUSD", help="plain symbol (default EURUSD)")
    commands.add_parser("info", help="show the account and check the broker profile")
    commands.add_parser(
        "depth", help="show how far back each symbol and timeframe goes, and its gaps"
    )
    return parser


def main(
    argv: list[str] | None = None,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    out: TextIO | None = None,
) -> int:
    args = _parser().parse_args(argv)
    out = out or sys.stdout
    url, brokers = settings()
    try:
        profiles = load_profiles(brokers)
        client = BridgeClient(url)
        server = str(client.call("account")["server"])
        profile = find_profile(profiles, server)
        mt5 = Mt5(client, profile)
        if args.command == "smoke":
            return checks.smoke(mt5, args.symbol, now, sleep, monotonic, out)
        if args.command == "depth":
            return depth.depth(mt5, profile, now(), out)
        return checks.info(mt5, profile, now, sleep, monotonic, out)
    except (Mt5Error, ProfileError) as e:
        print(clean(str(e)), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
