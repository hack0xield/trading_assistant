"""`asst.sh` against the fake `docker` (A0-skeleton AC-27, AC-30, AC-32)."""

from pathlib import Path

import pytest
from scripts import PASSWORD, compose_calls, docker_calls, project_copy, run_script

pytestmark = pytest.mark.slow

RUNNING = {"match": ["ps", "--status", "running", "assistant"], "stdout": "cid-assistant\n"}


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("asst"))


@pytest.mark.parametrize("target", ["local", "server"])
def test_ac30_runs_asst_in_the_running_service(project: Path, target: str) -> None:
    answers = [RUNNING, {"match": ["exec", "asst"], "stdout": "1a2b3c4\n"}]
    result, calls = run_script(project, "asst.sh", target, "version", scenario=answers)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "1a2b3c4\n"
    assert compose_calls(calls, "exec") == [["exec", "-T", "assistant", "asst", "version"]]
    for call in docker_calls(calls):
        assert "+ " + " ".join(call) in result.stderr
        assert call[1:3] == ["--context", "default" if target == "local" else "server"]
    assert PASSWORD not in result.stdout + result.stderr


def test_ac30_arguments_stay_separate_and_never_reach_a_shell(project: Path) -> None:
    args = ["user", "add", "a b", "$(touch pwned)", ";ls", "*", ""]
    result, calls = run_script(project, "asst.sh", "local", *args, scenario=[RUNNING])
    assert result.returncode == 0, result.stderr
    assert compose_calls(calls, "exec") == [["exec", "-T", "assistant", "asst", *args]]
    assert not (project / "pwned").exists()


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
