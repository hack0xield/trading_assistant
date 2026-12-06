import io
import json
import sys
from collections.abc import Callable
from pathlib import Path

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


def test_launch_writes_private_config_and_returns_terminal_exit_code(tmp_path: Path) -> None:
    config, report = tmp_path / "startup.ini", tmp_path / "report.json"
    code = launch(CREDS, config, fake_cmd(config, report, 7), answers(False, True), poll=0.5)
    seen = json.loads(report.read_text())
    assert code == 7
    assert seen["mode"] == 0o600
    assert "Password=s3cret*-=;pw" in bytes.fromhex(seen["text"]).decode("utf-16")
    assert seen["deleted"] is True
    assert not config.exists()


def test_launch_deletes_config_after_timeout_when_never_logged_in(tmp_path: Path) -> None:
    config, report = tmp_path / "startup.ini", tmp_path / "report.json"
    cmd = fake_cmd(config, report, 3)
    code = launch(CREDS, config, cmd, answers(False), timeout=1, poll=0.05)
    assert code == 3
    assert json.loads(report.read_text())["deleted"] is True


def test_launch_keeps_password_off_the_terminal_command_line(tmp_path: Path) -> None:
    config, report = tmp_path / "startup.ini", tmp_path / "report.json"
    launch(CREDS, config, fake_cmd(config, report, 0), answers(True), poll=0.5)
    argv = json.loads(report.read_text())["argv"]
    assert not any(CREDS.password in arg for arg in argv)
    assert not any(CREDS.password in arg for arg in TERMINAL_CMD)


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


def test_launch_waits_for_terminal_to_stop_when_interrupted(tmp_path: Path) -> None:
    config, done = tmp_path / "startup.ini", tmp_path / "saved"
    cmd = [sys.executable, "-c", SLOW_STOP_TERMINAL, str(done)]

    def interrupted() -> bool:
        raise SystemExit(143)

    try:
        launch(CREDS, config, cmd, interrupted, poll=0.5)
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
