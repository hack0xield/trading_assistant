"""A run's summary and the config values that differ between runs (B4-api AC-9–AC-11, AC-15).

Every number comes from the run's stored files, unrounded (ARCH-7.3); nothing here reads them.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

# The keys of `metrics.json` a summary carries (AC-10).
METRIC_KEYS = (
    "trades",
    "win_rate",
    "net_usd",
    "profit_factor",
    "avg_r",
    "expectancy_usd",
    "max_drawdown_usd",
    "max_drawdown_pct",
    "max_consecutive_losses",
    "max_open_positions",
    "peak_open_risk_usd",
)
NO_NAME = "-"  # the shown name of an empty one, as the run list shows it (B1-run-store AC-55)


def run_mode(record: dict) -> str:
    """`backtest` for a run stored before live runs existed (plan 1.7, D-3)."""
    return record.get("mode") or "backtest"


def run_status(record: dict) -> str:
    """`done` for a stored backtest (D-3)."""
    return record.get("status") or "done"


def run_summary(
    run_id: str,
    record: dict,
    metrics: dict,
    quality: dict | None,
    warnings: int,
    tier: str,
    link: str | None,
) -> dict:
    """The AC-9 keys of a run. `timeframes` in the config's order, or the record's one timeframe
    for a run stored before B1-strategy-sdk; `requester` null when the record has none (6.5); a
    metric null where `metrics.json` lacks it (AC-10)."""
    strategy = record.get("strategy") or {}
    config = record.get("config") or {}
    listed = config.get("timeframes")
    timeframes = [str(t) for t in listed] if isinstance(listed, list) and listed else None
    short = (quality or {}).get("short_history")
    return {
        "run_id": run_id,
        "link": link,
        "type": strategy["type"],
        "strategy": strategy.get("name") or NO_NAME,
        "symbol": record["instrument"]["symbol"],
        "timeframes": timeframes or [record["timeframe"]],
        "from": record["period"]["from"],
        "to": record["period"]["to"],
        "requester": record.get("requester"),
        "created_utc": record["created_utc"],
        "mode": run_mode(record),
        "status": run_status(record),
        "tier": tier,
        "metrics": {key: metrics.get(key) for key in METRIC_KEYS},
        "warnings": warnings,
        "short_history": isinstance(short, dict) and short.get("accepted") is True,
        "params": config.get("params"),
    }


def _flatten(node: dict, prefix: str, out: dict[str, Any]) -> None:
    for key, value in node.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict):
            _flatten(value, f"{name}.", out)
        else:
            out[name] = value


def _same(values: list[Any]) -> bool:
    """Equal as JSON: `true` is not `1` and `1` is not `1.0`, as Python's `==` would have it."""
    texts = {json.dumps(v, sort_keys=True) for v in values}
    return len(texts) == 1


def config_diff(configs: Sequence[dict]) -> dict[str, list]:
    """Each dotted key whose values are not all equal, mapped to its value per config in order,
    None where a config lacks it; objects are walked, lists and scalars are leaves (AC-15)."""
    flat = []
    for config in configs:
        out: dict[str, Any] = {}
        _flatten(config, "", out)
        flat.append(out)
    keys = sorted({key for f in flat for key in f})
    diff = {}
    for key in keys:
        values = [f.get(key) for f in flat]
        if not _same(values):
            diff[key] = values
    return diff
