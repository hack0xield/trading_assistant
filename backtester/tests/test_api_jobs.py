"""The job endpoints (B4-jobs AC-1–AC-7, AC-24–AC-26, AC-28, AC-30–AC-33)."""

import json
import shutil
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from api_server import api_client
from fastapi.testclient import TestClient

from backtester.domain.jobs.jobs import request_sha256

SAMPLE = Path(__file__).resolve().parents[1] / "strategies" / "sample_ma_cross" / "eurusd_h1.json"
T0 = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
GOOD = {"strategy": "sample_ma_cross/eurusd_h1", "from": "2025-01-01", "to": "2025-12-31"}


class Clock:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> datetime:
        return self.t


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def configs(tmp_path: Path) -> Path:
    root = tmp_path / "strategies"
    (root / "sample_ma_cross").mkdir(parents=True)
    shutil.copy(SAMPLE, root / "sample_ma_cross" / "eurusd_h1.json")
    data = json.loads(SAMPLE.read_text())
    (root / "sample_ma_cross" / "with_period.json").write_text(
        json.dumps(data | {"period": {"from": "2025-03-01", "to": "2025-03-31"}})
    )
    return root


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "db" / "catalog.sqlite"


@pytest.fixture
def client(db: Path, configs: Path, clock: Clock) -> TestClient:
    return api_client(db_path=db, strategies_dir=configs, now=clock)


def count(db: Path) -> int:
    if not db.exists():
        return 0
    with sqlite3.connect(db) as c:
        return c.execute("SELECT count(*) FROM jobs").fetchone()[0]


def test_create_returns_201_with_every_key(client: TestClient) -> None:
    r = client.post("/api/v1/jobs", json=GOOD | {"seed": 3}, headers={"X-Requester": "bob"})
    assert r.status_code == 201
    body = r.json()
    assert len(body["job_id"]) == 26
    assert body == {
        "job_id": body["job_id"],
        "status": "queued",
        "strategy": "sample_ma_cross/eurusd_h1",
        "from": "2025-01-01",
        "to": "2025-12-31",
        "seed": 3,
        "accept_short_history": False,
        "requester": "bob",
        "created_utc": "2026-12-12T10:00:00Z",
        "started_utc": None,
        "finished_utc": None,
        "progress": None,
        "run_id": None,
        "link": None,
        "reused": False,
        "error_code": None,
        "error": None,
        "available_from": None,
    }
    assert client.get(f"/api/v1/jobs/{body['job_id']}").json() == body


def test_period_comes_from_the_config(client: TestClient) -> None:
    r = client.post("/api/v1/jobs", json={"strategy": "sample_ma_cross/with_period"})
    assert (r.status_code, r.json()["from"], r.json()["to"]) == (201, "2025-03-01", "2025-03-31")
    r = client.post(
        "/api/v1/jobs", json={"strategy": "sample_ma_cross/with_period", "to": "2025-04-02"}
    )
    assert (r.json()["from"], r.json()["to"]) == ("2025-03-01", "2025-04-02")


S = "sample_ma_cross/eurusd_h1"
PAT = "String should match pattern "
MISSING = "not in the body or the config's period"
BAD_BODIES = [
    ({"strategy": S, "bogus": 1}, "bogus: Extra inputs are not permitted"),
    ({"strategy": "../x/y"}, "strategy: " + PAT + "'^[a-z0-9_]{1,64}/[a-z0-9_-]{1,64}$'"),
    ({"strategy": "a/b", "requester": "bob"}, "requester: Extra inputs are not permitted"),
    ({"strategy": "a/b", "overrides": [1]}, "overrides: Input should be a valid dictionary"),
    ({"strategy": "a/b", "from": "2025-1-1"}, "from: " + PAT + "'^\\d{4}-\\d{2}-\\d{2}$'"),
    ({"strategy": S, "from": "2025-13-01", "to": "2025-12-31"}, "from: not a date YYYY-MM-DD"),
    ({"strategy": S, "from": "2025-05-01", "to": "2025-04-30"}, "from: is after to"),
    ({"strategy": S, "to": "2025-04-30"}, "from: " + MISSING),
    ({"strategy": S, "from": "2025-04-30"}, "to: " + MISSING),
    ({"strategy": S, "seed": "1"}, "seed: Input should be a valid integer"),
    ({}, "strategy: Field required"),
    ({"strategy": "nope/x", "from": "2025-01-01", "to": "2025-01-02"}, "no strategy config nope/x"),
]


@pytest.mark.parametrize(("body", "detail"), BAD_BODIES)
def test_bad_body_is_422_and_stores_nothing(
    client: TestClient, db: Path, body: dict, detail: str
) -> None:
    r = client.post("/api/v1/jobs", json=body)
    assert (r.status_code, r.json()["detail"]) == (422, detail)
    assert count(db) == 0


@pytest.mark.parametrize("seed", [10**20, 2**63, -(2**63) - 1])
def test_seed_outside_64_bits_is_422(client: TestClient, db: Path, seed: int) -> None:
    # The seed is stored as a SQLite integer, which holds -2^63..2^63-1 (9.1).
    r = client.post("/api/v1/jobs", json=GOOD | {"seed": seed})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("seed: ")
    assert count(db) == 0


@pytest.mark.parametrize("seed", [2**63 - 1, -(2**63)])
def test_seed_at_the_64_bit_ends_is_stored(client: TestClient, seed: int) -> None:
    r = client.post("/api/v1/jobs", json=GOOD | {"seed": seed})
    assert r.status_code == 201
    assert client.get(f"/api/v1/jobs/{r.json()['job_id']}").json()["seed"] == seed


def test_body_that_is_not_an_object(client: TestClient) -> None:
    r = client.post("/api/v1/jobs", content="[1]", headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("body: ")


def test_unknown_key_with_control_characters_is_escaped(client: TestClient) -> None:
    r = client.post("/api/v1/jobs", json=GOOD | {"a\nb": 1})
    assert r.json()["detail"].startswith("a\\x0ab: ")


def test_other_endpoints_keep_the_default_422(client: TestClient) -> None:
    r = client.get("/api/v1/runs/20260101-000000-abcd/chart?from=abc")
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], list)


def test_config_problems(client: TestClient, configs: Path, db: Path) -> None:
    folder = configs / "sample_ma_cross"
    (folder / "broken.json").write_text("{nope")
    (folder / "badtype.json").write_text(json.dumps({"type": "zzz"}))
    data = json.loads((folder / "eurusd_h1.json").read_text())
    (folder / "wrong_folder.json").write_text(json.dumps(data | {"type": "margin_zone_e50"}))
    (folder / "badfield.json").write_text(json.dumps(data | {"timeframes": []}))
    details = {
        name: client.post("/api/v1/jobs", json=GOOD | {"strategy": f"sample_ma_cross/{name}"})
        for name in ("broken", "badtype", "wrong_folder", "badfield")
    }
    assert all(r.status_code == 422 for r in details.values())
    d = {n: r.json()["detail"] for n, r in details.items()}
    assert d["broken"].startswith(
        "strategies/sample_ma_cross/broken.json: not a readable JSON file: "
    )
    assert d["badtype"] == "strategies/sample_ma_cross/badtype.json: unknown strategy type: zzz"
    assert d["wrong_folder"].startswith("strategies/sample_ma_cross/wrong_folder.json: ")
    assert d["badfield"].startswith("strategies/sample_ma_cross/badfield.json: timeframes: ")
    assert count(db) == 0


def test_same_request_twice_gives_the_same_job(client: TestClient, db: Path) -> None:
    a = client.post("/api/v1/jobs", json=GOOD)
    b = client.post("/api/v1/jobs", json=GOOD, headers={"X-Requester": "other"})
    assert (a.status_code, b.status_code) == (201, 200)  # AC-20, 6.1: the first requester stays
    assert a.json()["requester"] == "admin"
    assert a.json() == b.json()
    assert count(db) == 1


def test_stored_config_and_hash_follow_the_request(
    client: TestClient, configs: Path, db: Path
) -> None:
    job_id = client.post("/api/v1/jobs", json=GOOD).json()["job_id"]
    path = configs / "sample_ma_cross" / "eurusd_h1.json"
    data = json.loads(path.read_text())
    path.write_text(json.dumps(data | {"params": {"fast": 5, "slow": 30}}))
    with sqlite3.connect(db) as c:
        config_json, sha = c.execute(
            "SELECT config_json, request_sha256 FROM jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
    stored = json.loads(config_json)
    assert (stored["params"]["fast"], stored["params"]["slow"]) == (10, 30)
    assert sha == request_sha256(
        "sample_ma_cross", "eurusd_h1", stored, "2025-01-01", "2025-12-31", 0, False
    )
    again = client.post("/api/v1/jobs", json=GOOD)
    assert again.status_code == 201
    assert again.json()["job_id"] != job_id  # the edited config is another request


def test_key_replay_conflict_and_expiry(client: TestClient, clock: Clock, db: Path) -> None:
    h = {"Idempotency-Key": "k-1"}
    first = client.post("/api/v1/jobs", json=GOOD, headers=h)
    client.post(f"/api/v1/jobs/{first.json()['job_id']}/cancel")  # ended jobs replay too
    replay = client.post("/api/v1/jobs", json=GOOD, headers=h)
    assert (first.status_code, replay.status_code) == (201, 200)
    assert replay.json()["job_id"] == first.json()["job_id"]
    assert replay.json()["status"] == "cancelled"
    other = client.post("/api/v1/jobs", json=GOOD | {"seed": 9}, headers=h)
    assert (other.status_code, other.json()["detail"]) == (
        422,
        "Idempotency-Key reused with a different request",
    )
    assert count(db) == 1
    clock.t = T0 + timedelta(hours=24, seconds=1)
    new = client.post("/api/v1/jobs", json=GOOD | {"seed": 9}, headers=h)
    assert new.status_code == 201
    again = client.post("/api/v1/jobs", json=GOOD | {"seed": 9}, headers=h)
    assert (again.status_code, again.json()["job_id"]) == (200, new.json()["job_id"])


@pytest.mark.parametrize("key", ["", "a b", "x" * 129, "a/b"])
def test_bad_key_is_422(client: TestClient, db: Path, key: str) -> None:
    r = client.post("/api/v1/jobs", json=GOOD, headers={"Idempotency-Key": key})
    assert (r.status_code, r.json()["detail"]) == (422, "bad Idempotency-Key")
    assert count(db) == 0


def test_key_of_128_characters_is_accepted(client: TestClient) -> None:
    r = client.post("/api/v1/jobs", json=GOOD, headers={"Idempotency-Key": "a" * 128})
    assert r.status_code == 201


def test_the_21st_queued_job_is_refused(client: TestClient, db: Path) -> None:
    for seed in range(20):
        assert client.post("/api/v1/jobs", json=GOOD | {"seed": seed}).status_code == 201
    r = client.post("/api/v1/jobs", json=GOOD | {"seed": 20})
    assert (r.status_code, r.json()["detail"]) == (429, "queue full (20 jobs)")
    assert count(db) == 20


def test_unknown_job_is_404_with_escaped_id(client: TestClient) -> None:
    assert client.get("/api/v1/jobs/nope").json() == {"detail": "no job nope"}
    r = client.post("/api/v1/jobs/a%0Ab/cancel")
    assert (r.status_code, r.json()["detail"]) == (404, "no job a\\x0ab")


def test_cancel_in_every_status(client: TestClient, db: Path, clock: Clock) -> None:
    queued = client.post("/api/v1/jobs", json=GOOD).json()["job_id"]
    running = client.post("/api/v1/jobs", json=GOOD | {"seed": 1}).json()["job_id"]
    done = client.post("/api/v1/jobs", json=GOOD | {"seed": 2}).json()["job_id"]
    failed = client.post("/api/v1/jobs", json=GOOD | {"seed": 3}).json()["job_id"]
    with sqlite3.connect(db) as c:
        c.execute("UPDATE jobs SET status = 'running' WHERE job_id = ?", (running,))
        c.execute("UPDATE jobs SET status = 'done' WHERE job_id = ?", (done,))
        c.execute("UPDATE jobs SET status = 'failed' WHERE job_id = ?", (failed,))
    r = client.post(f"/api/v1/jobs/{queued}/cancel")
    assert (r.status_code, r.json()["status"], r.json()["finished_utc"]) == (
        200,
        "cancelled",
        "2026-12-12T10:00:00Z",
    )
    r = client.post(f"/api/v1/jobs/{running}/cancel")
    assert (r.status_code, r.json()["status"]) == (202, "running")
    for job_id, status in ((queued, "cancelled"), (done, "done"), (failed, "failed")):
        r = client.post(f"/api/v1/jobs/{job_id}/cancel")
        assert (r.status_code, r.json()) == (409, {"detail": f"job {job_id} is {status}"})
    assert client.get(f"/api/v1/jobs/{done}").json()["status"] == "done"
    assert client.get(f"/api/v1/jobs/{failed}").json()["status"] == "failed"


def test_cancel_route_allows_post_only(client: TestClient) -> None:
    r = client.get("/api/v1/jobs/x/cancel")
    assert r.status_code == 405


# B4-api AC-17, AC-18, AC-20, AC-21, AC-22

OVERRIDE_REFUSALS = [
    ({"type": "x"}, "overrides.type: cannot be overridden"),
    (
        {"period": {"from": "2025-01-01", "to": "2025-01-02"}},
        "overrides.period: cannot be overridden",
    ),
    ({"params": {"fast": 0}}, "overrides: params.fast: "),
    ({"params": {"nope": 1}}, "overrides: params.nope: "),
    ({"costs": {"spread_points": -1}}, "overrides: costs.spread_points: "),
    ({"bogus": 1}, "overrides: bogus: "),
    ({"params": 5}, "overrides: params: "),
]


def stored_config(db: Path, job_id: str) -> dict:
    with sqlite3.connect(db) as c:
        return json.loads(
            c.execute("SELECT config_json FROM jobs WHERE job_id = ?", (job_id,)).fetchone()[0]
        )


def test_overrides_are_merged_validated_and_stored(client: TestClient, db: Path) -> None:
    base = client.post("/api/v1/jobs", json=GOOD).json()
    r = client.post("/api/v1/jobs", json=GOOD | {"overrides": {"params": {"fast": 5}}})
    assert r.status_code == 201
    merged = stored_config(db, r.json()["job_id"])
    assert (merged["params"]["fast"], merged["params"]["slow"]) == (5, 30)
    assert r.json()["strategy"] == "sample_ma_cross/eurusd_h1"
    # 6.2: an override equal to the base is the base request
    same = client.post("/api/v1/jobs", json=GOOD | {"overrides": {"params": {"fast": 10}}})
    assert (same.status_code, same.json()["job_id"]) == (200, base["job_id"])
    empty = client.post("/api/v1/jobs", json=GOOD | {"overrides": {}})
    assert empty.json()["job_id"] == base["job_id"]
    again = client.post("/api/v1/jobs", json=GOOD | {"overrides": {"params": {"fast": 5}}})
    assert again.json()["job_id"] == r.json()["job_id"]
    assert count(db) == 2


def test_override_refusals_store_nothing(client: TestClient, db: Path) -> None:
    for overrides, detail in OVERRIDE_REFUSALS:
        r = client.post("/api/v1/jobs", json=GOOD | {"overrides": overrides})
        assert r.status_code == 422, overrides
        assert r.json()["detail"].startswith(detail), (overrides, r.json())
    assert count(db) == 0


def test_requester_header(client: TestClient, db: Path) -> None:
    ok = client.post("/api/v1/jobs", json=GOOD, headers={"X-Requester": "tg-1001"})
    assert ok.json()["requester"] == "tg-1001"
    for bad in ("Bob", "a b", "x" * 65, ""):
        r = client.post("/api/v1/jobs", json=GOOD | {"seed": 9}, headers={"X-Requester": bad})
        assert (r.status_code, r.json()) == (422, {"detail": "bad X-Requester"}), bad
    assert count(db) == 1


def test_job_list(client: TestClient, db: Path, clock: Clock) -> None:
    ids = []
    for seed, who in ((1, "a"), (2, "b"), (3, "a"), (4, "b")):
        clock.t = T0 + timedelta(seconds=seed)
        r = client.post("/api/v1/jobs", json=GOOD | {"seed": seed}, headers={"X-Requester": who})
        ids.append(r.json()["job_id"])
    with sqlite3.connect(db) as c:
        c.execute("UPDATE jobs SET status = 'done' WHERE job_id = ?", (ids[0],))
    body = client.get("/api/v1/jobs").json()
    assert body["total"] == 4
    assert [j["job_id"] for j in body["jobs"]] == ids[::-1]
    assert body["jobs"][0].keys() == client.get(f"/api/v1/jobs/{ids[0]}").json().keys()
    page = client.get("/api/v1/jobs", params={"limit": 2, "offset": 1}).json()
    assert (page["total"], [j["job_id"] for j in page["jobs"]]) == (4, [ids[2], ids[1]])
    mine = client.get("/api/v1/jobs", params={"requester": "a", "status": "queued"}).json()
    assert (mine["total"], [j["job_id"] for j in mine["jobs"]]) == (1, [ids[2]])
    assert client.get("/api/v1/jobs", params={"status": "done"}).json()["total"] == 1
    assert client.get("/api/v1/jobs", params={"offset": 9}).json() == {"jobs": [], "total": 4}


def test_job_list_refusals(client: TestClient) -> None:
    for params, name in (
        ({"status": "x"}, "status"),
        ({"requester": "A"}, "requester"),
        ({"limit": 0}, "limit"),
        ({"limit": 201}, "limit"),
        ({"offset": -1}, "offset"),
        ({"limit": "a"}, "limit"),
    ):
        r = client.get("/api/v1/jobs", params=params)
        assert r.status_code == 422, params
        assert r.json()["detail"].startswith(name + ": "), r.json()
