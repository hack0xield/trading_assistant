from pathlib import Path

import pytest
from mt5ctl import (
    ConfigError,
    Credentials,
    check,
    last_journal_line,
    read_credentials,
    startup_config,
)

ENV = {"MT5_LOGIN": "5012345", "MT5_PASSWORD": "pa*s-w=o;rd", "MT5_SERVER": "MetaQuotes-Demo"}

DEMO = {
    "connected": True,
    "login": 5012345,
    "server": "MetaQuotes-Demo",
    "trade_mode": 0,
    "build": 5430,
}


def test_read_credentials_passes_special_characters_unchanged() -> None:
    assert read_credentials(ENV) == Credentials("5012345", "pa*s-w=o;rd", "MetaQuotes-Demo")


@pytest.mark.parametrize("var", ["MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER"])
@pytest.mark.parametrize("value", [None, "", "  "])
def test_read_credentials_missing_or_empty_names_the_variable(var: str, value: str | None) -> None:
    env = {k: v for k, v in ENV.items() if k != var}
    if value is not None:
        env[var] = value
    with pytest.raises(ConfigError, match=f"^{var} is missing or empty$"):
        read_credentials(env)


@pytest.mark.parametrize("var", ["MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER"])
@pytest.mark.parametrize("brk", ["\n", "\r"])
def test_read_credentials_line_break_names_the_variable(var: str, brk: str) -> None:
    env = {**ENV, var: f"abc{brk}def"}
    with pytest.raises(ConfigError, match=f"^{var} contains a line break$") as err:
        read_credentials(env)
    assert "abc" not in str(err.value)


def test_startup_config_holds_credentials_and_suppresses_dialogs() -> None:
    text = startup_config(Credentials("5012345", "pa*s-w=o;rd", "MetaQuotes-Demo"))
    lines = text.splitlines()
    assert lines[0] == "[Common]"
    assert "Login=5012345" in lines
    assert "Password=pa*s-w=o;rd" in lines
    assert "Server=MetaQuotes-Demo" in lines
    assert "NewsEnable=0" in lines


def write_journal(path: Path, lines: list[str]) -> None:
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-16-le"))


def test_last_journal_line_reads_newest_file_utf16(tmp_path: Path) -> None:
    write_journal(tmp_path / "20261205.log", ["old line"])
    write_journal(tmp_path / "20261206.log", ["first", "authorized on MetaQuotes-Demo", "", ""])
    assert last_journal_line(tmp_path) == "authorized on MetaQuotes-Demo"


def test_last_journal_line_ignores_other_logs(tmp_path: Path) -> None:
    write_journal(tmp_path / "20261206.log", ["terminal line"])
    write_journal(tmp_path / "metaeditor.log", ["compiled FFT.mq5"])
    assert last_journal_line(tmp_path) == "terminal line"


def test_last_journal_line_skips_bom(tmp_path: Path) -> None:
    (tmp_path / "20261206.log").write_bytes("﻿only line\r\n".encode("utf-16-le"))
    assert last_journal_line(tmp_path) == "only line"


@pytest.mark.parametrize("make", ["missing", "empty_dir", "empty_file"])
def test_last_journal_line_none_without_journal(tmp_path: Path, make: str) -> None:
    logs = tmp_path / "logs"
    if make != "missing":
        logs.mkdir()
    if make == "empty_file":
        (logs / "20261206.log").write_bytes(b"")
    assert last_journal_line(logs) is None


def test_check_logged_in_demo() -> None:
    assert check(DEMO, "any", "5012345") == (
        0,
        "logged in: login=5012345 server=MetaQuotes-Demo mode=demo build=5430",
    )


@pytest.mark.parametrize("probe", [None, {**DEMO, "connected": False}])
def test_check_not_logged_in_prints_journal_line(probe: dict | None) -> None:
    assert check(probe, "'5012345': authorization failed", "5012345") == (
        1,
        "MT5 not logged in: '5012345': authorization failed",
    )


def test_check_not_logged_in_without_journal() -> None:
    assert check(None, None, "5012345") == (1, "MT5 not logged in: no journal yet")


@pytest.mark.parametrize("trade_mode", [1, 2])
def test_check_not_a_demo_account(trade_mode: int) -> None:
    assert check({**DEMO, "trade_mode": trade_mode}, None, "5012345") == (1, "not a demo account")


def test_check_not_a_demo_account_before_wrong_account() -> None:
    probe = {**DEMO, "trade_mode": 2, "login": 999}
    assert check(probe, None, "5012345") == (1, "not a demo account")


def test_check_wrong_account() -> None:
    assert check({**DEMO, "login": 777}, None, "5012345") == (
        1,
        "wrong account: login=777, expected 5012345",
    )


def test_check_removes_control_characters_from_broker_strings() -> None:
    code, msg = check(None, "Network\t'5012345': failed\x1b[31m\x07", "5012345")
    assert (code, msg) == (1, "MT5 not logged in: Network '5012345': failed[31m")
    code, msg = check({**DEMO, "server": "Demo\nServer\x00"}, None, "5012345")
    assert msg == "logged in: login=5012345 server=Demo Server mode=demo build=5430"
