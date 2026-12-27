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


ACCOUNT = {"MYFXBOOK_EMAIL": "admin@example.test", "MYFXBOOK_PASSWORD": "secret-password"}


def test_acc_ac2_the_myfxbook_login_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = read(monkeypatch, **ACCOUNT)

    settings.check_myfxbook()

    assert (settings.myfxbook_email, settings.myfxbook_password) == (
        "admin@example.test",
        "secret-password",
    )


@pytest.mark.parametrize("name", ["MYFXBOOK_EMAIL", "MYFXBOOK_PASSWORD"])
@pytest.mark.parametrize("absent", [False, True])
def test_acc_ac2_an_empty_or_absent_myfxbook_variable_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch, name: str, absent: bool
) -> None:
    settings = read(monkeypatch, **{**ACCOUNT, name: ""})
    if absent:
        monkeypatch.delenv(name)
        settings = Settings.from_env()

    with pytest.raises(SettingsError, match=name):
        settings.check_myfxbook()


def test_acc_the_account_credentials_are_not_in_the_settings_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    text = repr(read(monkeypatch, **ACCOUNT))

    assert "secret-" not in text and "admin@" not in text


@pytest.mark.parametrize(("set_to", "used"), [("", "openrouter"), ("anthropic", "anthropic")])
def test_ev_ac20_the_judge_settings_come_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, set_to: str, used: str
) -> None:
    settings = read(
        monkeypatch,
        EVAL_JUDGE_PROVIDER=set_to,
        EVAL_JUDGE_MODEL="vendor/judge",
        ASST_TARGET="server",
    )

    assert (settings.eval_judge_provider, settings.eval_judge_model, settings.target) == (
        used,
        "vendor/judge",
        "server",
    )
