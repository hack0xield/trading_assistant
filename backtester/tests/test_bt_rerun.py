"""`bt rerun` (B1-run-store AC-16–AC-18, AC-21–AC-23, AC-25–AC-27)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from conftest import RunningBridge
from test_bt_run import (  # noqa: F401
    ARGS,
    NOW,
    Paths,
    bt_run,
    memory_line,
    offline,
    paths,
    rates,
)

from backtester.domain.runs.record import record_sha256
from backtester.entrypoints import cli

RERUN_NOW = NOW + timedelta(hours=1)


def bt_rerun(*argv: str) -> int:
    return cli.main(["rerun", *argv], now=lambda: RERUN_NOW)


def record(folder: Path) -> dict:
    return json.loads((folder / "record.json").read_text())


@pytest.fixture
def stored(paths: Paths) -> Paths:  # noqa: F811
    assert bt_run(str(paths.config), *ARGS) == 0
    return paths


@pytest.mark.slow
def test_ac23_a_rerun_on_the_same_account_equals_the_original(
    stored: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    (original,) = stored.run_folders()
    capsys.readouterr()
    assert bt_rerun(original.name) == 0
    out, err = capsys.readouterr()
    new = next(f for f in stored.run_folders() if f != original)
    for name in ("trades.parquet", "metrics.json", "orders.parquet", "signals.parquet",
                 "bars.parquet", "elements.parquet", "equity.parquet", "quality.json"):  # fmt: skip
        assert (original / name).read_bytes() == (new / name).read_bytes(), name
    a, b = record(original), record(new)
    assert a["record_sha256"] == b["record_sha256"] == record_sha256(b)
    assert b["rerun_of"] == original.name and "rerun_of" not in a
    assert b["strategy"]["name"] == a["strategy"]["name"] == "eurusd_h1"
    lines = out.splitlines()
    assert lines[lines.index(f"run: {new.name}") + 1] == f"rerun of: {original.name}"
    assert "warning" not in err


@pytest.mark.slow
def test_ac22_a_changed_version_warns_and_goes_on(
    stored: Paths, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    (original,) = stored.run_folders()
    monkeypatch.setenv("APP_VERSION", "newer")
    capsys.readouterr()
    assert bt_rerun(original.name) == 0
    assert "warning: app_version 1a2b3c4, now newer" in capsys.readouterr().err
    # B2-run-panels AC-14: the line is also a `run` row of the new run's log, at the period start
    new = next(f for f in stored.run_folders() if f != original)
    log = pq.read_table(new / "log.parquet").to_pylist()
    start = datetime.fromisoformat(record(new)["period"]["start_utc"])
    row = {
        "time": start,
        "level": "warning",
        "source": "run",
        "message": "app_version 1a2b3c4, now newer",
        "trade": None,
        "order_id": None,
        "signal": None,
    }
    assert row in log


@pytest.mark.slow
def test_b2_the_logs_of_a_run_and_its_rerun_skip_the_summary_line(
    paths: Paths,  # noqa: F811
    bridge: RunningBridge,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # B2-run-panels AC-9, AC-10, AC-14: 45 minutes missing on 2025-01-15 from 10:00 server time
    # (bridge times are server time) = 08:00 UTC.
    hole = (datetime(2025, 1, 15, 10, tzinfo=UTC), datetime(2025, 1, 15, 10, 45, tzinfo=UTC))
    lo, hi = (int(t.timestamp()) for t in hole)
    bridge.fake.rates["EURUSD"] = [r for r in rates() if not lo <= r["time"] < hi]
    assert bt_run(str(paths.config), *ARGS) == 0
    (original,) = paths.run_folders()
    monkeypatch.setenv("APP_VERSION", "newer")
    capsys.readouterr()
    assert bt_rerun(original.name) == 0
    err = capsys.readouterr().err
    assert "warning: data quality: 1 gaps" in err  # printed, but never a row
    new = next(f for f in paths.run_folders() if f != original)
    start = datetime.fromisoformat(record(new)["period"]["start_utc"])
    gap = (
        datetime(2025, 1, 15, 8, tzinfo=UTC),
        "warning",
        "price_data",
        "No EURUSD M1 bars for 45 m on an open day.",
    )
    assert [
        (r["time"], r["level"], r["source"], r["message"])
        for r in pq.read_table(original / "log.parquet").to_pylist()
    ] == [gap]
    assert [
        (r["time"], r["level"], r["source"], r["message"])
        for r in pq.read_table(new / "log.parquet").to_pylist()
    ] == [(start, "warning", "run", "app_version 1a2b3c4, now newer"), gap]


@pytest.mark.slow
def test_ac17_ac18_set_and_overrides(stored: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    (original,) = stored.run_folders()
    code = bt_rerun(
        original.name, "--set", "params.fast=3", "--to", "2025-01-10", "--seed", "7",
        "--requester", "ann",
    )  # fmt: skip
    assert code == 0
    new = record(next(f for f in stored.run_folders() if f != original))
    assert new["config"]["params"]["fast"] == 3
    assert new["period"]["from"] == "2025-01-02" and new["period"]["to"] == "2025-01-10"
    assert new["seed"] == 7 and new["requester"] == "ann"
    assert new["record_sha256"] != record(original)["record_sha256"]


@pytest.mark.slow
def test_ac26_no_such_run(stored: Paths, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    for bad in ("nope", "../x", "0" * 26):
        assert bt_rerun(bad) == 2
        assert capsys.readouterr().err == f"no run {bad}\n"
    assert len(stored.run_folders()) == 1


@pytest.mark.slow
@pytest.mark.parametrize(
    ("sets", "message"),
    [
        (["x"], "--set must be <field>=<value>"),
        (["params.nope=1"], "--set params.nope: no such field in the config of {id}"),
    ],
)
def test_ac25_bad_set(
    stored: Paths, capsys: pytest.CaptureFixture[str], sets: list[str], message: str
) -> None:
    (original,) = stored.run_folders()
    capsys.readouterr()
    assert bt_rerun(original.name, "--set", sets[0]) == 2
    assert capsys.readouterr().err == message.format(id=original.name) + "\n"
    assert len(stored.run_folders()) == 1


@pytest.mark.slow
def test_ac27_a_config_that_fails_its_schema(
    stored: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    (original,) = stored.run_folders()
    capsys.readouterr()
    assert bt_rerun(original.name, "--set", "params.fast=-1") == 1
    err = capsys.readouterr().err
    assert err.startswith(f"run {original.name} config: params")
    assert len(stored.run_folders()) == 1


@pytest.mark.slow
def test_ac27_a_type_that_no_longer_exists(
    stored: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    (original,) = stored.run_folders()
    path = original / "record.json"
    data = json.loads(path.read_text())
    data["config"]["type"] = "gone"
    path.write_text(json.dumps(data))
    capsys.readouterr()
    assert bt_rerun(original.name) == 1
    assert capsys.readouterr().err == f"run {original.name} config: unknown strategy type: gone\n"


@pytest.mark.slow
@pytest.mark.parametrize("value", ["not a day", 5, None])
def test_6_11_a_hand_edited_period_is_one_line_not_a_traceback(
    stored: Paths, capsys: pytest.CaptureFixture[str], value: object
) -> None:
    (original,) = stored.run_folders()
    path = original / "record.json"
    data = json.loads(path.read_text())
    data["period"]["from"] = value
    path.write_text(json.dumps(data))
    capsys.readouterr()
    assert bt_rerun(original.name) == 1
    err = capsys.readouterr().err
    assert err.startswith(f"run {original.name}: record.json is not usable")
    assert err.count("\n") == 1
    assert len(stored.run_folders()) == 1


@pytest.mark.slow
@pytest.mark.parametrize("value", ["x", 1.5, True, None])
def test_6_11_a_hand_edited_seed_is_one_line_not_a_traceback(
    stored: Paths, capsys: pytest.CaptureFixture[str], value: object
) -> None:
    (original,) = stored.run_folders()
    path = original / "record.json"
    data = json.loads(path.read_text())
    data["seed"] = value
    path.write_text(json.dumps(data))
    capsys.readouterr()
    assert bt_rerun(original.name) == 1
    err = capsys.readouterr().err
    assert err == f"run {original.name}: record.json is not usable: seed is not an integer\n"
    assert len(stored.run_folders()) == 1


def test_a_bad_requester_is_a_usage_error(
    offline: Paths,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert bt_rerun("x", "--requester", "Bad Name") == 2
    assert "--requester must match" in capsys.readouterr().err


@pytest.mark.slow
def test_now_is_not_the_original_time(stored: Paths) -> None:
    (original,) = stored.run_folders()
    assert bt_rerun(original.name) == 0
    new = next(f for f in stored.run_folders() if f != original)
    assert record(new)["created_utc"] != record(original)["created_utc"]
    assert datetime.fromisoformat(record(new)["created_utc"]).tzinfo is UTC


@pytest.mark.slow
def test_ac16_a_rerun_adds_its_index_row(stored: Paths) -> None:
    import sqlite3

    (original,) = stored.run_folders()
    assert bt_rerun(original.name) == 0
    new = next(f for f in stored.run_folders() if f != original)
    db = sqlite3.connect(stored.db)
    try:
        ids = {r[0] for r in db.execute("SELECT * FROM runs")}
    finally:
        db.close()
    assert ids == {original.name, new.name}


@pytest.mark.slow
def test_6_19_a_fixed_spread_record_with_a_zero_floor_reruns(stored: Paths) -> None:
    (original,) = stored.run_folders()
    a = record(original)
    assert a["config"]["costs"]["spread_points"] == 10
    assert a["config"]["costs"]["min_spread_points"] == 0
    assert bt_rerun(original.name) == 0
    b = record(next(f for f in stored.run_folders() if f != original))
    assert b["config_sha256"] == a["config_sha256"]


@pytest.mark.slow
def test_6_20_a_floor_needs_the_bar_spread(
    stored: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    (original,) = stored.run_folders()
    capsys.readouterr()
    assert bt_rerun(original.name, "--set", "costs.min_spread_points=2") == 1
    assert capsys.readouterr().err == (
        f"run {original.name} config: costs.min_spread_points: "
        'applies only when spread_points is "bar"\n'
    )
    assert len(stored.run_folders()) == 1
    code = bt_rerun(
        original.name, "--set", "costs.min_spread_points=2", "--set", 'costs.spread_points="bar"'
    )
    assert code == 0
    assert len(stored.run_folders()) == 2


@pytest.mark.slow
def test_ac11_a_rerun_warns_for_its_stored_period_and_for_overrides(
    stored: Paths, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    (original,) = stored.run_folders()
    monkeypatch.setenv("RUN_MEMORY_MIB", "1")
    capsys.readouterr()
    assert bt_rerun(original.name) == 0
    assert memory_line(1) in capsys.readouterr().err.splitlines()  # 2025-01-02..20, 19 days
    assert bt_rerun(original.name, "--from", "2025-01-03", "--to", "2025-01-12") == 0
    err = capsys.readouterr().err.splitlines()
    assert memory_line(1, n=10 * 1440) in err


# run-origin-2026-12-13 AC-1, AC-2: a rerun is edited from the config its parent names, read now


@pytest.mark.slow
def test_a_rerun_records_the_named_config_as_read_now(
    stored: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    (original,) = stored.run_folders()
    monkeypatch.chdir(stored.root)  # no image `strategies/` here: the saved config is the one
    saved = stored.root / "saved"
    monkeypatch.setenv("BT_SAVED_STRATEGIES_DIR", str(saved))
    now = {
        "type": "sample_ma_cross",
        "instruments": ["EURUSD"],
        "timeframes": ["H1"],
        "costs": {"spread_points": 12},
        "params": {"fast": 3},
        "period": {"from": "2025-01-01", "to": "2025-01-31"},
    }
    (saved / "sample_ma_cross").mkdir(parents=True)
    (saved / "sample_ma_cross" / "eurusd_h1.json").write_text(json.dumps(now))
    assert bt_rerun(original.name) == 0
    new = next(f for f in stored.run_folders() if f != original)
    b = record(new)
    assert b["config"] == record(original)["config"]  # the run is the parent's config
    origin = b["origin"]
    assert {k: origin[k] for k in ("kind", "name", "found", "period", "set")} == {
        "kind": "config",
        "name": "eurusd_h1",
        "found": True,
        "period": now["period"],
        "set": [
            "costs.spread_points",
            "instruments",
            "params.fast",
            "period.from",
            "period.to",
            "timeframes",
            "type",
        ],
    }
    assert origin["config"]["params"]["fast"] == 3  # as the file is now, not the parent's 2
    assert origin["config"]["params"]["slow"] == 30  # resolved: the type's default
    assert origin["config"]["costs"]["min_spread_points"] == 0
