"""The service's settings, from the environment. An empty variable counts as unset."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    db_path: Path
    version: str
    backtester_url: str
    web_dist: Path

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        return cls(
            db_path=Path(env.get("ASSISTANT_DB") or "/app/data/db/assistant.sqlite3"),
            version=env.get("APP_VERSION") or "dev",
            backtester_url=env.get("BACKTESTER_URL") or "http://backtester:8000",
            web_dist=Path(env.get("ASSISTANT_WEB_DIST") or "/app/web/dist"),
        )
