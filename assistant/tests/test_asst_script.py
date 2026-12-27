"""`asst.sh` against the fake `docker` (A0-skeleton AC-27, AC-30, AC-32; account-source AC-12)."""

from pathlib import Path

import pytest
from scripts import PASSWORD, compose_calls, docker_calls, project_copy, run_script

pytestmark = pytest.mark.slow

RUNNING = {"match": ["ps", "--status", "running", "assistant"], "stdout": "cid-assistant\n"}
ZONE = {"TZ": "Europe/Kyiv"}


def exec_call(zone: str, *args: str, target: str = "local") -> list[str]:
    env = ["-e", f"ASST_TIMEZONE={zone}", "-e", f"ASST_TARGET={target}"]
    return ["exec", "-T", *env, "assistant", "asst", *args]


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("asst"))


@pytest.mark.parametrize("target", ["local", "server"])
def test_ac30_runs_asst_in_the_running_service(project: Path, target: str) -> None:
    answers = [RUNNING, {"match": ["exec", "asst"], "stdout": "1a2b3c4\n"}]
    result, calls = run_script(project, "asst.sh", target, "version", scenario=answers, env=ZONE)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "1a2b3c4\n"
    assert compose_calls(calls, "exec") == [exec_call("Europe/Kyiv", "version", target=target)]
    for call in docker_calls(calls):
        assert "+ " + " ".join(call) in result.stderr
        assert call[1:3] == ["--context", "default" if target == "local" else "server"]
    assert PASSWORD not in result.stdout + result.stderr


def test_ac30_arguments_stay_separate_and_never_reach_a_shell(project: Path) -> None:
    args = ["user", "add", "a b", "$(touch pwned)", ";ls", "*", ""]
    result, calls = run_script(project, "asst.sh", "local", *args, scenario=[RUNNING], env=ZONE)
    assert result.returncode == 0, result.stderr
    assert compose_calls(calls, "exec") == [exec_call("Europe/Kyiv", *args)]
    assert not (project / "pwned").exists()


def localtime_link(folder: Path, path: str) -> str:
    """A link like /etc/localtime to `path` under `folder`."""
    zone_file = folder / path
    zone_file.parent.mkdir(parents=True, exist_ok=True)
    zone_file.touch()
    link = folder / "localtime"
    link.symlink_to(zone_file)
    return str(link)


@pytest.mark.parametrize(
    ("tz", "linked", "zone"),
    [
        ("America/New_York", "zoneinfo/Asia/Tokyo", "America/New_York"),
        (":America/New_York", "zoneinfo/Asia/Tokyo", "America/New_York"),
        ("", "zoneinfo/Asia/Tokyo", "Asia/Tokyo"),
        (":/etc/localtime", "zoneinfo/Asia/Tokyo", "Asia/Tokyo"),
        ("", "plain/localtime-copy", ""),
    ],
)
def test_ac12_passes_the_callers_zone(
    project: Path, tmp_path: Path, tz: str, linked: str, zone: str
) -> None:
    env = {"TZ": tz, "ASST_LOCALTIME": localtime_link(tmp_path, linked)}
    result, calls = run_script(project, "asst.sh", "local", "version", scenario=[RUNNING], env=env)
    assert result.returncode == 0, result.stderr
    assert compose_calls(calls, "exec") == [exec_call(zone, "version")]


@pytest.mark.parametrize("code", [1, 2, 7])
def test_ac30_exits_with_asst_exit_code(project: Path, code: int) -> None:
    answers = [RUNNING, {"match": ["exec"], "exit": code}]
    result, _ = run_script(project, "asst.sh", "local", "nope", scenario=answers)
    assert result.returncode == code


@pytest.mark.parametrize("target", ["local", "server"])
def test_ac32_not_running_names_the_service_and_the_target(project: Path, target: str) -> None:
    result, calls = run_script(project, "asst.sh", target, "version")
    assert result.returncode == 1
    assert f"the assistant service is not running on {target}" in result.stderr
    assert compose_calls(calls, "exec") == []


def test_ac32_docker_not_answering(project: Path) -> None:
    result, calls = run_script(
        project, "asst.sh", "local", "version", scenario=[{"match": ["ps"], "exit": 1}]
    )
    assert result.returncode == 1
    assert "cannot reach Docker on local" in result.stderr
    assert compose_calls(calls, "exec") == []


def test_needs_a_target(project: Path) -> None:
    result, calls = run_script(project, "asst.sh")
    assert result.returncode == 1
    assert calls == []
