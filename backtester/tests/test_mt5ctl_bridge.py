"""The bridge program in the mt5 container: the terminal gate (AC-34) and its supervisor entry."""

import configparser
from pathlib import Path

import mt5ctl
import pytest

MT5BRIDGE = Path(__file__).resolve().parent.parent / "mt5bridge"


def test_wait_for_terminal_polls_until_running() -> None:
    answers = iter([False, False, True])
    sleeps: list[float] = []

    mt5ctl.wait_for_terminal(lambda: next(answers), sleeps.append, poll=2)

    assert sleeps == [2, 2]


def test_bridge_starts_wine_python_only_once_the_terminal_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    answers = iter([False, False, True])

    def running() -> bool:
        answer = next(answers)
        events.append(f"running={answer}")
        return answer

    def execvp(file: str, args: list[str]) -> None:
        events.append("exec")
        events.append(" ".join(args))
        raise SystemExit(0)

    monkeypatch.setattr(mt5ctl, "terminal_running", running)
    monkeypatch.setattr(mt5ctl.time, "sleep", lambda s: events.append(f"sleep {s}"))
    monkeypatch.setattr(mt5ctl.os, "execvp", execvp)

    with pytest.raises(SystemExit):
        mt5ctl.main(["mt5ctl.py", "bridge"])

    assert events == [
        "running=False",
        "sleep 2",
        "running=False",
        "sleep 2",
        "running=True",
        "exec",
        r"wine C:\Python312\python.exe Z:\opt\mt5\bridge.py",
    ]


@pytest.fixture
def bridge_program() -> configparser.SectionProxy:
    conf = configparser.RawConfigParser()
    conf.read(MT5BRIDGE / "supervisord.conf")
    return conf["program:bridge"]


def test_supervisor_runs_the_wrapper(bridge_program: configparser.SectionProxy) -> None:
    assert bridge_program["command"] == "python3 -u /opt/mt5/mt5ctl.py bridge"
    assert bridge_program["priority"] == "35"
    assert bridge_program["autorestart"] == "true"
    assert bridge_program["stopasgroup"] == "true"
    assert bridge_program["killasgroup"] == "true"
    assert bridge_program["stdout_logfile"] == "/dev/stdout"
    assert bridge_program["redirect_stderr"] == "true"


def test_bridge_never_holds_the_password(bridge_program: configparser.SectionProxy) -> None:
    assert bridge_program["environment"] == 'MT5_PASSWORD=""'


def test_bridge_is_in_the_image() -> None:
    lines = (MT5BRIDGE / "Dockerfile").read_text().splitlines()
    copies = [line for line in lines if line.startswith("COPY")]
    assert any("bridge.py" in line.split() for line in copies)
    assert "!bridge.py" in (MT5BRIDGE / ".dockerignore").read_text().splitlines()


def test_startup_config_allows_algo_trading_for_the_bridge() -> None:
    # Without it the terminal answers every order with 10027 "AutoTrading disabled by client".
    text = mt5ctl.startup_config(mt5ctl.Credentials("5012345", "pw", "MetaQuotes-Demo"))
    conf = configparser.RawConfigParser()
    conf.optionxform = str
    conf.read_string(text)

    assert dict(conf["Experts"]) == {"AllowLiveTrading": "1", "Enabled": "1", "AllowDllImport": "0"}
    assert conf["Common"]["Login"] == "5012345"
