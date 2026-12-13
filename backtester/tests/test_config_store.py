"""`ConfigStore`: image and saved configs, the image first, no overwrite (B4-launcher AC-33,
AC-35)."""

import json
from pathlib import Path

import pytest

from backtester.adapters.storage.configs import ConfigExists, ConfigStore


@pytest.fixture
def store(tmp_path: Path) -> ConfigStore:
    image = tmp_path / "image"
    (image / "t").mkdir(parents=True)
    (image / "t" / "a.json").write_text('{"from": "image"}')
    (image / "t" / "both.json").write_text('{"from": "image"}')
    saved = tmp_path / "saved"
    (saved / "t").mkdir(parents=True)
    (saved / "t" / "both.json").write_text('{"from": "saved"}')
    (saved / "t" / "b.json").write_text('{"from": "saved"}')
    return ConfigStore(image, saved)


def test_names_list_a_shared_config_once(store: ConfigStore) -> None:
    assert store.names() == {("t", "a"), ("t", "b"), ("t", "both")}


def test_the_image_file_wins(store: ConfigStore) -> None:
    path = store.path("t", "both")
    assert path is not None
    assert json.loads(path.read_text())["from"] == "image"
    saved = store.path("t", "b")
    assert saved is not None
    assert json.loads(saved.read_text())["from"] == "saved"
    assert store.path("t", "nope") is None


def test_save_creates_a_folder_and_returns_the_config_path(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "image", tmp_path / "saved")
    assert store.names() == set()
    assert store.save("t", "x", {"k": 1}) == "strategies/t/x.json"
    assert json.loads((tmp_path / "saved" / "t" / "x.json").read_text()) == {"k": 1}
    assert store.names() == {("t", "x")}
    assert [p.name for p in (tmp_path / "saved" / "t").iterdir()] == ["x.json"]


def test_save_never_overwrites_a_saved_or_an_image_config(store: ConfigStore) -> None:
    for name in ("b", "a", "both"):
        before = store.path("t", name).read_text()  # type: ignore[union-attr]
        with pytest.raises(ConfigExists):
            store.save("t", name, {"new": True})
        assert store.path("t", name).read_text() == before  # type: ignore[union-attr]
    assert not (store.saved_root / "t" / "a.json").exists()
