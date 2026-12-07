"""Linux-side control of the MT5 terminal in the `mt5` container: stdlib only, Python 3.12+."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

CREDENTIAL_VARS = ("MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER")
DEMO_TRADE_MODE = 0  # ACCOUNT_TRADE_MODE_DEMO

# The startup config lives on the container's tmpfs (D-3); Wine maps / to Z:.
CONFIG_PATH = Path("/run/mt5/startup.ini")
TERMINAL_CMD = [
    "wine",
    r"C:\Program Files\MetaTrader 5\terminal64.exe",
    "/portable",
    r"/config:Z:\run\mt5\startup.ini",
]
PROBE_CMD = ["wine", r"C:\Python312\python.exe", r"Z:\opt\mt5\probe.py"]
BRIDGE_CMD = ["wine", r"C:\Python312\python.exe", r"Z:\opt\mt5\bridge.py"]
PROBE_TIMEOUT = 15
# WM_CLOSE, so the terminal saves its data; no /f (B0-deploy-skeleton D-8).
CLOSE_CMD = ["wine", "taskkill", "/im", "terminal64.exe"]
# STOP_TIMEOUT for the close, then TERM_TIMEOUT after SIGTERM: together below stopwaitsecs=50
# in supervisord.conf.
STOP_TIMEOUT = 45
TERM_TIMEOUT = 3
# "Max bars in chart" also caps the bars the terminal serves per symbol and timeframe
# (B0-data-sources AC-7, D-5); the default 100,000 holds about 3 months of M1. The deepest
# series, EURUSD M1, held 10.13M bars on 2026-12-06 and grows by about 0.37M a year.
MAX_BARS = 11_000_000
SUPERVISOR_CONF = "/opt/mt5/supervisord.conf"


class ConfigError(Exception):
    """A credential variable is unusable. The message names the variable, never its value."""


@dataclass(frozen=True)
class Credentials:
    login: str
    password: str
    server: str

    def __repr__(self) -> str:
        return f"Credentials(login={self.login!r}, password='***', server={self.server!r})"


def read_credentials(env: Mapping[str, str]) -> Credentials:
    values = []
    for var in CREDENTIAL_VARS:
        value = env.get(var, "")
        if not value.strip():
            raise ConfigError(f"{var} is missing or empty")
        if "\n" in value or "\r" in value:
            raise ConfigError(f"{var} contains a line break")
        values.append(value)
    return Credentials(*values)


def startup_config(c: Credentials) -> str:
    """The terminal's `/config:` file: log in, and skip the news and proxy dialogs (spec 6.5).

    `[Experts]` turns on Algo Trading, which the bridge's orders need, and keeps DLL imports
    off (B0-mt5-bridge AC-36, D-12). The bridge still refuses orders on a non-demo account (AC-5).
    `[Charts]` raises the bars served per symbol and timeframe (B0-data-sources D-5).
    """
    lines = [
        "[Common]",
        f"Login={c.login}",
        f"Password={c.password}",
        f"Server={c.server}",
        "ProxyEnable=0",
        "CertInstall=0",
        "NewsEnable=0",
        "[Experts]",
        "AllowLiveTrading=1",
        "Enabled=1",
        "AllowDllImport=0",
        "[Charts]",
        f"MaxBars={MAX_BARS}",
    ]
    return "\r\n".join(lines) + "\r\n"


def clean(text: str) -> str:
    """One line of plain text: whitespace controls become spaces, other controls are dropped."""
    out = []
    for ch in text:
        if ch in "\t\n\r\v\f":
            out.append(" ")
        elif not unicodedata.category(ch).startswith("C"):
            out.append(ch)
    return " ".join("".join(out).split())


def _newest_log(logs_dir: Path) -> Path | None:
    """The terminal's newest day journal. The folder also holds `metaeditor.log`."""
    files = sorted(logs_dir.glob("[0-9]" * 8 + ".log")) if logs_dir.is_dir() else []
    return files[-1] if files else None


def last_journal_line(logs_dir: Path) -> str | None:
    """The last non-empty line of the newest `YYYYMMDD.log` (UTF-16 LE), or None."""
    newest = _newest_log(logs_dir)
    if newest is None:
        return None
    text = newest.read_bytes().decode("utf-16-le", errors="replace").lstrip("﻿")
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else None


def check(probe: dict | None, journal_line: str | None, expected_login: str) -> tuple[int, str]:
    """The login check's exit code and message (AC-2, AC-3, AC-4, AC-12)."""
    if probe is None or not probe.get("connected"):
        reason = clean(journal_line) if journal_line is not None else "no journal yet"
        return 1, f"MT5 not logged in: {reason}"
    if probe.get("trade_mode") != DEMO_TRADE_MODE:
        return 1, "not a demo account"
    login = clean(str(probe.get("login")))
    if login != expected_login:
        return 1, f"wrong account: login={login}, expected {expected_login}"
    server = clean(str(probe.get("server")))
    build = clean(str(probe.get("build")))
    return 0, f"logged in: login={login} server={server} mode=demo build={build}"


def launch(
    creds: Credentials,
    config_path: Path,
    terminal_cmd: list[str],
    is_logged_in: Callable[[], bool],
    timeout: float = 180,
    poll: float = 5,
    close_cmd: list[str] = CLOSE_CMD,
    stop_timeout: float = STOP_TIMEOUT,
) -> int:
    """Start the terminal with a startup config that exists only until login or `timeout` (D-3).

    Returns the terminal's exit code, so the supervisor restarts it (AC-7). When interrupted
    (SIGTERM becomes SystemExit in `main`), closes the terminal with `close_cmd` first and
    waits up to `stop_timeout` before it signals the terminal (B0-deploy-skeleton D-8).
    """
    fd = os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-16", newline="") as f:
        f.write(startup_config(creds))
    proc = None
    try:
        # Its own process group: supervisord's stopasgroup SIGTERM would otherwise reach the
        # terminal directly, and Wine exits about 20 ms after it, before the close request.
        proc = subprocess.Popen(terminal_cmd, process_group=0)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                proc.wait(timeout=poll)
                break
            except subprocess.TimeoutExpired:
                pass
            if is_logged_in():
                break
        config_path.unlink(missing_ok=True)
        return proc.wait()
    except BaseException:
        if proc is not None:
            _stop(proc, close_cmd, stop_timeout)
        raise
    finally:
        config_path.unlink(missing_ok=True)


def _stop(proc: subprocess.Popen, close_cmd: list[str], stop_timeout: float) -> None:
    """Close the terminal, then SIGTERM and SIGKILL its process group if it hangs on."""
    if proc.poll() is not None:
        return
    print("mt5ctl: closing terminal", file=sys.stderr, flush=True)
    start = time.monotonic()
    try:
        subprocess.run(close_cmd, timeout=stop_timeout, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"mt5ctl: close command failed: {clean(str(e))}", file=sys.stderr, flush=True)
    try:
        proc.wait(timeout=max(0.0, stop_timeout - (time.monotonic() - start)))
    except subprocess.TimeoutExpired:
        print("mt5ctl: terminal did not close, terminating", file=sys.stderr, flush=True)
        _signal_group(proc, signal.SIGTERM)
        try:
            proc.wait(timeout=TERM_TIMEOUT)
        except subprocess.TimeoutExpired:
            _signal_group(proc, signal.SIGKILL)
            proc.wait()
    elapsed = time.monotonic() - start
    print(f"mt5ctl: terminal exited after {elapsed:.1f} s", file=sys.stderr, flush=True)


def _signal_group(proc: subprocess.Popen, sig: signal.Signals) -> None:
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass


def follow_journal(logs_dir: Path, out: TextIO, poll: float, stop: Callable[[], bool]) -> None:
    """Copy lines the terminal adds to its journal to `out` as UTF-8, following day files."""
    current = _newest_log(logs_dir)
    offset = current.stat().st_size if current else 0
    pending = b""

    def read_new() -> None:
        nonlocal offset, pending
        if current is None:
            return
        try:
            with current.open("rb") as f:
                f.seek(offset)
                data = f.read()
        except FileNotFoundError:
            return
        offset += len(data)
        pending += data
        end, i = -1, pending.find(b"\n\x00")
        while i != -1:
            if i % 2 == 0:
                end = i
            i = pending.find(b"\n\x00", i + 1)
        if end == -1:
            return
        text = pending[: end + 2].decode("utf-16-le", errors="replace")
        pending = pending[end + 2 :]
        for line in text.splitlines():
            line = clean(line.lstrip("\ufeff"))
            if line:
                out.write(line + "\n")
        out.flush()

    while True:
        read_new()
        newer = _newest_log(logs_dir)
        if newer is not None and newer != current:
            current, offset, pending = newer, 0, b""
            read_new()
        if stop():
            return
        time.sleep(poll)


def run_probe() -> dict | None:
    """The account as the terminal's API reports it (D-4), or None if the probe fails."""
    try:
        result = subprocess.run(PROBE_CMD, capture_output=True, text=True, timeout=PROBE_TIMEOUT)
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        probe = json.loads(lines[-1]) if lines else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return probe if isinstance(probe, dict) else None


def terminal_running() -> bool:
    try:
        result = subprocess.run(
            ["supervisorctl", "-c", SUPERVISOR_CONF, "status", "terminal"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return "RUNNING" in result.stdout


def wait_for_terminal(
    is_running: Callable[[], bool], sleep: Callable[[float], None], poll: float = 2
) -> None:
    """Return once the supervisor reports the terminal running (B0-mt5-bridge AC-34, D-10)."""
    while not is_running():
        sleep(poll)


def terminal_dir() -> Path:
    prefix = Path(os.environ.get("WINEPREFIX", Path.home() / ".wine"))
    return prefix / "drive_c" / "Program Files" / "MetaTrader 5"


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) == 2 else ""
    if command == "launch":
        try:
            creds = read_credentials(os.environ)
        except ConfigError as e:
            print(f"mt5ctl: {e}", file=sys.stderr)
            return 2

        def on_sigterm(*_: object) -> None:
            # A second SIGTERM must not cut the clean stop short (D-8).
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            sys.exit(143)

        signal.signal(signal.SIGTERM, on_sigterm)

        def logged_in() -> bool:
            return check(run_probe(), None, creds.login)[0] == 0

        return launch(creds, CONFIG_PATH, TERMINAL_CMD, logged_in)
    if command == "bridge":
        # The bridge's initialize() starts a terminal when none runs, so start it only once
        # the supervisor's terminal runs (B0-mt5-bridge D-10).
        wait_for_terminal(terminal_running, time.sleep)
        os.execvp(BRIDGE_CMD[0], BRIDGE_CMD)
    if command == "journal":
        follow_journal(terminal_dir() / "logs", sys.stdout, poll=2, stop=lambda: False)
        return 0
    if command == "check":
        # The probe's initialize() starts a terminal when none runs, so ask the supervisor first.
        probe = run_probe() if terminal_running() else None
        journal_line = last_journal_line(terminal_dir() / "logs")
        code, message = check(probe, journal_line, os.environ.get("MT5_LOGIN", ""))
        print(message)
        if code:
            _to_container_log(f"mt5-check: {message}")
        return code
    print("usage: mt5ctl.py launch|bridge|journal|check", file=sys.stderr)
    return 2


def _to_container_log(line: str) -> None:
    """Health check output is not in `docker logs`; PID 1's stderr is (spec 7.3)."""
    try:
        with open("/proc/1/fd/2", "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main(sys.argv))
