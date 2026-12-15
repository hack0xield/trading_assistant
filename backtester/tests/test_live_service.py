"""The `live` service on fake children and a fake clock (B3-live-runner AC-8, AC-35, AC-49, D-2,
spec 7.3, 7.4)."""

from __future__ import annotations

import json
import subprocess
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from api_server import api_client
from fakes import FakeLiveRunStore, FakeRunIndex

from backtester.adapters.storage.live_runs import SqliteLiveRuns
from backtester.adapters.storage.memory_holds import SqliteMemoryBudget
from backtester.adapters.storage.run_index import SqliteRunIndex
from backtester.adapters.storage.ulid import ulid
from backtester.app.live import EVENT_TYPE, LiveEnd, LiveRunState, Standing, StopRequest
from backtester.domain.runs.index import IndexRow
from backtester.entrypoints import live as live_mod
from backtester.entrypoints.live import LiveService, health, run_child, state_from_row

T0 = datetime(2026, 12, 14, 9, 0, 30, tzinfo=UTC)
CONFIG = json.loads(Path("strategies/sample_ma_cross/eurusd_m1.json").read_text())
BASE = "http://localhost:8000"


def run_id(n: int) -> str:
    return ulid(1_800_000_000_000 + n, bytes(10))


class FakeChild:
    """A child process; with `obeys`, it ends when asked to (SIGTERM)."""

    def __init__(self, obeys: bool = False) -> None:
        self.code: int | None = None
        self.killed = False
        self.terminated = False
        self.obeys = obeys

    def poll(self) -> int | None:
        return self.code

    def terminate(self) -> None:
        self.terminated = True
        if self.obeys:
            self.code = 143

    def kill(self) -> None:
        self.killed = True
        self.code = -9

    def wait(self, timeout: float | None = None) -> int:
        if self.code is None:
            raise subprocess.TimeoutExpired("live --run", timeout or 0.0)
        return self.code


class Rig:
    def __init__(self, tmp_path: Path) -> None:
        self.db = tmp_path / "db" / "catalog.sqlite"
        self.store = SqliteLiveRuns(self.db)
        self.clock = T0
        self.mono = 0.0
        self.spawned: list[tuple[str, FakeChild]] = []
        self.lines: list[dict] = []
        self.files = FakeLiveRunStore()  # the run folders
        self.index = FakeRunIndex()
        self.service = LiveService(
            self.store, self.spawn, lambda: self.clock, lambda: self.mono, log=self.lines.append
        )

    def spawn(self, rid: str) -> FakeChild:
        child = FakeChild()
        self.spawned.append((rid, child))
        return child

    def create(self, n: int, mode: str = "live") -> None:
        self.store.create(
            run_id(n), mode=mode, config=CONFIG, name="eurusd_m1", requester="agent",
            warmup_from="2026-11-01", login=7, server="S", seed=0, now=T0,
        )  # fmt: skip

    def tick(self, seconds: float = 0.5) -> None:
        self.mono += seconds
        self.clock += timedelta(seconds=seconds)
        self.service.tick()

    def spawned_ids(self) -> list[str]:
        return [rid for rid, _ in self.spawned]


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def test_ac_35_after_a_restart_every_running_run_gets_a_child_again(rig: Rig) -> None:
    for n in (1, 2, 3):
        rig.create(n)
    rig.store.claim(run_id(1), T0)
    rig.store.claim(run_id(2), T0)
    rig.store.finish(run_id(2), "stopped", None, T0)  # ended: no child
    rig.tick()  # the first turn of a new service
    assert rig.spawned_ids() == [run_id(1), run_id(3)]
    resumed, started = rig.lines[0], rig.lines[1]
    assert (resumed["event"], resumed["run_id"]) == ("live_run_resumed", run_id(1))
    assert (started["event"], started["run_id"]) == ("live_run_started", run_id(3))
    rig.tick()
    assert rig.spawned_ids() == [run_id(1), run_id(3)]  # one child per run
    third = rig.store.get(run_id(3))
    assert third is not None and third.status == "running" and third.started_utc is not None


def test_ac_35_a_child_that_dies_is_started_again_after_a_pause(rig: Rig) -> None:
    rig.create(1)
    rig.tick()
    rig.spawned[0][1].code = 1
    rig.tick()
    assert [line["event"] for line in rig.lines][-1] == "live_run_process_died"
    assert len(rig.spawned) == 1
    rig.tick(live_mod.RESTART_S)
    assert rig.spawned_ids() == [run_id(1), run_id(1)]
    assert rig.lines[-1]["event"] == "live_run_resumed"


def test_events_ac_14_a_resumed_run_keeps_its_signals_choice(rig: Rig) -> None:
    rig.store.create(
        run_id(1), mode="live", config=CONFIG, name="eurusd_m1", requester="agent",
        warmup_from="2026-11-01", login=7, server="S", seed=0, now=T0, signals=True,
    )  # fmt: skip
    rig.create(2)
    for n in (1, 2):
        rig.store.claim(run_id(n), T0)
    rows = [rig.store.get(run_id(n)) for n in (1, 2)]
    flags = [state_from_row(r, None).request.signals for r in rows if r is not None]
    assert flags == [True, False]


def test_a_run_that_ended_gets_no_new_child(rig: Rig) -> None:
    rig.create(1)
    rig.tick()
    rig.store.finish(run_id(1), "stopped", None, T0)
    rig.spawned[0][1].code = 0
    rig.tick(live_mod.RESTART_S + 1)
    assert rig.spawned_ids() == [run_id(1)]


def test_ac_8_an_abandoned_run_gets_no_child(rig: Rig) -> None:
    rig.create(1)
    rig.store.abandon(run_id(1), T0)
    rig.tick()
    assert rig.spawned == []


def test_stop_kills_the_children_and_leaves_the_runs_running(rig: Rig) -> None:
    rig.create(1)
    rig.tick()
    rig.service.stop()
    assert rig.spawned[0][1].killed
    row = rig.store.get(run_id(1))
    assert row is not None and row.status == "running"


def test_the_heartbeat_is_kept_and_health_reads_it(rig: Rig) -> None:
    assert health(rig.store, T0) == 1
    rig.tick()
    assert health(rig.store, rig.clock + timedelta(seconds=59)) == 0
    assert health(rig.store, rig.clock + timedelta(seconds=60)) == 1


def test_ac_35_the_state_of_a_child_is_what_the_row_holds(rig: Rig) -> None:
    rig.create(1, "signal")
    rig.store.claim(run_id(1), T0)
    row = rig.store.get(run_id(1))
    assert row is not None
    state = state_from_row(row, BASE)
    request = state.request
    assert (state.run_id, state.magic, state.started_utc) == (run_id(1), row.magic, T0)
    assert state.link == f"{BASE}/runs/{run_id(1)}"
    assert (request.mode, request.requester, request.warmup_from) == (
        "signal", "agent", date(2026, 11, 1),
    )  # fmt: skip
    assert (request.strategy.type_id, request.name, request.config.instruments) == (
        "sample_ma_cross", "eurusd_m1", ["EURUSD"],
    )  # fmt: skip
    assert (request.login, request.server) == (7, "S")
    assert state_from_row(row, None).link is None


class Runners:
    """A fake `run_live` and `resume_live`."""

    def __init__(self, end: LiveEnd | Exception) -> None:
        self.end = end
        self.called: list[tuple[str, LiveRunState, StopRequest | None]] = []

    def __call__(self, which: str):  # noqa: ANN204
        def go(state: LiveRunState, stop_requested) -> LiveEnd:  # noqa: ANN001
            self.called.append((which, state, stop_requested()))
            if isinstance(self.end, Exception):
                raise self.end
            return self.end

        return go


def child(rig: Rig, tmp_path: Path, runners: Runners) -> int:
    return run_child(
        run_id(1), rig.store, tmp_path / "runs", start=runners("start"), resume=runners("resume"),
        now=lambda: T0, web_base_url=BASE, files=rig.files, index=rig.index, log=rig.lines.append,
    )  # fmt: skip


def test_ac_35_a_child_resumes_a_run_whose_folder_exists_and_starts_one_without(
    rig: Rig, tmp_path: Path
) -> None:
    rig.create(1)
    rig.store.claim(run_id(1), T0)
    first = Runners(LiveEnd("stopped"))
    assert child(rig, tmp_path, first) == 0
    assert [c[0] for c in first.called] == ["start"]
    row = rig.store.get(run_id(1))
    assert row is not None and row.status == "stopped"

    rig.create(2)
    rig.store.claim(run_id(2), T0)
    (tmp_path / "runs" / run_id(2)).mkdir(parents=True)
    second = Runners(LiveEnd("failed", "boom"))
    code = run_child(
        run_id(2), rig.store, tmp_path / "runs", start=second("start"), resume=second("resume"),
        now=lambda: T0, web_base_url=None, files=rig.files, index=rig.index,
        log=rig.lines.append,
    )  # fmt: skip
    assert code == 0
    assert [c[0] for c in second.called] == ["resume"]
    row = rig.store.get(run_id(2))
    assert row is not None and (row.status, row.error) == ("failed", "boom")


def test_a_stop_is_read_from_the_row_and_marked_taken(rig: Rig, tmp_path: Path) -> None:
    rig.create(1)
    rig.store.claim(run_id(1), T0)
    rig.store.request_stop(run_id(1), True, T0)
    runners = Runners(LiveEnd("stopped"))
    child(rig, tmp_path, runners)
    assert runners.called[0][2] == StopRequest(keep_positions=True)
    taken = rig.store._db.execute("SELECT stop_taken_utc FROM live_runs").fetchone()[0]
    assert taken == "2026-12-14T09:00:30Z"


def test_a_refused_start_fails_the_run_with_an_event(rig: Rig, tmp_path: Path) -> None:
    from backtester.app.live import LiveRefused

    rig.create(1)
    rig.store.claim(run_id(1), T0)
    assert child(rig, tmp_path, Runners(LiveRefused("account 7 is not a demo account"))) == 0
    row = rig.store.get(run_id(1))
    assert row is not None and row.status == "failed"
    event = rig.store._db.execute("SELECT type, run_id, data_json FROM events").fetchone()
    data = json.loads(event[2])
    assert (event[0], event[1], event[0] == EVENT_TYPE) == ("live_run.status", run_id(1), True)
    assert data["status"] == "failed" and "not a demo account" in data["error"]
    assert data["strategy"] == {"type": "sample_ma_cross", "name": "eurusd_m1"}
    assert data["link"] == f"{BASE}/runs/{run_id(1)}"


def test_a_bug_in_a_child_leaves_the_run_running_for_a_restart(rig: Rig, tmp_path: Path) -> None:
    rig.create(1)
    rig.store.claim(run_id(1), T0)
    with pytest.raises(RuntimeError):
        child(rig, tmp_path, Runners(RuntimeError("bug")))
    row = rig.store.get(run_id(1))
    assert row is not None and row.status == "running"


def test_ac_49_the_service_takes_no_memory_hold(rig: Rig, tmp_path: Path) -> None:
    for n in (1, 2):
        rig.create(n)
    rig.tick()
    child(rig, tmp_path, Runners(LiveEnd("stopped")))
    budget = SqliteMemoryBudget(rig.db, lambda: T0, lambda s: None)
    try:
        assert budget.holds() == []  # nothing a job's memory wait (B4-jobs AC-17) would count
    finally:
        budget.close()
    source = Path(live_mod.__file__).read_text(encoding="utf-8")
    assert "memory_holds" not in source and "RUN_MEMORY_MIB" not in source


def test_stop_asks_each_child_to_end_and_kills_only_one_that_does_not(rig: Rig) -> None:
    rig.create(1)
    rig.create(2)
    rig.tick()
    (_, obeys), (_, stuck) = rig.spawned
    obeys.obeys = True
    rig.service.stop()
    assert obeys.terminated and stuck.terminated
    assert not obeys.killed and stuck.killed


def test_a_child_asked_to_end_leaves_between_polls() -> None:
    ending = threading.Event()
    sleep = live_mod.sleep_or_end(ending)
    sleep(0.0)
    ending.set()
    with pytest.raises(SystemExit):
        sleep(5.0)


# B3-live-events AC-19: a signal event's tier and newest backtest, from the run index


def test_events_ac_19_the_standing_is_the_strategies_tier_and_the_newest_backtest_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db, configs = tmp_path / "db" / "index.sqlite3", tmp_path / "strategies"
    for name in ("eurusd_h1", "gbpusd_h1", "usdjpy_h1"):
        (configs / "sample_ma_cross").mkdir(parents=True, exist_ok=True)
        (configs / "sample_ma_cross" / f"{name}.json").write_text("{}")

    def row(n: int, name: str, sha: int, mode: str = "backtest") -> IndexRow:
        return IndexRow(
            run_id(n), f"2026-12-07T1{n}:00:00Z", "sample_ma_cross", name, "EURUSD", "H1",
            "2025-01-02", "2025-01-20", "admin", f"{sha:064x}", 1, 1.0, mode,
        )  # fmt: skip

    index = SqliteRunIndex(db)
    for r in (
        row(1, "eurusd_h1", 1),
        row(2, "eurusd_h1", 2),
        row(3, "eurusd_h1", 1, "live"),  # newer, but not a backtest
        row(4, "gbpusd_h1", 4),
    ):
        index.add(r)
    monkeypatch.setenv("BT_TIER_N", "1")
    try:
        strategies = api_client(db_path=db, strategies_dir=configs).get("/api/v1/strategies")
        [ma] = [t for t in strategies.json()["types"] if t["type"] == "sample_ma_cross"]
        tiers = {s["name"]: s["tier"] for s in ma["strategies"]}
        assert tiers == {"eurusd_h1": "popular", "gbpusd_h1": "rare", "usdjpy_h1": "untested"}
        linked = live_mod.IndexStanding(index, live_mod.cli_runs.tier_n(), BASE)
        unlinked = live_mod.IndexStanding(index, live_mod.cli_runs.tier_n(), None)
        for name, tier in tiers.items():
            standing = linked.standing("sample_ma_cross", name)
            assert standing.tier == tier == unlinked.standing("sample_ma_cross", name).tier
        assert linked.standing("sample_ma_cross", "eurusd_h1") == Standing(
            "popular", run_id(2), f"{BASE}/runs/{run_id(2)}"
        )
        assert linked.standing("sample_ma_cross", "usdjpy_h1") == Standing("untested", None, None)
        gbpusd = unlinked.standing("sample_ma_cross", "gbpusd_h1")
        assert gbpusd == Standing("rare", run_id(4), None)
    finally:
        index.close()


# AC-33, D-1: the run's row and its folder end alike


def folder_record(rid: str, status: str = "running") -> dict:
    ended = None if status == "running" else "2026-12-14T09:05:00Z"
    return {
        "run_id": rid, "created_utc": "2026-12-14T09:00:30Z",
        "strategy": {"type": "sample_ma_cross", "version": 1, "name": "eurusd_m1"},
        "instrument": {"symbol": "EURUSD"}, "timeframe": "M1",
        "period": {"from": "2026-12-14", "to": "2026-12-14"}, "mode": "live", "status": status,
        "live": {
            "warmup_from": "2026-11-01", "started_utc": "2026-12-14T09:00:30Z", "ended_utc": ended,
            "ended": None if ended is None else "stop", "error": None, "magic": 1,
        },
    }  # fmt: skip


def with_folder(rig: Rig, tmp_path: Path, status: str = "running", config: dict = CONFIG) -> str:
    rid = run_id(1)
    rig.store.create(
        rid, mode="live", config=config, name="eurusd_m1", requester="agent",
        warmup_from="2026-11-01", login=7, server="S", seed=0, now=T0,
    )  # fmt: skip
    rig.store.claim(rid, T0)
    (tmp_path / "runs" / rid).mkdir(parents=True)
    rig.files.create(rid, folder_record(rid))
    if status != "running":
        rig.files.seal(rid, folder_record(rid, status))
    return rid


def events_of(rig: Rig) -> list[dict]:
    rows = rig.store._db.execute("SELECT data_json FROM events").fetchall()
    return [json.loads(r[0]) for r in rows]


def ended_utc(rig: Rig, rid: str) -> str:
    sql = "SELECT ended_utc FROM live_runs WHERE run_id = ?"
    return rig.store._db.execute(sql, (rid,)).fetchone()[0]


@pytest.mark.parametrize(
    "why", ["config", "refused"], ids=["config no longer valid", "resume refused"]
)
def test_ac_33_a_run_that_cannot_resume_is_failed_in_its_folder_and_index_too(
    rig: Rig, tmp_path: Path, why: str
) -> None:
    from backtester.app.live import LiveRefused

    config = {"type": "no_such_type"} if why == "config" else CONFIG
    rid = with_folder(rig, tmp_path, config=config)
    runners = Runners(LiveRefused("broker profile p of account 7 on S not found"))
    assert child(rig, tmp_path, runners) == 0
    row = rig.store.get(rid)
    assert row is not None and row.status == "failed" and row.error
    sealed = rig.files.sealed[rid]
    assert (sealed["status"], sealed["live"]["ended"], sealed["live"]["error"]) == (
        "failed", "error", row.error,
    )  # fmt: skip
    assert sealed["live"]["ended_utc"] == ended_utc(rig, rid) == "2026-12-14T09:00:30Z"
    assert rig.index.rows[rid].run_status == "failed"  # type: ignore[attr-defined]
    assert [e["status"] for e in events_of(rig)] == ["failed"]


def test_ac_33_a_run_whose_folder_ended_has_its_row_ended_to_match(
    rig: Rig, tmp_path: Path
) -> None:
    """The child was killed after it sealed the folder and before it ended the row."""
    rid = with_folder(rig, tmp_path, "stopped", config={"type": "no_such_type"})
    sealed = dict(rig.files.sealed[rid])
    assert child(rig, tmp_path, Runners(LiveEnd("stopped"))) == 0
    row = rig.store.get(rid)
    assert row is not None and (row.status, row.error) == ("stopped", None)
    assert ended_utc(rig, rid) == "2026-12-14T09:05:00Z"
    assert rig.files.sealed[rid] == sealed and rig.index.rows == {}
    assert events_of(rig) == []


def test_a_run_ends_its_row_at_the_time_its_folder_says(rig: Rig, tmp_path: Path) -> None:
    rid = with_folder(rig, tmp_path)
    at = T0 + timedelta(minutes=5)
    assert child(rig, tmp_path, Runners(LiveEnd("stopped", ended_utc=at))) == 0
    assert ended_utc(rig, rid) == "2026-12-14T09:05:30Z"


@pytest.mark.parametrize("mode", ["live", "signal"])
def test_a_live_run_failed_without_resuming_says_its_mt5_orders_were_left(
    rig: Rig, tmp_path: Path, mode: str
) -> None:
    """Nothing is sent to MT5 for a run that cannot resume, so its error says what it left,
    and `bt live stop` and the run viewer show it (cf. AC-32, AC-40)."""
    from backtester.app.live import LiveRefused

    rid = with_folder(rig, tmp_path)
    rig.store._db.execute("UPDATE live_runs SET mode = ?", (mode,))
    rig.store._db.commit()
    runners = Runners(LiveRefused("broker profile p of account 7 on S not found"))
    assert child(rig, tmp_path, runners) == 0
    row = rig.store.get(rid)
    assert row is not None and row.error is not None
    assert row.error.startswith("broker profile p of account 7 on S not found")
    hint = f"its MT5 orders and positions (magic {row.magic}) were not cancelled or closed"
    assert (hint in row.error) == (mode == "live")
    assert rig.files.sealed[rid]["live"]["error"] == row.error
    assert [e["error"] for e in events_of(rig)] == [row.error]


# live-start AC-6: a run refused before its folder ends failed with a folder


def test_start_ac_6_a_run_refused_before_its_folder_gets_one_listed_and_open_as_failed(
    rig: Rig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each refusal point: the config (`state_from_row`), the broker profile (the child's check
    before the bridge) and the history (`prepare`, a listed specs version with no EURUSD row)."""
    import random
    import threading

    from fakes import CALENDAR_D
    from test_live_run import START, Live
    from test_run_backtest import LOGIN, NOW, PROFILES, SERVER, SPECS_D, specs_row

    from backtester.adapters.storage.catalog import SqliteCatalog
    from backtester.adapters.storage.run_files import LiveRunFiles
    from backtester.app.datasets import CALENDAR, import_rows
    from backtester.app.live import run_live
    from backtester.app.specs import SPECS

    runs = tmp_path / "runs"
    files, index = LiveRunFiles(runs), SqliteRunIndex(rig.db)
    bad, unprofiled, unspecified = run_id(1), run_id(2), run_id(3)

    def claimed(rid: str, config: dict, login: int = 7, server: str = "S") -> None:
        rig.store.create(
            rid, mode="live", config=config, name="eurusd_m1", requester="agent",
            warmup_from="2025-01-03", login=login, server=server, seed=0, now=T0,
        )  # fmt: skip
        rig.store.claim(rid, START)

    live = Live(runs=files, index=index)  # type: ignore[arg-type]
    rows = [specs_row(datetime(2024, 1, 1, tzinfo=UTC), "EURGBP")]
    import_rows(SPECS_D, rows, "f.csv", "0" * 64, "metaquotes-demo", NOW, live.datasets)

    def start(state: LiveRunState, stop_requested) -> LiveEnd:  # noqa: ANN001
        return run_live(
            state, profiles=PROFILES, catalog=live.catalog, cache=live.cache,
            terminal_for=lambda p: live.terminal, orders=live.orders, runs=files, index=index,
            events=live.events, strategies=live.strategies,
            definitions={SPECS: SPECS_D, CALENDAR: CALENDAR_D}, datasets=live.datasets,
            make_rng=random.Random, app_version="1a2b3c4", now=live.now,
            sleep=live.clock.sleep, stop_requested=stop_requested,
        )  # fmt: skip

    def child(rid: str) -> int:
        return run_child(
            rid, rig.store, runs, start=start, resume=start, now=lambda: T0, web_base_url=BASE,
            files=files, index=index, log=rig.lines.append, profiles=PROFILES,
            catalog=live.catalog, app_version="1a2b3c4",
        )  # fmt: skip

    claimed(bad, CONFIG | {"params": {"fast": "ten"}})
    assert child(bad) == 0
    claimed(unprofiled, CONFIG)
    monkeypatch.setenv("BT_RUNS_DIR", str(runs))
    monkeypatch.setenv("WEB_BASE_URL", BASE)
    catalog = SqliteCatalog(rig.db)
    try:
        brokers = tmp_path / "no-brokers"
        assert live_mod._child(
            unprofiled, "http://bridge.invalid", brokers, rig.store, catalog, index,
            threading.Event(),
        ) == 0  # fmt: skip
    finally:
        catalog.close()
    claimed(unspecified, CONFIG | {"datasets": ["instrument_specs@1"]}, LOGIN, SERVER)
    assert child(unspecified) == 0
    assert live.orders.writes() == []  # nothing sent to MT5
    index.close()

    client = api_client(runs_dir=runs, db_path=rig.db)
    listed = {r["run_id"]: r for r in client.get("/api/v1/runs").json()["runs"]}
    errors = {
        bad: "the run's config is not valid",
        unprofiled: "no broker profile for server S",
        unspecified: "dataset instrument_specs v1 has no row for EURUSD",
    }
    events = {
        rid: (kind, json.loads(data))
        for kind, rid, data in rig.store._db.execute("SELECT type, run_id, data_json FROM events")
    }
    for rid, error in errors.items():
        row = rig.store.get(rid)
        assert row is not None and row.status == "failed" and error in (row.error or ""), rid
        r = client.get(f"/api/v1/runs/{rid}")
        assert r.status_code == 200, (rid, r.text)
        record = r.json()["record"]
        assert (record["status"], record["mode"]) == ("failed", "live")
        live_part = record["live"]
        assert (live_part["ended"], live_part["error"]) == ("error", row.error)
        assert record["bars"] == record["bars"] | {"count": 0, "first_utc": None}
        assert r.json()["metrics"]["trades"] == 0
        log = client.get(f"/api/v1/runs/{rid}/log").json()["log"]
        assert [(x["level"], x["message"]) for x in log] == [("error", f"Run failed: {row.error}")]
        for tail in ("trades", "orders", "equity", "chart"):
            assert client.get(f"/api/v1/runs/{rid}/{tail}").status_code == 200, (rid, tail)
        assert listed[rid]["status"] == "failed"
        kind, data = events[rid]  # AC-48: the failed event, with its link
        assert kind == EVENT_TYPE
        assert (data["status"], data["error"]) == ("failed", row.error)
        assert data["link"] == f"{BASE}/runs/{rid}"
    broker = {rid: client.get(f"/api/v1/runs/{rid}").json()["record"]["broker_profile"]
              for rid in errors}  # fmt: skip
    assert broker[bad] is None and broker[unprofiled] is None
    assert broker[unspecified]["id"] == "metaquotes-demo"
