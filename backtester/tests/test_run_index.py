"""The run index: row, table and run-folder listing (B1-run-store AC-28, AC-34, AC-35, AC-51,
AC-54, 7.1)."""

import argparse
import time
from dataclasses import replace
from pathlib import Path

import pytest
from api_server import api_client

from backtester.adapters.storage.run_files import RunReader
from backtester.adapters.storage.run_index import ReadOnlyRunIndex, SqliteRunIndex
from backtester.adapters.storage.ulid import ulid
from backtester.domain.runs.index import IndexRow, NotIndexable, index_row
from backtester.domain.runs.record import record_sha256
from backtester.entrypoints import cli

RUN_ID = "01JFZ0000000000000000000AB"
RECORD = {
    "run_id": RUN_ID,
    "created_utc": "2026-12-07T10:00:00Z",
    "strategy": {"type": "sample_ma_cross", "version": 1, "name": "eurusd_m1"},
    "requester": "alice",
    "instrument": {"symbol": "EURUSD"},
    "timeframe": "M1",
    "period": {"from": "2025-01-02", "to": "2025-01-20"},
    "config": {"type": "sample_ma_cross"},
}
METRICS = {"trades": 4, "net_usd": -12.5}


def row(n: int, **over: object) -> IndexRow:
    base = dict(
        run_id=ulid(1_700_000_000_000 + n, bytes(10)),
        created_utc=f"2026-12-07T10:{n // 60:02d}:{n % 60:02d}Z",
        type="sample_ma_cross", name="a", symbol="EURUSD", timeframe="M1",
        first_day="2025-01-02", last_day="2025-01-20", requester="admin",
        record_sha256=f"{n:064x}", trades=n, net_usd=float(n),
    )  # fmt: skip
    return IndexRow(**(base | over))  # type: ignore[arg-type]


# AC-28, AC-35, AC-54


def test_row_has_the_columns_of_ac28() -> None:
    r = index_row(RUN_ID, RECORD, METRICS)
    assert r == IndexRow(
        RUN_ID, "2026-12-07T10:00:00Z", "sample_ma_cross", "eurusd_m1", "EURUSD", "M1",
        "2025-01-02", "2025-01-20", "alice", record_sha256(RECORD), 4, -12.5, "backtest", "done",
    )  # fmt: skip


def test_ac35_record_before_the_spec_gets_no_name_and_requester_admin() -> None:
    old = {**RECORD, "strategy": {"type": "sample_ma_cross", "version": 1}}
    del old["requester"]
    r = index_row(RUN_ID, old, METRICS)
    assert (r.name, r.requester, r.record_sha256) == ("", "admin", record_sha256(old))


@pytest.mark.parametrize(
    ("drop", "text"),
    [
        ("created_utc", "record.json lacks created_utc"),
        ("strategy", "record.json lacks strategy.type"),
        ("instrument", "record.json lacks instrument.symbol"),
        ("timeframe", "record.json lacks timeframe"),
        ("period", "record.json lacks period.from"),
    ],
)
def test_ac54_a_missing_record_key_is_named(drop: str, text: str) -> None:
    record = {k: v for k, v in RECORD.items() if k != drop}
    with pytest.raises(NotIndexable, match=text):
        index_row(RUN_ID, record, METRICS)


@pytest.mark.parametrize(
    ("record", "text"),
    [
        ({**RECORD, "period": {"from": "2025-01-02\x1b[2J", "to": "2025-01-20"}}, "period.from"),
        ({**RECORD, "period": {"from": "2025-01-02", "to": "2025-13-40"}}, "period.to"),
        ({**RECORD, "period": {"from": "2025-01-02", "to": 5}}, "period.to"),
        ({**RECORD, "created_utc": "yesterday"}, "created_utc is not a time"),
    ],
)
def test_a_hand_edited_day_or_time_is_not_indexable_and_named(record: dict, text: str) -> None:
    with pytest.raises(NotIndexable, match=text) as e:
        index_row(RUN_ID, record, METRICS)
    assert "\x1b" not in str(e.value)


def test_ac54_a_missing_metric_is_named() -> None:
    with pytest.raises(NotIndexable, match="metrics.json lacks net_usd"):
        index_row(RUN_ID, RECORD, {"trades": 1})


# The table


def test_add_replaces_a_row_and_ids_and_drop_follow(tmp_path: Path) -> None:
    index = SqliteRunIndex(tmp_path / "db" / "x.sqlite3")
    a, b = row(1), row(2)
    index.add(a)
    index.add(b)
    index.add(row(1, trades=99))
    assert index.ids() == {a.run_id, b.run_id}
    assert index.find()[-1].trades == 99
    index.drop([a.run_id])
    assert index.ids() == {b.run_id}
    index.close()


def test_run_ids_lists_every_run_of_a_strategy_once_each(tmp_path: Path) -> None:
    index = SqliteRunIndex(tmp_path / "db" / "x.sqlite3")
    same = "f" * 64
    rows = [row(1, record_sha256=same), row(2, record_sha256=same), row(3), row(4, name="b")]
    rows.append(row(5, type="other"))
    for r in rows:
        index.add(r)
    index.close()
    reader = ReadOnlyRunIndex(tmp_path / "db" / "x.sqlite3")
    try:
        assert reader.run_ids("sample_ma_cross", "a") == [r.run_id for r in rows[:3]]
        assert reader.run_ids("sample_ma_cross", "b") == [rows[3].run_id]
        assert reader.run_ids("sample_ma_cross", "none") == []
    finally:
        reader.close()


def test_find_filters_newest_first_with_overlap_on_days(tmp_path: Path) -> None:
    index = SqliteRunIndex(tmp_path / "x.sqlite3")
    rows = [
        row(1, first_day="2025-01-01", last_day="2025-01-10"),
        row(2, first_day="2025-02-01", last_day="2025-02-10", symbol="GBPUSD"),
        row(3, first_day="2025-03-01", last_day="2025-03-10", requester="bob", name=""),
        row(4, type="other", first_day="2025-01-05", last_day="2025-03-05"),
    ]
    for r in rows:
        index.add(r)
    ids = lambda **kw: [r.run_id for r in index.find(**kw)]  # noqa: E731
    assert ids() == [r.run_id for r in reversed(rows)]
    assert ids(limit=2) == [rows[3].run_id, rows[2].run_id]
    assert ids(type="other") == [rows[3].run_id]
    assert ids(type="sample_ma_cross", name="") == [rows[2].run_id]
    assert ids(symbol="GBPUSD") == [rows[1].run_id]
    assert ids(requester="bob") == [rows[2].run_id]
    # Touching ends overlap; a range beyond every period matches nothing.
    assert ids(from_day="2025-01-10", to_day="2025-01-10") == [rows[3].run_id, rows[0].run_id]
    assert ids(from_day="2025-02-11", to_day="2025-02-28") == [rows[3].run_id]
    assert ids(from_day="2025-04-01") == []
    assert ids(to_day="2024-12-31") == []
    index.close()


def test_a_value_is_never_sql(tmp_path: Path) -> None:
    index = SqliteRunIndex(tmp_path / "x.sqlite3")
    index.add(row(1))
    assert index.find(symbol="x' OR '1'='1") == []
    assert len(index.ids()) == 1
    index.close()


def test_the_table_has_the_planned_indexes(tmp_path: Path) -> None:
    index = SqliteRunIndex(tmp_path / "x.sqlite3")
    names = {r[0] for r in index._db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"runs_type_name", "runs_symbol", "runs_requester", "runs_created"} <= names
    assert index._db.execute("PRAGMA user_version").fetchone()[0] == 11
    index.close()


def test_ac_19_the_newest_backtest_of_a_name_skips_live_runs(tmp_path: Path) -> None:
    index = SqliteRunIndex(tmp_path / "x.sqlite3")
    assert index.newest_backtest("sample_ma_cross", "a") is None
    for n, over in [(1, {}), (3, {}), (5, {"run_mode": "live"}), (4, {"name": "b"})]:
        index.add(row(n, **over))
    assert index.newest_backtest("sample_ma_cross", "a") == row(3).run_id
    assert index.newest_backtest("sample_ma_cross", "b") == row(4).run_id
    assert index.newest_backtest("sample_ma_cross", "none") is None
    index.close()


def test_find_over_10000_rows_takes_under_a_second(tmp_path: Path) -> None:
    index = SqliteRunIndex(tmp_path / "x.sqlite3")
    index._db.execute("BEGIN")
    for n in range(10_000):
        index.add(row(n, name=f"s{n % 50}", symbol=("EURUSD", "GBPUSD")[n % 2]))
    index._db.execute("COMMIT")
    start = time.perf_counter()
    found = index.find(symbol="EURUSD", from_day="2025-01-05", limit=50)
    counts = index.counts()
    assert time.perf_counter() - start < 1.0
    assert len(found) == 50
    assert len(counts) == 50
    index.close()


# RunReader.ids


def test_reader_ids_lists_run_folders_only(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    (root / RUN_ID).mkdir(parents=True)
    (root / ".partial" / RUN_ID).mkdir(parents=True)
    (root / "not-a-run").mkdir()
    (root / "01JFZ0000000000000000000AC").write_text("a file")
    assert RunReader(root).ids() == [RUN_ID]
    assert RunReader(tmp_path / "none").ids() == []


# AC-51


def test_ac51_no_bt_command_and_no_route_deletes_a_run() -> None:
    parser = cli._parser()
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    words = ("delete", "remove", "rm", "prune", "purge", "clean", "drop")
    for name, p in sub.choices.items():
        assert not any(w in name for w in words)
        for inner in p._actions:
            if isinstance(inner, argparse._SubParsersAction):
                assert not any(w in c for c in inner.choices for w in words)


def test_ac51_the_api_has_no_delete_route(tmp_path: Path) -> None:
    app = api_client(
        bridge_url="http://127.0.0.1:9", brokers_dir=tmp_path, version="x", runs_dir=tmp_path
    ).app
    for route in app.routes:
        methods = getattr(route, "methods", None) or set()
        assert not methods & {"DELETE"}, route


# B4-jobs AC-29


def test_with_records_gives_the_newest_first_as_times(tmp_path: Path) -> None:
    index = SqliteRunIndex(tmp_path / "x.sqlite3")
    # As text "…:00.500Z" sorts before "…:00Z" ('.' < 'Z'), as times it is the later one.
    a = row(1, created_utc="2026-12-07T10:00:00Z", record_sha256="a" * 64)
    b = row(2, created_utc="2026-12-07T10:00:00.500Z", record_sha256="b" * 64)
    c = row(3, created_utc="2026-12-07T09:59:59Z", record_sha256="a" * 64)
    d = row(4, created_utc="2026-12-08T00:00:00Z", record_sha256="d" * 64)
    for r in (a, b, c, d):
        index.add(r)
    assert index.with_records(["a" * 64, "b" * 64]) == [b.run_id, a.run_id, c.run_id]
    assert index.with_records(["a" * 64]) == [a.run_id, c.run_id]
    assert index.with_records(["e" * 64]) == []
    assert index.with_records([]) == []
    index.close()


# B3-live-runner AC-45: a live or signal run is never counted toward a tier nor reused by a job


def live_record(run_id: str, mode: str, status: str) -> dict:
    return RECORD | {
        "run_id": run_id,
        "created_utc": "2026-12-08T10:00:00Z",
        "mode": mode,
        "status": status,
        "live": {
            "warmup_from": "2024-12-20", "started_utc": "2025-01-02T08:00:00Z", "ended_utc": None,
            "ended": None, "error": None, "magic": 990001,
        },
    }  # fmt: skip


def test_ac_45_counts_and_reuse_leave_out_live_and_signal_runs(tmp_path: Path) -> None:
    index = SqliteRunIndex(tmp_path / "x.sqlite3")
    backtest = index_row(RUN_ID, RECORD, METRICS)
    sha = backtest.record_sha256
    live_id, signal_id, alone_id = (ulid(1_800_000_000_000 + n, bytes(10)) for n in (1, 2, 3))
    # Newer runs of the same strategy, two with the backtest's record hash, one with its own.
    live = replace(
        index_row(live_id, live_record(live_id, "live", "running"), METRICS), record_sha256=sha
    )
    signal = replace(
        index_row(signal_id, live_record(signal_id, "signal", "stopped"), METRICS),
        record_sha256=sha,
    )
    alone = replace(index_row(alone_id, live_record(alone_id, "live", "failed"), METRICS),
                    record_sha256="f" * 64)  # fmt: skip
    for r in (backtest, live, signal, alone):
        index.add(r)

    assert index.counts() == {("sample_ma_cross", "eurusd_m1"): 1}
    assert index.with_records([sha]) == [RUN_ID]
    assert index.with_records(["f" * 64]) == []
    index.close()


# B3-drift-check AC-19, AC-20, AC-21, AC-17: a replay is in no tier and no reuse


def test_ac_19_a_replay_row_keeps_its_run_and_stays_out_of_tiers_and_reuse(tmp_path: Path) -> None:
    index = SqliteRunIndex(tmp_path / "x.sqlite3")
    backtest = index_row(RUN_ID, RECORD, METRICS)
    replay_id, other_id = (ulid(1_800_000_000_000 + n, bytes(10)) for n in (1, 2))
    record = RECORD | {"run_id": replay_id, "replay": {"run_id": "SRC", "cutoff_utc": "x"}}
    replay = replace(index_row(replay_id, record, METRICS), record_sha256=backtest.record_sha256)
    other = replace(index_row(other_id, record, METRICS), record_sha256="e" * 64)
    assert replay.replay_of == "SRC" and backtest.replay_of is None
    for r in (backtest, replay, other):
        index.add(r)
    sha = backtest.record_sha256
    assert index.counts() == {("sample_ma_cross", "eurusd_m1"): 1}
    assert index.newest_backtest("sample_ma_cross", "eurusd_m1") == RUN_ID
    assert index.with_records([sha, "e" * 64]) == [RUN_ID]
    assert index.with_replays("SRC", [sha, "e" * 64]) == [other_id, replay_id]
    assert index.with_replays("SRC", [sha]) == [replay_id]
    assert index.with_replays("OTHER", [sha]) == []
    assert index.with_replays("SRC", []) == []
    ro = ReadOnlyRunIndex(tmp_path / "x.sqlite3")
    assert ro.counts() == {("sample_ma_cross", "eurusd_m1"): 1}
    assert ro.newest_backtest("sample_ma_cross", "eurusd_m1") == RUN_ID
    # 6.2: the API finds a run's replays by the run's ID alone, newest first
    assert ro.replays("SRC") == [other_id, replay_id]
    assert ro.replays(RUN_ID) == []
    ro.close()
    index.close()
