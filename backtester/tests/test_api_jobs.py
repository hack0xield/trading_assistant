"""The job endpoints (B4-jobs AC-1–AC-7, AC-24–AC-26, AC-28, AC-30–AC-33; B4-launcher AC-17–AC-19,
AC-22, AC-24, AC-25, AC-44, AC-45)."""

import json
import shutil
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from api_server import api_client, unchanged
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


def make_configs(root: Path) -> Path:
    (root / "sample_ma_cross").mkdir(parents=True)
    shutil.copy(SAMPLE, root / "sample_ma_cross" / "eurusd_h1.json")
    data = json.loads(SAMPLE.read_text())
    (root / "sample_ma_cross" / "with_period.json").write_text(
        json.dumps(data | {"period": {"from": "2025-03-01", "to": "2025-03-31"}})
    )
    return root


@pytest.fixture
def configs(tmp_path: Path) -> Path:
    return make_configs(tmp_path / "strategies")


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "db" / "catalog.sqlite"


@pytest.fixture
def client(db: Path, configs: Path, clock: Clock, tmp_path: Path) -> TestClient:
    return api_client(
        db_path=db,
        strategies_dir=configs,
        saved_strategies_dir=tmp_path / "saved",
        runs_dir=tmp_path / "runs",
        now=clock,
    )


@pytest.fixture(scope="module")
def shared(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[TestClient, Path]]:
    """One app for the tests that only refuse or read: nothing is stored (AC-16)."""
    root = tmp_path_factory.mktemp("jobs")
    configs, db = make_configs(root / "strategies"), root / "db" / "catalog.sqlite"
    with unchanged(
        configs
    ):  # the catalog may be created on a first read; each test counts its rows
        yield api_client(db_path=db, strategies_dir=configs, runs_dir=root / "runs"), db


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
        "config": body["config"],
        "overrides": None,
        "rerun_of": None,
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
    assert body["config"]["type"] == "sample_ma_cross"
    assert (body["config"]["params"]["fast"], body["config"]["params"]["slow"]) == (10, 30)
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
    ({}, "strategy: give exactly one of strategy, config and rerun_of"),
    ({"strategy": "nope/x", "from": "2025-01-01", "to": "2025-01-02"}, "no strategy config nope/x"),
]


def test_bad_body_is_422_and_stores_nothing(shared: tuple[TestClient, Path]) -> None:
    client, db = shared
    for body, detail in BAD_BODIES:
        r = client.post("/api/v1/jobs", json=body)
        assert (r.status_code, r.json()["detail"]) == (422, detail), body
        assert count(db) == 0, body


@pytest.mark.parametrize("seed", [2**63, -(2**63) - 1])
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


def test_body_that_is_not_an_object(shared: tuple[TestClient, Path]) -> None:
    client, db = shared
    r = client.post("/api/v1/jobs", content="[1]", headers={"content-type": "application/json"})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("body: ")


def test_unknown_key_with_control_characters_is_escaped(shared: tuple[TestClient, Path]) -> None:
    client, db = shared
    r = client.post("/api/v1/jobs", json=GOOD | {"a\nb": 1})
    assert r.json()["detail"].startswith("a\\x0ab: ")


def test_other_endpoints_keep_the_default_422(shared: tuple[TestClient, Path]) -> None:
    client, db = shared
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


@pytest.mark.parametrize("key", ["", "a b", "x" * 129])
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


def test_unknown_job_is_404_with_escaped_id(shared: tuple[TestClient, Path]) -> None:
    client, db = shared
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


def test_cancel_route_allows_post_only(shared: tuple[TestClient, Path]) -> None:
    client, db = shared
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
    # B4-launcher 6.16, 6.17: a null deletes the key, so a required one is missing
    ({"costs": {"spread_points": None}}, "overrides: costs.spread_points: "),
    ({"type": None}, "overrides.type: cannot be overridden"),
    ({"period": None}, "overrides.period: cannot be overridden"),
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
    # B4-launcher AC-50: a null deletes the key before validation; one the base lacks is a no-op
    absent = client.post("/api/v1/jobs", json=GOOD | {"overrides": {"params": {"nope": None}}})
    assert (absent.status_code, absent.json()["job_id"]) == (200, base["job_id"])
    switch = {
        "risk": {"mode": "money", "money": 50, "volume": None},
        "params": {"stop_points": 100},
    }
    money = client.post("/api/v1/jobs", json=GOOD | {"overrides": switch})
    assert money.status_code == 201, money.json()
    assert stored_config(db, money.json()["job_id"])["risk"] == {"mode": "money", "money": 50}
    assert (money.json()["strategy"], money.json()["overrides"]) == (S, switch)
    assert count(db) == 3


def test_override_refusals_store_nothing(shared: tuple[TestClient, Path]) -> None:
    client, db = shared
    for overrides, detail in OVERRIDE_REFUSALS:
        r = client.post("/api/v1/jobs", json=GOOD | {"overrides": overrides})
        assert r.status_code == 422, overrides
        assert r.json()["detail"].startswith(detail), (overrides, r.json())
        assert count(db) == 0, overrides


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


def test_job_list_refusals(shared: tuple[TestClient, Path]) -> None:
    client, db = shared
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


# B4-launcher AC-17–AC-19, AC-22, AC-24, AC-25, AC-44, AC-45

RUN = "01JEXAMP4E0000000000000000"  # 26 characters of the run ID alphabet
BROKEN = "01JBRKEN000000000000000000"
BADSEED = "01JBADSEED0000000000000000"
MISSING_RUN = "01JABSENT00000000000000000"  # well formed, no stored run
BIG_SEED = 424242


def write_run(tmp_path: Path, run_id: str = RUN, name: str = "eurusd_h1", **record: object) -> None:
    config = json.loads(SAMPLE.read_text())
    folder = tmp_path / "runs" / run_id
    folder.mkdir(parents=True)
    body = {
        "strategy": {"name": name, "type": "sample_ma_cross", "version": 1},
        "period": {"from": "2025-02-01", "to": "2025-02-28"},
        "config": config,
        "seed": BIG_SEED,
    }
    (folder / "record.json").write_text(json.dumps(body | record))


def test_job_from_a_whole_config(client: TestClient, db: Path) -> None:
    config = json.loads(SAMPLE.read_text())
    r = client.post(
        "/api/v1/jobs", json={"config": config, "from": "2025-01-01", "to": "2025-02-01"}
    )
    assert r.status_code == 201
    body = r.json()
    assert (body["strategy"], body["overrides"], body["rerun_of"]) == (
        "sample_ma_cross",
        None,
        None,
    )
    assert body["config"]["params"]["fast"] == 10
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT type, name FROM jobs").fetchone() == ("sample_ma_cross", "")
    twin = client.post(
        "/api/v1/jobs", json={"config": config, "from": "2025-01-01", "to": "2025-02-01"}
    )
    assert (twin.status_code, twin.json()["job_id"]) == (200, body["job_id"])
    period = config | {"period": {"from": "2025-03-01", "to": "2025-03-31"}}
    r = client.post("/api/v1/jobs", json={"config": period})
    assert (r.json()["from"], r.json()["to"]) == ("2025-03-01", "2025-03-31")


def test_body_forms_and_bad_configs_are_422(client: TestClient, db: Path, tmp_path: Path) -> None:
    write_run(tmp_path)
    config = json.loads(SAMPLE.read_text())
    days = {"from": "2025-01-01", "to": "2025-02-01"}
    cases = [
        ({"config": config, "strategy": S}, "strategy: give exactly one"),
        ({"config": config, "rerun_of": RUN}, "strategy: give exactly one"),
        ({"strategy": S, "rerun_of": RUN}, "strategy: give exactly one"),
        ({"config": config, "overrides": {}}, "overrides: not allowed with config"),
        ({"config": config | {"params": {"fast": 0, "slow": 30}}}, "config: params.fast: "),
        ({"config": config | {"type": "nope"}}, "config: unknown strategy type: nope"),
        ({"config": config | {"bogus": 1}}, "config: bogus: "),
    ]
    for body, detail in cases:
        r = client.post("/api/v1/jobs", json=days | body)
        assert r.status_code == 422, body
        assert r.json()["detail"].startswith(detail), (body, r.json())
    assert count(db) == 0


def test_rerun_takes_the_runs_config_period_seed_and_name(
    client: TestClient, db: Path, tmp_path: Path
) -> None:
    write_run(tmp_path)
    r = client.post("/api/v1/jobs", json={"rerun_of": RUN, "overrides": {"params": {"fast": 4}}})
    assert r.status_code == 201
    body = r.json()
    assert (body["strategy"], body["rerun_of"], body["seed"]) == (S, RUN, BIG_SEED)
    assert (body["from"], body["to"]) == ("2025-02-01", "2025-02-28")
    assert body["overrides"] == {"params": {"fast": 4}}
    assert (body["config"]["params"]["fast"], body["config"]["params"]["slow"]) == (4, 30)
    # AC-50: a null deletes a key of the run's config
    switch = {
        "risk": {"mode": "percent", "percent": 1, "volume": None},
        "params": {"stop_points": 100},
    }
    pct = client.post("/api/v1/jobs", json={"rerun_of": RUN, "overrides": switch})
    assert pct.status_code == 201, pct.json()
    assert pct.json()["config"]["risk"] == {"mode": "percent", "percent": 1}
    assert pct.json()["rerun_of"] == RUN
    r = client.post(
        "/api/v1/jobs",
        json={"rerun_of": RUN, "from": "2025-02-05", "seed": 0, "accept_short_history": True},
    )
    assert (r.json()["from"], r.json()["to"], r.json()["seed"]) == ("2025-02-05", "2025-02-28", 0)
    # the hash ignores rerun_of: the same request by name is the rerun's twin
    twin = client.post(
        "/api/v1/jobs",
        json={
            "strategy": S,
            "from": "2025-02-01",
            "to": "2025-02-28",
            "seed": BIG_SEED,
            "overrides": {"params": {"fast": 4}},
        },
    )
    assert (twin.status_code, twin.json()["job_id"]) == (200, body["job_id"])
    assert count(db) == 3  # with the risk switch


def test_rerun_of_a_run_with_no_name_has_the_type_as_strategy(
    client: TestClient, tmp_path: Path
) -> None:
    write_run(tmp_path, name="")
    r = client.post("/api/v1/jobs", json={"rerun_of": RUN})
    assert (r.status_code, r.json()["strategy"]) == (201, "sample_ma_cross")


def test_rerun_refusals_store_nothing(client: TestClient, db: Path, tmp_path: Path) -> None:
    write_run(tmp_path)
    write_run(
        tmp_path,
        BROKEN,
        config={"type": "sample_ma_cross", "params": {"old": 1}},
    )
    write_run(tmp_path, BADSEED, seed="x")
    cases = [
        ({"rerun_of": "not-an-id"}, "rerun_of: no run not-an-id"),
        ({"rerun_of": MISSING_RUN}, f"rerun_of: no run {MISSING_RUN}"),
        ({"rerun_of": RUN + "0"}, f"rerun_of: no run {RUN}0"),
        ({"rerun_of": "a\nb"}, "rerun_of: no run a\\x0ab"),
        ({"rerun_of": BROKEN}, "rerun_of: config "),
        (
            {"rerun_of": BADSEED},
            f"rerun_of: run {BADSEED}: record.json is not usable",
        ),
        ({"rerun_of": RUN, "overrides": {"params": {"fast": 0}}}, "rerun_of: config params.fast"),
        ({"rerun_of": RUN, "overrides": {"type": "x"}}, "overrides.type: cannot be overridden"),
    ]
    for body, detail in cases:
        r = client.post("/api/v1/jobs", json=body)
        assert r.status_code == 422, body
        assert r.json()["detail"].startswith(detail), (body, r.json())
    assert count(db) == 0


def test_remove(client: TestClient, db: Path) -> None:
    ids = {
        status: client.post("/api/v1/jobs", json=GOOD | {"seed": n}).json()["job_id"]
        for n, status in enumerate(["queued", "running", "done", "failed", "cancelled"])
    }
    with sqlite3.connect(db) as c:
        for status in ("running", "done", "failed", "cancelled"):
            c.execute("UPDATE jobs SET status = ? WHERE job_id = ?", (status, ids[status]))
    for status in ("queued", "running", "done"):
        r = client.delete(f"/api/v1/jobs/{ids[status]}")
        assert (r.status_code, r.json()) == (409, {"detail": f"job {ids[status]} is {status}"})
        assert client.get(f"/api/v1/jobs/{ids[status]}").status_code == 200
    for status in ("failed", "cancelled"):
        r = client.delete(f"/api/v1/jobs/{ids[status]}")
        assert (r.status_code, r.content) == (204, b"")
        assert client.get(f"/api/v1/jobs/{ids[status]}").status_code == 404
        assert ids[status] not in [j["job_id"] for j in client.get("/api/v1/jobs").json()["jobs"]]
    r = client.delete(f"/api/v1/jobs/{ids['failed']}")
    assert (r.status_code, r.json()) == (404, {"detail": f"no job {ids['failed']}"})
    assert client.delete("/api/v1/jobs/a%0Ab").json() == {"detail": "no job a\\x0ab"}
    assert client.get("/api/v1/jobs").json()["total"] == 3


def test_remove_keeps_the_feed_event(client: TestClient) -> None:
    job_id = client.post("/api/v1/jobs", json=GOOD).json()["job_id"]
    assert client.post(f"/api/v1/jobs/{job_id}/cancel").status_code == 200
    before = client.get("/api/v1/events").json()
    assert client.delete(f"/api/v1/jobs/{job_id}").status_code == 204
    assert client.get("/api/v1/events").json() == before
    assert [e["job_id"] for e in before["events"]] == [job_id]


def test_ac51_the_contract_says_a_null_override_deletes_the_key() -> None:
    contract = json.loads((SAMPLE.parents[2] / "contract" / "v1.json").read_text())
    body = contract["paths"]["/api/v1/jobs"]["post"]["requestBody"]
    text = body["content"]["application/json"]["schema"]["properties"]["overrides"]["description"]
    assert "`null` deletes the key from the base config" in text


# run-origin-2026-12-13 AC-1–AC-3, 1.3


def stored_origin(db: Path, job_id: str) -> dict:
    with sqlite3.connect(db) as c:
        row = c.execute("SELECT origin_json FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    return json.loads(row[0])


def test_a_job_from_a_file_keeps_the_files_values_before_overrides(
    client: TestClient, db: Path
) -> None:
    r = client.post("/api/v1/jobs", json=GOOD | {"overrides": {"params": {"fast": 5}}})
    origin = stored_origin(db, r.json()["job_id"])
    assert (origin["kind"], origin["name"], origin["found"]) == ("config", "eurusd_h1", True)
    assert origin["config"]["params"]["fast"] == 10
    assert stored_config(db, r.json()["job_id"])["params"]["fast"] == 5
    assert "params.fast" in origin["set"]


def test_a_job_from_a_config_has_the_types_defaults_as_origin(client: TestClient, db: Path) -> None:
    config = json.loads(SAMPLE.read_text())
    r = client.post(
        "/api/v1/jobs", json={"config": config, "from": "2025-01-01", "to": "2025-02-01"}
    )
    origin = stored_origin(db, r.json()["job_id"])
    assert (origin["kind"], origin["name"], origin["set"]) == ("defaults", "sample_ma_cross", [])
    assert origin["found"] is True


def test_a_rerun_job_reads_the_parent_base_now(
    client: TestClient, db: Path, tmp_path: Path
) -> None:
    write_run(tmp_path)
    r = client.post("/api/v1/jobs", json={"rerun_of": RUN})
    origin = stored_origin(db, r.json()["job_id"])
    assert (origin["kind"], origin["name"], origin["found"]) == ("config", "eurusd_h1", True)
    write_run(tmp_path, "01JGANE0000000000000000000", name="no_such_config")
    gone = client.post("/api/v1/jobs", json={"rerun_of": "01JGANE0000000000000000000"})
    assert stored_origin(db, gone.json()["job_id"]) == {
        "kind": "config", "name": "no_such_config", "found": False, "config": None,
        "set": [], "period": None,
    }  # fmt: skip


def test_submits_that_differ_only_in_the_base_file_are_one_job(
    client: TestClient, configs: Path, db: Path
) -> None:
    first = client.post("/api/v1/jobs", json=GOOD)
    path = configs / "sample_ma_cross" / "eurusd_h1.json"
    data = json.loads(path.read_text())
    path.write_text(json.dumps(data | {"risk": data["risk"] | {"mode": "fixed"}}))
    second = client.post("/api/v1/jobs", json=GOOD)  # one more key set, same resolved config
    assert (second.status_code, second.json()["job_id"]) == (200, first.json()["job_id"])
    assert count(db) == 1
    assert "risk.mode" not in stored_origin(db, first.json()["job_id"])["set"]
