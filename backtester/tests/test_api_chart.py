"""The chart endpoint by range (B2-run-viewer AC-9–AC-15, D-1)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from api_server import api_client
from big_run import FIVE_YEARS_M1, METRICS, record, write_big_run
from fastapi.testclient import TestClient
from test_api_runs import BARS, BROKERS, FULL, QUALITY, T_S, free_port, vm_hwm_kib, write_runs

from backtester.adapters.storage.run_files import RunFiles
from backtester.domain.market.bars import BarBuilder
from backtester.domain.market.broker import Bar, ServerTimeRule, to_ms
from backtester.domain.market.timeframe import Timeframe
from backtester.domain.strategy.elements import ElementRow

RUN = "01JFZ0000000000000000000CH"
UNKNOWN = "01JFZ0000000000000000000CJ"
MIN = timedelta(minutes=1)
START = datetime(2025, 3, 3, 9, tzinfo=UTC)  # a Monday
START_S = int(START.timestamp())
CHART_ELEMENTS = [
    {"name": "Zone", "kind": "zone"},
    {"name": "SMA", "kind": "line"},
    {"name": "Roll", "kind": "marker"},
    {"name": "Lvl", "kind": "level"},
]


def bars(start: datetime, minutes: list[int]) -> list[Bar]:
    """One bar per listed minute; open `1 + m/1000`, high +0.5, low -0.5, close `open + 0.25`."""
    return [
        Bar(start + m * MIN, 1 + m / 1000, 1.5 + m / 1000, 0.5, 1.25 + m / 1000, 1, 0)
        for m in minutes
    ]


def write_run(
    root: Path,
    run_id: str,
    rows: list[Bar],
    elements: list[ElementRow],
    profile: str = "metaquotes-demo",
) -> None:
    rec = record(run_id, len(rows))
    rec["chart_elements"] = CHART_ELEMENTS
    rec["broker_profile"] = {"id": profile, "sha256": "a" * 64}
    rec["bars"]["first_utc"] = rows[0].time_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    rec["period"]["start_utc"] = rec["bars"]["first_utc"]
    rec["period"]["end_utc"] = (rows[-1].time_utc + MIN).strftime("%Y-%m-%dT%H:%M:%SZ")
    RunFiles(root).write(run_id, rec, METRICS, [], {Timeframe.M1: rows}, elements, QUALITY, [], [])


def step(m: int, start: datetime = START) -> datetime:
    """The step time of the M1 bar `m` minutes after `start`: its close (B1-strategy-sdk AC-41)."""
    return start + (m + 1) * MIN


ELEMENTS = [
    ElementRow("Zone", "zone", step(2), "used", low=1.0, high=1.1),
    ElementRow("Zone", "zone", step(3), "used", low=1.2, high=1.3),
    ElementRow("Roll", "marker", step(2), "used", value=1.05, text="a"),
    ElementRow("Roll", "marker", step(3), "used", value=1.06, text="b"),
    ElementRow("SMA", "line", step(2), "used", value=1.01),
    ElementRow("SMA", "line", step(2), "final", value=1.02),
    ElementRow("SMA", "line", step(3), "used", value=1.03),
    ElementRow("SMA", "line", step(3), "final"),  # a removed final value
    ElementRow("Lvl", "level", step(6), "used", value=1.5),
]


@pytest.fixture
def api(tmp_path: Path) -> TestClient:
    root = tmp_path / "runs"
    write_run(root, RUN, bars(START, list(range(10))), ELEMENTS)
    write_run(root, UNKNOWN, bars(START, list(range(10))), ELEMENTS, profile="no-such-broker")
    return api_client(
        bridge_url=f"http://127.0.0.1:{free_port()}", brokers_dir=BROKERS, runs_dir=root
    )


def chart(api: TestClient, run: str = RUN, **params: int) -> dict:
    r = api.get(f"/api/v1/runs/{run}/chart", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_chart_lowest_timeframe_gives_stored_bars_in_range_and_elements_by_kind(
    api: TestClient,
) -> None:
    body = chart(api, **{"from": START_S + 120, "to": START_S + 5 * 60})
    assert (body["timeframe"], body["from"], body["to"]) == ("M1", START_S + 120, START_S + 300)
    assert body["bars"] == {  # minutes 2, 3 and 4: the range is half open
        "time": [START_S + 120, START_S + 180, START_S + 240],
        "open": [1.002, 1.003, 1.004],
        "high": [1.502, 1.503, 1.504],
        "low": [0.5, 0.5, 0.5],
        "close": [1.252, 1.253, 1.254],
    }
    # Elements come in declaration order; each time is the step time minus one M1 bar.
    by_name = {e["name"]: e for e in body["elements"]}
    assert [e["name"] for e in body["elements"]] == ["Zone", "SMA", "Roll", "Lvl"]
    assert [e["kind"] for e in body["elements"]] == ["zone", "line", "marker", "level"]
    t2, t3 = START_S + 120, START_S + 180
    assert by_name["Zone"]["used"] == {"time": [t2, t3], "low": [1.0, 1.2], "high": [1.1, 1.3]}
    assert by_name["Zone"]["final"] == {"time": [], "low": [], "high": []}
    assert by_name["Zone"]["has_final"] is False
    assert by_name["Roll"]["used"] == {"time": [t2, t3], "value": [1.05, 1.06], "text": ["a", "b"]}
    assert by_name["SMA"]["used"] == {"time": [t2, t3], "value": [1.01, 1.03]}
    assert by_name["SMA"]["final"] == {"time": [t2, t3], "value": [1.02, None]}
    assert by_name["SMA"]["has_final"] is True
    assert by_name["Lvl"]["used"] == {"time": [], "value": []}  # its value is at minute 6


def test_chart_default_range_is_the_first_bar_to_the_end_of_the_period(api: TestClient) -> None:
    body = chart(api)
    assert (body["timeframe"], body["from"], body["to"]) == ("M1", START_S, START_S + 600)
    assert len(body["bars"]["time"]) == 10
    only_from = chart(api, **{"from": START_S + 300})
    assert (only_from["from"], only_from["to"]) == (START_S + 300, START_S + 600)
    assert len(only_from["bars"]["time"]) == 5
    assert chart(api, to=START_S + 60)["bars"]["time"] == [START_S]


@pytest.mark.parametrize("lo, hi", [(100, 100), (200, 100)])
def test_chart_bad_range_is_422(api: TestClient, lo: int, hi: int) -> None:
    r = api.get(f"/api/v1/runs/{RUN}/chart", params={"from": lo, "to": hi})
    assert r.status_code == 422
    assert r.json() == {"detail": f"bad range: {lo}–{hi}"}


def test_chart_too_long_range_is_422_past_d1(api: TestClient) -> None:
    span = 20_000 * 86400
    ok = api.get(f"/api/v1/runs/{RUN}/chart", params={"from": 0, "to": span})
    assert ok.status_code == 200 and ok.json()["timeframe"] == "D1"
    r = api.get(f"/api/v1/runs/{RUN}/chart", params={"from": 0, "to": span + 1})
    assert r.status_code == 422
    assert r.json() == {"detail": f"range too long for one chart: 0–{span + 1}"}


def test_chart_timeframe_follows_the_span_and_builds_m5_bars_from_the_lowest(
    api: TestClient,
) -> None:
    # 20,001 minutes is one over the lowest timeframe's limit: M5. Bars of minutes 0-4 and 5-9.
    body = chart(api, **{"from": START_S, "to": START_S + 20_001 * 60})
    assert body["timeframe"] == "M5"
    assert body["bars"] == {
        "time": [START_S, START_S + 300],
        "open": [1.0, 1.005],
        "high": [1.504, 1.509],
        "low": [0.5, 0.5],
        "close": [1.254, 1.259],
    }
    by_name = {e["name"]: e for e in body["elements"]}
    # Minutes 2 and 3 fall in the first bar: lines keep the last value, a marker keeps both.
    assert by_name["Zone"]["used"] == {"time": [START_S], "low": [1.2], "high": [1.3]}
    assert by_name["SMA"]["used"] == {"time": [START_S], "value": [1.03]}
    assert by_name["SMA"]["final"] == {"time": [START_S], "value": [None]}
    assert by_name["Roll"]["used"] == {
        "time": [START_S, START_S], "value": [1.05, 1.06], "text": ["a", "b"],
    }  # fmt: skip
    assert by_name["Lvl"]["used"] == {"time": [START_S + 300], "value": [1.5]}


def test_chart_d1_bars_open_at_server_midnight_across_a_dst_change(tmp_path: Path) -> None:
    # Europe/Athens clocks jump at 01:00 UTC on 2025-03-30: the server day of the 30th opens at
    # 22:00 UTC on the 29th (+2 h) and the 31st's at 21:00 UTC on the 30th (+3 h).
    first = datetime(2025, 3, 29, 22, 30, tzinfo=UTC)
    rows = [
        Bar(first + timedelta(hours=h), 1.0 + h, 2.0 + h, 0.5, 1.5 + h, 1, 0) for h in range(30)
    ]
    root = tmp_path / "runs"
    write_run(root, RUN, rows, [])
    client = api_client(
        bridge_url=f"http://127.0.0.1:{free_port()}", brokers_dir=BROKERS, runs_dir=root
    )
    start = int(datetime(2025, 3, 29, tzinfo=UTC).timestamp())
    body = chart(client, **{"from": start, "to": start + 3334 * 86400})
    assert body["timeframe"] == "D1"
    day_a = int(datetime(2025, 3, 29, 22, tzinfo=UTC).timestamp())
    day_b = int(datetime(2025, 3, 30, 21, tzinfo=UTC).timestamp())
    # Hours 0-22 (to 20:30 UTC on the 30th) are the first day, hours 23-29 the second.
    assert body["bars"] == {
        "time": [day_a, day_b],
        "open": [1.0, 24.0],
        "high": [24.0, 31.0],
        "low": [0.5, 0.5],
        "close": [23.5, 31.5 - 1.0],
    }


def test_chart_build_equals_bar_builder_through_the_api(tmp_path: Path) -> None:
    # Dense M1 bars across the 2025-03-30 change, charted as M5 and as H1.
    first = datetime(2025, 3, 29, 23, tzinfo=UTC)
    minutes = [m for m in range(0, 480) if m % 7 != 3]
    rows = bars(first, minutes)
    root = tmp_path / "runs"
    write_run(root, RUN, rows, [])
    client = api_client(
        bridge_url=f"http://127.0.0.1:{free_port()}", brokers_dir=BROKERS, runs_dir=root
    )
    rule = ServerTimeRule(zone="Europe/Athens")
    lo = int(first.timestamp())
    for tf, span in ((Timeframe.M5, 20_001 * 60), (Timeframe.H1, 20_000 * 1800 + 1)):
        builder = BarBuilder(tf, rule)
        builder.add(rows)
        want = [b for b in builder.bars() if to_ms(b.time_utc) // 1000 >= lo]
        got = chart(client, **{"from": lo, "to": lo + span})
        assert got["timeframe"] == str(tf)
        assert got["bars"]["time"] == [to_ms(b.time_utc) // 1000 for b in want]
        assert got["bars"]["open"] == [b.open for b in want]
        assert got["bars"]["high"] == [b.high for b in want]
        assert got["bars"]["low"] == [b.low for b in want]
        assert got["bars"]["close"] == [b.close for b in want]


def test_chart_above_the_lowest_timeframe_needs_the_run_broker_profile(api: TestClient) -> None:
    ok = api.get(f"/api/v1/runs/{UNKNOWN}/chart", params={"from": START_S, "to": START_S + 600})
    assert ok.status_code == 200
    r = api.get(
        f"/api/v1/runs/{UNKNOWN}/chart", params={"from": START_S, "to": START_S + 20_001 * 60}
    )
    assert r.status_code == 503
    assert r.json() == {"detail": "no broker profile no-such-broker"}


def test_chart_range_must_be_integers(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{RUN}/chart", params={"from": "x"})
    assert r.status_code == 422


WEEK = 7 * 86400
DAY = 86400


def serve(root: Path, tmp_path: Path):  # noqa: ANN201
    port = free_port()
    env = os.environ | {
        "BT_RUNS_DIR": str(root),
        "BT_BROKERS_DIR": str(BROKERS),
        "BT_DB_PATH": str(tmp_path / "none.sqlite3"),
        "MT5_BRIDGE_URL": f"http://127.0.0.1:{free_port()}",
    }
    cmd = [sys.executable, "-m", "uvicorn", "--factory", "backtester.entrypoints.api:create_app"]
    cmd += ["--host", "127.0.0.1", "--port", str(port), "--no-access-log"]
    log = (tmp_path / "uvicorn.log").open("w")
    proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
    return proc, port, log


@pytest.mark.slow
@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="needs Linux /proc")
def test_api_serves_any_range_of_a_5_year_run_within_300_mib_and_1_s(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    big = "01JFZ00000000000000000B1G0"
    write_big_run(root, big, bars=FIVE_YEARS_M1, elements=FIVE_YEARS_M1)
    proc, port, log = serve(root, tmp_path)
    first = int(datetime(2021, 1, 4, tzinfo=UTC).timestamp())
    span = (FIVE_YEARS_M1 - 1) * 60
    try:
        end = time.monotonic() + 30
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=60) as c:
            while True:
                try:
                    c.get("/api/v1/runs/" + RUN)
                    break
                except httpx.TransportError:
                    if time.monotonic() > end or proc.poll() is not None:
                        raise
                    time.sleep(0.1)
            cases = {
                "whole": ({}, "H4"),
                # What the UI sends first: the whole period, one visible width either side (AC-27)
                "ui": ({"from": first - span, "to": first + 2 * span}, "D1"),
                "week": ({"from": first + 30 * DAY, "to": first + 30 * DAY + WEEK}, "M1"),
                "day": ({"from": first + 400 * DAY, "to": first + 401 * DAY}, "M1"),
            }
            for _ in range(2):
                for name, (params, tf) in cases.items():
                    t0 = time.monotonic()
                    r = c.get(f"/api/v1/runs/{big}/chart", params=params)
                    took = time.monotonic() - t0
                    assert r.status_code == 200, r.text
                    body = r.json()
                    assert body["timeframe"] == tf, name
                    assert 0 < len(body["bars"]["time"]) <= 20_000, name
                    assert took < 1.0, (name, took)
        assert vm_hwm_kib(proc.pid) < 300 * 1024
    finally:
        proc.terminate()
        proc.wait(15)
        log.close()


def test_chart_older_run_gives_line_elements_with_used_values_only(tmp_path: Path) -> None:
    """AC-14: a run stored before B1-strategy-sdk (`test_api_runs.write_old_run`)."""
    write_runs(tmp_path / "runs")
    bridge_url = f"http://127.0.0.1:{free_port()}"
    old = api_client(bridge_url=bridge_url, brokers_dir=BROKERS, runs_dir=tmp_path / "runs")
    r = old.get(f"/api/v1/runs/{FULL}/chart")
    assert r.status_code == 200
    none = {"time": [], "value": []}
    assert r.json() == {
        "timeframe": "H1",
        "from": T_S,  # the first bar's open, then the end of the period (AC-12)
        "to": T_S + 13 * 3600,
        "bars": {
            "time": [T_S + 3600 * i for i in range(6)],
            "open": [b.open for b in BARS],
            "high": [b.high for b in BARS],
            "low": [1.07] * 6,
            "close": [1.085] * 6,
        },
        "elements": [
            {"name": "SMA 2", "kind": "line", "has_final": False,
             "used": {"time": [T_S + 3600, T_S + 7200], "value": [1.0805, 1.0815]}, "final": none},
            {"name": "SMA 3", "kind": "line", "has_final": False,
             "used": {"time": [T_S + 7200, T_S + 10800], "value": [1.081, 1.082]}, "final": none},
        ],
    }  # fmt: skip
    assert T_S == 1740992400


def test_chart_older_run_lists_an_element_without_values_in_range(tmp_path: Path) -> None:
    """AC-14: "SMA 3" of the older run has its first value at T_S + 7200, outside the range, and
    is still listed, so its legend row stays while panning."""
    write_runs(tmp_path / "runs")
    bridge_url = f"http://127.0.0.1:{free_port()}"
    old = api_client(bridge_url=bridge_url, brokers_dir=BROKERS, runs_dir=tmp_path / "runs")
    r = old.get(f"/api/v1/runs/{FULL}/chart", params={"from": T_S, "to": T_S + 7200})
    assert r.status_code == 200
    none = {"time": [], "value": []}
    assert r.json()["elements"] == [
        {"name": "SMA 2", "kind": "line", "has_final": False,
         "used": {"time": [T_S + 3600], "value": [1.0805]}, "final": none},
        {"name": "SMA 3", "kind": "line", "has_final": False, "used": none, "final": none},
    ]  # fmt: skip
