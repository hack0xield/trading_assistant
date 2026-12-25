"""`logs.sh` and `stop.sh` against the fake `docker` (A0-skeleton AC-25–AC-28)."""

import re
from pathlib import Path

import pytest
from scripts import (
    PASSWORD,
    PROJECT,
    compose_calls,
    docker_calls,
    project_copy,
    run_script,
)

CONTEXTS = {"local": "default", "server": "server"}
LABEL = "label=com.docker.compose.project=assistant"
RUNS = [
    ("logs.sh", ("assistant", "--since", "1h")),
    ("logs.sh", ()),
    ("stop.sh", ()),
]
RUN_IDS = ["logs-one", "logs-all", "stop"]
SCENARIO = [
    {"match": ["ps", LABEL], "stdout": "cid-run-1\ncid-run-2\n"},
    {"match": ["logs"], "stdout": "assistant-1 | a log line\n"},
]


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("ops"))


@pytest.mark.slow
@pytest.mark.parametrize("target", ["local", "server"])
@pytest.mark.parametrize(("name", "args"), RUNS, ids=RUN_IDS)
def test_ac27_prints_every_docker_command_to_stderr_first(
    project: Path, target: str, name: str, args: tuple
) -> None:
    result, calls = run_script(project, name, target, *args, scenario=SCENARIO)
    assert result.returncode == 0, result.stderr
    assert docker_calls(calls)
    for call in docker_calls(calls):
        assert "+ " + " ".join(call) in result.stderr
        assert call[call.index("--context") + 1] == CONTEXTS[target]


@pytest.mark.slow
@pytest.mark.parametrize(("name", "args"), RUNS, ids=RUN_IDS)
def test_ac28_secret_in_no_output(project: Path, name: str, args: tuple) -> None:
    result, calls = run_script(project, name, "server", *args, scenario=SCENARIO)
    assert PASSWORD not in result.stdout + result.stderr
    assert not any(PASSWORD in arg for call in calls for arg in call)
    assert not any("config" in call for call in docker_calls(calls))


@pytest.mark.slow
@pytest.mark.parametrize("name", ["logs.sh", "stop.sh"])
@pytest.mark.parametrize("args", [(), ("staging",)], ids=["none", "missing-file"])
def test_scripts_need_a_target(project: Path, name: str, args: tuple) -> None:
    result, calls = run_script(project, name, *args)
    assert result.returncode != 0
    assert calls == []


@pytest.mark.slow
@pytest.mark.parametrize(
    ("args", "tail"),
    [
        ((), []),
        (("assistant",), ["assistant"]),
        (("backup", "--since", "1h"), ["--since", "1h", "backup"]),
    ],
    ids=["all", "service", "service-since"],
)
def test_ac25_logs_follow_the_last_200_lines(project: Path, args: tuple, tail: list) -> None:
    result, calls = run_script(project, "logs.sh", "local", *args, scenario=SCENARIO)
    assert result.returncode == 0, result.stderr
    assert compose_calls(calls) == [["logs", "-f", "--tail", "200", *tail]]
    assert "a log line" in result.stdout


@pytest.mark.slow
@pytest.mark.parametrize("args", [("--since",), ("--until", "1h")])
def test_ac25_logs_refuse_bad_arguments(project: Path, args: tuple) -> None:
    result, calls = run_script(project, "logs.sh", "local", *args)
    assert result.returncode == 1
    assert "usage:" in result.stderr
    assert calls == []


@pytest.mark.slow
def test_ac26_stop_stops_compose_then_every_other_container(project: Path) -> None:
    result, calls = run_script(project, "stop.sh", "local", scenario=SCENARIO)
    assert result.returncode == 0, result.stderr
    assert compose_calls(calls) == [["stop"]]
    assert docker_calls(calls)[-1][3:] == ["stop", "cid-run-1", "cid-run-2"]
    for call in docker_calls(calls):
        assert not {"down", "rm", "volume", "prune", "-v", "--volumes", "kill"} & set(call), call


@pytest.mark.slow
def test_ac26_stop_with_no_other_container(project: Path) -> None:
    result, calls = run_script(project, "stop.sh", "local")
    assert result.returncode == 0, result.stderr
    assert len(docker_calls(calls)) == 2


@pytest.mark.parametrize("name", ["deploy.sh", "stop.sh", "deploy/lib.sh"])
def test_ac26_stop_and_deploy_never_remove_volumes(name: str) -> None:
    removal = re.compile(r"down\b[^\n]*(-v\b|--volumes)|volume\s+(rm|prune)|system\s+prune")
    assert not removal.search((PROJECT / name).read_text())
