"""The service's settings, from the environment. An empty variable counts as unset."""

from __future__ import annotations

import os
from collections.abc import Collection
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from assistant.domain.budget import parse_usd

PROVIDER_KEYS = {"anthropic": "ANTHROPIC_API_KEY", "openrouter": "OPENROUTER_API_KEY"}


class SettingsError(Exception):
    """A setting the service cannot start with; the message names it."""


@dataclass(frozen=True)
class Settings:
    db_path: Path
    version: str
    backtester_url: str
    web_dist: Path
    chat_base_url: str = ""
    model_provider: str = ""
    model: str = ""
    anthropic_api_key: str = field(default="", repr=False)
    openrouter_api_key: str = field(default="", repr=False)
    myfxbook_email: str = field(default="", repr=False)
    myfxbook_password: str = field(default="", repr=False)
    display_zone: str = ""  # the caller's zone, which `asst.sh` passes in (AC-12)
    trader_monthly_budget_usd: str = ""
    # The tone judge of `asst eval` (`A1-evals` AC-20); the service starts without them
    eval_judge_provider: str = "openrouter"
    eval_judge_model: str = ""
    target: str = ""  # `local` or `server`, which `asst.sh` passes in (`A1-evals` AC-22)

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        return cls(
            db_path=Path(env.get("ASSISTANT_DB") or "/app/data/db/assistant.sqlite3"),
            version=env.get("APP_VERSION") or "dev",
            backtester_url=env.get("BACKTESTER_URL") or "http://backtester:8000",
            web_dist=Path(env.get("ASSISTANT_WEB_DIST") or "/app/web/dist"),
            chat_base_url=env.get("CHAT_BASE_URL") or "",
            model_provider=env.get("MODEL_PROVIDER") or "",
            model=env.get("MODEL") or "",
            anthropic_api_key=env.get("ANTHROPIC_API_KEY") or "",
            openrouter_api_key=env.get("OPENROUTER_API_KEY") or "",
            myfxbook_email=env.get("MYFXBOOK_EMAIL") or "",
            myfxbook_password=env.get("MYFXBOOK_PASSWORD") or "",
            display_zone=env.get("ASST_TIMEZONE") or "",
            trader_monthly_budget_usd=env.get("TRADER_MONTHLY_BUDGET_USD") or "",
            eval_judge_provider=env.get("EVAL_JUDGE_PROVIDER") or "openrouter",
            eval_judge_model=env.get("EVAL_JUDGE_MODEL") or "",
            target=env.get("ASST_TARGET") or "",
        )

    @property
    def api_key(self) -> str:
        """The key of the chosen provider."""
        return {
            "anthropic": self.anthropic_api_key,
            "openrouter": self.openrouter_api_key,
        }.get(self.model_provider, "")

    def check_model(self, priced: Collection[str]) -> None:
        """Raises `SettingsError` for the model settings the service must not start with
        (`A0-runtime` AC-33). `priced` are the models of the price table."""
        if self.model_provider not in PROVIDER_KEYS:
            raise SettingsError("MODEL_PROVIDER must be anthropic or openrouter")
        if not self.model:
            raise SettingsError("MODEL is empty")
        if not self.api_key:
            raise SettingsError(f"{PROVIDER_KEYS[self.model_provider]} is missing")
        if self.model_provider == "anthropic" and self.model not in priced:
            raise SettingsError(f"MODEL {self.model} has no row in config/prices.json")

    def budget_default(self) -> Decimal:
        """The monthly budget of a trader with none of their own. Raises `SettingsError` naming
        the variable when it is missing or no amount (`A1-runtime-limits` AC-7)."""
        try:
            return parse_usd(self.trader_monthly_budget_usd)
        except ValueError as e:
            raise SettingsError(f"TRADER_MONTHLY_BUDGET_USD: {e}") from e

    def check_myfxbook(self) -> None:
        """Raises `SettingsError` naming the first empty or absent Myfxbook login variable
        (`A0-account-source` AC-2)."""
        for name, value in [
            ("MYFXBOOK_EMAIL", self.myfxbook_email),
            ("MYFXBOOK_PASSWORD", self.myfxbook_password),
        ]:
            if not value:
                raise SettingsError(f"{name} is missing")
