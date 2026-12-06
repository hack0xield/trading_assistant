"""The startup config deepens the history the terminal serves (B0-data-sources AC-7, D-5)."""

import configparser

import mt5ctl


def _config() -> configparser.RawConfigParser:
    conf = configparser.RawConfigParser()
    conf.optionxform = str
    conf.read_string(mt5ctl.startup_config(mt5ctl.Credentials("5012345", "pw", "MetaQuotes-Demo")))
    return conf


def test_startup_config_raises_max_bars_in_chart() -> None:
    # The default 100,000 bars caps M1 and M5 history at 100,000 bars per symbol.
    assert _config()["Charts"]["MaxBars"] == str(mt5ctl.MAX_BARS)
    assert mt5ctl.MAX_BARS > 100_000


def test_startup_config_keeps_login_and_experts() -> None:
    conf = _config()
    assert conf["Common"]["Login"] == "5012345"
    assert conf["Experts"]["Enabled"] == "1"
