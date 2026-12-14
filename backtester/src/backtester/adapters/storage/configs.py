"""Strategy configs from two folders: the image's `strategies/` and the saved ones on a volume
(B4-launcher AC-30, AC-33, AC-35, D-1). The image's file wins; a save never overwrites."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


class ConfigExists(Exception):
    """A config of that type and name exists, in the image or saved."""


def _names(root: Path) -> set[tuple[str, str]]:
    found = set()
    if root.is_dir():
        for path in root.glob("*/*.json"):
            found.add((path.parent.name, path.stem))
    return found


class ConfigStore:
    def __init__(self, image_root: Path, saved_root: Path) -> None:
        self.image_root = image_root
        self.saved_root = saved_root

    def names(self) -> set[tuple[str, str]]:
        """(type, name) of every config, each once."""
        return _names(self.image_root) | _names(self.saved_root)

    def path(self, type_id: str, name: str) -> Path | None:
        """The file of the config, the image's before the saved one; None when there is none.
        The caller has checked `type_id` and `name` (7.3)."""
        for root in (self.image_root, self.saved_root):
            path = root / type_id / f"{name}.json"
            if path.is_file():
                return path
        return None

    def saved(self, type_id: str, name: str) -> bool | None:
        """False when the image has the config (it wins), True when only the saved folder has
        it, None when neither does. The caller has checked `type_id` and `name` (7.3)."""
        if (self.image_root / type_id / f"{name}.json").is_file():
            return False
        return True if (self.saved_root / type_id / f"{name}.json").is_file() else None

    def delete(self, type_id: str, name: str) -> bool:
        """Removes the saved file only, never the image's; False when there is none."""
        try:
            (self.saved_root / type_id / f"{name}.json").unlink()
        except FileNotFoundError:
            return False
        return True

    def save(self, type_id: str, name: str, data: dict) -> str:
        """Writes the config as a new saved file and returns `strategies/<type>/<name>.json`.
        Raises `ConfigExists` and writes nothing when the config exists."""
        if self.path(type_id, name) is not None:
            raise ConfigExists(f"{type_id}/{name}")
        folder = self.saved_root / type_id
        folder.mkdir(parents=True, exist_ok=True)
        text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        fd, temp = tempfile.mkstemp(prefix=f".{name}.", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.link(temp, folder / f"{name}.json")  # fails when the name is taken: no overwrite
        except FileExistsError:
            raise ConfigExists(f"{type_id}/{name}") from None
        finally:
            os.unlink(temp)
        return f"strategies/{type_id}/{name}.json"
