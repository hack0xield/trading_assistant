"""Broker profile files: `brokers/<id>.json`, one per broker (B0-mt5-bridge D-3)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import ValidationError

from backtester.app.backtest import ProfileFile
from backtester.domain.market.broker import BrokerProfile


class ProfileError(Exception):
    """A profile file is unusable, or no profile matches the account. Names the file and field."""


def load_profiles(directory: Path) -> list[BrokerProfile]:
    """Every `*.json` profile in `directory`, validated (AC-17)."""
    return [f.profile for f in load_profile_files(directory)]


def load_profile_files(directory: Path) -> list[ProfileFile]:
    """Every `*.json` profile in `directory`, validated, with its file's SHA-256
    (B1-walking-skeleton AC-35)."""
    profiles: list[ProfileFile] = []
    seen: dict[str, str] = {}
    files = sorted(directory.glob("*.json")) if directory.is_dir() else []
    for path in files:
        try:
            raw = path.read_bytes()
            data = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as e:
            raise ProfileError(f"{path.name}: not a readable JSON file: {e}") from e
        try:
            profile = BrokerProfile.model_validate(data)
        except ValidationError as e:
            error = e.errors()[0]
            field = ".".join(str(part) for part in error["loc"]) or "(root)"
            raise ProfileError(f"{path.name}: {field}: {error['msg']}") from e
        if profile.mt5_server in seen:
            raise ProfileError(
                f"{path.name}: mt5_server {profile.mt5_server} is also in "
                f"{seen[profile.mt5_server]}"
            )
        seen[profile.mt5_server] = path.name
        profiles.append(ProfileFile(profile, hashlib.sha256(raw).hexdigest()))
    return profiles


def find_profile(profiles: list[BrokerProfile], server: str) -> BrokerProfile:
    """The profile whose `mt5_server` is the account's server (AC-14, AC-16)."""
    for profile in profiles:
        if profile.mt5_server == server:
            return profile
    raise ProfileError(f"no broker profile for server {server}")
