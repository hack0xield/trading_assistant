"""Replay jobs in the job child and the run index (B3-drift-check AC-17, AC-19, AC-20, AC-21)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_bt_run import CONFIG, NOW, OFFLINE_URL, Paths, prepare
from test_job_run import submit

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.domain.runs.index import IndexRow
from backtester.domain.runs.origin import leaf_paths, replay_origin
from backtester.domain.strategy.config import config_dict, parse_config
from backtester.domain.strategy.registry import STRATEGY_TYPES
from backtester.entrypoints import job_run

SOURCE = "01JSRC0000000000000000000A"
START = "2025-01-02T08:00:00Z"
CUTOFF = "2025-01-03T09:00:00Z"


@pytest.fixture
def offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Paths:
    p = Paths(tmp_path)
    prepare(p, monkeypatch, OFFLINE_URL)
    return p


# The live run's recorded config (no Costs, B3-live-launcher D-8) and the replay's, with the
# dialog's Costs
RECORDED = config_dict(parse_config(CONFIG, STRATEGY_TYPES).config, live=True)
COSTS = {
    "spread_points": 7, "min_spread_points": 0, "commission_per_lot": 3.5, "slippage_points": 1,
}  # fmt: skip


def submit_replay(p: Paths, job_id: str) -> None:
    from backtester.domain.jobs.jobs import NewJob

    config = config_dict(parse_config(CONFIG | {"costs": COSTS}, STRATEGY_TYPES).config)
    replay = {"run_id": SOURCE, "start_utc": START, "cutoff_utc": CUTOFF}
    store = SqliteJobs(p.db)
    store.submit(
        NewJob(job_id, "sample_ma_cross", "eurusd_h1", config, "2025-01-01", "2025-01-20", 0,
               False, "admin", NOW, origin=replay_origin(SOURCE, RECORDED), replay=replay),
        None, NOW,
    )  # fmt: skip
    store.close()


def changed(base: dict, config: dict) -> list[str]:
    """The leaf keys whose value differs between `base` and `config` (AC-22)."""

    def leaves(data: dict) -> dict:
        out = {}
        for path in leaf_paths(data):
            value: object = data
            for key in path.split("."):
                assert isinstance(value, dict)
                value = value[key]
            out[path] = value
        return out

    a, b = leaves(base), leaves(config)
    return sorted(k for k in a.keys() | b.keys() if a.get(k, a) != b.get(k, b))


def indexed(p: Paths, run_id: str, created: str, sha: str, replay_of: str | None) -> None:
    store = SqliteRunIndex(p.db)
    store.add(IndexRow(run_id, created, "t", "n", "EURUSD", "H1", "2025-01-01", "2025-12-31",
                       "admin", sha, 0, 0.0, replay_of=replay_of))  # fmt: skip
    store.close()


def test_ac_17_the_request_of_a_replay_job_carries_its_replay_and_origin(offline: Paths) -> None:
    submit_replay(offline, "J1")
    request = job_run._request("J1")
    assert request.replay is not None
    assert request.replay.run_id == SOURCE
    assert request.replay.start_utc == datetime(2025, 1, 2, 8, tzinfo=UTC)
    assert request.replay.cutoff_utc == datetime(2025, 1, 3, 9, tzinfo=UTC)
    # AC-22: the job's stored origin, whose base is the live run's recorded config, so the
    # replay's Costs show as changed
    assert request.origin == replay_origin(SOURCE, RECORDED)
    assert request.origin is not None
    assert changed(request.origin["config"], config_dict(request.config)) == [
        "costs.commission_per_lot", "costs.min_spread_points", "costs.slippage_points",
        "costs.spread_points",
    ]  # fmt: skip


def test_ac_17_a_plain_job_has_no_replay(offline: Paths) -> None:
    submit(offline, "J1")
    assert job_run._request("J1").replay is None


def test_ac_17_a_replay_job_reuses_only_a_replay_of_its_run(offline: Paths) -> None:
    sha = "a" * 64
    old, plain, other = (f"01J{n}00000000000000000000A" for n in "OPQ")
    indexed(offline, old, "2026-12-01T10:00:00Z", sha, SOURCE)
    indexed(offline, plain, "2026-12-02T10:00:00Z", sha, None)
    indexed(offline, other, "2026-12-03T10:00:00Z", sha, "01JOTHER00000000000000000A")
    for run_id in (old, plain, other):
        (offline.runs / run_id).mkdir(parents=True)
    reuse = job_run.reuse_from(offline.db, offline.runs, SOURCE)
    assert reuse([sha]) == old
    assert job_run.reuse_from(offline.db, offline.runs)([sha]) == plain  # a plain job: no replay
    assert job_run.reuse_from(offline.db, offline.runs, "01JNONE00000000000000000A")([sha]) is None


def test_ac_19_ac_20_ac_21_replays_are_in_no_tier_and_never_the_newest_backtest(
    offline: Paths,
) -> None:
    store = SqliteRunIndex(offline.db)
    store.add(IndexRow("01JAAA0000000000000000000A", "2026-12-01T10:00:00Z", "t", "n", "EURUSD",
                       "H1", "a", "b", "admin", "a" * 64, 0, 0.0))  # fmt: skip
    store.add(IndexRow("01JBBB0000000000000000000A", "2026-12-02T10:00:00Z", "t", "n", "EURUSD",
                       "H1", "a", "b", "admin", "b" * 64, 0, 0.0, replay_of=SOURCE))  # fmt: skip
    assert store.counts() == {("t", "n"): 1}
    assert store.newest_backtest("t", "n") == "01JAAA0000000000000000000A"
    assert store.with_records(["b" * 64]) == []
    assert store.with_replays(SOURCE, ["b" * 64]) == ["01JBBB0000000000000000000A"]
    store.close()
