"""`start_run` and `stop_run`, the request half of `bt live` and the API, on a real
`SqliteLiveRuns` with fakes and a fake clock (B3-live-launcher D-1; B3-live-runner AC-3, AC-8,
AC-31)."""

from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fakes import FakeCatalog, FakeOrderTerminal
from test_run_backtest import LOGIN, PROFILES, SERVER

from backtester.adapters.storage.live_runs import SqliteLiveRuns
from backtester.adapters.storage.run_files import RunReader
from backtester.app.live import LiveRefused, LiveRequest
from backtester.domain.strategy import registry
from backtester.domain.strategy.config import parse_config
from backtester.entrypoints.live_control import (
    PAGE_SECONDS,
    TAKE_SECONDS,
    NoLiveRun,
    NotRunning,
    NotTaken,
    page_status,
    start_run,
    stop_run,
)
from strategies import TEST_TYPES

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
CONFIG = {
    "type": "step_script",
    "instruments": ["EURUSD"],
    "timeframes": ["M1"],
    "costs": {"spread_points": 1},
    "params": {},
}
OTHER_ID = "01JFZ0000000000000000000MV"


class Clock:
    def __init__(self, on_sleep=None) -> None:
        self.mono = 0.0
        self.slept = 0.0
        self.on_sleep = on_sleep

    def sleep(self, seconds: float) -> None:
        self.mono += seconds
        self.slept += seconds
        if self.on_sleep is not None:
            self.on_sleep()


@pytest.fixture
def store(tmp_path: Path):
    s = SqliteLiveRuns(tmp_path / "bt.db")
    yield s
    s.close()


def request(mode: str = "live", signals: bool = False) -> LiveRequest:
    parsed = parse_config(CONFIG, registry.STRATEGY_TYPES | TEST_TYPES)
    return LiveRequest(
        parsed.config,
        parsed.params,
        parsed.strategy,
        mode,  # type: ignore[arg-type]
        date(2026, 9, 15),
        LOGIN,
        SERVER,
        name="eurusd_m1",
        signals=signals,
    )


def start(store: SqliteLiveRuns, clock: Clock, req: LiveRequest | None = None, **kw):
    return start_run(
        store,
        req or request(),
        CONFIG,
        terminal=kw.get("terminal") or FakeOrderTerminal(),
        catalog=FakeCatalog(),
        profiles=PROFILES,
        page=kw.get("page") or (lambda run_id: "running"),
        now=lambda: NOW,
        sleep=clock.sleep,
        monotonic=lambda: clock.mono,
    )


def claiming(store: SqliteLiveRuns) -> Clock:
    def claim() -> None:
        for row in store.active():
            store.claim(row.run_id, NOW)

    return Clock(claim)


def test_start_returns_the_row_once_the_service_took_it(store: SqliteLiveRuns) -> None:
    result = start(store, claiming(store), request("signal", signals=True))
    row = result.row
    assert result.outcome == "opened"
    stored = store.get(row.run_id)
    assert stored is not None and stored == row
    assert (row.status, row.mode, row.name, row.warmup_from, row.signals) == (
        "running",
        "signal",
        "eurusd_m1",
        "2026-09-15",
        True,
    )


def test_start_refused_stores_no_run(store: SqliteLiveRuns) -> None:
    terminal = FakeOrderTerminal()
    terminal.info["trade_mode"] = 2
    clock = Clock()
    with pytest.raises(LiveRefused, match="not a demo account"):
        start(store, clock, terminal=terminal)
    assert store.active() == [] and clock.slept == 0


def test_start_not_taken_abandons_the_run_after_take_seconds(store: SqliteLiveRuns) -> None:
    clock = Clock()
    with pytest.raises(NotTaken) as e:
        start(store, clock)
    row = store.get(e.value.run_id)
    assert row is not None and row.status == "abandoned"
    assert TAKE_SECONDS <= clock.slept < TAKE_SECONDS + 1


def test_start_returns_a_row_that_failed_after_the_take(store: SqliteLiveRuns) -> None:
    def fail() -> None:
        for row in store.active():
            store.claim(row.run_id, NOW)
            store.finish(row.run_id, "failed", "boom", NOW)

    result = start(store, Clock(fail))
    assert result.outcome == "failed"
    assert (result.row.status, result.row.error) == ("failed", "boom")


def test_start_ac_1_waits_for_the_folder_after_the_take(store: SqliteLiveRuns) -> None:
    clock = claiming(store)
    result = start(store, clock, page=lambda run_id: "running" if clock.slept >= 5 else None)
    assert result.outcome == "opened" and 5 <= clock.slept < 6


def test_start_ac_7_a_failed_page_waits_for_its_row_to_end_failed(store: SqliteLiveRuns) -> None:
    # live-start AC-6: a run refused before its folder gets a `failed` record, then its row ends
    def refuse() -> None:
        for row in store.active():
            store.claim(row.run_id, NOW)
            if clock.slept >= 3:
                store.finish(row.run_id, "failed", "no broker profile", NOW)

    clock = Clock(refuse)
    result = start(store, clock, page=lambda run_id: "failed")
    assert result.outcome == "failed" and 3 <= clock.slept < 4
    assert (result.row.status, result.row.error) == ("failed", "no broker profile")


def test_start_ac_7_a_failed_page_whose_row_never_ends_is_failed_after_page_seconds(
    store: SqliteLiveRuns,
) -> None:
    clock = claiming(store)
    result = start(store, clock, page=lambda run_id: "failed")
    assert result.outcome == "failed" and result.row.status == "running"
    assert PAGE_SECONDS <= clock.slept - 0.5 < PAGE_SECONDS + 1


def test_start_ac_3_a_run_with_no_folder_is_starting_after_page_seconds(
    store: SqliteLiveRuns,
) -> None:
    clock = claiming(store)
    result = start(store, clock, page=lambda run_id: None)
    assert result.outcome == "starting" and result.row.status == "running"
    assert PAGE_SECONDS <= clock.slept - 0.5 < PAGE_SECONDS + 1


def test_start_page_status_reads_the_record_and_is_none_without_one(tmp_path: Path) -> None:
    run_id = "01JFZ0000000000000000000MV"
    status = page_status(RunReader(tmp_path))
    assert status(run_id) is None  # no folder
    (tmp_path / run_id).mkdir()
    assert status(run_id) is None  # no record, so no page
    (tmp_path / run_id / "record.json").write_text('{"status": "failed"}')
    assert status(run_id) == "failed"


def running(store: SqliteLiveRuns) -> str:
    return start(store, claiming(store)).row.run_id


def test_stop_stores_the_request_once(store: SqliteLiveRuns) -> None:
    run_id = running(store)
    assert stop_run(store, run_id, True, NOW) is True
    assert stop_run(store, run_id, False, NOW) is False
    request_ = store.stop_request(run_id)
    assert request_ is not None and request_.keep_positions is True


def test_a_stop_racing_another_finds_the_stored_request(
    store: SqliteLiveRuns, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second stop that read the row before the first stored its request answers False."""
    run_id = running(store)
    first = store.request_stop

    def rival_first(run_id_: str, keep: bool, at: datetime) -> bool:
        first(run_id_, True, at)
        return first(run_id_, keep, at)

    monkeypatch.setattr(store, "request_stop", rival_first)
    assert stop_run(store, run_id, False, NOW) is False
    request_ = store.stop_request(run_id)
    assert request_ is not None and request_.keep_positions is True


def test_stop_of_an_unknown_run(store: SqliteLiveRuns) -> None:
    with pytest.raises(NoLiveRun) as e:
        stop_run(store, OTHER_ID, False, NOW)
    assert e.value.run_id == OTHER_ID


def test_stop_of_a_run_that_is_not_running(store: SqliteLiveRuns) -> None:
    with pytest.raises(NotRunning) as e:
        stop_run(store, start_abandoned(store), False, NOW)
    assert e.value.status == "abandoned"


def start_abandoned(store: SqliteLiveRuns) -> str:
    with pytest.raises(NotTaken) as e:
        start(store, Clock())
    return e.value.run_id
