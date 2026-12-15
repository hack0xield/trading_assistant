# ruff: noqa: F811
"""`bt runs`, `bt runs reindex`, and the index row `bt run` adds (B1-run-store AC-28–AC-35,
AC-53–AC-55)."""

import json
import re
import sqlite3

import pytest
from test_bt_run import ARGS, NOW, Paths, bt_run, offline, paths  # noqa: F401

from backtester.adapters.storage.run_files import json_text
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.adapters.storage.run_rename import rename_run
from backtester.adapters.storage.ulid import ulid
from backtester.domain.runs.record import record_sha256
from backtester.entrypoints import cli


def folder_id(n: int) -> str:
    return ulid(1_700_000_000_000 + n, bytes(10))


def store(
    p: Paths,
    n: int,
    *,
    name: str | None = "a",
    symbol: str = "EURUSD",
    requester: str | None = "admin",
    created: str | None = None,
    first: str = "2025-01-02",
    last: str = "2025-01-20",
    net: float = 1.5,
) -> str:
    """A run folder with the record and metrics the index reads."""
    run_id = folder_id(n)
    strategy = {"type": "sample_ma_cross", "version": 1}
    if name is not None:
        strategy["name"] = name
    record = {
        "run_id": run_id,
        "created_utc": created or f"2026-12-07T10:{n:02d}:00Z",
        "strategy": strategy,
        "instrument": {"symbol": symbol},
        "timeframe": "M1",
        "period": {"from": first, "to": last},
        "config": {"type": "sample_ma_cross", "n": n},
    }
    if requester is not None:
        record["requester"] = requester
    folder = p.runs / run_id
    folder.mkdir(parents=True)
    (folder / "record.json").write_text(json_text(record))
    (folder / "metrics.json").write_text(json_text({"trades": n, "net_usd": net}))
    return run_id


def bt(*argv: str) -> int:
    return cli.main(list(argv), now=lambda: NOW)


def rows(p: Paths) -> dict[str, tuple]:
    db = sqlite3.connect(p.db)
    try:
        return {r[0]: r for r in db.execute("SELECT * FROM runs")}
    finally:
        db.close()


def reindex(p: Paths, capsys: pytest.CaptureFixture[str]) -> tuple[str, str]:
    assert bt("runs", "reindex") == 0
    c = capsys.readouterr()
    return c.out, c.err


# AC-34, AC-35, AC-54


def test_reindex_adds_missing_drops_orphans_and_leaves_folders(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    p = offline
    a, b = store(p, 1), store(p, 2)
    index = SqliteRunIndex(p.db)
    from backtester.domain.runs.index import IndexRow

    index.add(IndexRow(folder_id(9), "x", "t", "n", "s", "M1", "d", "d", "admin", "h", 0, 0.0))
    index.close()
    before = {f.name: (f / "record.json").read_bytes() for f in p.run_folders()}
    out, err = reindex(p, capsys)
    assert out == "indexed 2, added 2, dropped 1, skipped 0\n"
    assert err == ""
    assert set(rows(p)) == {a, b}
    assert {f.name: (f / "record.json").read_bytes() for f in p.run_folders()} == before
    out, _ = reindex(p, capsys)
    assert out == "indexed 2, added 0, dropped 0, skipped 0\n"


def test_run_origin_ac16_reindex_keeps_a_renamed_runs_new_name(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    p = offline
    run_id = store(p, 1, name="eurusd_a")
    reindex(p, capsys)
    assert rename_run(p.runs, p.db, run_id, "test1")
    renamed = json.loads((p.runs / run_id / "record.json").read_text())
    reindex(p, capsys)
    assert rows(p)[run_id][3] == "test1"
    p.db.unlink()  # rebuilt from the folders alone
    out, _ = reindex(p, capsys)
    assert out == "indexed 1, added 1, dropped 0, skipped 0\n"
    row = rows(p)[run_id]
    assert (row[3], row[9]) == ("test1", renamed["record_sha256"])


def test_ac35_a_run_from_before_the_spec_is_indexed_with_defaults(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id = store(offline, 1, name=None, requester=None)
    reindex(offline, capsys)
    record = json.loads((offline.runs / run_id / "record.json").read_text())
    row = rows(offline)[run_id]
    assert (row[3], row[8], row[9]) == ("", "admin", record_sha256(record))


def test_ac54_an_unreadable_or_incomplete_run_is_skipped_and_named(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    p = offline
    good = store(p, 1)
    broken, lacking, nometrics = store(p, 2), store(p, 3), store(p, 4)
    (p.runs / broken / "record.json").write_text("{not json")
    record = json.loads((p.runs / lacking / "record.json").read_text())
    del record["instrument"]
    (p.runs / lacking / "record.json").write_text(json.dumps(record))
    (p.runs / nometrics / "metrics.json").unlink()
    (p.runs / ".partial").mkdir()
    out, err = reindex(p, capsys)
    assert out == "indexed 1, added 1, dropped 0, skipped 3\n"
    assert set(rows(p)) == {good}
    lines = err.splitlines()
    assert [ln.split(":")[0] for ln in lines] == [
        f"skipped {i}" for i in (broken, lacking, nometrics)
    ]
    assert "record.json lacks instrument.symbol" in lines[1]


def test_reindex_with_no_runs_folder(offline: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    out, _ = reindex(offline, capsys)
    assert out == "indexed 0, added 0, dropped 0, skipped 0\n"


# AC-30–AC-33, AC-53, AC-55


LINE = re.compile(
    r"^(?P<id>\w{26})  (?P<created>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d\d:\d\d)  "
    r"(?P<strategy>\S+)  "
    r"(?P<symbol>\S+) (?P<tf>\S+)  (?P<from>\S+)\.\.(?P<to>\S+)  (?P<req>\S+)  trades (?P<n>\d+)  "
    r"net (?P<net>\S+) USD(?:  (?P<link>\S+))?$"
)


def listing(capsys: pytest.CaptureFixture[str], *argv: str) -> list[str]:
    assert bt("runs", *argv) == 0
    return capsys.readouterr().out.splitlines()


def test_ac31_line_newest_first_with_zone_offset_and_link(
    offline: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BT_TIMEZONE", "Europe/Kyiv")
    a = store(offline, 1, created="2026-12-07T10:00:00Z")
    b = store(offline, 2, name=None, requester="bob", created="2026-07-01T10:00:00Z", net=-3.0)
    reindex(offline, capsys)
    lines = listing(capsys)
    assert [LINE.match(ln).group("id") for ln in lines] == [a, b]  # type: ignore[union-attr]
    assert lines[0] == (
        f"{a}  2026-12-07 12:00:00 +02:00  sample_ma_cross/a  EURUSD M1  2025-01-02..2025-01-20  "
        f"admin  trades 1  net 1.50 USD  http://localhost:8000/runs/{a}"
    )
    # The offset is the one valid at that time (summer), and a missing name shows as `-` (AC-55).
    assert lines[1] == (
        f"{b}  2026-07-01 13:00:00 +03:00  sample_ma_cross/-  EURUSD M1  2025-01-02..2025-01-20  "
        f"bob  trades 2  net -3.00 USD  http://localhost:8000/runs/{b}"
    )


def test_ac53_without_web_base_url_no_links_and_one_notice(
    offline: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("WEB_BASE_URL")
    store(offline, 1)
    store(offline, 2)
    reindex(offline, capsys)
    lines = listing(capsys)
    assert len(lines) == 2
    assert all(LINE.match(ln) and LINE.match(ln).group("link") is None for ln in lines)  # type: ignore[union-attr]
    bt("runs")
    assert capsys.readouterr().err == "WEB_BASE_URL not set; no run links\n"


def test_ac32_no_match_prints_no_runs(offline: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    assert listing(capsys) == ["no runs"]
    store(offline, 1)
    reindex(offline, capsys)
    assert listing(capsys, "--symbol", "GBPUSD") == ["no runs"]


def test_ac30_every_filter_given_must_match(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    p = offline
    a = store(p, 1)
    b = store(
        p, 2, symbol="GBPUSD", requester="bob", name=None, first="2025-03-01", last="2025-03-31"
    )
    c = store(p, 3, name="b", first="2025-02-01", last="2025-02-28")
    reindex(p, capsys)

    def ids(*argv: str) -> list[str]:
        return [ln.split()[0] for ln in listing(capsys, *argv)]

    assert ids("--type", "sample_ma_cross") == [c, b, a]
    assert ids("--strategy", "sample_ma_cross/a") == [a]
    assert ids("--strategy", "sample_ma_cross/-") == [b]
    assert ids("--symbol", "GBPUSD") == [b]
    assert ids("--requester", "bob") == [b]
    assert ids("--from", "2025-02-15") == [c, b]
    assert ids("--to", "2025-01-31") == [a]
    assert ids("--from", "2025-01-20", "--to", "2025-02-01") == [c, a]
    assert ids("--from", "2025-02-15", "--symbol", "EURUSD") == [c]
    assert listing(capsys, "--type", "other") == ["no runs"]
    assert listing(capsys, "--type", "other", "--strategy", "sample_ma_cross/a") == ["no runs"]
    assert ids("--type", "sample_ma_cross", "--strategy", "sample_ma_cross/a") == [a]
    assert ids("--limit", "2") == [c, b]


@pytest.mark.parametrize(
    ("argv", "option"),
    [
        (["--from", "2025-1-2"], "--from"),
        (["--from", "2025-02-30"], "--from"),
        (["--to", "tomorrow"], "--to"),
        (["--strategy", "sample_ma_cross"], "--strategy"),
        (["--strategy", "a/b/c"], "--strategy"),
        (["--limit", "0"], "--limit"),
        (["--limit", "501"], "--limit"),
    ],
)
def test_ac33_a_malformed_value_exits_2_naming_the_option(
    offline: Paths, capsys: pytest.CaptureFixture[str], argv: list[str], option: str
) -> None:
    assert bt("runs", *argv) == 2
    c = capsys.readouterr()
    assert c.out == ""
    assert option in c.err
    assert c.err.count("\n") == 1


def test_a_limit_of_500_is_allowed(offline: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    assert listing(capsys, "--limit", "500") == ["no runs"]


def test_text_from_a_record_is_printed_clean(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    store(offline, 1, requester="evil\x1b[2Jx")
    reindex(offline, capsys)
    out = listing(capsys)
    assert len(out) == 1
    assert "\x1b" not in out[0]


def test_a_hand_edited_period_is_not_indexed_so_nothing_raw_is_printed(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    p = offline
    good, bad, badtime = store(p, 1), store(p, 2), store(p, 3)
    for run_id, key, value in (
        (bad, "period", {"from": "2025-01-02\x1b[2J", "to": "2025-01-20"}),
        (badtime, "created_utc", "not a time"),
    ):
        path = p.runs / run_id / "record.json"
        record = json.loads(path.read_text())
        record[key] = value
        path.write_text(json.dumps(record))
    out, err = reindex(p, capsys)
    assert out == "indexed 1, added 1, dropped 0, skipped 2\n"
    assert set(rows(p)) == {good}
    assert "\x1b" not in err
    assert "record.json period.from is not a YYYY-MM-DD day" in err
    assert "record.json created_utc is not a time" in err


def test_a_row_with_control_characters_or_a_bad_time_is_printed_clean_in_one_line(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    p = offline
    run_id = store(p, 1)
    SqliteRunIndex(p.db).close()
    db = sqlite3.connect(p.db)
    db.execute(
        "INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,'backtest','done',NULL)",
        (run_id, "bad\x1b[2Jtime", "t", "n", "s", "M1", "a\x1b[2J", "b\x07", "admin", "h", 1, 1.0),
    )
    db.commit()
    db.close()
    [line] = listing(capsys)
    assert not any(ord(ch) < 32 for ch in line)
    assert "\x1b" not in line


# AC-28, AC-29: `bt run` indexes the run it stored


@pytest.mark.slow
def test_ac28_bt_run_adds_one_row_after_the_rename(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt_run(str(paths.config), *ARGS, "--requester", "alice") == 0
    capsys.readouterr()
    [folder] = paths.run_folders()
    record = json.loads((folder / "record.json").read_text())
    metrics = json.loads((folder / "metrics.json").read_text())
    assert rows(paths) == {
        folder.name: (
            folder.name, "2026-12-07T10:00:00Z", "sample_ma_cross", "eurusd_h1", "EURUSD", "H1",
            ARGS[1], ARGS[3], "alice", record_sha256(record), metrics["trades"], metrics["net_usd"],
            "backtest", "done", None,
        )
    }  # fmt: skip


@pytest.mark.slow
def test_ac29_a_failed_index_write_keeps_the_folder_and_exits_0(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(self: SqliteRunIndex, row: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    add = SqliteRunIndex.add
    monkeypatch.setattr(SqliteRunIndex, "add", fail)
    assert bt_run(str(paths.config), *ARGS) == 0
    c = capsys.readouterr()
    assert "run stored but not indexed; run bt runs reindex\n" in c.err
    [folder] = paths.run_folders()
    assert (folder / "record.json").is_file()
    assert any(ln.startswith("run: ") for ln in c.out.splitlines())
    monkeypatch.setattr(SqliteRunIndex, "add", add)
    out, _ = reindex(paths, capsys)
    assert out == "indexed 1, added 1, dropped 0, skipped 0\n"


# B3-live-runner D-1: reindex reads mode and status from the folder's record


def test_reindex_reads_mode_and_status_from_the_record(
    offline: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    p = offline
    plain, live = store(p, 1), store(p, 2)
    path = p.runs / live / "record.json"
    record = json.loads(path.read_text()) | {"mode": "live", "status": "running"}
    path.write_text(json_text(record))
    reindex(p, capsys)
    db = sqlite3.connect(p.db)
    try:
        found = dict(db.execute("SELECT run_id, run_mode || '/' || run_status FROM runs"))
    finally:
        db.close()
    assert found == {plain: "backtest/done", live: "live/running"}
