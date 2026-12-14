"""`bt data` end to end, files in `tmp_path` (B1-reference-data AC-3, AC-5, AC-6, AC-8–AC-11,
AC-14, AC-16–AC-20, AC-48; B1-market-data AC-8, AC-10–AC-14, AC-34)."""

import io
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import RunningBridge

from backtester.adapters.storage.catalog import SqliteCatalog
from backtester.entrypoints import cli, cli_data

NOW = datetime(2026, 12, 8, 9, 30, tzinfo=UTC)
DATASETS = Path(__file__).resolve().parents[1] / "datasets"
PROFILE = {
    "id": "metaquotes-demo",
    "mt5_server": "MetaQuotes-Demo",
    "server_time": {"zone": "Europe/Athens", "shift_hours": 0},
    "symbols": {"EURUSD": "EURUSD"},
    "demo_expiry": {"rule": "r", "source": "s"},
}
VIX = {
    "name": "vix",
    "kind": "series",
    "scope": "global",
    "description": "VIX close",
    "key": [],
    "columns": {"time": "time", "close": "number"},
}
SESSIONS = {
    "name": "sessions",
    "kind": "effective_dated",
    "scope": "broker",
    "description": "test",
    "key": ["symbol"],
    "columns": {
        "symbol": "text",
        "valid_from": "time",
        "status": {"type": "text", "values": ["open", "closed"]},
    },
}
VIX_CSV = b"time,close\n2024-01-03T00:00Z,13.5\n2024-01-02T00:00Z,12.5\n"
SESSIONS_CSV = b"symbol,valid_from,status\nEURUSD,2024-01-02T00:00+02:00,open\n"


class Paths:
    def __init__(self, root: Path) -> None:
        self.definitions = root / "definitions"
        self.datasets = root / "data" / "datasets"
        self.brokers = root / "brokers"
        self.db = root / "data" / "db" / "backtester.sqlite3"
        self.root = root

    def define(self, d: dict) -> None:
        (self.definitions / f"{d['name']}.json").write_text(json.dumps(d))

    def file(self, name: str, data: bytes) -> str:
        path = self.root / name
        path.write_bytes(data)
        return str(path)

    def versions(self) -> list[str]:
        if not self.datasets.is_dir():
            return []
        return sorted(
            str(p.relative_to(self.datasets)) for p in self.datasets.glob("*/*/v*") if p.is_dir()
        )


@pytest.fixture
def paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Paths:
    p = Paths(tmp_path)
    p.definitions.mkdir()
    p.brokers.mkdir()
    (p.brokers / "metaquotes-demo.json").write_text(json.dumps(PROFILE))
    (p.brokers / "other.json").write_text(
        json.dumps(PROFILE | {"id": "other", "mt5_server": "Other-Demo"})
    )
    p.define(VIX)
    p.define(SESSIONS)
    for name, value in {
        "BT_DEFINITIONS_DIR": str(p.definitions),
        "BT_DATASETS_DIR": str(p.datasets),
        "BT_BROKERS_DIR": str(p.brokers),
        "BT_DB_PATH": str(p.db),
        "MT5_LOGIN": "5012345",
        "MT5_SERVER": "MetaQuotes-Demo",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("BT_TIMEZONE", raising=False)
    return p


def bt(capsys, *argv: str, stdin: bytes | io.RawIOBase = b"") -> tuple[int, str, str]:
    stream = io.BytesIO(stdin) if isinstance(stdin, bytes) else stdin
    code = cli.main(["data", *argv], now=lambda: NOW, stdin=stream)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def parquet(table: pa.Table) -> bytes:
    sink = io.BytesIO()
    pq.write_table(table, sink)
    return sink.getvalue()


# AC-5


def test_import_a_global_file(paths: Paths, capsys) -> None:
    code, out, err = bt(capsys, "import", "vix", paths.file("vix.csv", VIX_CSV))
    assert (code, err) == (0, "")
    assert out == (
        "imported vix v1: 2 rows, 2024-01-02 00:00:00 +00:00 – 2024-01-03 00:00:00 +00:00\n"
    )
    assert paths.versions() == ["vix/global/v1"]
    meta = json.loads((paths.datasets / "vix/global/v1/meta.json").read_text())
    assert meta["source"] == "vix.csv"


def test_import_a_broker_file_for_the_account_profile(paths: Paths, capsys) -> None:
    code, out, _ = bt(capsys, "import", "sessions", paths.file("s.csv", SESSIONS_CSV))
    assert code == 0
    assert out.startswith("imported sessions v1 for metaquotes-demo: 1 rows, 2024-01-01 22:00")
    assert paths.versions() == ["sessions/metaquotes-demo/v1"]


def test_versions_count_up(paths: Paths, capsys) -> None:
    bt(capsys, "import", "vix", paths.file("vix.csv", VIX_CSV))
    code, out, _ = bt(
        capsys, "import", "vix", paths.file("vix2.csv", VIX_CSV + b"2024-01-04T00:00Z,1\n")
    )
    assert code == 0 and out.startswith("imported vix v2: 3 rows")


# AC-6, AC-7


def test_import_from_stdin_csv_and_parquet(paths: Paths, capsys) -> None:
    code, out, _ = bt(capsys, "import", "vix", "-", stdin=b"\xef\xbb\xbf" + VIX_CSV)
    assert code == 0 and out.startswith("imported vix v1: 2 rows")
    table = pa.table(
        {
            "time": pa.array([datetime(2024, 1, 5, tzinfo=UTC)], pa.timestamp("us", tz="UTC")),
            "close": [15.0],
        }
    )
    code, out, _ = bt(capsys, "import", "vix", "-", stdin=parquet(table))
    assert code == 0 and out.startswith("imported vix v2: 1 rows, 2024-01-05")
    meta = json.loads((paths.datasets / "vix/global/v2/meta.json").read_text())
    assert meta["source"] == "stdin"


def test_parquet_with_an_unknown_column(paths: Paths, capsys) -> None:
    table = pa.table({"time": ["2024-01-05T00:00Z"], "close": [1.0], "zzz": [1]})
    code, _, err = bt(capsys, "import", "vix", "-", stdin=parquet(table))
    assert code == 1
    assert err == "stdin:1: zzz: not in the definition\n"


# AC-8


def test_errors_stop_at_10_lines_and_store_nothing(paths: Paths, capsys) -> None:
    data = b"time,close\n" + b"".join(b"2024-01-%02dT00:00Z,x\n" % (i + 1) for i in range(12))
    code, out, err = bt(capsys, "import", "vix", paths.file("bad.csv", data))
    assert (code, out) == (1, "")
    lines = err.splitlines()
    assert lines[0] == "bad.csv:1: close: not a number"
    assert lines[9] == "bad.csv:10: close: not a number"
    assert lines[10] == "… and 2 more"
    assert len(lines) == 11
    assert paths.versions() == []


@pytest.mark.parametrize(
    ("data", "line"),
    [
        (b"time,close\n2024-01-02,1\n", "f.csv:1: time: time without a UTC offset or Z"),
        (b"time,close\n2024-01-02T00:00Z,nan\n", "f.csv:1: close: not a number"),
        (b"time,close\n2024-01-02T00:00Z,\n", "f.csv:1: close: empty value"),
        (b"time\n2024-01-02T00:00Z\n", "f.csv:1: close: missing column"),
        (
            b"time,close\n2024-01-02T00:00Z,1\n2024-01-02T02:00+02:00,2\n",
            "f.csv:2: time: same key and time as row 1",
        ),
        (b"time,close\n", "f.csv: no rows"),
    ],
)
def test_refused_files(paths: Paths, capsys, data: bytes, line: str) -> None:
    code, _, err = bt(capsys, "import", "vix", paths.file("f.csv", data))
    assert code == 1
    assert err.splitlines() == [line]
    assert paths.versions() == []


def test_empty_stdin(paths: Paths, capsys) -> None:
    assert bt(capsys, "import", "vix", "-")[1:] == ("", "stdin: no rows\n")


def test_value_outside_values_is_printed_clean(paths: Paths, capsys) -> None:
    data = SESSIONS_CSV.replace(b"open", b"\x1b[31mopen")
    code, _, err = bt(capsys, "import", "sessions", paths.file("s.csv", data))
    assert code == 1
    assert "\x1b" not in err
    assert err.startswith("s.csv:1: status: not one of open, closed")


def test_unreadable_csv(paths: Paths, capsys) -> None:
    code, _, err = bt(capsys, "import", "vix", "-", stdin=b"time,close\n\xff\n")
    assert code == 1 and err.startswith("stdin: not UTF-8")


# AC-9


def test_unknown_dataset(paths: Paths, capsys) -> None:
    code, _, err = bt(capsys, "import", "nope", "-")
    assert (code, err) == (1, "unknown dataset: nope; known: sessions, vix\n")


# AC-10


class Zeros(io.RawIOBase):
    def __init__(self, size: int) -> None:
        self.left = size

    def readable(self) -> bool:
        return True

    def read(self, n: int = -1) -> bytes:
        n = self.left if n < 0 else min(n, self.left)
        self.left -= n
        return b"0" * n


@pytest.mark.slow
def test_too_large_from_stdin(paths: Paths, capsys) -> None:
    code, _, err = bt(capsys, "import", "vix", "-", stdin=Zeros(200_000_001))
    assert (code, err) == (1, "file too large: 200.1 MB > 200 MB\n")


@pytest.mark.slow
def test_too_large_file(paths: Paths, capsys) -> None:
    path = paths.root / "big.csv"
    with open(path, "wb") as f:
        f.truncate(250_000_000)
    code, _, err = bt(capsys, "import", "vix", str(path))
    assert (code, err) == (1, "file too large: 250.0 MB > 200 MB\n")


@pytest.mark.parametrize(
    ("size", "text"),
    [(200_000_001, "200.1"), (200_100_000, "200.1"), (200_100_001, "200.2"), (10**9, "1000.0")],
)
def test_megabytes_round_up(size: int, text: str) -> None:
    assert cli_data.megabytes(size) == text


def test_read_capped_keeps_up_to_the_limit() -> None:
    assert cli_data.read_capped(io.BytesIO(b"abc"), limit=3) == b"abc"
    with pytest.raises(cli_data.TooLarge) as e:
        cli_data.read_capped(io.BytesIO(b"abcd"), limit=3)
    assert e.value.size == 4


def test_missing_file(paths: Paths, capsys) -> None:
    code, _, err = bt(capsys, "import", "vix", str(paths.root / "none.csv"))
    assert code == 1 and "none.csv: cannot read" in err


# AC-11


def test_same_rows_again_are_unchanged(paths: Paths, capsys) -> None:
    bt(capsys, "import", "vix", paths.file("vix.csv", VIX_CSV))
    reordered = b"time,close\n2024-01-02T02:00+02:00,12.5\n2024-01-03T00:00Z,13.5\n"
    code, out, _ = bt(capsys, "import", "vix", "-", stdin=reordered)
    assert (code, out) == (0, "unchanged: vix v1\n")
    assert paths.versions() == ["vix/global/v1"]


# AC-14; B1-market-data AC-14: `refetch` only adds month versions


def test_data_offers_no_command_that_changes_a_version() -> None:
    parser = cli._parser()
    groups = next(a for a in parser._actions if a.dest == "group")
    # B1-run-store; B1-shared-parts AC-37: `new-type`; B3-live-runner AC-1: `live`
    assert set(groups.choices) == {
        "run", "rerun", "runs", "tiers", "mt5", "data", "new-type", "live",
    }  # fmt: skip
    data = groups.choices["data"]
    commands = next(a for a in data._actions if a.dest == "command")
    assert set(commands.choices) == {
        "import",
        "list",
        "snapshot-specs",
        "infer-calendar",
        "refetch",
        "convert",  # B1-mz-e50-core AC-36: prints a CSV, stores nothing
    }


# AC-16, AC-17


def test_profile_flag_picks_the_profile(paths: Paths, capsys) -> None:
    code, out, _ = bt(
        capsys, "import", "sessions", paths.file("s.csv", SESSIONS_CSV), "--profile", "other"
    )
    assert code == 0 and out.startswith("imported sessions v1 for other:")
    assert paths.versions() == ["sessions/other/v1"]


def test_broker_import_needs_the_account(
    paths: Paths, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MT5_LOGIN")
    code, _, err = bt(capsys, "import", "sessions", paths.file("s.csv", SESSIONS_CSV))
    assert (code, err) == (1, "MT5_LOGIN and MT5_SERVER must be set\n")


def test_broker_import_with_no_profile_for_the_server(
    paths: Paths, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MT5_SERVER", "Nobody-Demo")
    code, _, err = bt(capsys, "import", "sessions", paths.file("s.csv", SESSIONS_CSV))
    assert (code, err) == (1, "no broker profile for server Nobody-Demo\n")


def test_unknown_profile(paths: Paths, capsys) -> None:
    code, _, err = bt(capsys, "import", "sessions", "-", "--profile", "nope", stdin=SESSIONS_CSV)
    assert (code, err) == (1, "unknown broker profile: nope\n")


def test_profile_on_a_global_dataset(paths: Paths, capsys) -> None:
    code, _, err = bt(capsys, "import", "vix", "-", "--profile", "other", stdin=VIX_CSV)
    assert (code, err) == (1, "vix is global; --profile does not apply\n")


# AC-18, AC-19, AC-20


def test_list_with_no_versions(paths: Paths, capsys) -> None:
    code, out, _ = bt(capsys, "list")
    assert code == 0
    assert out.splitlines() == [
        "sessions effective_dated metaquotes-demo: no versions",
        "vix series global: no versions",
    ]


def test_list_shows_a_profile_named_broker(paths: Paths, capsys) -> None:
    """Review R1 finding 3: a real profile ID `broker` is listed with its versions."""
    (paths.brokers / "broker.json").write_text(
        json.dumps(PROFILE | {"id": "broker", "mt5_server": "Broker-Demo"})
    )
    bt(capsys, "import", "sessions", "-", "--profile", "broker", stdin=SESSIONS_CSV)
    code, out, _ = bt(capsys, "list", "sessions")
    assert code == 0
    assert any(line.startswith("sessions effective_dated broker v1: ") for line in out.splitlines())


def test_list_latest_versions(paths: Paths, capsys) -> None:
    bt(capsys, "import", "vix", paths.file("vix.csv", VIX_CSV))
    bt(capsys, "import", "vix", paths.file("vix2.csv", VIX_CSV + b"2024-01-04T00:00Z,1\n"))
    bt(capsys, "import", "sessions", "-", "--profile", "other", stdin=SESSIONS_CSV)
    code, out, _ = bt(capsys, "list")
    assert code == 0
    assert out.splitlines() == [
        "sessions effective_dated metaquotes-demo: no versions",
        "sessions effective_dated other v1: 1 rows, 2024-01-01 22:00:00 +00:00 – "
        "2024-01-01 22:00:00 +00:00, imported 2026-12-08 09:30:00 +00:00",
        "vix series global v2: 3 rows, 2024-01-02 00:00:00 +00:00 – "
        "2024-01-04 00:00:00 +00:00, imported 2026-12-08 09:30:00 +00:00",
    ]


def test_list_one_dataset_every_version(paths: Paths, capsys) -> None:
    bt(capsys, "import", "vix", paths.file("vix.csv", VIX_CSV))
    bt(capsys, "import", "vix", "-", stdin=VIX_CSV + b"2024-01-04T00:00Z,1\n")
    code, out, _ = bt(capsys, "list", "vix")
    assert code == 0
    lines = out.splitlines()
    assert lines[0].startswith("vix series global v2: 3 rows") and lines[0].endswith(
        ", source stdin"
    )
    assert lines[1].startswith("vix series global v1: 2 rows")
    assert lines[1].endswith(", source vix.csv")
    assert len(lines) == 2


def test_list_unknown_dataset(paths: Paths, capsys) -> None:
    assert bt(capsys, "list", "nope")[0] == 1


def test_list_without_an_account_shows_stored_profiles(
    paths: Paths, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MT5_LOGIN")
    bt(capsys, "import", "sessions", "-", "--profile", "other", stdin=SESSIONS_CSV)
    out = bt(capsys, "list", "sessions")[1]
    assert out.startswith("sessions effective_dated other v1:")


def test_times_in_bt_timezone(paths: Paths, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BT_TIMEZONE", "Europe/Kyiv")
    out = bt(capsys, "import", "vix", paths.file("vix.csv", VIX_CSV))[1]
    assert out.endswith("2024-01-02 02:00:00 +02:00 – 2024-01-03 02:00:00 +02:00\n")
    out = bt(capsys, "list", "vix")[1]
    assert "imported 2026-12-08 11:30:00 +02:00" in out


# AC-48


def test_list_reads_versions_with_their_own_definition(paths: Paths, capsys) -> None:
    bt(capsys, "import", "vix", paths.file("vix.csv", VIX_CSV))
    paths.define(VIX | {"kind": "events"})
    out = bt(capsys, "list")[1]
    assert "vix series global v1: 2 rows" in out


# AC-3


@pytest.mark.parametrize("argv", [["list"], ["import", "vix", "-"]])
def test_a_bad_definition_stops_every_data_command(paths: Paths, capsys, argv: list[str]) -> None:
    (paths.definitions / "broken.json").write_text(
        json.dumps(VIX | {"name": "broken", "kind": "x"})
    )
    code, out, err = bt(capsys, *argv, stdin=VIX_CSV)
    assert (code, out) == (1, "")
    assert err.startswith("bad dataset definition broken.json: kind")
    assert paths.versions() == []


def test_a_definition_that_is_not_json(paths: Paths, capsys) -> None:
    (paths.definitions / "broken.json").write_text("{")
    code, _, err = bt(capsys, "list")
    assert code == 1 and err.startswith("bad dataset definition broken.json: not a readable JSON")


# bt data snapshot-specs: AC-11, AC-34, AC-51, ARCH-3.10


@pytest.fixture
def specs(paths: Paths, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch) -> RunningBridge:
    shutil.copy(DATASETS / "instrument_specs.json", paths.definitions)
    monkeypatch.setenv("MT5_BRIDGE_URL", bridge.url)
    return bridge


def ops(bridge: RunningBridge) -> list[str]:
    lines = bridge.out.getvalue().splitlines()
    return [json.loads(line)["op"] for line in lines if '"op"' in line]


@pytest.mark.slow
def test_snapshot_specs_stores_a_version(paths: Paths, specs: RunningBridge, capsys) -> None:
    code, out, err = bt(capsys, "snapshot-specs")
    assert (code, err) == (0, "")
    assert out == (
        "imported instrument_specs v1 for metaquotes-demo: 1 rows, "
        "2026-12-08 09:30:00 +00:00 – 2026-12-08 09:30:00 +00:00\n"
    )
    assert ops(specs) == ["account", "symbols"]
    assert SqliteCatalog(paths.db).last_snapshot("metaquotes-demo") == NOW
    code, out, _ = bt(capsys, "snapshot-specs")
    assert (code, out) == (0, "unchanged: instrument_specs v1\n")
    specs.fake.symbols["EURUSD"]["swap_long"] = -9.0
    later = NOW + timedelta(days=1)
    assert cli.main(["data", "snapshot-specs"], now=lambda: later) == 0
    out = capsys.readouterr().out
    assert out.startswith("imported instrument_specs v2 for metaquotes-demo: 2 rows")


@pytest.mark.slow
def test_snapshot_specs_on_another_account(
    paths: Paths, specs: RunningBridge, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MT5_LOGIN", "777")
    code, _, err = bt(capsys, "snapshot-specs")
    assert code == 1
    assert err == (
        "the terminal is logged in to 5012345 on MetaQuotes-Demo, not 777 on MetaQuotes-Demo\n"
    )
    assert ops(specs) == ["account"]
    assert paths.versions() == []


@pytest.mark.slow
def test_snapshot_specs_with_an_unknown_symbol(paths: Paths, specs: RunningBridge, capsys) -> None:
    del specs.fake.symbols["EURUSD"]
    code, _, err = bt(capsys, "snapshot-specs")
    assert (code, err) == (1, "unknown symbol: EURUSD\n")
    assert paths.versions() == []
    assert SqliteCatalog(paths.db).last_snapshot("metaquotes-demo") is None


def older_bridge(bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch) -> None:
    """A bridge older than the app: its `symbols` answer lacks the AC-32 properties (6.16)."""
    real = bridge.bridge._op_symbols
    kept = {"name", "known", "last_tick_msc", "digits"}

    def older(args: dict) -> list[dict]:
        return [{k: v for k, v in e.items() if k in kept} for e in real(args)]

    monkeypatch.setattr(bridge.bridge, "_op_symbols", older)


@pytest.mark.slow
def test_snapshot_specs_unexpected_answer_from_an_older_bridge(
    paths: Paths, specs: RunningBridge, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-54."""
    older_bridge(specs, monkeypatch)
    code, out, err = bt(capsys, "snapshot-specs")
    assert (code, out, err) == (1, "", "MT5 bridge sent an unexpected answer: symbols\n")
    assert paths.versions() == []
    assert SqliteCatalog(paths.db).last_snapshot("metaquotes-demo") is None


# bt data infer-calendar: AC-11, AC-41, AC-53


def m1_rates(first: datetime, last: datetime) -> list[dict]:
    """M1 rates every minute on weekdays, timed in server wall time counted as UTC."""
    out, t = [], first
    while t < last:
        if t.weekday() < 5:
            ts = int(t.timestamp())
            out.append({"time": ts, "open": 1.1, "high": 1.1, "low": 1.1, "close": 1.1} | {
                "tick_volume": 1, "spread": 1})  # fmt: skip
        t += timedelta(minutes=1)
    return out


@pytest.mark.slow
def test_infer_calendar_from_m1_bars(
    paths: Paths, specs: RunningBridge, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copy(DATASETS / "trading_calendar.json", paths.definitions)
    monkeypatch.setenv("BT_CACHE_DIR", str(paths.root / "cache"))
    specs.fake.empty_before_history = True
    # 2025-02-12 10:00 server = 08:00 UTC; 2025-03 is the newest ended month on 04-10.
    specs.fake.rates["EURUSD"] = m1_rates(
        datetime(2025, 2, 12, 10, tzinfo=UTC), datetime(2025, 4, 10, tzinfo=UTC)
    )
    now = datetime(2025, 4, 10, 12, tzinfo=UTC)
    assert cli.main(["data", "infer-calendar"], now=lambda: now) == 0
    captured = capsys.readouterr()
    assert captured.out == (
        "imported trading_calendar v1 for metaquotes-demo: 48 rows, "
        "2025-02-11 22:00:00 +00:00 – 2025-03-30 21:00:00 +00:00\n"  # after the DST change
    )
    assert "first EURUSD M1 bar: 2025-02-12 08:00:00 +00:00" in captured.err
    assert ops(specs)[0] == "account"
    assert (
        paths.root / "cache" / "metaquotes-demo" / "EURUSD" / "M1" / "2025-02.parquet"
    ).is_file()
    before = len(ops(specs))
    assert cli.main(["data", "infer-calendar"], now=lambda: now) == 0
    assert capsys.readouterr().out == "unchanged: trading_calendar v1\n"
    assert len(ops(specs)) == before  # all cached: no bridge request, not even the account


# bt data refetch: B1-market-data AC-8, AC-10–AC-14, AC-34, AC-35


@pytest.fixture
def refetching(
    paths: Paths, specs: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> RunningBridge:
    monkeypatch.setenv("BT_CACHE_DIR", str(paths.root / "cache"))
    # 2025-11-03 00:00 .. 2025-11-07 24:00 server = 2025-11-02 22:00 .. 2025-11-07 22:00 UTC.
    specs.fake.rates["EURUSD"] = m1_rates(
        datetime(2025, 11, 3, tzinfo=UTC), datetime(2025, 11, 8, tzinfo=UTC)
    )
    return specs


def month_file(paths: Paths, name: str) -> Path:
    return paths.root / "cache" / "metaquotes-demo" / "EURUSD" / "M1" / name


@pytest.mark.slow
def test_refetch_stores_new_and_changed_months_and_keeps_unchanged(
    paths: Paths, refetching: RunningBridge, capsys
) -> None:
    code, out, err = bt(capsys, "refetch", "EURUSD", "--from", "2025-11", "--to", "2025-11")
    assert (code, out) == (0, "new EURUSD M1 2025-11: v1, 7200 bars\n")
    assert err == "fetched EURUSD M1 2025-11: 7200 bars\n"
    assert ops(refetching) == ["account", "bars"]
    v1 = month_file(paths, "2025-11.parquet").read_bytes()

    code, out, _ = bt(capsys, "refetch", "EURUSD", "--from", "2025-11", "--to", "2025-11")
    assert (code, out) == (0, "unchanged EURUSD M1 2025-11: v1\n")

    refetching.fake.rates["EURUSD"] = refetching.fake.rates["EURUSD"][:-60]
    code, out, _ = bt(capsys, "refetch", "EURUSD", "--from", "2025-11", "--to", "2025-11")
    assert (code, out) == (0, "changed EURUSD M1 2025-11: v2, 7200 → 7140 bars\n")
    assert month_file(paths, "2025-11.parquet").read_bytes() == v1  # AC-14
    assert month_file(paths, "2025-11.v2.parquet").is_file()


@pytest.mark.slow
def test_refetch_prints_one_line_per_month_oldest_first(
    paths: Paths, refetching: RunningBridge, capsys
) -> None:
    code, out, _ = bt(capsys, "refetch", "EURUSD", "--from", "2025-10", "--to", "2025-12")
    assert code == 0
    assert out.splitlines() == [
        "empty answer for EURUSD M1 2025-10; nothing stored",
        "new EURUSD M1 2025-11: v1, 7200 bars",
        "empty answer for EURUSD M1 2025-12; nothing stored",
    ]
    assert ops(refetching) == ["account", "bars", "bars", "bars"]


@pytest.mark.slow
def test_refetch_up_to_a_far_month_takes_the_ended_months(
    paths: Paths, refetching: RunningBridge, capsys
) -> None:
    code, out, _ = bt(capsys, "refetch", "EURUSD", "--from", "2026-11", "--to", "9999-12")
    assert (code, out) == (0, "empty answer for EURUSD M1 2026-11; nothing stored\n")
    assert ops(refetching) == ["account", "bars"]


@pytest.mark.slow
def test_refetch_skips_a_month_that_has_not_ended(
    paths: Paths, refetching: RunningBridge, capsys
) -> None:
    # NOW is 2026-12-08: 2026-12 has not ended.
    code, out, _ = bt(capsys, "refetch", "EURUSD", "--from", "2026-11", "--to", "2026-12")
    assert (code, out) == (0, "empty answer for EURUSD M1 2026-11; nothing stored\n")
    assert ops(refetching) == ["account", "bars"]


@pytest.fixture
def offline(paths: Paths, monkeypatch: pytest.MonkeyPatch) -> Paths:
    """No bridge: nobody listens at its URL, so a command that calls it fails with other text."""
    shutil.copy(DATASETS / "instrument_specs.json", paths.definitions)
    monkeypatch.setenv("MT5_BRIDGE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("BT_CACHE_DIR", str(paths.root / "cache"))
    return paths


@pytest.mark.parametrize(
    ("first", "last", "text"),
    [
        ("2025-13", "2025-12", "bad month: 2025-13"),
        ("2025-1", "2025-12", "bad month: 2025-1"),
        ("2025-11", "25-12", "bad month: 25-12"),
        ("2025-11", "2025-11-01", "bad month: 2025-11-01"),
        ("0000-01", "2025-11", "bad month: 0000-01"),
        ("２０２５-11", "2025-11", "bad month: ２０２５-11"),
        ("2025-12", "2025-11", "--from is after --to"),
        ("2026-12", "2027-02", "no ended month from 2026-12 to 2027-02"),
    ],
)
def test_refetch_bad_months_make_no_bridge_request(
    offline: Paths, capsys, first: str, last: str, text: str
) -> None:
    code, out, err = bt(capsys, "refetch", "EURUSD", "--from", first, "--to", last)
    assert (code, out, err) == (1, "", text + "\n")


def test_refetch_an_unknown_symbol_makes_no_bridge_request(offline: Paths, capsys) -> None:
    code, out, err = bt(capsys, "refetch", "GBPUSD", "--from", "2025-11", "--to", "2025-11")
    assert (code, out, err) == (1, "", "GBPUSD is not in broker profile metaquotes-demo\n")


@pytest.mark.slow
def test_refetch_on_another_account_requests_no_bars(
    paths: Paths, refetching: RunningBridge, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MT5_LOGIN", "777")
    code, out, err = bt(capsys, "refetch", "EURUSD", "--from", "2025-11", "--to", "2025-11")
    assert (code, out) == (1, "")
    assert err == (
        "the terminal is logged in to 5012345 on MetaQuotes-Demo, not 777 on MetaQuotes-Demo\n"
    )
    assert ops(refetching) == ["account"]
    assert not (paths.root / "cache").exists()


@pytest.mark.slow
def test_refetch_a_bad_bar_stores_nothing_for_that_month(
    paths: Paths, refetching: RunningBridge, capsys
) -> None:
    # Spec 6.11: 2025-11-05 10:00 server = 08:00 UTC.
    bad = int(datetime(2025, 11, 5, 10, tzinfo=UTC).timestamp())
    for r in refetching.fake.rates["EURUSD"]:
        if r["time"] == bad:
            r["high"] = float("inf")
    code, out, err = bt(capsys, "refetch", "EURUSD", "--from", "2025-11", "--to", "2025-11")
    assert (code, out, err) == (1, "", "bad bar from MT5: EURUSD M1 2025-11-05 08:00 +00:00\n")
    assert not month_file(paths, "2025-11.parquet").exists()


@pytest.mark.slow
def test_refetch_keeps_earlier_months_when_the_bridge_goes_down(
    paths: Paths, refetching: RunningBridge, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Spec 6.12: the bridge fails after 2025-11.
    real = refetching.bridge._op_bars
    seen: list[int] = []

    def bars_then_down(args: dict) -> list:
        seen.append(1)
        if len(seen) > 1:
            raise RuntimeError("terminal lost")
        return real(args)

    monkeypatch.setattr(refetching.bridge, "_op_bars", bars_then_down)
    code, out, err = bt(capsys, "refetch", "EURUSD", "--from", "2025-11", "--to", "2025-12")
    assert code == 1
    assert out == "new EURUSD M1 2025-11: v1, 7200 bars\n"
    # Any bridge error (Mt5Error) ends the command; `MT5 bridge unavailable` takes the same path.
    assert err == "fetched EURUSD M1 2025-11: 7200 bars\ninternal error: RuntimeError\n"
    assert month_file(paths, "2025-11.parquet").is_file()


@pytest.mark.slow
def test_refetch_keeps_earlier_months_when_the_bridge_is_unreachable(
    paths: Paths, refetching: RunningBridge, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Spec 6.12: the bridge cannot be reached after 2025-11.
    real = httpx.Client.post
    bars: list[str] = []

    def post(self: httpx.Client, url: str, **kwargs: object) -> httpx.Response:
        if url == "/bars":
            bars.append(url)
            if len(bars) > 1:
                raise httpx.ConnectError("connection refused")
        return real(self, url, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx.Client, "post", post)
    code, out, err = bt(capsys, "refetch", "EURUSD", "--from", "2025-11", "--to", "2025-12")
    address = refetching.url.removeprefix("http://").rstrip("/")
    assert (code, out) == (1, "new EURUSD M1 2025-11: v1, 7200 bars\n")
    assert err.splitlines()[-1] == f"MT5 bridge unavailable at {address}"
    assert month_file(paths, "2025-11.parquet").is_file()
    assert not month_file(paths, "2025-12.parquet").exists()


def test_data_help_lists_refetch_with_its_arguments(capsys) -> None:
    with pytest.raises(SystemExit):
        cli.main(["data", "--help"])
    listed = " ".join(capsys.readouterr().out.split())
    assert "refetch <symbol> --from <YYYY-MM> --to <YYYY-MM>:" in listed  # AC-34
    with pytest.raises(SystemExit):
        cli.main(["data", "refetch", "--help"])
    text = capsys.readouterr().out
    assert "usage: bt data refetch [-h] --from FROM_MONTH --to TO_MONTH symbol" in " ".join(
        text.split()
    )
    assert "YYYY-MM" in text
