"""Golden runs: `run_backtest` on a case folder's fixed data, with fakes at the ports and no bridge
(B1-execution AC-49).

A case folder holds `m1.parquet` (M1 bars of the UTC months the run touches, as the price cache
stores them), `broker.json` (the broker profile ID and the rows of the datasets the run reads, a
broker dataset such as `instrument_specs` and `trading_calendar` exported from a local
`data/datasets`, a `global` one such as `cme_margins` imported under scope `global`) and
`config.json` (the strategy config). The run's days are the config's `period`, else `FROM_DAY` to
`TO_DAY`.

`uv run python tests/golden.py write <type>` writes the expected result of the type's current
version (AC-46, AC-48).
"""

from __future__ import annotations

import json
import random
import sys
import tempfile
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from pathlib import Path

import pyarrow.parquet as pq
from fakes import FakeCache, FakeCatalog, FakeDatasetStore

from backtester.adapters.mt5.profiles import load_profile_files
from backtester.adapters.storage.price_cache import SCHEMA
from backtester.adapters.storage.run_files import RunFiles
from backtester.app.backtest import RunRequest, run_backtest
from backtester.app.datasets import GLOBAL, import_rows
from backtester.app.engine import ENGINE_VERSION
from backtester.domain.market.broker import Bar, BrokerProfile, from_ms, iso_utc, run_range
from backtester.domain.market.timeframe import Timeframe, touched_periods
from backtester.domain.refdata.definition import parse_definition
from backtester.domain.refdata.rows import check_rows
from backtester.domain.strategy import registry
from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.config import parse_config

ROOT = Path(__file__).parent / "golden"
PROJECT = Path(__file__).parents[1]
SYMBOL = "EURUSD"
# Server days: 2025-10-02 00:00 EEST is 2025-10-01 21:00 UTC and 2025-10-31 00:00 EET is
# 2025-10-30 22:00 UTC, so the run reads only the UTC month 2025-10.
FROM_DAY, TO_DAY = date(2025, 10, 2), date(2025, 10, 30)
# After every case month: a month still running at NOW is read from the terminal.
NOW = datetime(2026, 3, 2, tzinfo=UTC)
SEED = 0
RUN_ID = "01JFZ0000000000000000000GD"
LOGIN = 5012345


class TerminalBuilt(AssertionError):
    """A golden run asked for a terminal; it must read only the case's data."""


def _no_terminal(profile: BrokerProfile):
    raise TerminalBuilt(f"golden run built a terminal for {profile.id}")


def _bars(path: Path) -> list[Bar]:
    table = pq.read_table(path, schema=SCHEMA)
    times = table.column("time").cast("int64").to_pylist()
    cols = [table.column(n).to_pylist() for n in SCHEMA.names[1:]]
    return [Bar(from_ms(t), *rest) for t, *rest in zip(times, *cols, strict=True)]


def _datasets(broker: dict, definitions: dict) -> FakeDatasetStore:
    store = FakeDatasetStore()
    for name, found in broker["datasets"].items():
        d = definitions[name]
        rows = check_rows(list(d.columns), found["rows"], d, f"{name} in broker.json")
        imported = datetime.fromisoformat(found["imported_utc"])
        scope = GLOBAL if d.scope == "global" else broker["profile"]
        outcome = import_rows(
            d, rows, found["source"], found["source_sha256"], scope, imported, store
        )
        assert outcome.info.number == found["version"]
    return store


def _row(row: dict) -> dict:
    return {k: iso_utc(v) if isinstance(v, datetime) else v for k, v in row.items()}


def run_case(
    case_dir: Path,
    tmp: Path,
    config: dict | None = None,
    types: Mapping[str, type[Strategy]] = registry.STRATEGY_TYPES,
) -> tuple[list[dict], dict]:
    """Runs the case with `config`, else its `config.json`, and returns the rows of
    `trades.parquet` (times as ISO UTC strings) and `metrics.json`."""
    broker = json.loads((case_dir / "broker.json").read_text(encoding="utf-8"))
    data = config if config is not None else json.loads((case_dir / "config.json").read_text())
    definitions = {
        name: parse_definition(
            json.loads((PROJECT / "datasets" / f"{name}.json").read_text()), f"{name}.json"
        )
        for name in broker["datasets"]
    }
    profiles = load_profile_files(PROJECT / "brokers")
    profile = next(p.profile for p in profiles if p.profile.id == broker["profile"])
    parsed = parse_config(data, types)
    symbol = parsed.config.instruments[0] if parsed.config.instruments else SYMBOL
    period = parsed.config.period
    first, last = (FROM_DAY, TO_DAY) if period is None else (period.first, period.last)
    cache = FakeCache()
    bars = _bars(case_dir / "m1.parquet")
    start, end = run_range(profile.server_time, first, last)
    for month in touched_periods(Timeframe.M1, start, end):
        found = [b for b in bars if b.time_utc.strftime("%Y-%m") == month]
        if found:
            cache.months[(profile.id, symbol, month)] = [found]
    request = RunRequest(
        parsed.config,
        parsed.params,
        parsed.strategy,
        first,
        last,
        SEED,
        LOGIN,
        profile.mt5_server,
    )
    result = run_backtest(
        request,
        profiles=profiles,
        catalog=FakeCatalog(),
        cache=cache,
        terminal_for=_no_terminal,
        runs=RunFiles(tmp),
        now=NOW,
        run_id=RUN_ID,
        make_rng=random.Random,
        app_version="golden",
        progress=lambda line: None,
        definitions=definitions,
        datasets=_datasets(broker, definitions),
    )
    folder = Path(result.folder)
    trades = [_row(r) for r in pq.read_table(folder / "trades.parquet").to_pylist()]
    metrics = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))
    return trades, metrics


def case_outputs(tmp: Path) -> dict[str, list[dict]]:
    """The rows of `orders`, `signals` and `elements` (times as ISO UTC strings) of the one run
    folder `run_case` wrote under `tmp`."""
    (folder,) = {p.parent for p in tmp.rglob("metrics.json")}
    return {
        name: [
            _row(_without_null_new(r))
            for r in pq.read_table(folder / f"{name}.parquet").to_pylist()
        ]
        for name in ("orders", "signals", "elements")
    }


def _without_null_new(row: dict) -> dict:
    """A row without the `position_id` and `tag` columns of B1-independent-positions while they
    are null, as a file stored before them reads (D-6: a missing and a null column are alike)."""
    return {k: v for k, v in row.items() if k not in ("position_id", "tag") or v is not None}


# Expected results per type version and engine version (B1-execution AC-45–AC-48, D-10;
# B1-costs-margin AC-24, AC-25, D-9): `<root>/<type>/v<version>/engine-<engine>/` holds
# `trades.json` and `metrics.json`, written once by `write` and never overwritten. A run is compared
# only with the result of its type's current version and the current engine.

MAX_BARS_BYTES = 2_000_000
COMMAND = "uv run python tests/golden.py write"


class GoldenExists(Exception):
    """The type's current version already has an expected result on this engine (AC-48)."""


def _by_id(types: Iterable[type[Strategy]]) -> dict[str, type[Strategy]]:
    return {t.type_id: t for t in types}


def _case(root: Path, type_id: str) -> Path | None:
    """The type's case folder, or None when a file is missing or the bars pass 2 MB (AC-45)."""
    case = root / type_id / "case"
    if not all((case / n).is_file() for n in ("m1.parquet", "config.json", "broker.json")):
        return None
    if (case / "m1.parquet").stat().st_size > MAX_BARS_BYTES:
        return None
    return case


def _run(case: Path, types: Mapping[str, type[Strategy]]) -> tuple[list[dict], dict]:
    with tempfile.TemporaryDirectory() as tmp:
        return run_case(case, Path(tmp), types=types)


def _differs(label: str, want: object, got: object) -> str:
    return f"{label} expected {json.dumps(want)}, got {json.dumps(got)}"


def _difference(expected: tuple[list[dict], dict], got: tuple[list[dict], dict]) -> str | None:
    """The first differing trade (counted from 1), the trade count, or the first differing
    metric (AC-47)."""
    (want_trades, want_metrics), (got_trades, got_metrics) = expected, got
    for i, (want, have) in enumerate(zip(want_trades, got_trades, strict=False), start=1):
        for column in list(want) + [c for c in have if c not in want]:
            if want.get(column) != have.get(column):
                return _differs(f"trade {i} {column}", want.get(column), have.get(column))
    if len(want_trades) != len(got_trades):
        return f"trade count expected {len(want_trades)}, got {len(got_trades)}"
    for name in list(want_metrics) + [m for m in got_metrics if m not in want_metrics]:
        if want_metrics.get(name) != got_metrics.get(name):
            return _differs(f"metric {name}", want_metrics.get(name), got_metrics.get(name))
    return None


def _result_folder(root: Path, strategy: type[Strategy], engine: str) -> Path:
    return root / strategy.type_id / f"v{strategy.version}" / f"engine-{engine}"


def problems(
    types: Iterable[type[Strategy]], root: Path = ROOT, engine: str = ENGINE_VERSION
) -> list[str]:
    """One line per type whose case is missing, whose current version has no expected result on
    `engine`, or whose run differs from it (AC-45–AC-47)."""
    by_id = _by_id(types)
    out = []
    for type_id, strategy in by_id.items():
        case = _case(root, type_id)
        if case is None:
            out.append(f"no golden case for {type_id}: {root}/{type_id}/case")
            continue
        version = _result_folder(root, strategy, engine)
        if not ((version / "trades.json").is_file() and (version / "metrics.json").is_file()):
            out.append(
                f"no golden result for {type_id} v{strategy.version} on engine {engine}; "
                f"write it with {COMMAND} {type_id}"
            )
            continue
        expected = (
            json.loads((version / "trades.json").read_text(encoding="utf-8")),
            json.loads((version / "metrics.json").read_text(encoding="utf-8")),
        )
        difference = _difference(expected, _run(case, by_id))
        if difference is not None:
            out.append(f"golden {type_id} v{strategy.version}: {difference}")
    return out


def write(
    type_id: str,
    root: Path = ROOT,
    types: Iterable[type[Strategy]] = registry.REGISTERED,
    engine: str = ENGINE_VERSION,
) -> Path:
    """Runs the type's case and writes its current version's expected result on `engine`; returns
    its folder. Raises GoldenExists, writing nothing, when that pair has one (AC-48), and
    ValueError for an unknown type or a missing case."""
    by_id = _by_id(types)
    if type_id not in by_id:
        raise ValueError(f"unknown strategy type: {type_id}")
    version = _result_folder(root, by_id[type_id], engine)
    if (version / "trades.json").exists() or (version / "metrics.json").exists():
        raise GoldenExists(
            f"{type_id} v{by_id[type_id].version} already has a golden result on engine {engine}; "
            "raise a version"
        )
    case = _case(root, type_id)
    if case is None:
        raise ValueError(f"no golden case for {type_id}: {root}/{type_id}/case")
    trades, metrics = _run(case, by_id)
    version.mkdir(parents=True, exist_ok=True)
    for name, data in (("trades.json", trades), ("metrics.json", metrics)):
        (version / name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return version


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "write":
        print("usage: uv run python tests/golden.py write <type>", file=sys.stderr)
        return 2
    try:
        folder = write(argv[1])
    except (GoldenExists, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    print(f"wrote {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
