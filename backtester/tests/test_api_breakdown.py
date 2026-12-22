"""`GET /api/v1/runs/{run_id}/breakdown` (B5-trade-breakdown AC-1, AC-10–AC-12, 6.8, 7.1).

The grouping itself is pinned in `test_breakdown.py`; these tests cover what the endpoint adds:
the stored trades it reads, the broker profile it looks up, and its answers on refusal.
"""

import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from api_server import api_client, unchanged
from big_run import write_big_run
from fastapi.testclient import TestClient
from test_api_runs import BROKERS, METRICS, QUALITY, TRADES, free_port, record

from backtester.adapters.storage.run_files import LiveRunFiles, RunFiles

RUN = "01JFZ0000000000000000002AB"
NO_PROFILE = "01JFZ0000000000000000002CD"  # a live run refused before its profile resolved
UNKNOWN = "01JFZ0000000000000000002EF"  # its record names a profile that isn't loaded
MISSING = "01JFZ0000000000000000002ZZ"
BIG = "01JFZ0000000000000000002GH"


def app(runs: Path) -> TestClient:
    url = f"http://127.0.0.1:{free_port()}"
    return api_client(bridge_url=url, brokers_dir=BROKERS, version="abc1234", runs_dir=runs)


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    root = tmp_path_factory.mktemp("breakdown") / "runs"
    files = RunFiles(root)
    files.write(RUN, record(RUN), METRICS, TRADES, {}, [], QUALITY, [], [])
    unknown = record(UNKNOWN)
    unknown["broker_profile"] = {"id": "no-such-broker", "sha256": "a" * 64}
    files.write(UNKNOWN, unknown, METRICS, TRADES, {}, [], QUALITY, [], [])
    refused = record(NO_PROFILE)
    del refused["broker_profile"]
    LiveRunFiles(root).create(NO_PROFILE, refused)
    with unchanged(root):
        yield root


@pytest.fixture(scope="module")
def api(runs: Path) -> TestClient:
    return app(runs)


def group(rows: list[dict], key: str, value: object) -> dict:
    return next({k: v for k, v in g.items() if k != key} for g in rows if g[key] == value)


ZERO = {"trades": 0, "wins": 0, "win_rate": None, "net_usd": 0.0, "profit_factor": None}


def test_ac1_answers_the_run_breakdown_in_broker_time(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{RUN}/breakdown")
    assert r.status_code == 200, r.text
    body = r.json()
    assert list(body) == [
        "run_id", "time_zone", "trades", "by_hour", "by_weekday", "by_session", "by_direction",
    ]  # fmt: skip
    assert body["run_id"] == RUN
    assert body["time_zone"] == {"zone": "Europe/Athens", "shift_hours": 0}
    assert body["trades"] == 2
    # TRADES: a long entered Mon 2025-03-03 10:00 UTC (+150), a short at 12:00 UTC (-100);
    # Athens is UTC+2 then, London on GMT, New York not yet on summer time (07:00 EST).
    win = {"trades": 1, "wins": 1, "win_rate": 1.0, "net_usd": 150.0, "profit_factor": None}
    loss = {"trades": 1, "wins": 0, "win_rate": 0.0, "net_usd": -100.0, "profit_factor": 0.0}
    assert group(body["by_hour"], "hour", 12) == win
    assert group(body["by_hour"], "hour", 14) == loss
    assert group(body["by_weekday"], "weekday", "mon") == {
        "trades": 2, "wins": 1, "win_rate": 0.5, "net_usd": 50.0, "profit_factor": 1.5,
    }  # fmt: skip
    assert group(body["by_session"], "session", "london") == group(
        body["by_weekday"], "weekday", "mon"
    )
    assert group(body["by_session"], "session", "new_york") == ZERO
    assert group(body["by_direction"], "direction", "long") == win
    assert group(body["by_direction"], "direction", "short") == loss


def test_ac1_ac9_run_with_no_broker_profile_has_null_zone_and_empty_groups(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{NO_PROFILE}/breakdown")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["time_zone"], body["trades"]) == (None, 0)
    assert [len(body[k]) for k in ("by_hour", "by_weekday", "by_session", "by_direction")] == [
        24, 7, 4, 2,
    ]  # fmt: skip
    assert body["by_session"][3] == {"session": "outside", **ZERO}


def test_ac10_unknown_or_malformed_run_id_is_404(api: TestClient) -> None:
    for run_id in (MISSING, "not-a-run", "01JFZ000000000000000000OIL"):
        r = api.get(f"/api/v1/runs/{run_id}/breakdown")
        assert r.status_code == 404, run_id


def test_ac11_broker_profile_not_loaded_is_503_naming_it(api: TestClient) -> None:
    r = api.get(f"/api/v1/runs/{UNKNOWN}/breakdown")
    assert r.status_code == 503
    assert r.json() == {"detail": "no broker profile no-such-broker"}


def test_ac12_a_request_changes_no_file_of_the_run_folder(api: TestClient, runs: Path) -> None:
    with unchanged(runs / RUN):
        assert api.get(f"/api/v1/runs/{RUN}/breakdown").status_code == 200


@pytest.mark.slow
def test_7_1_breakdown_of_100000_trades_within_2_s(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_big_run(runs, BIG, trades=100_000)
    client = app(runs)
    started = time.monotonic()
    r = client.get(f"/api/v1/runs/{BIG}/breakdown")
    took = time.monotonic() - started
    assert r.status_code == 200, r.text
    assert r.json()["trades"] == 100_000
    assert took < 2.0, took
