"""`POST /api/v1/strategies/{type}/{name}` (B4-launcher AC-30, AC-32–AC-35)."""

import json
import shutil
from pathlib import Path

import pytest
from api_server import api_client
from fastapi.testclient import TestClient

from backtester.adapters.storage.run_index import SqliteRunIndex

SAMPLE = Path(__file__).resolve().parent.parent / "strategies/sample_ma_cross/eurusd_h1.json"
URL = "/api/v1/strategies/sample_ma_cross"


@pytest.fixture
def saved(tmp_path: Path) -> Path:
    return tmp_path / "saved"


@pytest.fixture
def client(tmp_path: Path, saved: Path) -> TestClient:
    image = tmp_path / "image"
    (image / "sample_ma_cross").mkdir(parents=True)
    shutil.copy(SAMPLE, image / "sample_ma_cross" / "eurusd_h1.json")
    db = tmp_path / "db" / "i.sqlite3"
    SqliteRunIndex(db).close()
    return api_client(db_path=db, strategies_dir=image, saved_strategies_dir=saved)


def config() -> dict:
    return json.loads(SAMPLE.read_text())


def files(saved: Path) -> list[str]:
    return sorted(str(p.relative_to(saved)) for p in saved.rglob("*") if p.is_file())


def test_ac30_a_saved_config_is_listed_read_and_run(client: TestClient, saved: Path) -> None:
    r = client.post(f"{URL}/my_copy", json=config())
    assert (r.status_code, r.json()) == (201, {"config": "strategies/sample_ma_cross/my_copy.json"})
    types = client.get("/api/v1/strategies").json()["types"]
    rows = {s["name"]: s for t in types for s in t["strategies"]}
    assert rows["my_copy"] == {
        "name": "my_copy",
        "config": "strategies/sample_ma_cross/my_copy.json",
        "runs": 0,
        "tier": "untested",
    }
    assert client.get(f"{URL}/my_copy").json() == config()
    job = client.post(
        "/api/v1/jobs",
        json={"strategy": "sample_ma_cross/my_copy", "from": "2025-03-03", "to": "2025-03-07"},
    )
    assert job.status_code == 201
    assert job.json()["strategy"] == "sample_ma_cross/my_copy"
    assert files(saved) == ["sample_ma_cross/my_copy.json"]


RULE = ": must match ^[a-z0-9][a-z0-9_]{0,63}$"
BAD_NAMES = [
    ("", 404, "Not Found"),  # an empty name is no route
    ("Upper", 422, "name Upper" + RULE),
    ("_x", 422, "name _x" + RULE),
    ("a-b", 422, "name a-b" + RULE),
    ("a.b", 422, "name a.b" + RULE),
    ("a b", 422, "name a b" + RULE),
    ("x" * 65, 422, "name " + "x" * 65 + RULE),
    ("a%00b", 422, "name a\\x00b" + RULE),
    ("é", 422, "name é" + RULE),
]


def test_ac32_a_bad_name_answers_422_and_stores_nothing(client: TestClient, saved: Path) -> None:
    for name, status, detail in BAD_NAMES:
        r = client.post(f"{URL}/{name}", json=config())
        assert (r.status_code, r.json()["detail"]) == (status, detail), name
        assert not saved.exists() or files(saved) == [], name


def test_ac32_a_name_of_64_characters_is_fine(client: TestClient) -> None:
    assert client.post(f"{URL}/{'x' * 64}", json=config()).status_code == 201


def test_ac32_traversal_in_a_name_or_type_builds_no_path(client: TestClient, saved: Path) -> None:
    for url in (f"{URL}/..%2Fevil", "/api/v1/strategies/..%2Fx/a", "/api/v1/strategies/nope/a"):
        assert client.post(url, json=config()).status_code in (404, 422)
    assert not saved.exists() or files(saved) == []


def test_ac33_an_existing_name_answers_409_in_the_image_and_saved(
    client: TestClient, saved: Path
) -> None:
    r = client.post(f"{URL}/eurusd_h1", json=config() | {"risk": {"volume": 2.0}})
    assert r.status_code == 409
    assert "sample_ma_cross/eurusd_h1" in r.json()["detail"]
    assert files(saved) == []
    assert client.post(f"{URL}/mine", json=config()).status_code == 201
    first = (saved / "sample_ma_cross" / "mine.json").read_text()
    again = client.post(f"{URL}/mine", json=config() | {"risk": {"volume": 2.0}})
    assert again.status_code == 409
    assert (saved / "sample_ma_cross" / "mine.json").read_text() == first


def test_ac34_a_config_failing_its_schema_answers_422_naming_the_field(
    client: TestClient, saved: Path
) -> None:
    bad = config() | {"risk": {"volume": "lots"}}
    r = client.post(f"{URL}/bad", json=bad)
    assert r.status_code == 422
    assert "risk" in r.json()["detail"]
    other = client.post(f"{URL}/bad", json=config() | {"type": "zeta"})
    assert other.status_code == 422
    assert client.post(f"{URL}/bad", json=[1]).status_code == 422
    assert not saved.exists() or files(saved) == []


def test_ac35_the_image_file_is_listed_once_and_read(client: TestClient, saved: Path) -> None:
    (saved / "sample_ma_cross").mkdir(parents=True)
    (saved / "sample_ma_cross" / "eurusd_h1.json").write_text('{"type": "other"}')
    types = client.get("/api/v1/strategies").json()["types"]
    names = [s["name"] for t in types if t["type"] == "sample_ma_cross" for s in t["strategies"]]
    assert names.count("eurusd_h1") == 1
    assert client.get(f"{URL}/eurusd_h1").json() == config()
