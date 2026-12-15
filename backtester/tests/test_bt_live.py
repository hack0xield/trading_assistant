# ruff: noqa: F811
"""`bt live start|stop|list` on the real bridge around `FakeMt5` and a fake clock
(B3-live-runner AC-1, AC-2, AC-3, AC-8, AC-9, AC-31, AC-34, AC-53)."""

import json
import sqlite3
from datetime import UTC, datetime

import pytest
from conftest import RunningBridge
from test_bt_run import Paths, paths  # noqa: F401

from backtester.adapters.storage.live_runs import SqliteLiveRuns
from backtester.adapters.storage.ulid import ulid
from backtester.entrypoints import cli

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
MISSING_ID = ulid(1_800_000_000_000, bytes(10))


class Clock:
    """A fake `sleep` that advances the fake `monotonic` and `now`, and calls `on_sleep`."""

    def __init__(self, on_sleep=None) -> None:
        self.mono = 0.0
        self.on_sleep = on_sleep
        self.slept = 0.0

    def sleep(self, seconds: float) -> None:
        self.mono += seconds
        self.slept += seconds
        if self.on_sleep is not None:
            self.on_sleep()

    def now(self) -> datetime:
        return NOW


def bt(clock: Clock, *argv: str) -> int:
    return cli.main(["live", *argv], now=clock.now, sleep=clock.sleep, monotonic=lambda: clock.mono)


def store(p: Paths) -> SqliteLiveRuns:
    return SqliteLiveRuns(p.db)


def rows(p: Paths) -> list[tuple]:
    db = sqlite3.connect(p.db)
    try:
        return db.execute(
            "SELECT run_id, mode, status, requester, warmup_from FROM live_runs"
        ).fetchall()
    finally:
        db.close()


def write_page(p: Paths, run_id: str, status: str = "running") -> None:
    """The run folder with a record of `status`, as the live process writes it."""
    folder = p.runs / run_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "record.json").write_text(json.dumps({"run_id": run_id, "status": status}))


def service_claims(p: Paths) -> Clock:
    """A clock whose first sleep is the `live` service claiming every starting run and
    writing its run folder."""

    def claim() -> None:
        s = store(p)
        for row in s.active():
            s.claim(row.run_id, NOW)
            write_page(p, row.run_id)
        s.close()

    return Clock(claim)


def running(p: Paths, n: int = 1, mode: str = "live") -> str:
    run_id = ulid(1_800_000_000_000 + n, bytes(10))
    s = store(p)
    s.create(
        run_id,
        mode=mode,
        config=json.loads(p.config.read_text()),
        name="eurusd_h1",
        requester="admin",
        warmup_from="2026-09-15",
        login=5012345,
        server="MetaQuotes-Demo",
        seed=0,
        now=NOW,
    )
    s.claim(run_id, NOW)
    s.close()
    return run_id


def test_ac_1_start_creates_a_running_run_and_prints_id_and_link(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt(service_claims(paths), "start", str(paths.config), "--mode", "live") == 0
    [(run_id, mode, status, requester, warmup)] = rows(paths)
    assert (mode, status, requester, warmup) == ("live", "running", "admin", "2026-09-15")
    out = capsys.readouterr().out
    assert f"run: {run_id}\n" in out
    assert f"link: http://localhost:8000/runs/{run_id}\n" in out


def test_start_ac_5_a_run_still_starting_prints_its_id_and_the_note_and_exits_0(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    def claim() -> None:
        s = store(paths)
        for row in s.active():
            s.claim(row.run_id, NOW)  # taken, but no folder yet
        s.close()

    clock = Clock(claim)
    assert bt(clock, "start", str(paths.config), "--mode", "live") == 0
    [(run_id, _, status, _, _)] = rows(paths)
    out = capsys.readouterr().out
    assert status == "running" and f"run: {run_id}\n" in out
    assert "still starting" in out and "link:" not in out
    assert 60 <= clock.slept < 63  # the 0.5 s polls of the take, then the 60 s wait


def test_start_ac_5_the_link_waits_for_the_run_folder(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[int] = []

    def claim() -> None:
        s = store(paths)
        for row in s.active():
            s.claim(row.run_id, NOW)
            calls.append(1)
            if len(calls) > 3:  # the folder appears three polls after the take
                write_page(paths, row.run_id)
        s.close()

    assert bt(Clock(claim), "start", str(paths.config), "--mode", "live") == 0
    assert "link: http://localhost:8000/runs/" in capsys.readouterr().out


def test_start_ac_7_a_run_that_failed_after_the_take_prints_the_error_and_exits_1(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail() -> None:
        s = store(paths)
        for row in s.active():
            s.claim(row.run_id, NOW)
            s.finish(row.run_id, "failed", "no broker profile", NOW)
        s.close()

    assert bt(Clock(fail), "start", str(paths.config), "--mode", "live") == 1
    [(run_id, _, status, _, _)] = rows(paths)
    err = capsys.readouterr().err
    assert status == "failed" and run_id in err and "no broker profile" in err


def test_start_ac_7_a_refused_run_whose_failed_folder_comes_before_its_row_exits_1(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    # live-start AC-6: the refused run's folder and index row are written before its row ends
    def refuse() -> None:
        s = store(paths)
        for row in s.active():
            s.claim(row.run_id, NOW)
            write_page(paths, row.run_id, "failed")
            if clock.slept >= 2:
                s.finish(row.run_id, "failed", "no broker profile", NOW)
        s.close()

    clock = Clock(refuse)
    assert bt(clock, "start", str(paths.config), "--mode", "live") == 1
    [(run_id, _, status, _, _)] = rows(paths)
    out, err = capsys.readouterr()
    assert status == "failed" and run_id in err and "no broker profile" in err
    assert "link:" not in out and 2 <= clock.slept < 3


def test_ac_1_a_signal_run_takes_from(paths: Paths) -> None:
    clock = service_claims(paths)
    assert bt(clock, "start", str(paths.config), "--mode", "signal", "--from", "2026-12-01") == 0
    [(_, mode, status, _, warmup)] = rows(paths)
    assert (mode, status, warmup) == ("signal", "running", "2026-12-01")


def test_events_ac_14_signals_flag_is_stored_on_the_row_and_kept_by_a_resume(
    paths: Paths,
) -> None:
    from backtester.entrypoints.live import state_from_row

    clock = service_claims(paths)
    assert bt(clock, "start", str(paths.config), "--mode", "live", "--signals") == 0
    s = store(paths)
    [row] = s.active()
    assert row.signals is True and state_from_row(row, None).request.signals is True
    s.close()
    clock = service_claims(paths)
    assert bt(clock, "start", str(paths.config), "--mode", "live") == 0
    s = store(paths)
    plain = [r for r in s.active() if r.run_id != row.run_id]
    assert [r.signals for r in plain] == [False]
    s.close()


def test_events_ac_15_a_signal_run_sends_with_or_without_the_flag(paths: Paths) -> None:
    clock = service_claims(paths)
    assert bt(clock, "start", str(paths.config), "--mode", "signal") == 0
    s = store(paths)
    [row] = s.active()
    assert (row.mode, row.signals) == ("signal", False)  # the run sends by its mode (D-2)
    s.close()


@pytest.mark.parametrize("content", [None, "{not json", '{"type": "sample_ma_cross"}'])
def test_ac_2_a_bad_config_exits_1_naming_the_path_and_creates_no_run(
    paths: Paths, capsys: pytest.CaptureFixture[str], content: str | None
) -> None:
    path = paths.root / "bad.json"
    if content is not None:
        path.write_text(content)
    assert bt(Clock(), "start", str(path), "--mode", "live") == 1
    assert str(path) in capsys.readouterr().err
    assert rows(paths) == []


BAD_COSTS = [
    None,
    {"spread_points": -1},
    {"spread_points": "abc"},
    {"spread_points": 1, "min_spread_points": 5},
]


def costs_config(p: Paths, costs: dict | None) -> str:
    """The test config with `costs` (left out when None), written beside it; its path."""
    data = json.loads(p.config.read_text())
    data.pop("costs")
    if costs is not None:
        data["costs"] = costs
    path = p.root / "odd_costs.json"
    path.write_text(json.dumps(data))
    return str(path)


@pytest.mark.parametrize("costs", [*BAD_COSTS, {"spread_points": 10}])
def test_ac_48_ac_49_a_live_start_ignores_the_costs_and_stores_none(
    paths: Paths, costs: dict | None
) -> None:
    from backtester.entrypoints.live import state_from_row

    assert bt(service_claims(paths), "start", costs_config(paths, costs), "--mode", "live") == 0
    s = store(paths)
    [row] = s.active()
    s.close()
    assert (row.mode, row.status) == ("live", "running")
    assert "costs" not in row.config
    assert row.config["params"] == {"fast": 2, "slow": 5}
    # the live service reads the row, and its resume, without the costs (AC-49)
    assert state_from_row(row, None).request.mode == "live"


@pytest.mark.parametrize("costs", BAD_COSTS)
def test_ac_50_a_signal_start_with_bad_costs_exits_1_naming_them(
    paths: Paths, capsys: pytest.CaptureFixture[str], costs: dict | None
) -> None:
    path = costs_config(paths, costs)
    assert bt(Clock(), "start", path, "--mode", "signal") == 1
    err = capsys.readouterr().err
    assert path in err and "costs" in err
    assert rows(paths) == []


def test_ac_48_a_live_start_still_checks_every_other_field(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    data = json.loads(paths.config.read_text()) | {"costs": {"spread_points": -1}}
    data["params"] = {"fast": "x"}
    path = paths.root / "bad_params.json"
    path.write_text(json.dumps(data))
    assert bt(Clock(), "start", str(path), "--mode", "live") == 1
    assert "params" in capsys.readouterr().err
    assert rows(paths) == []


def test_ac_3_the_cli_shows_the_refusal_of_a_non_demo_account(
    paths: Paths, bridge: RunningBridge, capsys: pytest.CaptureFixture[str]
) -> None:
    bridge.fake.trade_mode = 2
    assert bt(Clock(), "start", str(paths.config), "--mode", "live") == 1
    assert "not a demo account" in capsys.readouterr().err
    assert rows(paths) == []


def test_ac_8_a_service_that_does_not_take_the_run_abandons_it_after_30_s(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = Clock()
    assert bt(clock, "start", str(paths.config), "--mode", "live") == 1
    assert "live service is not running" in capsys.readouterr().err
    assert 30 <= clock.slept < 31
    [(run_id, _, status, _, _)] = rows(paths)
    assert status == "abandoned"
    s = store(paths)
    assert s.claim(run_id, NOW) is False  # the run never starts
    s.close()


@pytest.mark.parametrize(
    "value", ["2026-12-14", "2027-01-01", "2026-13-01", "yesterday", "20261201"]
)
def test_ac_9_from_must_be_a_date_before_the_start(
    paths: Paths, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    assert bt(Clock(), "start", str(paths.config), "--mode", "live", "--from", value) == 1
    assert "--from" in capsys.readouterr().err
    assert rows(paths) == []


def test_ac_31_stop_names_an_id_that_is_no_run_or_not_running(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt(Clock(), "stop", MISSING_ID) == 1
    assert MISSING_ID in capsys.readouterr().err
    assert bt(Clock(), "stop", "../etc") == 1
    assert "../etc" in capsys.readouterr().err
    run_id = running(paths)
    s = store(paths)
    s.finish(run_id, "stopped", None, NOW)
    s.close()
    assert bt(Clock(), "stop", run_id) == 1
    err = capsys.readouterr().err
    assert run_id in err and "stopped" in err


def end_the_run(p: Paths, run_id: str, status: str = "stopped") -> Clock:
    """A clock whose first sleep is the service taking the stop request and ending the run."""

    def take() -> None:
        s = store(p)
        s.stop_taken(run_id, NOW)
        s.finish(run_id, status, "boom" if status == "failed" else None, NOW)
        s.close()

    return Clock(take)


def test_ac_30_stop_asks_and_waits_for_the_end_and_exits_0(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id = running(paths, mode="signal")
    assert bt(end_the_run(paths, run_id), "stop", run_id, "--keep-positions") == 0
    assert f"run {run_id} stopped" in capsys.readouterr().out
    s = store(paths)
    assert s.get(run_id).keep_positions is True
    s.close()


def test_ac_32_a_run_that_ended_failed_exits_1(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id = running(paths)
    assert bt(end_the_run(paths, run_id, "failed"), "stop", run_id) == 1
    assert "boom" in capsys.readouterr().err


def test_ac_53_a_service_that_does_not_take_the_stop_keeps_the_request(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id = running(paths)
    clock = Clock()
    assert bt(clock, "stop", run_id) == 1
    assert "live service is not running" in capsys.readouterr().err
    assert 30 <= clock.slept < 31
    s = store(paths)
    assert s.stop_request(run_id) is not None
    assert s.get(run_id).status == "running"
    s.close()


def test_ac_34_list_prints_the_running_runs_or_says_there_are_none(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bt(Clock(), "list") == 0
    assert "no running" in capsys.readouterr().out
    a, b = running(paths, 1), running(paths, 2, "signal")
    s = store(paths)
    s.create(
        ulid(1_800_000_000_099, bytes(10)),
        mode="live",
        config={"type": "sample_ma_cross"},
        name="x",
        requester="admin",
        warmup_from="2026-09-15",
        login=1,
        server="s",
        seed=0,
        now=NOW,
    )  # starting, not listed
    s.close()
    assert bt(Clock(), "list") == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith(
        f"{a}  sample_ma_cross/eurusd_h1  live  admin  2026-12-14 09:00:00 +00:00"
    )
    assert lines[0].endswith(f"http://localhost:8000/runs/{a}")
    assert "signal" in lines[1] and lines[1].split()[0] == b


def test_ac_32_a_run_that_left_orders_on_mt5_exits_1_naming_them(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    """The run takes the stop, tries to close for 60 s, then seals: the wait covers all of it."""
    from backtester.adapters.storage.run_files import LiveRunFiles
    from backtester.domain.runs.log import LogRow

    run_id = running(paths)
    left = (
        "Left open on MT5: position 5: buy 0.1 lots opened at 1.1, stop loss none, take profit "
        "none; not closed: MT5 10018: Market closed"
    )
    files = LiveRunFiles(paths.runs)
    files.create(run_id, {})
    files.update(
        run_id, record={}, metrics={}, trades=[], bars={}, elements=[], orders=[], signals=[],
        equity=[], log=[LogRow(NOW, "warning", "execution", left, None, None, None)],
    )  # fmt: skip
    steps: list[str] = []

    def service() -> None:
        if not steps:
            steps.append("taken")
            s = store(paths)
            s.stop_taken(run_id, NOW)
            s.close()
        elif len(steps) == 1 and clock.mono >= 62:  # 60 s of tries, then the seal
            steps.append("ended")
            s = store(paths)
            s.finish(run_id, "stopped", None, NOW)
            s.close()

    clock = Clock(service)
    assert bt(clock, "stop", run_id) == 1
    err = capsys.readouterr().err
    assert "left on MT5" in err and "not closed: MT5 10018: Market closed" in err
    assert steps == ["taken", "ended"]


def test_ac_32_a_run_that_could_not_read_mt5_at_its_stop_exits_1_saying_so(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    """The run never read its MT5 orders and positions within the 60 s, so it can't name them:
    its run log says so, and `bt live stop` reports that row."""
    from backtester.adapters.storage.run_files import LiveRunFiles
    from backtester.app.live import not_read_text
    from backtester.domain.runs.log import LogRow

    run_id = running(paths)
    files = LiveRunFiles(paths.runs)
    files.create(run_id, {})
    text = not_read_text("MT5 bridge timeout")
    files.update(
        run_id, record={}, metrics={}, trades=[], bars={}, elements=[], orders=[], signals=[],
        equity=[], log=[LogRow(NOW, "warning", "execution", text, None, None, None)],
    )  # fmt: skip
    steps: list[str] = []

    def service() -> None:
        s = store(paths)
        if not steps:
            steps.append("taken")
            s.stop_taken(run_id, NOW)
        elif len(steps) == 1:
            steps.append("ended")
            s.finish(run_id, "stopped", None, NOW)
        s.close()

    clock = Clock(service)
    assert bt(clock, "stop", run_id) == 1
    err = capsys.readouterr().err
    assert "left on MT5" in err and "were not read" in err and "MT5 bridge timeout" in err


def test_ac_32_bt_live_stop_waits_out_a_stop_on_a_bridge_that_does_not_answer(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    """After its 60 s the run starts no MT5 call, but one close and one read may still wait for
    their timeouts (10 s to connect, 30 s and 10 s to answer) before it seals."""
    from backtester.adapters.storage.run_files import LiveRunFiles
    from backtester.domain.runs.log import LogRow

    run_id = running(paths)
    left = "Left open on MT5: position 5: buy 0.1 lots; not closed: MT5 bridge timeout"
    files = LiveRunFiles(paths.runs)
    files.create(run_id, {})
    files.update(
        run_id, record={}, metrics={}, trades=[], bars={}, elements=[], orders=[], signals=[],
        equity=[], log=[LogRow(NOW, "warning", "execution", left, None, None, None)],
    )  # fmt: skip
    taken: list[float] = []

    def service() -> None:
        s = store(paths)
        if not taken:
            taken.append(clock.mono)
            s.stop_taken(run_id, NOW)
        elif clock.mono - taken[0] >= 60 + 10 + 30 + 10 + 10:
            s.finish(run_id, "stopped", None, NOW)
        s.close()

    clock = Clock(service)
    assert bt(clock, "stop", run_id) == 1
    err = capsys.readouterr().err
    assert "left on MT5" in err and "not closed: MT5 bridge timeout" in err


def test_ac_32_bt_live_stop_waits_out_a_close_and_its_read_begun_before_the_deadline(
    paths: Paths, capsys: pytest.CaptureFixture[str]
) -> None:
    """A close begun just before the 60 s may take 10 s to connect and 30 s to answer; the read
    after it makes three calls of 10 s to connect and 10 s to answer each."""
    from backtester.adapters.storage.run_files import LiveRunFiles
    from backtester.domain.runs.log import LogRow

    run_id = running(paths)
    left = "Left open on MT5: position 5: buy 0.1 lots; not closed: MT5 bridge timeout"
    files = LiveRunFiles(paths.runs)
    files.create(run_id, {})
    files.update(
        run_id, record={}, metrics={}, trades=[], bars={}, elements=[], orders=[], signals=[],
        equity=[], log=[LogRow(NOW, "warning", "execution", left, None, None, None)],
    )  # fmt: skip
    taken: list[float] = []

    def service() -> None:
        s = store(paths)
        if not taken:
            taken.append(clock.mono)
            s.stop_taken(run_id, NOW)
        elif clock.mono - taken[0] >= 60 + (10 + 30) + 3 * (10 + 10) + 10:
            s.finish(run_id, "stopped", None, NOW)
        s.close()

    clock = Clock(service)
    assert bt(clock, "stop", run_id) == 1
    assert "not closed: MT5 bridge timeout" in capsys.readouterr().err
