"""Account mode names, and whether the terminal can serve `backtester` (B0-deploy-skeleton D-4)."""

from __future__ import annotations

TRADE_MODES = {0: "demo", 1: "contest", 2: "real"}  # ACCOUNT_TRADE_MODE_*
MARGIN_MODES = {0: "netting", 1: "exchange", 2: "hedging"}  # ACCOUNT_MARGIN_MODE_RETAIL_*
DEMO = 0

NOT_CONNECTED = "terminal not connected"
NOT_DEMO = "not a demo account"


def mode_name(modes: dict[int, str], mode: int) -> str:
    return modes.get(mode, f"unknown ({mode})")


def health_reason(connected: bool, trade_mode: int | None) -> str | None:
    """Why the terminal can't serve `backtester`, or None when it can (AC-21).

    `trade_mode` is None when the account was not read.
    """
    if not connected:
        return NOT_CONNECTED
    if trade_mode != DEMO:
        return NOT_DEMO
    return None
