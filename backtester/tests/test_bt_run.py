"""`bt run` end to end: the CLI, the real bridge around `FakeMt5`, files in `tmp_path`.

B1-walking-skeleton AC-1, AC-3, AC-4, AC-6, AC-9, AC-20, AC-22, AC-31, AC-34, AC-38, AC-39.
"""

import io
import json
import os
import re
import shutil
import signal
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import RunningBridge
from pydantic import BaseModel

from backtester.domain.strategy import registry
from backtester.domain.strategy.base import Context, Strategy
from backtester.entrypoints import cli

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
    "symbol": "EURUSD",
    "timeframe": "H1",
    "spread_points": 10,
    "params": {"fast": 2, "slow": 5},
}
ARGS = ["--from", "2025-01-02", "--to", "2025-01-20"]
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
    """Hourly rates from 2024-12-30 00:00 to 2025-01-31 23:00 server time (EET, UTC+2)."""
    out, i = [], 0
    t = datetime(2024, 12, 30, tzinfo=UTC)  # server wall time, counted as UTC like the package
    while t < datetime(2025, 2, 1, tzinfo=UTC):
        c = round(1.1 + 0.001 * ((i * 7) % 13), 5)
        out.append(
            {"time": int(t.timestamp()), "open": c, "high": c + 0.0005, "low": c - 0.0005}
            | {"close": c, "tick_volume": 10, "spread": 1}
        )
        t += timedelta(hours=1)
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


@pytest.fixture
def paths(bridge: RunningBridge, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Paths:
    p = Paths(tmp_path)
    p.brokers.mkdir()
    (p.brokers / "metaquotes-demo.json").write_text(json.dumps(PROFILE))
    p.config.write_text(json.dumps(CONFIG))
    p.definitions.mkdir()
    (p.definitions / "vix.json").write_text(json.dumps(VIX))
    shutil.copy(DATASETS / "instrument_specs.json", p.definitions)
    bridge.fake.symbols["GBPUSD.zz"] = dict(bridge.fake.symbols["EURUSD"])
    bridge.fake.rates["EURUSD"] = rates()
    for name, value in {
        "MT5_BRIDGE_URL": bridge.url,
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
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("BT_TIMEZONE", raising=False)
    return p


def bridge_ops(bridge: RunningBridge) -> list[str]:
    """The operations the bridge served, from its request log."""
    lines = bridge.out.getvalue().splitlines()
    return [json.loads(line)["op"] for line in lines if '"op"' in line]


def bt_run(*argv: str) -> int:
    return cli.main(["run", *argv], now=lambda: NOW)


# AC-1, AC-22, AC-34


def test_first_run_fetches_stores_and_prints_the_summary(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt_run(str(paths.config), *ARGS) == 0
    captured = capsys.readouterr()
    # 2025 in UTC: 2025-01-01 02:00 .. 2025-01-31 23:00 server, 742 hourly bars.
    assert captured.err == "fetched EURUSD H1 2025: 742 bars\n"
    # At most 1 account, 1 symbols and 1 bars per missing period (7.4).
    assert bridge_ops(bridge) == ["account", "symbols", "bars"]
    [folder] = paths.run_folders()
    assert sorted(p.name for p in folder.iterdir()) == [
        "bars.parquet",
        "elements.parquet",
        "metrics.json",
        "record.json",
        "trades.parquet",
    ]
    assert f"folder: {folder}" in captured.out.splitlines()
    record = json.loads((folder / "record.json").read_text())
    assert record["run_id"] == folder.name
    assert record["app_version"] == "1a2b3c4"
    assert record["created_utc"] == "2026-12-07T10:00:00Z"
    assert len(record["broker_profile"]["sha256"]) == 64
    assert (paths.cache / "metaquotes-demo" / "EURUSD" / "H1" / "2025.parquet").is_file()
    assert paths.db.is_file()


# AC-20, AC-31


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
    for name in ("trades.parquet", "metrics.json", "bars.parquet", "elements.parquet"):
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


def test_runs_without_the_bridge_once_everything_is_stored(
    paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 6.7: the bridge is down and the run needs nothing from it.
    assert bt_run(str(paths.config), *ARGS) == 0
    monkeypatch.setenv("MT5_BRIDGE_URL", "http://127.0.0.1:9")
    assert bt_run(str(paths.config), *ARGS) == 0
    assert len(paths.run_folders()) == 2


# AC-39, AC-40, AC-42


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
        f"trades: {metrics['trades']}, wins {metrics['wins']}, "
        f"win rate {metrics['win_rate'] * 100:.1f} %",
    ]
    assert lines[8:] == [
        f"net: {metrics['net_points']:.1f} points, {metrics['net_usd']:.2f} USD",
        f"balance: 100000.00 -> {metrics['final_balance']:.2f} USD",
        f"max drawdown: {metrics['max_drawdown_points']:.1f} points, "
        f"{metrics['max_drawdown_usd']:.2f} USD",
        f"folder: {folder}",
        # B1-minimal-chart AC-7: the last line.
        f"link: http://localhost:8000/runs/{folder.name}",
    ]
    assert metrics["trades"] > 0
    assert re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", folder.name)


def test_summary_without_bt_timezone_is_utc(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt_run(str(paths.config), *ARGS) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "times: UTC"
    assert lines[5] == "period: 2025-01-01 22:00 +00:00 .. 2025-01-20 22:00 +00:00"


def test_no_trades_shows_a_dash_for_the_win_rate(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    # 6.4: fewer bars than `slow`.
    paths.config.write_text(json.dumps(CONFIG | {"params": {"fast": 10, "slow": 500}}))
    assert bt_run(str(paths.config), *ARGS) == 0
    assert "trades: 0, wins 0, win rate -" in capsys.readouterr().out.splitlines()


# B1-minimal-chart AC-7, AC-8: the run link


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
    ("missing key", {"type": "sample_ma_cross"}, ["{cfg}", *ARGS], "{cfg}: symbol: Field required"),
    ("out of range", CONFIG | {"spread_points": -1}, ["{cfg}", *ARGS], "{cfg}: spread_points: "),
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
    paths: Paths,
    bridge: RunningBridge,
    capsys: pytest.CaptureFixture[str],
    data: object,
    argv: list[str],
    expected: str,
) -> None:
    cfg = write_config(paths, data) if data is not None else str(paths.config)
    nope = str(paths.root / "missing.json")
    argv = [a.format(cfg=cfg, nope=nope) for a in argv]
    before = bridge.fake.names()

    assert bt_run(*argv) == 1

    err = capsys.readouterr().err
    assert err.startswith(expected.format(cfg=cfg, nope=nope)), err
    assert err.count("\n") == 1
    assert bridge.fake.names() == before
    assert paths.run_folders() == []
    assert not paths.db.exists()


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
    paths: Paths,
    bridge: RunningBridge,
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
    before = bridge.fake.names()

    assert bt_run(str(paths.config), *ARGS) == 1

    assert capsys.readouterr().err == expected + "\n"
    assert bridge.fake.names() == before
    assert paths.run_folders() == []


def test_zone_is_checked_before_the_config(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BT_TIMEZONE", "Mars/Olympus")
    assert bt_run(str(paths.root / "missing.json"), *ARGS) == 1
    assert capsys.readouterr().err.startswith("unknown time zone")


# AC-7, AC-12, AC-13, AC-38: a failed run leaves no folder


def test_no_bars_exits_1_and_leaves_no_folder(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt_run(str(paths.config), "--from", "2023-03-01", "--to", "2023-03-31") == 1
    err = capsys.readouterr().err.splitlines()
    assert err == [
        "fetched EURUSD H1 2023: 0 bars",
        "no bars for EURUSD H1 from 2023-03-01 to 2023-03-31",
    ]
    assert paths.run_folders() == []
    assert not (paths.runs / ".partial").exists() or not any((paths.runs / ".partial").iterdir())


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
    paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MT5_SERVER", "Other-Server")
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err == "no broker profile for server Other-Server\n"


def test_unknown_broker_symbol_stores_nothing(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    # B1-reference-data AC-51: the AC-36 snapshot covers every profile symbol.
    del bridge.fake.symbols["GBPUSD.zz"]
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err == "unknown symbol: GBPUSD.zz\n"
    assert paths.run_folders() == []
    assert not paths.cache.exists()
    assert not paths.datasets.exists()


def older_bridge(bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch) -> None:
    """A bridge older than the app: its `symbols` answer lacks the AC-32 properties (6.16)."""
    real = bridge.bridge._op_symbols
    kept = {"name", "known", "last_tick_msc", "digits"}

    def older(args: dict) -> list[dict]:
        return [{k: v for k, v in e.items() if k in kept} for e in real(args)]

    monkeypatch.setattr(bridge.bridge, "_op_symbols", older)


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
    assert not paths.datasets.exists()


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
    assert capsys.readouterr().err == "bad bar from MT5: EURUSD H1 2025-01-05 03:00 -05:00\n"
    assert not paths.cache.exists() or not any(paths.cache.rglob("*.parquet"))
    assert paths.run_folders() == []


def test_bridge_down_when_a_period_is_needed(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MT5_BRIDGE_URL", "http://127.0.0.1:9")
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err == "MT5 bridge unavailable at 127.0.0.1:9\n"
    assert paths.run_folders() == []


def test_sigterm_stops_the_run_and_leaves_no_folder(paths: Paths, bridge: RunningBridge) -> None:
    before = signal.getsignal(signal.SIGTERM)
    bridge.fake.delay = 1.0  # every terminal call takes 1 s
    timer = threading.Timer(0.3, os.kill, (os.getpid(), signal.SIGTERM))
    timer.start()
    try:
        with pytest.raises(SystemExit) as e:
            bt_run(str(paths.config), *ARGS)
    finally:
        timer.cancel()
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


def test_a_bad_definition_stops_bt_run(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    (paths.definitions / "vix.json").write_text(json.dumps(VIX | {"scope": "user"}))
    before = bridge.fake.names()
    assert bt_run(str(paths.config), *ARGS) == 1
    assert capsys.readouterr().err.startswith("bad dataset definition vix.json: scope")
    assert bridge.fake.names() == before
    assert paths.run_folders() == []


def test_a_dataset_listed_twice(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = write_config(paths, CONFIG | {"datasets": ["vix", "vix@2"]})
    before = bridge.fake.names()
    assert bt_run(cfg, *ARGS) == 1
    assert capsys.readouterr().err == f"{cfg}: datasets: vix is listed twice\n"
    assert bridge.fake.names() == before


@pytest.mark.parametrize(
    ("datasets", "expected"),
    [
        (["nope"], "unknown dataset: nope"),
        (["vix"], "dataset vix has no versions; import it with bt data import"),
    ],
)
def test_an_unavailable_dataset_stops_before_any_bars(
    paths: Paths,
    bridge: RunningBridge,
    capsys: pytest.CaptureFixture[str],
    datasets: list[str],
    expected: str,
) -> None:
    cfg = write_config(paths, CONFIG | {"datasets": datasets})
    assert bt_run(cfg, *ARGS) == 1
    assert capsys.readouterr().err == expected + "\n"
    assert "bars" not in bridge_ops(bridge)
    assert paths.run_folders() == []


class NoParams(BaseModel):
    pass


class ReadsVix(Strategy):
    type_id = "reads_vix"
    version = "1"
    Params = NoParams

    def on_bar(self, ctx: Context) -> None:
        ctx.dataset("vix").row()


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
        "strategy reads_vix failed at 2025-01-01 22:00 +00:00: "
        "dataset vix is not listed in the config"
    )
    assert paths.run_folders() == []
    cfg = write_config(paths, CONFIG | {"type": "reads_vix", "params": {}, "datasets": ["vix"]})
    assert bt_run(cfg, *ARGS) == 0
