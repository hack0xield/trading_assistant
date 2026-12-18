"""The chart endpoint by range (B2-run-viewer AC-9–AC-15, D-1)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from api_server import api_client, unchanged
from big_run import (
    FIVE_YEARS_M1,
    METRICS,
    SPARSE,
    SPARSE_EVERY_DAYS,
    SPARSE_FIRST_DAY,
    record,
    sparse_value,
    write_big_run,
)
from big_run import START as BIG_START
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


DST_RUN = "01JFZ0000000000000000000DS"
DENSE_RUN = "01JFZ0000000000000000000BD"
EDGE_RUN = "01JFZ0000000000000000000ED"
SNAP_RUN = "01JFZ0000000000000000000E5"

# Europe/Athens clocks jump at 01:00 UTC on 2025-03-30: hourly bars from 22:30 UTC on the 29th.
DST_FIRST = datetime(2025, 3, 29, 22, 30, tzinfo=UTC)
DST_ROWS = [
    Bar(DST_FIRST + timedelta(hours=h), 1.0 + h, 2.0 + h, 0.5, 1.5 + h, 1, 0) for h in range(30)
]
# Dense M1 bars across the same change, every seventh minute missing.
DENSE_FIRST = datetime(2025, 3, 29, 23, tzinfo=UTC)
DENSE_ROWS = bars(DENSE_FIRST, [m for m in range(0, 480) if m % 7 != 3])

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


@pytest.fixture(scope="module")
def api(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    """One app over every run of the file's tests, which only read it (B6-test-speed AC-16)."""
    root = tmp_path_factory.mktemp("chart") / "runs"
    write_run(root, RUN, bars(START, list(range(10))), ELEMENTS)
    write_run(root, UNKNOWN, bars(START, list(range(10))), ELEMENTS, profile="no-such-broker")
    write_run(root, DST_RUN, DST_ROWS, [])
    write_run(root, DENSE_RUN, DENSE_ROWS, [])
    write_run(root, EDGE_RUN, bars(START, EDGE_MINUTES), EDGE_ELEMENTS)
    write_run(root, SNAP_RUN, bars(START, SNAP_MINUTES), SNAP_ELEMENTS)
    write_runs(root)  # the older runs of `test_api_runs`, `FULL` among them
    with unchanged(root.parent):
        yield api_client(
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


def test_chart_d1_bars_open_at_server_midnight_across_a_dst_change(api: TestClient) -> None:
    # The server day of the 30th opens at 22:00 UTC on the 29th (+2 h) and the 31st's at 21:00
    # UTC on the 30th (+3 h).
    start = int(datetime(2025, 3, 29, tzinfo=UTC).timestamp())
    body = chart(api, DST_RUN, **{"from": start, "to": start + 3334 * 86400})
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


def test_chart_build_equals_bar_builder_through_the_api(api: TestClient) -> None:
    # `DENSE_ROWS`, across the 2025-03-30 change, charted as M5 and as H1.
    rule = ServerTimeRule(zone="Europe/Athens")
    lo = int(DENSE_FIRST.timestamp())
    for tf, span in ((Timeframe.M5, 20_001 * 60), (Timeframe.H1, 20_000 * 1800 + 1)):
        builder = BarBuilder(tf, rule)
        builder.add(DENSE_ROWS)
        want = [b for b in builder.bars() if to_ms(b.time_utc) // 1000 >= lo]
        got = chart(api, DENSE_RUN, **{"from": lo, "to": lo + span})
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


# AC-95: values at the range's edges (D-8)

DAY_M = 1440
EDGE_FROM = 4 * DAY_M  # the range: minutes 5760-5769 after START
EDGE_ELEMENTS = [
    ElementRow("Zone", "zone", step(DAY_M), "used", low=1.0, high=1.1),  # 3 days before `from`
    ElementRow("Roll", "marker", step(DAY_M), "used", value=1.05, text="a"),
    ElementRow("SMA", "line", step(EDGE_FROM - 30), "used", value=1.01),
    ElementRow("SMA", "line", step(EDGE_FROM - 30), "final", value=1.02),
    ElementRow("SMA", "line", step(EDGE_FROM - 20), "used", value=1.03),
    ElementRow("SMA", "line", step(EDGE_FROM - 20), "final"),  # a removed final value
    ElementRow("SMA", "line", step(EDGE_FROM + 40), "used", value=1.04),
    ElementRow("SMA", "line", step(EDGE_FROM + 50), "used", value=1.05),
    ElementRow("Lvl", "level", step(EDGE_FROM + 5), "used", value=1.5),  # nothing before
    ElementRow("Lvl", "level", step(EDGE_FROM + 100), "used", value=1.6),
]


EDGE_MINUTES = sorted(set(range(0, 5 * DAY_M, 60)) | set(range(EDGE_FROM, EDGE_FROM + 10)))

# M5: `from` is 2 minutes into the bar of minutes 0-4, `to` 3 minutes into the bar of 20000-20004.
SNAP_MINUTES = list(range(10)) + list(range(20_000, 20_015))
SNAP_ELEMENTS = [
    ElementRow("SMA", "line", step(1), "used", value=1.01),
    ElementRow("SMA", "line", step(3), "used", value=1.03),  # after `from`, in bar 0
    ElementRow("SMA", "line", step(7), "used", value=1.07),
    ElementRow("SMA", "line", step(20_004), "used", value=1.2),  # after `to`, in bar 20000
    ElementRow("SMA", "line", step(20_006), "used", value=1.21),
    ElementRow("SMA", "line", step(20_008), "used", value=1.22),
    ElementRow("SMA", "line", step(20_012), "used", value=1.23),
]


def test_chart_edge_values_are_the_last_before_and_the_first_after_the_range(
    api: TestClient,
) -> None:
    lo = START_S + EDGE_FROM * 60
    body = chart(api, EDGE_RUN, **{"from": lo, "to": lo + 600})
    assert body["timeframe"] == "M1"
    by_name = {e["name"]: e for e in body["elements"]}
    none, empty_zone = {"time": [], "value": []}, {"time": [], "low": [], "high": []}
    # Set 3 days before `from`: found by the widening search; no final rows, none after.
    assert by_name["Zone"]["used"] == empty_zone
    assert by_name["Zone"]["before"] == {
        "used": {"time": [START_S + DAY_M * 60], "low": [1.0], "high": [1.1]},
        "final": empty_zone,
    }
    assert by_name["Zone"]["after"] == {"used": empty_zone, "final": empty_zone}
    # Values on both sides and none inside; the last final value before is a removed one.
    assert by_name["SMA"]["used"] == none and by_name["SMA"]["final"] == none
    assert by_name["SMA"]["before"] == {
        "used": {"time": [lo - 20 * 60], "value": [1.03]},
        "final": {"time": [lo - 20 * 60], "value": [None]},
    }
    assert by_name["SMA"]["after"] == {
        "used": {"time": [lo + 40 * 60], "value": [1.04]},
        "final": none,
    }
    # Nothing before: no row; the first value after `to`.
    assert by_name["Lvl"]["used"] == {"time": [lo + 300], "value": [1.5]}
    assert by_name["Lvl"]["before"] == {"used": none, "final": none}
    lvl_after = {"time": [lo + 100 * 60], "value": [1.6]}
    assert by_name["Lvl"]["after"] == {"used": lvl_after, "final": none}
    # A marker before `from` gets neither key.
    assert "before" not in by_name["Roll"] and "after" not in by_name["Roll"]
    assert by_name["Roll"]["used"] == {"time": [], "value": [], "text": []}


def test_chart_edge_values_snap_to_the_chart_bar_on_m5(api: TestClient) -> None:
    # Rows that snap to a bar opening before `from` are `before`, the last of that bar; `after`
    # is the last row of the first bar opening at or after `to` (`SNAP_ELEMENTS`).
    lo, hi = START_S + 120, START_S + 20_003 * 60
    body = chart(api, SNAP_RUN, **{"from": lo, "to": hi})
    assert body["timeframe"] == "M5"
    sma = next(e for e in body["elements"] if e["name"] == "SMA")
    assert sma["used"] == {"time": [START_S + 300, START_S + 20_000 * 60], "value": [1.07, 1.2]}
    assert sma["before"]["used"] == {"time": [START_S], "value": [1.03]}
    assert sma["after"]["used"] == {"time": [START_S + 20_005 * 60], "value": [1.22]}


WEEK = 7 * 86400
DAY = 86400


def serve(root: Path, tmp_path: Path):  # noqa: ANN201
    port = free_port()
    env = os.environ | {
        "BT_RUNS_DIR": str(root),
        "BT_BROKERS_DIR": str(BROKERS),
        "BT_DB_PATH": str(tmp_path / "none.sqlite3"),
        # Empty: the start-up warm-up thread would otherwise check the repo's price cache and
        # datasets beside the measured requests.
        "BT_CACHE_DIR": str(tmp_path / "price-cache"),
        "BT_DATASETS_DIR": str(tmp_path / "datasets"),
        "MT5_BRIDGE_URL": f"http://127.0.0.1:{free_port()}",
    }
    cmd = [sys.executable, "-m", "uvicorn", "--factory", "backtester.entrypoints.api:create_app"]
    cmd += ["--host", "127.0.0.1", "--port", str(port), "--no-access-log"]
    log = (tmp_path / "uvicorn.log").open("w")
    proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
    return proc, port, log


def assert_edges(body: dict, params: dict, before: int, after: int) -> None:
    """The dense `SMA 10` has its edge values one bar before `from` and at `to`; the sparse line
    its values `before` and `after` (`big_run.sparse_value`), with none inside."""
    lo, hi = params["from"], params["to"]
    by_name = {e["name"]: e for e in body["elements"]}
    assert by_name["SMA 10"]["before"]["used"]["time"] == [lo - 60]
    assert by_name["SMA 10"]["after"]["used"]["time"] == [hi]
    zigzag = by_name[SPARSE]
    assert zigzag["used"] == {"time": [], "value": []}
    first = int(BIG_START.timestamp())
    day = SPARSE_FIRST_DAY * DAY
    every = SPARSE_EVERY_DAYS * DAY
    assert zigzag["before"]["used"] == {
        "time": [first + day + before * every],
        "value": [sparse_value(before)],
    }
    assert zigzag["after"]["used"] == {
        "time": [first + day + after * every],
        "value": [sparse_value(after)],
    }


@pytest.mark.slow
@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="needs Linux /proc")
def test_api_serves_any_range_of_a_5_year_run_within_300_mib_and_1_s(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    big = "01JFZ00000000000000000B1G0"
    write_big_run(root, big, bars=FIVE_YEARS_M1, elements=FIVE_YEARS_M1, sparse=True)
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
            # The sparse line's values (days 15, 45, ... 375, 405, ...) around each range, as
            # (k before, k after): none of them falls inside (AC-95).
            sparse_edges = {"week": (0, 1), "day": (12, 13)}
            took: dict[str, list[float]] = {name: [] for name in cases}
            for _ in range(2):
                for name, (params, tf) in cases.items():
                    t0 = time.monotonic()
                    r = c.get(f"/api/v1/runs/{big}/chart", params=params)
                    took[name].append(time.monotonic() - t0)
                    assert r.status_code == 200, r.text
                    body = r.json()
                    assert body["timeframe"] == tf, name
                    assert 0 < len(body["bars"]["time"]) <= 20_000, name
                    if name in sparse_edges:
                        assert_edges(body, params, *sparse_edges[name])
        # The faster of two rounds: a pause the suite's own load puts in one request can't fail
        # the 1 s bound (B6-test-speed edge 6.5), a slow endpoint still does.
        assert all(min(t) < 1.0 for t in took.values()), took
        assert vm_hwm_kib(proc.pid) < 300 * 1024
    finally:
        proc.terminate()
        proc.wait(15)
        log.close()


def test_chart_older_run_gives_line_elements_with_used_values_only(api: TestClient) -> None:
    """AC-14: a run stored before B1-strategy-sdk (`test_api_runs.write_old_run`)."""
    r = api.get(f"/api/v1/runs/{FULL}/chart")
    assert r.status_code == 200
    none = {"time": [], "value": []}
    nothing = {"used": none, "final": none}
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
             "used": {"time": [T_S + 3600, T_S + 7200], "value": [1.0805, 1.0815]}, "final": none,
             "before": nothing, "after": nothing},
            {"name": "SMA 3", "kind": "line", "has_final": False,
             "used": {"time": [T_S + 7200, T_S + 10800], "value": [1.081, 1.082]}, "final": none,
             "before": nothing, "after": nothing},
        ],
    }  # fmt: skip


def test_chart_older_run_lists_an_element_without_values_in_range(api: TestClient) -> None:
    """AC-14: "SMA 3" of the older run has its first value at T_S + 7200, outside the range, and
    is still listed, so its legend row stays while panning."""
    r = api.get(f"/api/v1/runs/{FULL}/chart", params={"from": T_S, "to": T_S + 7200})
    assert r.status_code == 200
    none = {"time": [], "value": []}
    nothing = {"used": none, "final": none}
    # Their next values, at T_S + 7200, are the `after` values, `used` only (AC-95).
    assert r.json()["elements"] == [
        {"name": "SMA 2", "kind": "line", "has_final": False,
         "used": {"time": [T_S + 3600], "value": [1.0805]}, "final": none, "before": nothing,
         "after": {"used": {"time": [T_S + 7200], "value": [1.0815]}, "final": none}},
        {"name": "SMA 3", "kind": "line", "has_final": False, "used": none, "final": none,
         "before": nothing,
         "after": {"used": {"time": [T_S + 7200], "value": [1.081]}, "final": none}},
    ]  # fmt: skip
