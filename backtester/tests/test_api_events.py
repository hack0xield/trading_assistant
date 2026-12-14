"""`GET /api/v1/events` (B4-api AC-24, AC-26, AC-27, AC-29, 6.7)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from api_server import api_client

from backtester.adapters.storage.jobs import SqliteJobs
from backtester.domain.jobs.jobs import JobStatus, NewJob

T0 = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
OPENAPI = Path(__file__).resolve().parent.parent / "web" / "openapi.json"


def make(store: SqliteJobs, job_id: str, seed: int) -> None:
    new = NewJob(job_id, "t", "n", {"a": 1}, "2025-01-01", "2025-12-31", seed, False, "tg-1", T0)
    store.submit(new, None, T0)


def test_feed_pages_filters_refusals_and_retention(tmp_path: Path) -> None:
    db = tmp_path / "db" / "catalog.sqlite"
    store = SqliteJobs(db)
    for i in range(1, 6):
        make(store, f"J{i}", i)
    store.cancel("J1", T0 + timedelta(seconds=1))
    store.claim_next(T0, 1)  # J2
    store.finish("J2", JobStatus.FAILED, T0 + timedelta(seconds=2), error_code="e", error="a\x1bb")
    store.cancel("J3", T0 + timedelta(seconds=3))
    store.cancel("J4", T0 + timedelta(seconds=4))
    store.cancel("J5", T0 + timedelta(seconds=5))
    store.close()
    client = api_client(db_path=db)

    # AC-24, AC-26: oldest first, the envelope, the last ID.
    body = client.get("/api/v1/events").json()
    assert [e["event_id"] for e in body["events"]] == [1, 2, 3, 4, 5]
    assert body["last_event_id"] == 5
    assert body["events"][1] == {
        "event_id": 2, "type": "job.finished", "time_utc": "2026-12-12T10:00:02Z",
        "job_id": "J2", "run_id": None, "requester": "tg-1",
        "data": {
            "status": "failed", "link": None, "reused": False,
            "error_code": "e", "error": "a\\x1bb",
        },
    }  # fmt: skip

    # Paging: `after`, `limit`, and `after` returned when nothing is newer.
    page = client.get("/api/v1/events", params={"after": 1, "limit": 2}).json()
    assert [e["event_id"] for e in page["events"]] == [2, 3] and page["last_event_id"] == 3
    empty = client.get("/api/v1/events", params={"after": 5}).json()
    assert empty == {"events": [], "last_event_id": 5}
    past = client.get("/api/v1/events", params={"after": 99}).json()
    assert past == {"events": [], "last_event_id": 99}

    # Type filter, repeatable; an unknown type is an empty page, not an error (6.7).
    only = client.get("/api/v1/events", params={"type": ["trade_signal"], "after": 0}).json()
    assert only == {"events": [], "last_event_id": 0}
    both = client.get("/api/v1/events", params=[("type", "trade_signal"), ("type", "job.finished")])
    assert len(both.json()["events"]) == 5

    # AC-27: each refusal names its parameter.
    for params, name in (
        ({"after": "-1"}, "after"),
        ({"after": "x"}, "after"),
        ({"type": "Bad Type"}, "type"),
        ({"type": "a" * 65}, "type"),
        ({"limit": "0"}, "limit"),
        ({"limit": "201"}, "limit"),
    ):
        r = client.get("/api/v1/events", params=params)
        assert r.status_code == 422, params
        assert r.json()["detail"].startswith(name + ": "), r.json()

    # AC-29: after a delete, `after` below the oldest kept answers from the oldest kept.
    store = SqliteJobs(db)
    assert store.delete_events_before(T0 + timedelta(seconds=3)) == 2
    store.close()
    kept = client.get("/api/v1/events", params={"after": 0}).json()
    assert [e["event_id"] for e in kept["events"]] == [3, 4, 5]


@pytest.fixture
def openapi() -> dict:
    """The app's schema as `web/openapi.json` holds it, which `test_openapi_schema.py` keeps equal
    to the app's: building it again costs 0.2 s."""
    return json.loads(OPENAPI.read_text(encoding="utf-8"))


def test_events_ac_24_the_feed_serves_signal_and_problem_events_and_says_how_long_it_keeps_them(
    openapi: dict,
) -> None:
    schema = openapi
    assert set(schema["webhooks"]) >= {"trade_signal", "strategy_signal", "live_run.problem"}
    doc = schema["paths"]["/api/v1/events"]["get"]["description"]
    assert "24 h" in doc and "30 days" in doc
    types = schema["components"]["schemas"]["EventOut"]["properties"]["data"]["description"]
    assert "`trade_signal`" in types and "`live_run.problem`" in types
