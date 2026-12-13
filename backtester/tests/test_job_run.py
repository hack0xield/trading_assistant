"""The job child (B4-jobs AC-8, AC-10–AC-12, AC-17, AC-18, AC-20, AC-29, plan 1.4)."""

import io
import json
from datetime import date
from math import ceil
from pathlib import Path

import pytest
from conftest import RunningBridge
from fakes import calendar_rows, store_calendar
from test_bt_run import CONFIG, NOW, OFFLINE_URL, RULE, Paths, history_from, prepare, rates

from backtester.adapters.storage.dataset_store import FileDatasetStore
from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.memory_holds import SqliteMemoryBudget
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.jobs.jobs import JobStatus, NewJob
from backtester.domain.runs.index import IndexRow
from backtester.domain.runs.memory import MODEL
from backtester.domain.runs.origin import config_origin
from backtester.domain.strategy.config import config_dict, merge_overrides, parse_config
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.entrypoints import job_run

RUN_ID = "01JRUN0000000000000000000A"


def submit(
    p: Paths,
    job_id: str,
    first: str = "2025-01-02",
    last: str = "2025-01-20",
    overrides: dict | None = None,
    accept_short_history: bool = False,
    rerun_of: str | None = None,
    origin: dict | None = None,
) -> None:
    config = config_dict(
        parse_config(merge_overrides(CONFIG, overrides or {}), STRATEGY_TYPES).config
    )
    store = SqliteJobs(p.db)
    store.submit(
        NewJob(job_id, "sample_ma_cross", "eurusd_h1", config, first, last, 0, accept_short_history,
               "trader-7", NOW, overrides if rerun_of else None, rerun_of, origin),
        None, NOW,
    )  # fmt: skip
    store.close()


def child(job_id: str, run_id: str = RUN_ID) -> tuple[int, list[dict]]:
    out = io.StringIO()
    code = job_run.main(job_id, run_id, out=out, now=lambda: NOW, sleep=lambda s: None)
    return code, [json.loads(line) for line in out.getvalue().splitlines()]


def with_calendar(p: Paths) -> None:
    rows = calendar_rows(["EURUSD"], RULE, date(2022, 1, 1), date(2025, 12, 31))
    store_calendar(FileDatasetStore(p.datasets), "metaquotes-demo", rows, NOW)


@pytest.fixture
def offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Paths:
    """A project whose bridge nobody serves: every case here ends before a bridge request."""
    p = Paths(tmp_path)
    prepare(p, monkeypatch, OFFLINE_URL)
    return p


def holds(p: Paths) -> list[str]:
    budget = SqliteMemoryBudget(p.db, lambda: NOW, lambda s: None)
    ids = [h.hold_id for h in budget.holds()]
    budget.close()
    return ids


# AC-11


def test_short_history_fails_with_the_day_it_starts(offline: Paths) -> None:
    history_from(offline, date(1995, 1, 2), date(1999, 1, 4))
    submit(offline, "J1", "1995-01-01", "1999-12-31")
    assert child("J1") == (
        0,
        [
            {
                "failed": "short_history",
                "error": "short history: EURUSD H1 starts 1999-01-04, after the run's start "
                "1995-01-01; available from 1999-01-04. Add --accept-short-history to run from "
                "1999-01-04",
                "available_from": "1999-01-04",
            }
        ],
    )
    assert offline.run_folders() == []


# AC-12


def test_a_run_error_gives_the_bt_run_text(offline: Paths) -> None:
    submit(offline, "J1")  # no calendar stored
    error = (
        "dataset trading_calendar has no version for broker profile metaquotes-demo; "
        "run bt data infer-calendar"
    )
    assert child("J1") == (0, [{"failed": "run_error", "error": error, "available_from": None}])


def test_no_account_is_a_run_error(offline: Paths, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MT5_LOGIN")
    submit(offline, "J1")
    _, lines = child("J1")
    assert lines == [
        {"failed": "run_error", "error": "MT5_LOGIN and MT5_SERVER must be set",
         "available_from": None}
    ]  # fmt: skip


def test_the_bridge_down_is_a_run_error(offline: Paths) -> None:
    # Edge case 6.6: a job that needs the bridge fails as `bt run` does.
    with_calendar(offline)
    submit(offline, "J1")
    _, lines = child("J1")
    assert lines[-1] == {
        "failed": "run_error",
        "error": "MT5 bridge unavailable at 127.0.0.1:9",
        "available_from": None,
    }
    assert holds(offline) == []  # AC-18


def test_an_unknown_job(offline: Paths) -> None:
    assert child("nope") == (
        0,
        [{"failed": "run_error", "error": "job: no job nope", "available_from": None}],
    )


# AC-20


def test_a_job_above_the_budget_is_too_large_before_any_bridge_request(
    offline: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RUN_MEMORY_MIB", "100")
    with_calendar(offline)
    submit(offline, "J1")
    # Every fixture day is open with no break: 19 days of 1440 M1 bars; an H1 run.
    n = 19 * 1440
    e = ceil(MODEL.base_mib + MODEL.other_mib_per_bar * n)
    assert e > 100
    error = (
        f"this run needs about {e} MiB for {n} M1 bars; RUN_MEMORY_MIB on this target is 100 MiB"
    )
    assert child("J1") == (0, [{"failed": "too_large", "error": error, "available_from": None}])
    assert holds(offline) == []


# AC-29


def index(p: Paths, run_id: str, created: str, sha: str) -> None:
    store = SqliteRunIndex(p.db)
    store.add(IndexRow(run_id, created, "t", "n", "EURUSD", "H1", "2025-01-01", "2025-12-31",
                       "admin", sha, 0, 0.0))  # fmt: skip
    store.close()


def test_reuse_takes_the_newest_run_whose_folder_exists(offline: Paths) -> None:
    index(offline, "01JOLD0000000000000000000A", "2026-12-01T10:00:00Z", "a" * 64)
    index(offline, "01JMID0000000000000000000A", "2026-12-02T10:00:00.5Z", "b" * 64)
    index(offline, "01JNEW0000000000000000000A", "2026-12-03T10:00:00Z", "a" * 64)
    index(offline, "01JOTH0000000000000000000A", "2026-12-04T10:00:00Z", "c" * 64)
    for run_id in ("01JOLD0000000000000000000A", "01JMID0000000000000000000A"):
        (offline.runs / run_id).mkdir(parents=True)
    reuse = job_run.reuse_from(offline.db, offline.runs)
    assert reuse(["a" * 64, "b" * 64]) == "01JMID0000000000000000000A"  # the newest is deleted
    assert reuse(["a" * 64]) == "01JOLD0000000000000000000A"
    assert reuse(["c" * 64]) is None  # indexed, folder gone (edge case 6.5)
    assert reuse(["d" * 64]) is None


# AC-10, AC-29 on the bridge


@pytest.mark.slow
def test_a_run_is_stored_then_reused(
    tmp_path: Path, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = Paths(tmp_path)
    prepare(p, monkeypatch, bridge.url)
    bridge.fake.symbols["GBPUSD.zz"] = dict(bridge.fake.symbols["EURUSD"])
    bridge.fake.rates["EURUSD"] = rates()
    with_calendar(p)
    submit(p, "J1")

    code, lines = child("J1")
    assert code == 0
    assert lines[0]["progress"].startswith("fetched EURUSD M1 2025-01: ")
    assert lines[1:] == [
        {"loaded": True},  # the engine's lines come after the bars are loaded
        {"progress": "processed 2025-01"},
        {"done": RUN_ID, "reused": False},
    ]
    assert [f.name for f in p.run_folders()] == [RUN_ID]
    store = SqliteRunIndex(p.db)
    assert store.ids() == {RUN_ID}
    store.close()
    assert holds(p) == []

    code, lines = child("J1", "01JRUN0000000000000000000B")
    assert lines == [{"loaded": True}, {"done": RUN_ID, "reused": True}]  # cached, no engine
    assert [f.name for f in p.run_folders()] == [RUN_ID]


# B4-api AC-19, AC-23


@pytest.mark.slow
def test_a_run_with_overrides_carries_the_base_name_and_the_merged_config(
    tmp_path: Path, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = Paths(tmp_path)
    prepare(p, monkeypatch, bridge.url)
    bridge.fake.symbols["GBPUSD.zz"] = dict(bridge.fake.symbols["EURUSD"])
    bridge.fake.rates["EURUSD"] = rates()
    with_calendar(p)
    submit(p, "J1", overrides={"params": {"fast": 3, "slow": 7}})
    code, lines = child("J1")
    assert (code, lines[-1]) == (0, {"done": RUN_ID, "reused": False})
    record = json.loads((p.runs / RUN_ID / "record.json").read_text())
    assert (record["strategy"]["name"], record["requester"]) == ("eurusd_h1", "trader-7")
    assert (record["config"]["params"]["fast"], record["config"]["params"]["slow"]) == (3, 7)


@pytest.mark.slow
def test_the_run_record_holds_the_jobs_origin(
    tmp_path: Path, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = Paths(tmp_path)
    prepare(p, monkeypatch, bridge.url)
    bridge.fake.symbols["GBPUSD.zz"] = dict(bridge.fake.symbols["EURUSD"])
    bridge.fake.rates["EURUSD"] = rates()
    with_calendar(p)
    origin = config_origin("eurusd_h1", CONFIG, STRATEGY_TYPES)  # AC-1
    submit(p, "J1", origin=origin)
    code, lines = child("J1")
    assert (code, lines[-1]) == (0, {"done": RUN_ID, "reused": False})
    record = json.loads((p.runs / RUN_ID / "record.json").read_text())
    assert record["origin"] == origin


@pytest.mark.slow
def test_an_accepted_short_history_runs_from_the_history_start(
    tmp_path: Path, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = Paths(tmp_path)
    prepare(p, monkeypatch, bridge.url)
    bridge.fake.symbols["GBPUSD.zz"] = dict(bridge.fake.symbols["EURUSD"])
    bridge.fake.rates["EURUSD"] = rates()
    history_from(p, date(2024, 1, 1), date(2025, 1, 6))
    submit(p, "J1", "2025-01-01", accept_short_history=True)
    code, lines = child("J1")
    assert (code, lines[-1]) == (0, {"done": RUN_ID, "reused": False})
    record = json.loads((p.runs / RUN_ID / "record.json").read_text())
    assert record["period"]["from"] == "2025-01-06"
    quality = json.loads((p.runs / RUN_ID / "quality.json").read_text())
    assert quality["short_history"]["accepted"] is True


# B4-launcher AC-22, AC-23, AC-27

OLD_RUN = "01JOLD0000000000000000000A"
MONTH = {"month": "2025-01", "version": 2, "sha256": "aa", "stored": True}
CALENDAR = {"name": "calendar", "profile": "metaquotes-demo", "version": 3, "rows_sha256": "bb"}


def stored_run(p: Paths, **record: object) -> None:
    folder = p.runs / OLD_RUN
    folder.mkdir(parents=True)
    body = {
        "engine_version": "0",
        "strategy": {"name": "eurusd_h1", "version": 1},
        "fill_model": {"version": 1},
        "app_version": "old",
        "broker_profile": {"id": "metaquotes-demo"},
        "instrument": {"symbol": "EURUSD"},
        "data_snapshot": {"months": [MONTH]},
        "datasets": [CALENDAR],
    }
    (folder / "record.json").write_text(json.dumps(body | record))


def test_a_rerun_job_takes_the_runs_pins_and_names_its_changed_versions(offline: Paths) -> None:
    stored_run(offline)
    submit(offline, "J1", rerun_of=OLD_RUN)
    request = job_run._request("J1")
    assert request.rerun_of == OLD_RUN
    assert request.pins is not None
    assert dict(request.pins.months) == {"2025-01": (2, "aa")}
    assert dict(request.pins.datasets) == {"calendar": ("metaquotes-demo", 3, "bb")}
    assert (request.pins.profile_id, request.pins.symbol) == ("metaquotes-demo", "EURUSD")
    assert (
        request.warnings[0] == "warning: engine version 0, now " + request.warnings[0].split()[-1]
    )
    assert "warning: app_version old, now 1a2b3c4" in request.warnings


def test_a_plain_job_has_no_pins(offline: Paths) -> None:
    submit(offline, "J1")
    request = job_run._request("J1")
    assert (request.rerun_of, request.pins, request.warnings) == (None, None, ())


def test_overridden_datasets_drop_the_dataset_pins_and_keep_the_month_pins(
    offline: Paths,
) -> None:
    stored_run(offline)
    submit(offline, "J1", overrides={"datasets": []}, rerun_of=OLD_RUN)
    request = job_run._request("J1")
    assert request.pins is not None
    assert dict(request.pins.months) == {"2025-01": (2, "aa")}
    assert dict(request.pins.datasets) == {}


def test_a_rerun_of_a_run_deleted_since_is_a_run_error(offline: Paths) -> None:
    submit(offline, "J1", rerun_of=OLD_RUN)
    code, lines = child("J1")
    assert code == 0
    assert lines[-1]["failed"] == "run_error"
    assert lines[-1]["error"].startswith(f"rerun_of: run {OLD_RUN} is gone")


@pytest.mark.slow
def test_an_unchanged_rerun_job_gets_the_original_run_back(
    tmp_path: Path, bridge: RunningBridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = Paths(tmp_path)
    prepare(p, monkeypatch, bridge.url)
    bridge.fake.symbols["GBPUSD.zz"] = dict(bridge.fake.symbols["EURUSD"])
    bridge.fake.rates["EURUSD"] = rates()
    with_calendar(p)
    submit(p, "J1")
    assert child("J1")[1][-1] == {"done": RUN_ID, "reused": False}
    record = json.loads((p.runs / RUN_ID / "record.json").read_text())
    assert (record["period"]["from"], record["period"]["to"]) == ("2025-01-02", "2025-01-20")
    store = SqliteJobs(p.db)  # J1 is over, so J2 is not its queued twin
    store.claim_next(NOW, 1)
    store.finish("J1", JobStatus.DONE, NOW, run_id=RUN_ID)
    store.close()
    submit(p, "J2", rerun_of=RUN_ID)
    code, lines = child("J2", "01JRUN0000000000000000000B")
    assert (code, lines[-1]) == (0, {"done": RUN_ID, "reused": True})
    assert [f.name for f in p.run_folders()] == [RUN_ID]
