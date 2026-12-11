"""`deploy/bootstrap.sh` on the founder's machine, with the fake `ssh` (B0-deploy-skeleton 2.6).

The fake `ssh` runs non-`sudo` commands locally under a fake `HOME`, so the server's user is the
local `id -un`. `scp`, `sftp` and `rsync` are replaced by stubs that only record their argv, so
no test can reach the real server whatever way the script copies itself there.
"""

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from scripts import PASSWORD, project_copy, run_script

PROJECT = Path(__file__).resolve().parent.parent
SCRIPT = PROJECT / "deploy" / "bootstrap.sh"
REMOTE = "/tmp/bt-bootstrap.sh"
USER = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFakeKeyForTestsOnly admin@laptop\n"

RECORDER = f"""#!{sys.executable}
import json, os, sys
with open(os.path.join(os.environ["FAKE_DOCKER_DIR"], "calls.jsonl"), "a") as f:
    f.write(json.dumps([os.path.basename(sys.argv[0]), *sys.argv[1:]]) + "\\n")
"""


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("bootstrap"))


@pytest.fixture(autouse=True)
def copy_stubs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name in ("scp", "sftp", "rsync"):
        path = stubs / name
        path.write_text(RECORDER)
        path.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stubs}:{os.environ['PATH']}")


def fake_home(tmp_path: Path, authorized_keys: str | None) -> Path:
    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    if authorized_keys is not None:
        (home / ".ssh" / "authorized_keys").write_text(authorized_keys)
    return home


def remote_words(call: list[str]) -> list[str]:
    out: list[str] = []
    for arg in call[1:]:
        try:
            out += shlex.split(arg) if " " in arg else [arg]
        except ValueError:
            out.append(arg)
    return out


def sudo_calls(calls: list[list[str]]) -> list[list[str]]:
    return [c for c in calls if "sudo" in remote_words(c)]


def contains(seq: list[str], sub: list[str]) -> bool:
    return any(seq[i : i + len(sub)] == sub for i in range(len(seq) - len(sub) + 1))


# AC-37


@pytest.mark.slow
@pytest.mark.parametrize(
    "authorized_keys",
    [None, "", "\n\n", "# ssh-ed25519 AAAAC3Nza commented out\n"],
    ids=["no-file", "empty", "blank-lines", "comment-only"],
)
def test_ac37_refuses_without_an_ssh_key(
    project: Path, tmp_path: Path, authorized_keys: str | None
) -> None:
    home = fake_home(tmp_path, authorized_keys)
    result, calls = run_script(project, "deploy/bootstrap.sh", "server", home=home)
    assert result.returncode == 1
    message = f"no SSH key for {USER}; refusing to turn off password login"
    assert message in result.stdout + result.stderr
    assert sudo_calls(calls) == []
    # Nothing changed: the script was not even copied to the server.
    assert not any(REMOTE in arg for call in calls for arg in call)
    assert all(call[0] == "ssh" for call in calls), calls


@pytest.mark.slow
@pytest.mark.parametrize(
    "key",
    [
        KEY,
        "ecdsa-sha2-nistp256 AAAAE2VjZHNhLXNoYTItbmlzdHAyNTYAAAAIFake admin@laptop\n",
        "sk-ssh-ed25519@openssh.com AAAAGnNrLXNzaC1lZDI1NTE5QG9wZW5zc2guY29tFake admin@key\n",
        "# the admin's key\n\n" + KEY,
    ],
    ids=["ed25519", "ecdsa", "security-key", "after-a-comment"],
)
def test_ac37_with_a_key_runs_the_remote_part_with_sudo(
    project: Path, tmp_path: Path, key: str
) -> None:
    home = fake_home(tmp_path, key)
    result, calls = run_script(project, "deploy/bootstrap.sh", "server", home=home)
    assert result.returncode == 0, result.stdout + result.stderr
    [call] = sudo_calls(calls)
    assert call[0] == "ssh"
    args = remote_words(call)
    assert "-t" in args
    assert "vultr-trading-app" in args
    assert contains(args, ["sudo", "bash", REMOTE, "--remote", USER]), call
    # The script was copied to the server before it ran there.
    copies = [c for c in calls[: calls.index(call)] if any(REMOTE in arg for arg in c)]
    assert copies, calls


@pytest.mark.slow
def test_bootstrap_needs_the_target_file(project: Path, tmp_path: Path) -> None:
    home = fake_home(tmp_path, KEY)
    result, calls = run_script(project, "deploy/bootstrap.sh", "staging", home=home)
    assert result.returncode == 1
    assert "missing deploy/targets/staging.env" in result.stderr
    assert calls == []


# AC-18


@pytest.mark.slow
@pytest.mark.parametrize("authorized_keys", ["", KEY], ids=["refused", "ran"])
def test_ac18_bootstrap_prints_no_password(
    project: Path, tmp_path: Path, authorized_keys: str
) -> None:
    home = fake_home(tmp_path, authorized_keys)
    result, calls = run_script(project, "deploy/bootstrap.sh", "server", home=home)
    assert PASSWORD not in result.stdout + result.stderr
    assert not any(PASSWORD in arg for call in calls for arg in call)


# The script text: what the plan fixes for the remote part (AC-34, AC-35, AC-36 are proven on the
# server, plan Verification).


@pytest.mark.slow
def test_bootstrap_script_parses() -> None:
    result = subprocess.run(["bash", "-n", str(SCRIPT)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_bootstrap_script_is_executable() -> None:
    assert SCRIPT.stat().st_mode & 0o111


def text() -> str:
    return SCRIPT.read_text()


def test_ac34_sshd_hardening_file_turns_off_password_and_root_login() -> None:
    t = text()
    assert "/etc/ssh/sshd_config.d/00-hardening.conf" in t
    for line in (
        "PasswordAuthentication no",
        "KbdInteractiveAuthentication no",
        "PermitRootLogin no",
    ):
        assert re.search(rf"^\s*{line}\s*$", t, re.M), line
    assert re.search(r"\bsshd -t\b", t)
    assert re.search(r"\bsshd -T\b", t)


def test_ac35_ufw_denies_incoming_but_ssh() -> None:
    t = text()
    assert re.search(r"\bufw\b.*\bdefault deny incoming\b", t)
    assert re.search(r"\bufw\b.*\ballow \"?\$port\"?/tcp\b", t)


def test_ufw_allows_80_and_443_beside_22_for_the_public_proxy() -> None:
    """B2-run-viewer AC-49."""
    t = text()
    assert re.search(r"for port in 22 80 443; do", t)
    assert '"allow 80/tcp"' in t and '"allow 443/tcp"' in t  # kept, not deleted as strays


def test_ac36_docker_daemon_json_and_boot() -> None:
    t = text()
    assert "/etc/docker/daemon.json" in t
    assert re.search(r'"live-restore"\s*:\s*true', t)
    assert re.search(r'"log-driver"\s*:\s*"local"', t)
    assert re.search(r'"max-size"\s*:\s*"20m"', t)
    assert re.search(r'"max-file"\s*:\s*"5"', t)
    assert re.search(r"systemctl enable --now docker", t)


def test_ac36_swap_and_clock() -> None:
    t = text()
    assert "/swapfile" in t
    assert "/etc/fstab" in t
    assert "timedatectl set-ntp true" in t
