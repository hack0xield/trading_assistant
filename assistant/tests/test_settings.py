"""The model settings (`A0-runtime` AC-32, AC-33)."""

import pytest

from assistant.entrypoints.settings import Settings, SettingsError

PRICED = ["claude-sonnet-5-6"]
GOOD = {
    "MODEL_PROVIDER": "anthropic",
    "MODEL": "claude-sonnet-5-6",
    "ANTHROPIC_API_KEY": "key-anthropic",
    "OPENROUTER_API_KEY": "key-openrouter",
}


def read(monkeypatch: pytest.MonkeyPatch, **values: str) -> Settings:
    for name, value in {**GOOD, **values}.items():
        monkeypatch.setenv(name, value)
    return Settings.from_env()


@pytest.mark.parametrize(
    ("provider", "key"), [("anthropic", "key-anthropic"), ("openrouter", "key-openrouter")]
)
def test_rt_ac32_provider_model_and_key_come_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, provider: str, key: str
) -> None:
    settings = read(monkeypatch, MODEL_PROVIDER=provider)

    settings.check_model(PRICED)

    assert (settings.model_provider, settings.model) == (provider, "claude-sonnet-5-6")
    assert settings.api_key == key


@pytest.mark.parametrize(
    ("values", "named"),
    [
        ({"MODEL_PROVIDER": ""}, "MODEL_PROVIDER"),
        ({"MODEL_PROVIDER": "openai"}, "MODEL_PROVIDER"),
        ({"MODEL": ""}, "MODEL"),
        ({"ANTHROPIC_API_KEY": ""}, "ANTHROPIC_API_KEY"),
        ({"MODEL_PROVIDER": "openrouter", "OPENROUTER_API_KEY": ""}, "OPENROUTER_API_KEY"),
        ({"MODEL": "claude-unpriced-1"}, "MODEL"),
    ],
)
def test_rt_ac33_a_setting_it_cannot_use_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch, values: dict[str, str], named: str
) -> None:
    settings = read(monkeypatch, **values)

    with pytest.raises(SettingsError, match=rf"^{named}\b"):
        settings.check_model(PRICED)


def test_an_openrouter_model_needs_no_price(monkeypatch: pytest.MonkeyPatch) -> None:
    read(monkeypatch, MODEL_PROVIDER="openrouter", MODEL="deepseek/deepseek-chat").check_model(
        PRICED
    )


def test_the_keys_are_not_in_the_settings_text(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "key-" not in repr(read(monkeypatch))
