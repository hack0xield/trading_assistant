"""`bt run` end to end: the CLI, the real bridge around `FakeMt5`, files in `tmp_path`.

B1-walking-skeleton AC-1, AC-3, AC-4, AC-6, AC-9, AC-20, AC-22, AC-31, AC-34, AC-38, AC-39;
B1-market-data AC-1, AC-7, AC-19, AC-43. `FakeMt5.rates` is keyed by symbol only, so the rates
are M1 bars (plan 1.14).
"""

import hashlib
import io
import json
import os
import re
import shutil
import signal
import threading
import time
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from math import ceil
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from conftest import RunningBridge
from fakes import calendar_rows, store_calendar
from test_run_config import DEFAULT_PARAMS

from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.adapters.storage.memory_holds import SqliteMemoryBudget
from backtester.adapters.storage.run_files import json_text
from backtester.domain.market.bars import ClosedBar
from backtester.domain.market.broker import ServerTimeRule
from backtester.domain.runs.memory import MODEL
from backtester.domain.strategy import registry
from backtester.domain.strategy.base import Context, Strategy
from backtester.domain.strategy.params import StrategyParams
from backtester.entrypoints import cli
from strategies import TYPES

NOW = datetime(2026, 12, 7, 10, tzinfo=UTC)
DATASETS = Path(__file__).resolve().parents[1] / "datasets"
PROFILE = {
    "id": "metaquotes-demo",
    "mt5_server": "MetaQuotes-Demo",
    "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
    "symbols": {"EURUSD": "EURUSD", "GBPUSD": "GBPUSD.zz"},
    "demo_expiry": {"rule": "r", "source": "s"},
}
CONFIG = {
    "type": "sample_ma_cross",
    "instruments": ["EURUSD"],
    "timeframes": ["H1"],
    "costs": {"spread_points": 10},
    "params": {"fast": 2, "slow": 5},
}
ARGS = ["--from", "2025-01-02", "--to", "2025-01-20"]
RULE = ServerTimeRule(zone="Europe/Athens")
VIX = {
    "name": "vix",
    "kind": "series",
    "scope": "global",
    "description": "VIX close",
    "key": [],
    "columns": {"time": "time", "close": "number"},
}
VIX_CSV = b"time,close\n2024-01-02T00:00Z,12.5\n2025-02-01T00:00Z,13.5\n"


def rates() -> list[dict]:
    """M1 rates every minute from 2024-12-30 00:00 to 2025-01-31 23:59 server time (EET, UTC+2),
    the same prices through each hour, so the built H1 bars cross often."""
    out, i = [], 0
    t = datetime(2024, 12, 30, tzinfo=UTC)  # server wall time, counted as UTC like the package
    while t < datetime(2025, 2, 1, tzinfo=UTC):
        c = round(1.1 + 0.001 * ((i // 60 * 7) % 13), 5)
        out.append(
            {"time": int(t.timestamp()), "open": c, "high": c + 0.0005, "low": c - 0.0005}
            | {"close": c, "tick_volume": 10, "spread": 1}
        )
        t += timedelta(minutes=1)
        i += 1
    return out


class Paths:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.brokers = root / "brokers"
        self.cache = root / "data" / "price-cache"
        self.db = root / "data" / "db" / "backtester.sqlite3"
        self.runs = root / "runs"
        self.config = root / "eurusd_h1.json"
        self.definitions = root / "definitions"
        self.datasets = root / "data" / "datasets"

    def run_folders(self) -> list[Path]:
        if not self.runs.is_dir():
            return []
        return sorted(p for p in self.runs.iterdir() if p.name != ".partial")


def prepare(p: Paths, monkeypatch: pytest.MonkeyPatch, bridge_url: str) -> None:
    """The config, profile, definitions and environment of a run under `p.root`."""
    p.brokers.mkdir()
    (p.brokers / "metaquotes-demo.json").write_text(json.dumps(PROFILE))
    p.config.write_text(json.dumps(CONFIG))
    p.definitions.mkdir()
    (p.definitions / "vix.json").write_text(json.dumps(VIX))
    shutil.copy(DATASETS / "instrument_specs.json", p.definitions)
    shutil.copy(DATASETS / "trading_calendar.json", p.definitions)
    for name, value in {
        "MT5_BRIDGE_URL": bridge_url,
        "BT_BROKERS_DIR": str(p.brokers),
        "BT_CACHE_DIR": str(p.cache),
        "BT_DB_PATH": str(p.db),
        "BT_RUNS_DIR": str(p.runs),
        "BT_DEFINITIONS_DIR": str(p.definitions),
        "BT_DATASETS_DIR": str(p.datasets),
        "MT5_LOGIN": "5012345",
        "MT5_SERVER": "MetaQuotes-Demo",
        "APP_VERSION": "1a2b3c4",
        "WEB_BASE_URL": "http://localhost:8000",
        "RUN_MEMORY_MIB": "1000000",  # high: no memory warning in other tests (plan 1.5)
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("BT_TIMEZONE", raising=False)


@pytest.fixture
def paths(bridge: RunningBridge, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Paths:
    p = Paths(tmp_path)
    prepare(p, monkeypatch, bridge.url)
    bridge.fake.symbols["GBPUSD.zz"] = dict(bridge.fake.symbols["EURUSD"])
    bridge.fake.rates["EURUSD"] = rates()
    rows = calendar_rows(["EURUSD", "GBPUSD"], RULE, date(2022, 1, 1), date(2025, 12, 31))
    store_calendar(FileDatasetStore(p.datasets), "metaquotes-demo", rows, NOW)
    return p


# Nothing listens here, so a run that calls the bridge fails with an error other than the expected.
OFFLINE_URL = "http://127.0.0.1:9"


@pytest.fixture
def offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Paths:
    """The same run setup with no bridge and no stored calendar: for the checks that must fail
    before any bridge call."""
    p = Paths(tmp_path)
    prepare(p, monkeypatch, OFFLINE_URL)
    return p


def bridge_ops(bridge: RunningBridge) -> list[str]:
    """The operations the bridge served, from its request log."""
    lines = bridge.out.getvalue().splitlines()
    return [json.loads(line)["op"] for line in lines if '"op"' in line]


B1_RUN_STORE_KEYS = (
    "losses", "gross_profit_usd", "gross_loss_usd", "profit_factor", "expectancy_usd",
    "expectancy_points", "avg_r", "r_trades", "max_drawdown_pct", "max_consecutive_losses",
    "worst_day",
)  # fmt: skip


def bt_run(*argv: str) -> int:
    return cli.main(["run", *argv], now=lambda: NOW)


# AC-1, AC-22, AC-34


@pytest.mark.slow
def test_first_run_fetches_stores_and_prints_the_summary(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt_run(str(paths.config), *ARGS) == 0
    captured = capsys.readouterr()
    # 2025-01 in UTC: 2025-01-01 02:00 .. 2025-01-31 23:59 server, 742 hours of M1 (AC-1).
    # The run's M1 bars are all in server month 2025-01 (B1-execution AC-56).
    assert captured.err == "fetched EURUSD M1 2025-01: 44520 bars\nprocessed 2025-01\n"
    # At most 1 account, 1 symbols and 1 bars per missing period (7.4).
    assert bridge_ops(bridge) == ["account", "symbols", "bars"]
    [folder] = paths.run_folders()
    assert sorted(p.name for p in folder.iterdir()) == [
        "bars.parquet",
        "elements.parquet",
        "equity.parquet",  # B1-run-store AC-9
        "log.parquet",  # B2-run-panels AC-9
        "metrics.json",
        "orders.parquet",  # B1-execution AC-34
        "quality.json",
        "record.json",
        "signals.parquet",  # B1-execution AC-38
        "trades.parquet",
    ]
    assert f"folder: {folder}" in captured.out.splitlines()
    record = json.loads((folder / "record.json").read_text())
    assert record["run_id"] == folder.name
    assert record["app_version"] == "1a2b3c4"
    assert record["created_utc"] == "2026-12-07T10:00:00Z"
    assert len(record["broker_profile"]["sha256"]) == 64
    assert (paths.cache / "metaquotes-demo" / "EURUSD" / "M1" / "2025-01.parquet").is_file()
    assert not (paths.cache / "metaquotes-demo" / "EURUSD" / "H1").exists()
    assert paths.db.is_file()


# AC-20, AC-31


@pytest.mark.slow
def test_second_run_makes_no_bridge_call_and_gives_identical_files(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt_run(str(paths.config), *ARGS) == 0
    calls, ops = len(bridge.fake.calls), bridge_ops(bridge)
    capsys.readouterr()

    assert bt_run(str(paths.config), *ARGS) == 0

    assert len(bridge.fake.calls) == calls
    assert bridge_ops(bridge) == ops
    assert "fetched" not in capsys.readouterr().err
    first, second = paths.run_folders()
    # B1-minimal-chart AC-6: bars and recorded values too.
    names = ("trades.parquet", "metrics.json", "bars.parquet", "elements.parquet")
    for name in names + ("orders.parquet", "signals.parquet"):  # B1-execution 7.2
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


# B1-strategy-sdk AC-10: pinned from the code before B1-strategy-sdk (plan 1.3).
AC10_TRADES_SHA256 = "820bae435fc21c0c348c2af502cb0d8d59443d9d6bcb3e44bf8f892bdbff8243"
AC10_METRICS_SHA256 = "321e8b9da7d1714e06bc82627fff594991da0a1ad062f2a665fb8bbfae3b3af0"
AC10_COLUMNS = ["direction", "entry_time", "entry_price", "exit_time", "exit_price", "volume",
                "points", "usd", "exit_reason"]  # fmt: skip


@pytest.mark.slow
def test_ac10_sample_results_match_the_code_before_b1_strategy_sdk(
    paths: Paths, bridge: RunningBridge, tmp_path: Path
) -> None:
    # The old code charged no swap: the run's symbol has swap mode 0, and the metric keys of
    # B1-costs-margin AC-19 are left out of the file (plan 1.16).
    bridge.fake.symbols["EURUSD"]["swap_mode"] = 0
    assert bt_run(str(paths.config), *ARGS) == 0
    [folder] = paths.run_folders()
    full = json.loads((folder / "metrics.json").read_text())
    assert (full.pop("commission_usd"), full.pop("swap_usd")) == (0.0, 0.0)
    for key in B1_RUN_STORE_KEYS:  # B1-run-store AC-1 adds keys; the old ones are unchanged
        full.pop(key)
    metrics = full
    assert metrics["trades"] >= 2  # the hashes pin fills and exits
    # B1-execution AC-39 adds columns; the columns that code wrote, written alone, are its file.
    table = pq.read_table(folder / "trades.parquet").select(AC10_COLUMNS)
    pq.write_table(table, tmp_path / "trades.parquet")
    trades = hashlib.sha256((tmp_path / "trades.parquet").read_bytes()).hexdigest()
    result = hashlib.sha256(json_text(metrics).encode()).hexdigest()
    assert (trades, result) == (AC10_TRADES_SHA256, AC10_METRICS_SHA256)


# B1-strategy-sdk AC-5, AC-45, spec 6.4


@pytest.mark.slow
def test_the_period_comes_from_the_config(paths: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    cfg = write_config(paths, CONFIG | {"period": {"from": "2025-01-02", "to": "2025-01-20"}})
    assert bt_run(cfg) == 0
    out = capsys.readouterr().out
    assert "period: 2025-01-02 00:00 server .. 2025-01-21 00:00 server" in out


@pytest.mark.slow
def test_one_bound_on_the_command_line_the_other_from_the_config(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = write_config(paths, CONFIG | {"period": {"from": "2025-01-01", "to": "2025-01-20"}})
    assert bt_run(cfg, "--from", "2025-01-06") == 0
    assert "period: 2025-01-06 00:00 server .. 2025-01-21 00:00 server" in capsys.readouterr().out
    assert bt_run(cfg, "--to", "2025-01-10") == 0
    assert "period: 2025-01-01 00:00 server .. 2025-01-11 00:00 server" in capsys.readouterr().out


# run-origin-2026-12-13 AC-1, AC-2: `bt run <file>` is edited from that file


@pytest.mark.slow
def test_the_record_holds_the_file_as_its_origin(paths: Paths) -> None:
    own = {"from": "2025-01-02", "to": "2025-01-20"}
    cfg = write_config(paths, CONFIG | {"period": own})
    assert bt_run(cfg, "--from", "2025-01-06") == 0
    [folder] = paths.run_folders()
    record = json.loads((folder / "record.json").read_text())
    assert record["period"]["from"] == "2025-01-06"
    origin = record["origin"]
    assert {k: origin[k] for k in ("kind", "name", "found", "period")} == {
        "kind": "config",
        "name": "eurusd_h1",
        "found": True,
        "period": own,  # the file's own, not the run's
    }
    assert origin["set"] == [
        "costs.spread_points", "instruments", "params.fast", "params.slow", "period.from",
        "period.to", "timeframes", "type",
    ]  # fmt: skip
    assert origin["config"]["params"] == DEFAULT_PARAMS | {"fast": 2, "slow": 5}  # resolved
    assert origin["config"]["costs"]["min_spread_points"] == 0
    assert origin["config"] == record["config"]


@pytest.mark.slow
def test_a_zero_fraction_runs_and_is_stored_as_an_integer(paths: Paths) -> None:
    cfg = write_config(
        paths, CONFIG | {"costs": {"spread_points": 10.0}, "params": {"fast": 2.0, "slow": 5}}
    )
    assert bt_run(cfg, *ARGS) == 0
    [folder] = paths.run_folders()
    text = (folder / "record.json").read_text()
    config = json.loads(text)["config"]
    assert config["costs"] == {
        "spread_points": 10,
        "min_spread_points": 0,
        "commission_per_lot": 0.0,
        "slippage_points": 0,
    }
    assert config["account"] == {"balance": 100_000.0, "leverage": 100}
    assert config["params"] == DEFAULT_PARAMS | {"fast": 2, "slow": 5}
    assert '"spread_points": 10\n' in text


@pytest.mark.slow
def test_runs_without_the_bridge_once_everything_is_stored(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 6.7: the bridge is down and the run needs nothing from it.
    assert bt_run(str(paths.config), *ARGS) == 0
    monkeypatch.setenv("MT5_BRIDGE_URL", "http://127.0.0.1:9")
    assert bt_run(str(paths.config), *ARGS) == 0
    assert len(paths.run_folders()) == 2


# AC-39, AC-40, AC-42


def _n(value: float | None, digits: int = 2) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


@pytest.mark.slow
def test_summary_lines_in_order_in_bt_timezone(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BT_TIMEZONE", "America/New_York")
    assert bt_run(str(paths.config), *ARGS) == 0
    lines = capsys.readouterr().out.splitlines()
    [folder] = paths.run_folders()
    metrics = json.loads((folder / "metrics.json").read_text())
    assert lines[:8] == [
        "times: America/New_York",
        f"run: {folder.name}",
        "strategy: sample_ma_cross 1",
        "symbol: EURUSD H1",
        "period: 2025-01-02 00:00 server .. 2025-01-21 00:00 server",
        # 2025-01-02 00:00 server = 2025-01-01 22:00 UTC = 17:00 EST.
        "period: 2025-01-01 17:00 -05:00 .. 2025-01-20 17:00 -05:00",
        "bars: 456, first 2025-01-01 17:00 -05:00, last 2025-01-20 16:00 -05:00",
        f"trades: {metrics['trades']}, wins {metrics['wins']}, losses {metrics['losses']}, "
        f"win rate {metrics['win_rate'] * 100:.2f} %",
    ]
    worst = metrics["worst_day"]
    assert lines[8:] == [
        f"net: {metrics['net_points']:.1f} points, {metrics['net_usd']:.2f} USD; "
        f"gross profit {metrics['gross_profit_usd']:.2f} USD, "
        f"gross loss {metrics['gross_loss_usd']:.2f} USD",
        f"profit factor: {_n(metrics['profit_factor'])}; "
        f"expectancy: {_n(metrics['expectancy_usd'])} USD, "
        f"{_n(metrics['expectancy_points'], 1)} points per trade",
        f"average R: {_n(metrics['avg_r'])} over {metrics['r_trades']} trades",
        f"balance: 100000.00 -> {metrics['final_balance']:.2f} USD",
        f"max drawdown: {metrics['max_drawdown_points']:.1f} points, "
        f"{metrics['max_drawdown_usd']:.2f} USD, {metrics['max_drawdown_pct']:.2f} %",
        f"max consecutive losses: {metrics['max_consecutive_losses']}",
        "worst day: " + ("-" if worst is None else f"{worst['day']} {worst['usd']:.2f} USD"),
        # B1-execution AC-57. Each trade of `sample_ma_cross` is one market entry and one exit:
        # a `close` order, or the end-of-run close of the last trade, which is no order (plan
        # 1.10). Nothing is cancelled, expired or rejected. Each trade starts at a cross, which
        # records one signal (AC-43).
        f"orders: {2 * metrics['trades'] - 1} placed, {2 * metrics['trades'] - 1} filled, "
        f"0 cancelled, 0 expired, 0 rejected; signals: {metrics['trades']}; ambiguous trades: 0",
        f"costs: commission {metrics['commission_usd']:.2f} USD, "
        f"swap {metrics['swap_usd']:.2f} USD",  # B1-costs-margin AC-20
        f"folder: {folder}",
        # B1-minimal-chart AC-7: the last line.
        f"link: http://localhost:8000/runs/{folder.name}",
    ]
    assert metrics["trades"] > 0
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", folder.name)


@pytest.mark.slow
def test_summary_without_bt_timezone_is_utc(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt_run(str(paths.config), *ARGS) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "times: UTC"
    assert lines[5] == "period: 2025-01-01 22:00 +00:00 .. 2025-01-20 22:00 +00:00"


@pytest.mark.slow
def test_no_trades_shows_a_dash_for_the_win_rate(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    # 6.4: fewer bars than `slow`.
    paths.config.write_text(json.dumps(CONFIG | {"params": {"fast": 10, "slow": 500}}))
    assert bt_run(str(paths.config), *ARGS) == 0
    assert "trades: 0, wins 0, losses 0, win rate -" in capsys.readouterr().out.splitlines()


# B1-minimal-chart AC-7, AC-8: the run link


@pytest.mark.slow
@pytest.mark.parametrize(
    ("base", "link"),
    [
        ("https://bt.example.org", "https://bt.example.org"),
        ("http://localhost:8000/", "http://localhost:8000"),
        ("http://localhost:9000//", "http://localhost:9000"),
        ("https://example.org/bt/", "https://example.org/bt"),
    ],
)
def test_link_line_drops_a_trailing_slash(
    paths: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    base: str,
    link: str,
) -> None:
    monkeypatch.setenv("WEB_BASE_URL", base)
    assert bt_run(str(paths.config), *ARGS) == 0
    captured = capsys.readouterr()
    [folder] = paths.run_folders()
    assert captured.out.splitlines()[-1] == f"link: {link}/runs/{folder.name}"
    assert "WEB_BASE_URL" not in captured.err


@pytest.mark.slow
@pytest.mark.parametrize("how", ["unset", "empty"])
def test_no_base_url_says_so_on_stderr(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    if how == "unset":
        monkeypatch.delenv("WEB_BASE_URL")
    else:
        monkeypatch.setenv("WEB_BASE_URL", "")
    assert bt_run(str(paths.config), *ARGS) == 0
    captured = capsys.readouterr()
    [folder] = paths.run_folders()
    assert captured.out.splitlines()[-1] == f"folder: {folder}"
    assert "link:" not in captured.out
    assert captured.err.splitlines()[-1] == "WEB_BASE_URL not set; no run link"


# AC-3, AC-4, AC-6, AC-9, AC-41: checked before any bridge call


def write_config(paths: Paths, data: object) -> str:
    paths.config.write_text(data if isinstance(data, str) else json.dumps(data))
    return str(paths.config)


def dates(first: str, last: str) -> list[str]:
    return ["--from", first, "--to", last]


PRE_BRIDGE = [
    ("missing config", None, ["{nope}", *ARGS], "{nope}: not a readable JSON file: "),
    ("bad JSON", "{", ["{cfg}", *ARGS], "{cfg}: not a readable JSON file: "),
    ("unknown key", CONFIG | {"x": 1}, ["{cfg}", *ARGS], "{cfg}: x: Extra inputs are not"),
    ("missing key", {"type": "sample_ma_cross"}, ["{cfg}", *ARGS],
     "{cfg}: instruments: Field required"),
    ("out of range", CONFIG | {"costs": {"spread_points": -1}}, ["{cfg}", *ARGS],
     "{cfg}: costs.spread_points: "),
    ("fraction", CONFIG | {"costs": {"spread_points": 2.5}}, ["{cfg}", *ARGS],
     "{cfg}: costs.spread_points: "),
    ("floor with a fixed spread", CONFIG | {"costs": {"spread_points": 10, "min_spread_points": 2}},
     ["{cfg}", *ARGS], '{cfg}: costs.min_spread_points: applies only when spread_points is "bar"'),
    ("bad commission", CONFIG | {"costs": {"spread_points": 10, "commission_per_lot": -1}},
     ["{cfg}", *ARGS], "{cfg}: costs.commission_per_lot: "),
    ("bad leverage", CONFIG | {"account": {"leverage": 1001}}, ["{cfg}", *ARGS],
     "{cfg}: account.leverage: "),
    ("old format", {**CONFIG, "symbol": "EURUSD"}, ["{cfg}", *ARGS],
     "{cfg}: symbol: Extra inputs are not"),
    ("two symbols", CONFIG | {"instruments": ["EURUSD", "GBPUSD"]}, ["{cfg}", *ARGS],
     "{cfg}: instruments: one instrument per run; multi-symbol runs come with B5.8"),
    ("two frames", CONFIG | {"timeframes": ["H1", "D1"]}, ["{cfg}", *ARGS],
     "{cfg}: timeframes: sample_ma_cross takes exactly 1 timeframe"),
    ("no from", CONFIG, ["{cfg}", "--to", "2025-01-20"],
     "no --from: give it on the command line or in the config's period"),
    ("no to", CONFIG, ["{cfg}", "--from", "2025-01-02"],
     "no --to: give it on the command line or in the config's period"),
    ("period > cli to", CONFIG | {"period": {"from": "2025-01-21", "to": "2025-01-31"}},
     ["{cfg}", "--to", "2025-01-20"], "--from is after --to"),
    ("bad param", CONFIG | {"params": {"fast": 1}}, ["{cfg}", *ARGS], "{cfg}: params.fast: "),
    ("unknown type", CONFIG | {"type": "nope"}, ["{cfg}", *ARGS], "unknown strategy type: nope"),
    ("bad from", CONFIG, ["{cfg}", *dates("2025-1-2", "2025-01-20")], "bad date: 2025-1-2"),
    ("bad to", CONFIG, ["{cfg}", *dates("2025-01-02", "2025-02-30")], "bad date: 2025-02-30"),
    ("from > to", CONFIG, ["{cfg}", *dates("2025-01-21", "2025-01-20")], "--from is after --to"),
]  # fmt: skip


@pytest.mark.parametrize(
    ("data", "argv", "expected"), [c[1:] for c in PRE_BRIDGE], ids=[c[0] for c in PRE_BRIDGE]
)
def test_input_errors_exit_1_before_any_bridge_call(
    offline: Paths,
    capsys: pytest.CaptureFixture[str],
    data: object,
    argv: list[str],
    expected: str,
) -> None:
    # Nobody listens at the bridge URL: a call to it would give another error text.
    cfg = write_config(offline, data) if data is not None else str(offline.config)
    nope = str(offline.root / "missing.json")
    argv = [a.format(cfg=cfg, nope=nope) for a in argv]

    assert bt_run(*argv) == 1

    err = capsys.readouterr().err
    assert err.startswith(expected.format(cfg=cfg, nope=nope)), err
    assert err.count("\n") == 1
    assert offline.run_folders() == []
    assert not offline.db.exists()


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"MT5_LOGIN": None}, "MT5_LOGIN and MT5_SERVER must be set"),
        ({"MT5_SERVER": None}, "MT5_LOGIN and MT5_SERVER must be set"),
        ({"MT5_SERVER": ""}, "MT5_LOGIN and MT5_SERVER must be set"),
        ({"MT5_LOGIN": "50x"}, "MT5_LOGIN must be a number"),
        ({"BT_TIMEZONE": "Mars/Olympus"}, "unknown time zone in BT_TIMEZONE: Mars/Olympus"),
        # B1-minimal-chart AC-9; control characters are dropped from the message (9.2).
        ({"WEB_BASE_URL": "localhost:8000"}, "bad WEB_BASE_URL: localhost:8000"),
        ({"WEB_BASE_URL": "ftp://example.org"}, "bad WEB_BASE_URL: ftp://example.org"),
        ({"WEB_BASE_URL": "HTTP://example.org"}, "bad WEB_BASE_URL: HTTP://example.org"),
        ({"WEB_BASE_URL": "javascript:alert(1)"}, "bad WEB_BASE_URL: javascript:alert(1)"),
        ({"WEB_BASE_URL": "http://a b"}, "bad WEB_BASE_URL: http://a b"),
        ({"WEB_BASE_URL": " http://a"}, "bad WEB_BASE_URL: http://a"),
        ({"WEB_BASE_URL": "http://a\u00a0b"}, "bad WEB_BASE_URL: http://a b"),
        ({"WEB_BASE_URL": "http://a\x1b[31m"}, "bad WEB_BASE_URL: http://a[31m"),
        ({"WEB_BASE_URL": "http://a\u200eb"}, "bad WEB_BASE_URL: http://ab"),
        ({"WEB_BASE_URL": "http://a\x7f"}, "bad WEB_BASE_URL: http://a"),
    ],
)
def test_env_errors_exit_1_before_any_bridge_call(
    offline: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    env: dict[str, str | None],
    expected: str,
) -> None:
    for name, value in env.items():
        if value is None:
            monkeypatch.delenv(name)
        else:
            monkeypatch.setenv(name, value)

    assert bt_run(str(offline.config), *ARGS) == 1

    assert capsys.readouterr().err == expected + "\n"
    assert offline.run_folders() == []


def test_zone_is_checked_before_the_config(
    offline: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BT_TIMEZONE", "Mars/Olympus")
    assert bt_run(str(offline.root / "missing.json"), *ARGS) == 1
    assert capsys.readouterr().err.startswith("unknown time zone")


@pytest.mark.slow
def test_a_refused_run_makes_no_bridge_call(
    paths: Paths, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real bridge sees nothing of a run refused on its input, environment or calendar."""
    before = bridge.fake.names()
    assert bt_run(write_config(paths, CONFIG | {"x": 1}), *ARGS) == 1
    monkeypatch.delenv("MT5_LOGIN")
    assert bt_run(str(paths.config), *ARGS) == 1
    monkeypatch.setenv("MT5_LOGIN", "5012345")
    shutil.rmtree(paths.datasets / "trading_calendar")
    paths.config.write_text(json.dumps(CONFIG))
    assert bt_run(str(paths.config), *ARGS) == 1
    rows = calendar_rows(["GBPUSD"], RULE, date(2024, 12, 1), date(2025, 2, 28))
    store_calendar(FileDatasetStore(paths.datasets), "metaquotes-demo", rows, NOW)
    assert bt_run(str(paths.config), *ARGS) == 1
    assert bridge.fake.names() == before
    assert bridge_ops(bridge) == []
    assert paths.run_folders() == []


# AC-7, AC-12, AC-13, AC-38: a failed run leaves no folder


@pytest.mark.slow
def test_no_bars_exits_1_and_leaves_no_folder(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt_run(str(paths.config), "--from", "2023-03-01", "--to", "2023-03-31") == 1
    err = capsys.readouterr().err.splitlines()
    assert err == [
        "fetched EURUSD M1 2023-02: 0 bars",
        "fetched EURUSD M1 2023-03: 0 bars",
        "no bars for EURUSD H1 from 2023-03-01 to 2023-03-31",
    ]
    assert paths.run_folders() == []
    assert not (paths.runs / ".partial").exists() or not any((paths.runs / ".partial").iterdir())


@pytest.mark.slow
def test_terminal_on_another_account(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    bridge.fake.login = 777
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err == (
        "the terminal is logged in to 777 on MetaQuotes-Demo, not 5012345 on MetaQuotes-Demo\n"
    )
    assert bridge_ops(bridge) == ["account"]
    assert paths.run_folders() == []


def test_no_profile_for_the_server(
    offline: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MT5_SERVER", "Other-Server")
    assert bt_run(str(offline.config), *ARGS) == 1
    assert capsys.readouterr().err == "no broker profile for server Other-Server\n"


@pytest.mark.slow
def test_unknown_broker_symbol_stores_nothing(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    # B1-reference-data AC-51: the AC-36 snapshot covers every profile symbol.
    del bridge.fake.symbols["GBPUSD.zz"]
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err == "unknown symbol: GBPUSD.zz\n"
    assert paths.run_folders() == []
    assert not paths.cache.exists()
    assert not (paths.datasets / "instrument_specs").exists()


def older_bridge(bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch) -> None:
    """A bridge older than the app: its `symbols` answer lacks the AC-32 properties (6.16)."""
    real = bridge.bridge._op_symbols
    kept = {"name", "known", "last_tick_msc", "digits"}

    def older(args: dict) -> list[dict]:
        return [{k: v for k, v in e.items() if k in kept} for e in real(args)]

    monkeypatch.setattr(bridge.bridge, "_op_symbols", older)


@pytest.mark.slow
def test_first_run_unexpected_answer_from_an_older_bridge(
    paths: Paths,
    bridge: RunningBridge,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # B1-reference-data AC-54: the AC-36 snapshot fails cleanly.
    older_bridge(bridge, monkeypatch)
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err == "MT5 bridge sent an unexpected answer: symbols\n"
    assert paths.run_folders() == []
    assert not (paths.datasets / "instrument_specs").exists()


@pytest.mark.slow
def test_first_run_snapshots_the_instrument_specs(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    # B1-reference-data AC-29, AC-35, AC-36.
    assert bt_run(str(paths.config), *ARGS) == 0
    assert bridge_ops(bridge) == ["account", "symbols", "bars"]
    [version] = list((paths.datasets / "instrument_specs" / "metaquotes-demo").iterdir())
    assert version.name == "v1"
    record = json.loads((paths.run_folders()[0] / "record.json").read_text())
    [entry] = [e for e in record["datasets"] if e["name"] == "instrument_specs"]
    assert (entry["profile"], entry["version"], entry["earliest_used"]) == (
        "metaquotes-demo",
        1,
        True,
    )
    assert record["instrument"] == {
        "symbol": "EURUSD",
        "digits": 5,
        "contract_size": 100000.0,
        "currency_profit": "USD",
    }


@pytest.mark.slow
def test_bad_bar_from_mt5(
    paths: Paths,
    bridge: RunningBridge,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # 6.11: the bar at 2025-01-05 10:00 server = 08:00 UTC = 03:00 EST.
    monkeypatch.setenv("BT_TIMEZONE", "America/New_York")
    bad = int(datetime(2025, 1, 5, 10, tzinfo=UTC).timestamp())
    for r in bridge.fake.rates["EURUSD"]:
        if r["time"] == bad:
            r["close"] = float("nan")
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err == "bad bar from MT5: EURUSD M1 2025-01-05 03:00 -05:00\n"
    assert not paths.cache.exists() or not any(paths.cache.rglob("*.parquet"))
    assert paths.run_folders() == []


@pytest.mark.slow
def test_bridge_down_when_a_period_is_needed(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MT5_BRIDGE_URL", "http://127.0.0.1:9")
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err == "MT5 bridge unavailable at 127.0.0.1:9\n"
    assert paths.run_folders() == []


@pytest.mark.slow
def test_sigterm_stops_the_run_and_leaves_no_folder(paths: Paths, bridge: RunningBridge) -> None:
    before = signal.getsignal(signal.SIGTERM)
    bridge.fake.delay = 1.0  # every terminal call takes 1 s
    sent = threading.Event()

    def kill_once_handled() -> None:
        # Signal only once `bt run` has installed its handler: earlier, SIGTERM kills pytest.
        deadline = time.monotonic() + 10
        while signal.getsignal(signal.SIGTERM) == before and time.monotonic() < deadline:
            time.sleep(0.01)
        if signal.getsignal(signal.SIGTERM) != before:
            time.sleep(0.3)
            os.kill(os.getpid(), signal.SIGTERM)
            sent.set()

    killer = threading.Thread(target=kill_once_handled, daemon=True)
    killer.start()
    try:
        with pytest.raises(SystemExit) as e:
            bt_run(str(paths.config), *ARGS)
    finally:
        killer.join(timeout=15)
        bridge.fake.delay = 0.0
        # The request in flight answers a closed socket; wait for it, so its broken-pipe
        # traceback can't reach a later test's stderr.
        for t in threading.enumerate():
            if getattr(getattr(t, "_target", None), "__name__", "") == "process_request_thread":
                t.join(timeout=5)
    assert e.value.code == 143
    assert paths.run_folders() == []
    assert signal.getsignal(signal.SIGTERM) == before


# B1-reference-data AC-3, AC-21, AC-22, AC-28, AC-30, AC-50


def import_vix(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["data", "import", "vix", "-"], now=lambda: NOW, stdin=io.BytesIO(VIX_CSV))
    assert code == 0
    capsys.readouterr()


@pytest.mark.slow
def test_a_listed_dataset_is_recorded_and_runs_repeat(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    import_vix(capsys)
    cfg = write_config(paths, CONFIG | {"datasets": ["vix"]})
    assert bt_run(cfg, *ARGS) == 0
    assert bt_run(cfg, *ARGS) == 0
    assert "warning" not in capsys.readouterr().err
    first, second = paths.run_folders()
    for name in ("trades.parquet", "metrics.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes(), name
    record = json.loads((first / "record.json").read_text())
    [entry] = [e for e in record["datasets"] if e["name"] == "vix"]
    assert entry["profile"] == "global" and entry["version"] == 1
    assert entry["earliest_used"] is False
    meta = json.loads((paths.datasets / "vix" / "global" / "v1" / "meta.json").read_text())
    assert entry["rows_sha256"] == meta["rows_sha256"]


def test_a_bad_definition_stops_bt_run(offline: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    (offline.definitions / "vix.json").write_text(json.dumps(VIX | {"scope": "user"}))
    assert bt_run(str(offline.config), *ARGS) == 1
    assert capsys.readouterr().err.startswith("bad dataset definition vix.json: scope")
    assert offline.run_folders() == []


def test_a_dataset_listed_twice(offline: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    cfg = write_config(offline, CONFIG | {"datasets": ["vix", "vix@2"]})
    assert bt_run(cfg, *ARGS) == 1
    assert capsys.readouterr().err == f"{cfg}: datasets: vix is listed twice\n"


@pytest.mark.parametrize(
    ("datasets", "expected"),
    [
        (["nope"], "unknown dataset: nope"),
        (["vix"], "dataset vix has no versions; import it with bt data import"),
    ],
)
def test_an_unavailable_dataset_stops_before_any_bars(
    offline: Paths, capsys: pytest.CaptureFixture[str], datasets: list[str], expected: str
) -> None:
    cfg = write_config(offline, CONFIG | {"datasets": datasets})
    assert bt_run(cfg, *ARGS) == 1
    assert capsys.readouterr().err == expected + "\n"
    assert offline.run_folders() == []


class NoParams(StrategyParams):
    pass


class ReadsVix(Strategy):
    type_id = "reads_vix"
    version = 1
    Params = NoParams

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        ctx.dataset("vix").row()


@pytest.mark.slow
def test_reading_an_unlisted_dataset_fails_the_run(
    paths: Paths,
    bridge: RunningBridge,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setitem(registry.STRATEGY_TYPES, "reads_vix", ReadsVix)
    import_vix(capsys)
    cfg = write_config(paths, CONFIG | {"type": "reads_vix", "params": {}})
    assert bt_run(cfg, *ARGS) == 1
    err = capsys.readouterr().err.splitlines()
    assert err[-1] == (
        # B1-strategy-sdk AC-13: the first step, the close of the 22:00 bar.
        "strategy reads_vix failed at 2025-01-01 23:00 +00:00: "
        "dataset vix is not listed in the config"
    )
    assert paths.run_folders() == []
    cfg = write_config(paths, CONFIG | {"type": "reads_vix", "params": {}, "datasets": ["vix"]})
    assert bt_run(cfg, *ARGS) == 0


# B1-market-data AC-7, AC-19, AC-43


@pytest.mark.slow
def test_a_symbol_is_plain_everywhere_but_at_the_bridge(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    bridge.fake.rates["GBPUSD.zz"] = rates()
    cfg = write_config(paths, CONFIG | {"instruments": ["GBPUSD"]})
    assert bt_run(cfg, *ARGS) == 0
    assert capsys.readouterr().err == "fetched GBPUSD M1 2025-01: 44520 bars\nprocessed 2025-01\n"
    [request] = [c for c in bridge.fake.calls if c.name == "copy_rates_range"]
    assert request.args[0] == "GBPUSD.zz"
    assert (paths.cache / "metaquotes-demo" / "GBPUSD" / "M1" / "2025-01.parquet").is_file()
    record = json.loads((paths.run_folders()[0] / "record.json").read_text())
    assert record["instrument"]["symbol"] == "GBPUSD"
    [calendar] = [e for e in record["datasets"] if e["name"] == "trading_calendar"]
    assert (calendar["profile"], calendar["version"]) == ("metaquotes-demo", 1)


@pytest.mark.parametrize("listed", [[], ["trading_calendar"]])
def test_no_calendar_version_exits_1_before_any_bridge_call(
    offline: Paths, capsys: pytest.CaptureFixture[str], listed: list
) -> None:
    cfg = write_config(offline, CONFIG | {"datasets": listed})
    assert bt_run(cfg, *ARGS) == 1
    assert capsys.readouterr().err == (
        "dataset trading_calendar has no version for broker profile metaquotes-demo; "
        "run bt data infer-calendar\n"
    )
    assert offline.run_folders() == []


def test_no_calendar_row_for_the_symbol_exits_1_before_any_bridge_call(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = calendar_rows(["GBPUSD"], RULE, date(2024, 12, 1), date(2025, 2, 28))
    store_calendar(FileDatasetStore(offline.datasets), "metaquotes-demo", rows, NOW)
    assert bt_run(str(offline.config), *ARGS) == 1
    assert capsys.readouterr().err == (
        "dataset trading_calendar has no rows for EURUSD in broker profile metaquotes-demo; "
        "run bt data infer-calendar\n"
    )
    assert offline.run_folders() == []


# B1-market-data AC-22, AC-23, AC-31, AC-33, AC-35, AC-36


def history_from(paths: Paths, first: date, known_from: date) -> None:
    """A new calendar version for EURUSD from `first`, `unknown` before `known_from`."""
    last = date(2025, 12, 31)
    status = {first + timedelta(days=i): "unknown" for i in range((known_from - first).days)}
    rows = calendar_rows(["EURUSD"], RULE, first, last, status)
    store_calendar(FileDatasetStore(paths.datasets), "metaquotes-demo", rows, NOW)


@pytest.mark.slow
def test_a_1995_h1_run_stops_on_short_history_with_exit_3(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    history_from(paths, date(1995, 1, 2), date(1999, 1, 4))
    assert bt_run(str(paths.config), "--from", "1995-01-01", "--to", "1999-12-31") == 3
    captured = capsys.readouterr()
    assert captured.err == (
        "short history: EURUSD H1 starts 1999-01-04, after the run's start 1995-01-01; "
        "available from 1999-01-04. Add --accept-short-history to run from 1999-01-04\n"
    )
    assert captured.out == ""
    assert bridge_ops(bridge) == []
    assert paths.run_folders() == []


@pytest.mark.slow
def test_accepted_short_history_runs_from_the_history_start(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    history_from(paths, date(2024, 1, 1), date(2025, 1, 6))
    assert bt_run(str(paths.config), *ARGS, "--accept-short-history") == 0
    captured = capsys.readouterr()
    assert captured.err.splitlines()[0] == (
        "warning: short history accepted: running from 2025-01-06"
    )
    assert "period: 2025-01-06 00:00 server .. 2025-01-21 00:00 server" in captured.out
    [folder] = paths.run_folders()
    record = json.loads((folder / "record.json").read_text())
    assert record["period"]["from"] == "2025-01-06"
    quality = json.loads((folder / "quality.json").read_text())
    assert quality["short_history"] == {
        "requested_start_utc": "2025-01-01T22:00:00Z",
        "history_start_utc": "2025-01-05T22:00:00Z",
        "accepted": True,
    }


@pytest.mark.slow
def test_a_hole_prints_one_quality_line_before_the_summary(
    paths: Paths,
    bridge: RunningBridge,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # 45 minutes missing on Wednesday 2025-01-15 from 10:00 server = 08:00 UTC = 10:00 Kyiv.
    monkeypatch.setenv("BT_TIMEZONE", "Europe/Kyiv")
    hole = (datetime(2025, 1, 15, 10, tzinfo=UTC), datetime(2025, 1, 15, 10, 45, tzinfo=UTC))
    lo, hi = (int(t.timestamp()) for t in hole)
    bridge.fake.rates["EURUSD"] = [r for r in rates() if not lo <= r["time"] < hi]
    assert bt_run(str(paths.config), *ARGS) == 0
    captured = capsys.readouterr()
    assert captured.err.splitlines() == [
        "fetched EURUSD M1 2025-01: 44475 bars",
        "processed 2025-01",
        "warning: data quality: 1 gaps, longest 0.8 h from 2025-01-15 10:00 +02:00; "
        "0 outlier bars; 0 missing sessions; 0 unknown days; 0 days after the calendar; "
        "details in quality.json",
    ]
    assert "warning" not in captured.out
    [folder] = paths.run_folders()
    quality = json.loads((folder / "quality.json").read_text())
    assert quality["gaps"] == [
        {"start_utc": "2025-01-15T08:00:00Z", "end_utc": "2025-01-15T08:45:00Z", "minutes": 45}
    ]
    assert quality["trading_calendar"] == {"profile": "metaquotes-demo", "version": 1}


@pytest.mark.slow
def test_two_runs_give_byte_identical_quality(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    lo = int(datetime(2025, 1, 15, 10, tzinfo=UTC).timestamp())
    bridge.fake.rates["EURUSD"] = [r for r in rates() if not lo <= r["time"] < lo + 3600]
    assert bt_run(str(paths.config), *ARGS) == 0
    assert bt_run(str(paths.config), *ARGS) == 0
    first, second = paths.run_folders()
    for name in ("trades.parquet", "metrics.json", "quality.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


def test_run_help_names_every_option(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        cli.main(["run", "--help"])
    assert e.value.code == 0
    text = " ".join(capsys.readouterr().out.split())
    for option in ("config", "--from", "--to", "--seed", "--accept-short-history"):
        assert option in text
    assert "history start" in text and "exit code 3" in text


# B1-strategy-sdk AC-12


class ReadsBarsInSetup(Strategy):
    type_id = "reads_bars_in_setup"
    version = 1
    Params = NoParams

    def setup(self, ctx: Context) -> None:
        ctx.bars(ctx.timeframes[0])

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        pass


@pytest.mark.slow
def test_reading_bars_in_setup_fails_the_run(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    types = {"reads_bars_in_setup": ReadsBarsInSetup}
    cfg = write_config(paths, CONFIG | {"type": "reads_bars_in_setup", "params": {}})
    assert cli.main(["run", cfg, *ARGS], now=lambda: NOW, types=types) == 1
    assert capsys.readouterr().err.splitlines()[-1] == (
        "strategy reads_bars_in_setup failed in setup: NotInSetup: bars is not available in setup"
    )
    assert paths.run_folders() == []


# B1-strategy-sdk AC-26, AC-25


@pytest.mark.slow
def test_the_summary_names_every_timeframe_lowest_first(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = write_config(
        paths, CONFIG | {"type": "multi_frame", "timeframes": ["D1", "H1"], "params": {}}
    )
    assert cli.main(["run", cfg, *ARGS], now=lambda: NOW, types=TYPES) == 0
    assert "symbol: EURUSD H1 D1" in capsys.readouterr().out.splitlines()
    [folder] = paths.run_folders()
    names = pq.read_table(folder / "bars.parquet", columns=["timeframe"]).column(0).to_pylist()
    assert names == ["H1"] * 456 + ["D1"] * 19


# B1-costs-margin AC-12, AC-17: refused before any bars are requested; no run folder


@pytest.mark.slow
@pytest.mark.parametrize(
    ("values", "text"),
    [
        ({"swap_mode": 4}, "EURUSD: swap mode 4 is not supported yet"),
        ({"trade_calc_mode": 2}, "EURUSD: margin calc mode 2 is not supported yet"),
        ({"margin_initial": 2.5}, "EURUSD: fixed margin per lot is not supported yet"),
        ({"currency_margin": "CHF"}, "EURUSD: margin in CHF is not supported yet"),
    ],
)
def test_unsupported_specs_exit_1_before_any_bars(
    paths: Paths,
    bridge: RunningBridge,
    capsys: pytest.CaptureFixture[str],
    values: dict,
    text: str,
) -> None:
    bridge.fake.symbols["EURUSD"] |= values
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err == f"{text}\n"
    assert "bars" not in bridge_ops(bridge)
    assert paths.run_folders() == []
    assert not paths.cache.exists()


@pytest.mark.slow
def test_a_currency_name_is_printed_cleaned(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    bridge.fake.symbols["EURUSD"] |= {"currency_margin": "C\x1b[2JH\nF"}
    assert bt_run(str(paths.config), *ARGS) == 1
    err = capsys.readouterr().err
    assert err == "EURUSD: margin in C[2JH F is not supported yet\n"
    assert "bars" not in bridge_ops(bridge)


# B1-run-store AC-12, AC-13, AC-14, AC-15


@pytest.mark.slow
def test_record_holds_name_requester_and_hash(paths: Paths) -> None:
    from backtester.domain.runs.record import record_sha256

    assert bt_run(str(paths.config), *ARGS, "--requester", "ann_1") == 0
    [folder] = paths.run_folders()
    record = json.loads((folder / "record.json").read_text())
    assert record["strategy"]["name"] == paths.config.name.removesuffix(".json")
    assert record["requester"] == "ann_1"
    assert "rerun_of" not in record
    assert record["record_sha256"] == record_sha256(record)


@pytest.mark.slow
def test_requester_defaults_to_admin(paths: Paths) -> None:
    assert bt_run(str(paths.config), *ARGS) == 0
    [folder] = paths.run_folders()
    assert json.loads((folder / "record.json").read_text())["requester"] == "admin"


@pytest.mark.parametrize("bad", ["", "Ann", "a b", "a" * 65, "é"])
def test_bad_requester_exits_2_before_the_config_is_read(
    bad: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt_run("no/such/config.json", *ARGS, "--requester", bad) == 2
    assert capsys.readouterr().err == "--requester must match [a-z0-9_-]{1,64}\n"


# B1-run-memory-warning AC-4, AC-5, AC-8–AC-10, AC-12
# The fixture calendar has every day open with no break: 19 days of 1440 = 27360 M1 bars. An H1
# run's estimate is AC-6's `ceil(base + other_per_bar x n)` with the measured MODEL constants.
MEMORY_N = 19 * 1440


def h1_estimate(n: int) -> int:
    return ceil(MODEL.base_mib + MODEL.other_mib_per_bar * n)


MEMORY_ESTIMATE = h1_estimate(MEMORY_N)


def memory_line(limit: int, n: int = MEMORY_N) -> str:
    estimate = h1_estimate(n)
    return (
        f"warning: this run may need about {estimate} MiB for {n} M1 bars; "
        f"RUN_MEMORY_MIB on this target is {limit} MiB, so it may run out of memory"
    )


@pytest.mark.slow
@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("0", "0"),
        ("08", "08"),
        ("-1", "-1"),
        ("1.5", "1.5"),
        ("abc", "abc"),
        ("1\x012", "1\\x012"),
        ("1\u200b2", "1\\u200b2"),
    ],
)
def test_ac4_a_bad_limit_exits_1_before_any_bridge_request(
    paths: Paths,
    bridge: RunningBridge,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    value: str,
    shown: str,
) -> None:
    monkeypatch.setenv("RUN_MEMORY_MIB", value)
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err == f"bad RUN_MEMORY_MIB: {shown}\n"
    assert bridge_ops(bridge) == []
    assert paths.run_folders() == []


@pytest.mark.slow
@pytest.mark.parametrize("empty", [False, True])
def test_ac5_an_unset_or_empty_limit_prints_the_notice_and_runs(
    paths: Paths,
    bridge: RunningBridge,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    empty: bool,
) -> None:
    if empty:
        monkeypatch.setenv("RUN_MEMORY_MIB", "")
    else:
        monkeypatch.delenv("RUN_MEMORY_MIB")
    assert bt_run(str(paths.config), *ARGS) == 0
    err = capsys.readouterr().err.splitlines()
    assert err[0] == "RUN_MEMORY_MIB not set; no memory check"
    assert err[1].startswith("fetched")
    assert not any("may need about" in line for line in err)


@pytest.mark.slow
def test_ac8_a_limit_below_the_estimate_warns_with_the_hand_counted_bars(
    paths: Paths, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setenv("RUN_MEMORY_MIB", "1")
    assert bt_run(str(paths.config), *ARGS) == 0
    captured = capsys.readouterr()
    assert captured.err.splitlines()[0] == memory_line(1)
    assert "may need about" not in captured.out


@pytest.mark.slow
def test_ac9_a_limit_at_the_estimate_prints_nothing(
    paths: Paths, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setenv("RUN_MEMORY_MIB", str(MEMORY_ESTIMATE))
    assert bt_run(str(paths.config), *ARGS) == 0
    assert "may need about" not in capsys.readouterr().err
    monkeypatch.setenv("RUN_MEMORY_MIB", str(MEMORY_ESTIMATE - 1))
    assert bt_run(str(paths.config), *ARGS) == 0
    assert memory_line(MEMORY_ESTIMATE - 1) in capsys.readouterr().err.splitlines()


@pytest.mark.slow
def test_ac10_the_warning_follows_short_history_and_coverage_notes_and_precedes_fetching(
    paths: Paths, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    history_from(paths, date(2024, 1, 1), date(2025, 1, 6))
    late = b"time,close\n2025-01-10T00:00Z,12.5\n2025-02-01T00:00Z,13.5\n"
    code = cli.main(["data", "import", "vix", "-"], now=lambda: NOW, stdin=io.BytesIO(late))
    assert code == 0
    cfg = write_config(paths, CONFIG | {"datasets": ["vix"]})
    capsys.readouterr()
    monkeypatch.setenv("RUN_MEMORY_MIB", "1")
    assert bt_run(cfg, *ARGS, "--accept-short-history") == 0
    lines = capsys.readouterr().err.splitlines()
    # Accepted from 2025-01-06: 15 days.
    assert lines[0] == "warning: short history accepted: running from 2025-01-06"
    assert lines[1].startswith("warning: dataset vix v1 covers")
    assert lines[2] == memory_line(1, n=15 * 1440)
    assert lines[3].startswith("fetched")


@pytest.mark.slow
def test_ac12_the_warning_changes_neither_files_nor_exit_code(
    paths: Paths, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RUN_MEMORY_MIB", "1")
    assert bt_run(str(paths.config), *ARGS) == 0
    monkeypatch.setenv("RUN_MEMORY_MIB", "1000000")
    assert bt_run(str(paths.config), *ARGS) == 0
    first, second = paths.run_folders()
    names = ("trades.parquet", "metrics.json", "bars.parquet", "elements.parquet", "quality.json")
    for name in names + ("orders.parquet", "signals.parquet", "equity.parquet"):
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


# B4-jobs AC-17, AC-18, AC-21: one budget for `bt run` and the jobs


def other_hold(paths: Paths, estimate: int) -> SqliteMemoryBudget:
    """A live run of another process: holds `estimate` MiB in the same database."""
    other = SqliteMemoryBudget(paths.db, lambda: NOW, lambda s: None)
    other.acquire("other", estimate, 10**9, lambda line: None)
    return other


def bt_run_waiting(paths: Paths, other: SqliteMemoryBudget) -> tuple[int, list[float]]:
    """`bt run` whose sleep releases `other` on the first poll; returns the exit code and sleeps."""
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        other.release("other")

    code = cli.main(["run", str(paths.config), *ARGS], now=lambda: NOW, sleep=sleep)
    return code, sleeps


def holds(paths: Paths) -> list[str]:
    other = SqliteMemoryBudget(paths.db, lambda: NOW, lambda s: None)
    try:
        return [h.hold_id for h in other.holds()]
    finally:
        other.close()


@pytest.mark.slow
def test_b4_bt_run_waits_beside_a_live_hold_and_runs_after_it_ends(
    paths: Paths, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    limit = MEMORY_ESTIMATE + 100
    monkeypatch.setenv("RUN_MEMORY_MIB", str(limit))
    other = other_hold(paths, MEMORY_ESTIMATE)
    code, sleeps = bt_run_waiting(paths, other)
    assert code == 0
    assert sleeps == [1.0]
    err = capsys.readouterr().err.splitlines()
    line = (
        f"waiting for memory: this run needs about {MEMORY_ESTIMATE} MiB; "
        f"{MEMORY_ESTIMATE} of {limit} MiB held by 1 other runs"
    )
    assert err.count(line) == 1
    assert len(paths.run_folders()) == 1
    assert bridge_ops(bridge)  # it did run, after the wait
    assert holds(paths) == []  # released when it ended (AC-18)
    other.close()


@pytest.mark.slow
def test_b4_an_over_budget_bt_run_warns_then_waits_until_it_is_alone(
    paths: Paths, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setenv("RUN_MEMORY_MIB", "1")
    other = other_hold(paths, 1)
    code, sleeps = bt_run_waiting(paths, other)
    assert code == 0
    assert sleeps == [1.0]
    err = capsys.readouterr().err.splitlines()
    assert err[0] == memory_line(1)
    assert err[1] == (
        f"waiting for memory: this run needs about {MEMORY_ESTIMATE} MiB; "
        "1 of 1 MiB held by 1 other runs"
    )
    assert holds(paths) == []
    other.close()


@pytest.mark.slow
def test_b4_a_failed_bt_run_releases_its_hold(
    paths: Paths, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RUN_MEMORY_MIB", "1000000")
    bridge.fake.rates["EURUSD"] = []  # no bars: the run fails after the hold
    assert bt_run(str(paths.config), *ARGS) == 1
    assert "bars" in bridge_ops(bridge)  # past the check of AC-17: the hold was taken
    assert holds(paths) == []


# B1-mz-e50-core AC-30, AC-31, AC-32, AC-33, D-10

MZ = {
    "type": "margin_zone_e50",
    "instruments": ["EURUSD"],
    "timeframes": ["M1", "H4"],
    "costs": {"spread_points": 10},
    "params": {},
    "datasets": ["cme_margins", "trading_calendar"],
}
MZ_REFUSED = [
    ("one timeframe", MZ | {"timeframes": ["H4"]},
     "{cfg}: timeframes: margin_zone_e50 needs timeframes M1 and H4"),
    ("three timeframes", MZ | {"timeframes": ["M1", "H1", "H4"]},
     "{cfg}: timeframes: margin_zone_e50 needs timeframes M1 and H4"),
    ("a timeframe twice", MZ | {"timeframes": ["M1", "M1"]},
     "{cfg}: timeframes: margin_zone_e50 needs timeframes M1 and H4"),
    ("H4 twice", MZ | {"timeframes": ["M1", "H4", "H4"]},
     "{cfg}: timeframes: margin_zone_e50 needs timeframes M1 and H4"),
    ("no timeframes", MZ | {"timeframes": []},
     "{cfg}: timeframes: margin_zone_e50 needs timeframes M1 and H4"),
    ("other symbol", MZ | {"instruments": ["USDJPY"]},
     "{cfg}: instruments: margin_zone_e50 supports EURUSD, GBPUSD, XAUUSD"),
    ("no margins", MZ | {"datasets": ["trading_calendar"]},
     "{cfg}: datasets: margin_zone_e50 needs datasets cme_margins and trading_calendar"),
    ("no calendar", MZ | {"datasets": ["cme_margins"]},
     "{cfg}: datasets: margin_zone_e50 needs datasets cme_margins and trading_calendar"),
    ("a pinned margins, no calendar", MZ | {"datasets": ["cme_margins@1"]},
     "{cfg}: datasets: margin_zone_e50 needs datasets cme_margins and trading_calendar"),
]  # fmt: skip


@pytest.mark.slow
@pytest.mark.parametrize(
    ("data", "expected"), [c[1:] for c in MZ_REFUSED], ids=[c[0] for c in MZ_REFUSED]
)
def test_mz_e50_config_rules_refuse_before_any_bridge_request(
    paths: Paths,
    bridge: RunningBridge,
    capsys: pytest.CaptureFixture[str],
    data: object,
    expected: str,
) -> None:
    cfg = write_config(paths, data)
    assert bt_run(cfg, *ARGS) == 1
    assert capsys.readouterr().err == expected.format(cfg=cfg) + "\n"
    assert bridge_ops(bridge) == []
    assert paths.run_folders() == []


@pytest.mark.slow
def test_mz_e50_on_a_profile_without_daily_close_refuses_before_any_bridge_request(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt_run(write_config(paths, MZ), *ARGS) == 1
    assert capsys.readouterr().err == "broker profile metaquotes-demo has no daily_close\n"
    assert bridge_ops(bridge) == []
    assert paths.run_folders() == []


# B1-shared-parts AC-14, AC-18


class FixedOnly(Strategy):
    type_id = "fixed_only"
    version = 1
    Params = NoParams

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        pass


class Sizes(FixedOnly):
    type_id = "sizes"
    sizes_by_risk = True


RISK_REFUSED = [
    ("volume with percent", "sizes", {"mode": "percent", "volume": 1},
     "risk: volume does not apply to mode percent"),
    ("volume with money", "sizes", {"mode": "money", "volume": 1},
     "risk: volume does not apply to mode money"),
    ("percent with fixed", "sizes", {"percent": 1}, "risk: percent does not apply to mode fixed"),
    ("money with fixed", "sizes", {"mode": "fixed", "money": 1},
     "risk: money does not apply to mode fixed"),
    ("percent missing", "sizes", {"mode": "percent"}, "risk: mode percent needs percent"),
    ("money missing", "sizes", {"mode": "money"}, "risk: mode money needs money"),
    ("a type that sizes by volume only", "fixed_only", {"mode": "percent", "percent": 1},
     "risk: fixed_only sizes by fixed volume only"),
    ("money on that type", "fixed_only", {"mode": "money", "money": 1000},
     "risk: fixed_only sizes by fixed volume only"),
]  # fmt: skip


@pytest.mark.slow
@pytest.mark.parametrize(
    ("type_id", "risk", "expected"), [c[1:] for c in RISK_REFUSED], ids=[c[0] for c in RISK_REFUSED]
)
def test_a_wrong_risk_refuses_before_any_bridge_request(
    paths: Paths,
    bridge: RunningBridge,
    capsys: pytest.CaptureFixture[str],
    type_id: str,
    risk: dict,
    expected: str,
) -> None:
    types = {"fixed_only": FixedOnly, "sizes": Sizes}
    cfg = write_config(paths, CONFIG | {"type": type_id, "params": {}, "risk": risk})
    assert cli.main(["run", cfg, *ARGS], now=lambda: NOW, types=types) == 1
    assert capsys.readouterr().err == f"{cfg}: {expected}\n"
    assert bridge_ops(bridge) == []
    assert paths.run_folders() == []


# B1-atr-zone-e50 AC-27, AC-28, AC-29

ATR = {
    "type": "atr_zone_e50",
    "instruments": ["EURUSD"],
    "timeframes": ["M1", "H1", "H4"],
    "costs": {"spread_points": 10},
    "params": {},
}
ATR_REFUSED = [
    ("far_atr not above near_atr", ATR | {"params": {"near_atr": 2.5, "far_atr": 2.5}},
     "{cfg}: params: far_atr must be above near_atr"),
    ("far_atr below near_atr", ATR | {"params": {"near_atr": 3.0, "far_atr": 2.0}},
     "{cfg}: params: far_atr must be above near_atr"),
    ("no H1", ATR | {"timeframes": ["M1", "H4"]},
     "{cfg}: timeframes: atr_zone_e50 needs timeframes M1, H1 and H4"),
    ("an extra timeframe", ATR | {"timeframes": ["M1", "M5", "H1", "H4"]},
     "{cfg}: timeframes: atr_zone_e50 needs timeframes M1, H1 and H4"),
    ("max_positions 2 in netting", ATR | {"params": {"max_positions": 2}},
     "{cfg}: params: max_positions other than 1 needs account.mode hedging"),
]  # fmt: skip


@pytest.mark.slow
@pytest.mark.parametrize(
    ("data", "expected"), [c[1:] for c in ATR_REFUSED], ids=[c[0] for c in ATR_REFUSED]
)
def test_atr_zone_e50_config_rules_refuse_before_any_bridge_request(
    paths: Paths,
    bridge: RunningBridge,
    capsys: pytest.CaptureFixture[str],
    data: object,
    expected: str,
) -> None:
    cfg = write_config(paths, data)
    assert bt_run(cfg, *ARGS) == 1
    assert capsys.readouterr().err == expected.format(cfg=cfg) + "\n"
    assert bridge_ops(bridge) == []
    assert paths.run_folders() == []


def test_atr_zone_e50_config_without_datasets_parses() -> None:
    from backtester.domain.strategy.config import parse_config

    parsed = parse_config(ATR, registry.STRATEGY_TYPES)
    assert list(parsed.config.datasets) == []


# B1-independent-positions AC-3, AC-7, AC-9, AC-10


class Misuse(Strategy):
    """Makes one wrong call at its first step; declares hedging support."""

    type_id = "misuse"
    version = 1
    Params = NoParams
    supports_hedging = True
    calls = {
        "long_tag": lambda c: c.buy(tag="x" * 41),
        "empty_tag": lambda c: c.sell_limit(1.2, tag=""),
        "control_tag": lambda c: c.buy_stop(1.2, tag="a\nb"),
        "close_unnamed": lambda c: c.close(),
        "stops_unnamed": lambda c: c.set_stops(1.0, None),
        "close_unknown": lambda c: c.close(position=99),
        "stops_unknown": lambda c: c.set_stops(1.0, None, position=99),
    }

    def on_step(self, ctx: Context, closed: Sequence[ClosedBar]) -> None:
        self.calls[CALL[0]](ctx)


CALL = [""]


@pytest.mark.slow
@pytest.mark.parametrize(
    ("call", "mode", "message"),
    [
        ("long_tag", "netting", "over 40 characters"),
        ("empty_tag", "hedging", "tag is empty"),
        ("control_tag", "netting", "has a control character"),
        ("close_unnamed", "hedging", "close: position is needed with account.mode hedging"),
        ("stops_unnamed", "hedging", "set_stops: position is needed with account.mode hedging"),
        ("close_unknown", "netting", "close: position 99 is not an open position"),
        ("stops_unknown", "hedging", "set_stops: position 99 is not an open position"),
    ],
)
def test_ip_ac7_ip_ac9_ip_ac10_a_wrong_call_fails_the_run_and_writes_no_folder(
    paths: Paths, capsys: pytest.CaptureFixture[str], call: str, mode: str, message: str
) -> None:
    CALL[0] = call
    cfg = write_config(paths, CONFIG | {"type": "misuse", "params": {}, "account": {"mode": mode}})
    assert cli.main(["run", cfg, *ARGS], now=lambda: NOW, types={"misuse": Misuse}) == 1
    last = capsys.readouterr().err.splitlines()[-1]
    assert last.startswith("strategy misuse failed at 2025-01-01 23:00 +00:00: ")
    assert message in last
    assert paths.run_folders() == []


def test_ip_ac3_hedging_for_a_type_without_support_exits_1_before_any_bridge_request(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    config_file = DATASETS.parent / "strategies/margin_zone_e50/eurusd_a.json"
    netting_only = json.loads(config_file.read_text())
    cfg = write_config(offline, netting_only | {"account": {"mode": "hedging"}})
    assert bt_run(cfg, *ARGS) == 1
    assert capsys.readouterr().err == (
        f"{cfg}: account.mode: margin_zone_e50 does not support hedging\n"
    )
    assert offline.run_folders() == []
    assert not offline.db.exists()


# B1-independent-positions AC-29, AC-2


def _summary_of(positions: tuple[int, float | None] | None) -> list[str]:
    from datetime import UTC, date, datetime

    from backtester.app.backtest import RunCounts, RunResult
    from backtester.domain.metrics.metrics import metrics

    at = datetime(2025, 1, 6, tzinfo=UTC)
    result = RunResult(
        "01JFZ0000000000000000000AB", "/f", "sample_ma_cross", 1, "EURUSD", "M1", ("M1",),
        date(2025, 1, 6), date(2025, 1, 6), at, at, 1, at, at,
        metrics([], 100_000.0, 0.00001, lambda t: t.date()), {}, RunCounts(0, 0, 0, 0, 0, 0, 0),
        positions,
    )  # fmt: skip
    return cli._summary(result, None)


def test_ip_ac29_a_hedging_summary_prints_the_positions_line_after_costs() -> None:
    lines = _summary_of((3, 1234.5))
    i = next(k for k, line in enumerate(lines) if line.startswith("costs:"))
    assert lines[i + 1] == "positions: max open 3, peak open risk 1234.50 USD"
    assert lines[i + 2].startswith("folder:")


def test_ip_ac29_a_null_risk_prints_a_dash() -> None:
    assert "positions: max open 2, peak open risk — USD" in _summary_of((2, None))


def test_ip_ac2_ip_ac29_a_netting_summary_has_no_positions_line() -> None:
    assert not [line for line in _summary_of(None) if line.startswith("positions:")]
