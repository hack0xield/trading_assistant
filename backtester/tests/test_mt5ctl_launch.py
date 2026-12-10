import io
import json
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from mt5ctl import TERMINAL_CMD, Credentials, follow_journal, launch

CREDS = Credentials("5012345", "s3cret*-=;pw", "MetaQuotes-Demo")

# A fake terminal: records its argv and what it sees of the startup config, then waits
# (up to 5 s) until the config is gone and exits with the code given as its last argument.
FAKE_TERMINAL = """
import json, os, sys, time
config, report, code = sys.argv[1], sys.argv[2], int(sys.argv[3])
st = os.stat(config)
seen = {"argv": sys.argv, "mode": st.st_mode & 0o777, "text": open(config, "rb").read().hex()}
end = time.monotonic() + 5
while os.path.exists(config) and time.monotonic() < end:
    time.sleep(0.02)
seen["deleted"] = not os.path.exists(config)
open(report, "w").write(json.dumps(seen))
sys.exit(code)
"""


def fake_cmd(config: Path, report: Path, code: int) -> list[str]:
    return [sys.executable, "-c", FAKE_TERMINAL, str(config), str(report), str(code)]


def answers(*values: bool) -> Callable[[], bool]:
    it = iter(values)
    return lambda: next(it, values[-1])


@pytest.mark.slow
def test_launch_writes_private_config_and_returns_terminal_exit_code(tmp_path: Path) -> None:
    config, report = tmp_path / "startup.ini", tmp_path / "report.json"
    code = launch(CREDS, config, fake_cmd(config, report, 7), answers(False, True), poll=0.5)
    seen = json.loads(report.read_text())
    assert code == 7
    assert seen["mode"] == 0o600
    assert "Password=s3cret*-=;pw" in bytes.fromhex(seen["text"]).decode("utf-16")
    assert seen["deleted"] is True
    assert not config.exists()


@pytest.mark.slow
def test_launch_deletes_config_after_timeout_when_never_logged_in(tmp_path: Path) -> None:
    config, report = tmp_path / "startup.ini", tmp_path / "report.json"
    cmd = fake_cmd(config, report, 3)
    code = launch(CREDS, config, cmd, answers(False), timeout=1, poll=0.05)
    assert code == 3
    assert json.loads(report.read_text())["deleted"] is True


@pytest.mark.slow
def test_launch_keeps_password_off_the_terminal_command_line(tmp_path: Path) -> None:
    config, report = tmp_path / "startup.ini", tmp_path / "report.json"
    launch(CREDS, config, fake_cmd(config, report, 0), answers(True), poll=0.5)
    argv = json.loads(report.read_text())["argv"]
    assert not any(CREDS.password in arg for arg in argv)
    assert not any(CREDS.password in arg for arg in TERMINAL_CMD)


@pytest.mark.slow
def test_launch_deletes_config_when_terminal_exits_early(tmp_path: Path) -> None:
    config = tmp_path / "startup.ini"
    code = launch(CREDS, config, [sys.executable, "-c", "raise SystemExit(5)"], answers(False))
    assert code == 5
    assert not config.exists()


SLOW_STOP_TERMINAL = """
import signal, sys, time
done = sys.argv[1]
def stop(*_):
    time.sleep(0.5)
    open(done, "w").write("saved")
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
time.sleep(30)
"""


@pytest.mark.slow
def test_launch_waits_for_terminal_to_stop_when_interrupted(tmp_path: Path) -> None:
    config, done = tmp_path / "startup.ini", tmp_path / "saved"
    cmd = [sys.executable, "-c", SLOW_STOP_TERMINAL, str(done)]

    def interrupted() -> bool:
        raise SystemExit(143)

    try:
        # A do-nothing close_cmd: never the host's real `wine taskkill` (B0-deploy-skeleton D-8).
        launch(CREDS, config, cmd, interrupted, poll=0.5, close_cmd=["true"], stop_timeout=1)
    except SystemExit:
        pass
    assert done.read_text() == "saved"
    assert not config.exists()


def test_credentials_repr_hides_password() -> None:
    assert CREDS.password not in repr(CREDS)


def append(path: Path, *lines: str) -> None:
    with path.open("ab") as f:
        f.write("".join(f"{line}\r\n" for line in lines).encode("utf-16-le"))


def run_follower(logs: Path, steps: list[Callable[[], None]]) -> str:
    """Runs the follower; before each poll after the first, runs the next step."""
    out, todo = io.StringIO(), list(steps)

    def stop() -> bool:
        if not todo:
            return True
        todo.pop(0)()
        return False

    follow_journal(logs, out, poll=0, stop=stop)
    return out.getvalue()


def test_follow_journal_prints_new_lines_only(tmp_path: Path) -> None:
    day = tmp_path / "20261206.log"
    append(day, "before start")
    out = run_follower(tmp_path, [lambda: append(day, "line one", "line\ttwo\x1b")])
    assert out == "line one\nline two\n"


def test_follow_journal_waits_for_first_file_and_switches_to_newer_day(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    d1, d2 = logs / "20261206.log", logs / "20261207.log"
    steps = [
        lambda: None,
        lambda: (logs.mkdir(), d1.write_bytes("﻿".encode("utf-16-le")), append(d1, "a")),
        lambda: append(d1, "b"),
        lambda: append(d2, "c"),
        lambda: append(d2, "d"),
    ]
    assert run_follower(logs, steps) == "a\nb\nc\nd\n"


def test_follow_journal_ignores_other_logs(tmp_path: Path) -> None:
    day, editor = tmp_path / "20261206.log", tmp_path / "metaeditor.log"
    append(day, "before start")
    out = run_follower(tmp_path, [lambda: (append(editor, "compiled"), append(day, "journal"))])
    assert out == "journal\n"


def test_follow_journal_waits_for_complete_lines(tmp_path: Path) -> None:
    day = tmp_path / "20261206.log"
    day.write_bytes(b"")
    half = "partial".encode("utf-16-le")
    steps = [
        lambda: day.write_bytes(half[:5]),
        lambda: day.write_bytes(half + "\r\n".encode("utf-16-le")),
    ]
    assert run_follower(tmp_path, steps) == "partial\n"


# Clean stop (B0-deploy-skeleton D-8, AC-33): on SIGTERM, which `main` turns into SystemExit(143),
# `launch` asks the terminal to close with `close_cmd` and waits up to `stop_timeout` for it,
# then falls back to terminate() and kill().

# A fake terminal: says it is ready once its SIGTERM handler is set; exits by itself once the
# close marker exists (a WM_CLOSE); on SIGTERM writes `terminated` and exits.
CLOSABLE_TERMINAL = """
import os, signal, sys, time
marker, ready, terminated = sys.argv[1], sys.argv[2], sys.argv[3]
def stop(*_):
    open(terminated, "w").write("terminated")
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
open(ready, "w").write(str(os.getpid()))
end = time.monotonic() + 30
while not os.path.exists(marker) and time.monotonic() < end:
    time.sleep(0.02)
sys.exit(0)
"""

# A terminal that ignores both the close request and SIGTERM.
STUBBORN_TERMINAL = """
import os, signal, sys, time
ready = sys.argv[1]
signal.signal(signal.SIGTERM, signal.SIG_IGN)
open(ready, "w").write(str(os.getpid()))
time.sleep(60)
"""


def interrupted_when_ready(ready: Path) -> Callable[[], bool]:
    """`is_logged_in` that waits for the fake terminal, then acts like SIGTERM in `main`."""

    def check() -> bool:
        end = time.monotonic() + 10
        while not ready.exists() and time.monotonic() < end:
            time.sleep(0.02)
        raise SystemExit(143)

    return check


def stop_terminal(
    config: Path, cmd: list[str], ready: Path, close_cmd: list[str], stop_timeout: float
) -> float:
    """Run `launch` until the fake SIGTERM; return the seconds it took."""
    start = time.monotonic()
    try:
        launch(
            CREDS,
            config,
            cmd,
            interrupted_when_ready(ready),
            poll=0.05,
            close_cmd=close_cmd,
            stop_timeout=stop_timeout,
        )
    except SystemExit:
        pass
    return time.monotonic() - start


def gone(pid: int) -> bool:
    """True when the process no longer runs (reaped, or a zombie)."""
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except FileNotFoundError:
        return True
    return state == "Z"


EXITED = re.compile(r"mt5ctl: terminal exited after \d+(\.\d+)? s")


def test_ac33_close_cmd_asks_the_terminal_without_force() -> None:
    import mt5ctl

    assert mt5ctl.CLOSE_CMD == ["wine", "taskkill", "/im", "terminal64.exe"]
    assert not any(arg.lower() in ("/f", "-f") for arg in mt5ctl.CLOSE_CMD)
    assert mt5ctl.STOP_TIMEOUT == 45


@pytest.mark.slow
def test_ac33_terminal_closed_by_close_cmd_is_not_terminated(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    config, marker = tmp_path / "startup.ini", tmp_path / "closed"
    ready, terminated = tmp_path / "ready", tmp_path / "terminated"
    cmd = [sys.executable, "-c", CLOSABLE_TERMINAL, str(marker), str(ready), str(terminated)]
    close_cmd = [sys.executable, "-c", "import sys; open(sys.argv[1], 'w')", str(marker)]

    elapsed = stop_terminal(config, cmd, ready, close_cmd, stop_timeout=10)

    assert marker.exists()  # close_cmd ran
    assert not terminated.exists()  # no terminate()
    assert gone(int(ready.read_text()))
    assert elapsed < 5
    assert not config.exists()
    out = capfd.readouterr()
    text = out.out + out.err
    assert "mt5ctl: closing terminal" in text
    assert EXITED.search(text), text
    assert text.index("mt5ctl: closing terminal") < EXITED.search(text).start()


@pytest.mark.slow
def test_ac33_terminal_that_ignores_close_cmd_is_terminated_after_stop_timeout(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    config, marker = tmp_path / "startup.ini", tmp_path / "never-written"
    ready, terminated = tmp_path / "ready", tmp_path / "terminated"
    cmd = [sys.executable, "-c", CLOSABLE_TERMINAL, str(marker), str(ready), str(terminated)]
    close_cmd = [sys.executable, "-c", "pass"]  # does nothing

    elapsed = stop_terminal(config, cmd, ready, close_cmd, stop_timeout=1)

    assert terminated.read_text() == "terminated"  # the terminate() fallback ran
    assert gone(int(ready.read_text()))
    assert 1 <= elapsed < 6
    assert not config.exists()
    out = capfd.readouterr()
    text = out.out + out.err
    assert "mt5ctl: closing terminal" in text
    assert EXITED.search(text), text


@pytest.mark.slow
def test_ac33_terminal_that_ignores_sigterm_is_killed(tmp_path: Path) -> None:
    config, ready = tmp_path / "startup.ini", tmp_path / "ready"
    cmd = [sys.executable, "-c", STUBBORN_TERMINAL, str(ready)]
    close_cmd = [sys.executable, "-c", "pass"]

    elapsed = stop_terminal(config, cmd, ready, close_cmd, stop_timeout=1)

    assert gone(int(ready.read_text()))
    assert elapsed < 20
    assert not config.exists()
