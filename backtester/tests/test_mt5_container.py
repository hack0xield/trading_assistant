"""The mt5 container on the `local` target, with the real demo account (B0-mt5-terminal).

These tests start, restart and reset the local stack. Only they may delete the
`backtester_mt5-terminal` volume, and only with `deploy/targets/local.env` (plan 1.7).
They never print the password: a failed check says what leaked where, not the value.
"""

import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.mt5

PROJECT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT / "deploy" / "targets" / "local.env"
CONTAINER = "backtester-mt5"
VOLUME = "backtester_mt5-terminal"
TERMINAL_DIR = "/home/mt5/.wine/drive_c/Program Files/MetaTrader 5"
SUPERVISORCTL = ["supervisorctl", "-c", "/opt/mt5/supervisord.conf"]
LOGIN_LIMIT = 180  # AC-1, AC-6, AC-7


def target_values() -> dict[str, str]:
    assert ENV_FILE.name == "local.env", "container tests run only against the local target"
    values = {}
    for line in ENV_FILE.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("'\"")
    return values


def run(*args: str, timeout: float = 120, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, cwd=PROJECT, capture_output=True, text=True, timeout=timeout)
    if check and result.returncode != 0:
        raise AssertionError(f"{' '.join(args[:4])} … exited {result.returncode}")
    return result


def compose(*args: str, timeout: float = 120, check: bool = True):
    base = ("docker", "compose", "--env-file", str(ENV_FILE))
    return run(*base, *args, timeout=timeout, check=check)


def in_container(*args: str, timeout: float = 60, check: bool = False):
    return run("docker", "exec", CONTAINER, *args, timeout=timeout, check=check)


def inspect(fmt: str) -> str:
    return run("docker", "inspect", "-f", fmt, CONTAINER).stdout.strip()


def wait_for(condition, limit: float, what: str) -> float:
    """Polls `condition` until it holds; returns the seconds it took."""
    start = time.monotonic()
    while time.monotonic() - start < limit:
        if condition():
            return time.monotonic() - start
        time.sleep(2)
    raise AssertionError(f"{what} not reached within {limit} s")


def healthy() -> bool:
    return inspect("{{.State.Health.Status}}") == "healthy"


def mt5_check_ok() -> bool:
    return in_container("mt5-check", timeout=30).returncode == 0


def terminal_pids() -> set[str]:
    script = (
        "import os\n"
        "for p in os.listdir('/proc'):\n"
        "    try: c = open(f'/proc/{p}/cmdline','rb').read()\n"
        "    except OSError: continue\n"
        "    if b'terminal64.exe' in c and b'mt5ctl' not in c: print(p)\n"
    )
    return set(in_container("python3", "-c", script).stdout.split())


@pytest.fixture
def logged_in() -> None:
    """The stack is up and the terminal is logged in."""
    compose("up", "-d", "--wait", "--wait-timeout", "400", "mt5", timeout=900)


def test_fresh_start_logs_in() -> None:
    """AC-1, with AC-2 and AC-5 on the live terminal."""
    compose("build", "mt5", timeout=1800)
    compose("down", timeout=180)
    if run("docker", "volume", "inspect", VOLUME, check=False).returncode == 0:
        run("docker", "volume", "rm", VOLUME)
    compose("up", "-d", "mt5", timeout=180)
    took = wait_for(healthy, LOGIN_LIMIT, "healthy after a fresh start")
    result = in_container("mt5-check")
    assert result.returncode == 0
    login = target_values()["MT5_LOGIN"]
    assert result.stdout.startswith(f"logged in: login={login} server=")
    assert " mode=demo build=" in result.stdout
    print(f"fresh start healthy after {took:.0f} s")


def test_restart_logs_in_again_without_installer(logged_in: None) -> None:
    """AC-6."""
    run("docker", "restart", CONTAINER, timeout=120)
    took = wait_for(mt5_check_ok, LOGIN_LIMIT, "logged in after a container restart")
    found = in_container("sh", "-c", "find / -xdev -iname 'mt5setup*' 2>/dev/null").stdout
    assert found.strip() == ""
    print(f"logged in {took:.0f} s after restart")


def test_not_logged_in_reports_journal_line(logged_in: None) -> None:
    """AC-3 on the live container."""
    in_container(*SUPERVISORCTL, "stop", "terminal", timeout=90, check=True)
    try:
        result = in_container("mt5-check")
        assert result.returncode == 1
        assert result.stdout.startswith("MT5 not logged in: ")
        assert len(result.stdout.strip().splitlines()) == 1
    finally:
        in_container(*SUPERVISORCTL, "start", "terminal", timeout=90)
        wait_for(mt5_check_ok, LOGIN_LIMIT, "logged in after the terminal starts again")


def test_terminal_exit_logs_in_again_in_same_container(logged_in: None) -> None:
    """AC-7."""
    started = inspect("{{.State.StartedAt}}|{{.RestartCount}}")
    old = terminal_pids()
    assert old, "no terminal64.exe process"
    in_container("sh", "-c", f"kill -9 {' '.join(old)}", check=True)
    took = wait_for(
        lambda: bool(terminal_pids() - old) and mt5_check_ok(),
        LOGIN_LIMIT,
        "logged in after the terminal exits",
    )
    assert inspect("{{.State.StartedAt}}|{{.RestartCount}}") == started
    print(f"logged in {took:.0f} s after the terminal was killed")


SCAN = """
import os, sys
pw = os.environ["MT5_PASSWORD"]
needles = [pw.encode(), pw.encode("utf-16-le")]
skip = os.path.join(sys.argv[1], "Config", "accounts.dat")
hits = []
for root in sys.argv[1:]:
    for d, _, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f)
            if p == skip:
                continue
            try:
                data = open(p, "rb").read()
            except OSError:
                continue
            if any(n in data for n in needles):
                hits.append(p)
for p in os.listdir("/proc"):
    try:
        if needles[0] in open(f"/proc/{p}/cmdline", "rb").read():
            hits.append(f"/proc/{p}/cmdline")
    except OSError:
        pass
print("\\n".join(hits))
sys.exit(1 if hits else 0)
"""


def test_secret_not_in_logs_files_or_check_output(logged_in: None) -> None:
    """AC-9."""
    scan = in_container("python3", "-c", SCAN, TERMINAL_DIR, "/run/mt5", timeout=300)
    assert scan.returncode == 0, f"password found in: {scan.stdout.split()}"
    password = target_values()["MT5_PASSWORD"]
    logs = run("docker", "logs", CONTAINER, timeout=60)
    in_logs = password in logs.stdout or password in logs.stderr
    assert not in_logs, "password found in docker logs"
    check = in_container("mt5-check")
    in_check = password in check.stdout or password in check.stderr
    assert not in_check, "password found in mt5-check output"


def mt5_containers() -> set[str]:
    filt = "label=com.docker.compose.service=mt5"
    return set(run("docker", "ps", "-aq", "--filter", filt).stdout.split())


def test_second_container_refused(logged_in: None) -> None:
    """AC-11."""
    before = mt5_containers()
    try:
        result = compose("up", "-d", "--no-recreate", "--scale", "mt5=2", "mt5", check=False)
        created = mt5_containers() - before
    finally:
        for leftover in mt5_containers() - before:
            run("docker", "rm", "-f", leftover)
    assert result.returncode != 0
    assert created == set()
    assert inspect("{{.State.Running}}") == "true"
