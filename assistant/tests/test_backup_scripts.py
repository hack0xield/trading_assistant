"""`backup.sh` and `restore.sh` against the fake `docker` (A0-skeleton AC-27, AC-28, AC-37–40)."""

import re
from pathlib import Path

import pytest
from scripts import PASSWORD, compose_calls, docker_calls, project_copy, run_script, set_target

pytestmark = pytest.mark.slow

BACKUP_DIR = "/srv/backups/assistant"
ROOT = "/var/lib/docker"
JOB = "assistant.entrypoints.backup"


@pytest.fixture(scope="module")
def shared(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("backup"))


@pytest.fixture
def project(shared: Path) -> Path:
    set_target(shared, BACKUP_DIR=BACKUP_DIR)
    return shared


def printed_and_secret_free(result, calls: list[list[str]]) -> None:  # noqa: ANN001
    for call in docker_calls(calls):
        assert "+ " + " ".join(call) in result.stderr
    assert PASSWORD not in result.stdout + result.stderr
    assert not any(PASSWORD in arg for call in calls for arg in call)


def test_ac37_backup_runs_the_once_job_and_passes_its_output_on(project: Path) -> None:
    answers = [{"match": ["run", "backup"], "stdout": "snapshot 1a2b3c4d, repository 4096\n"}]
    result, calls = run_script(project, "backup.sh", "local", scenario=answers)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "snapshot 1a2b3c4d, repository 4096\n"
    assert compose_calls(calls) == [
        ["run", "--rm", "--no-deps", "backup", "python", "-m", JOB, "--once"]
    ]
    printed_and_secret_free(result, calls)


@pytest.mark.parametrize("code", [1, 125])
def test_ac38_backup_failure_prints_the_error_and_exits_1(project: Path, code: int) -> None:
    error = "restic backup exited 1: disk full\n"
    answers = [{"match": ["run", "backup"], "stderr": error, "exit": code}]
    result, _ = run_script(project, "backup.sh", "local", scenario=answers)
    assert result.returncode == 1
    assert error in result.stderr


@pytest.mark.parametrize(
    ("name", "args"), [("backup.sh", ()), ("restore.sh", ("latest", "/srv/x"))]
)
def test_without_backup_dir_nothing_runs(shared: Path, name: str, args: tuple) -> None:
    set_target(shared)
    result, calls = run_script(shared, name, "local", *args)
    assert result.returncode == 1
    assert "BACKUP_DIR is not set" in result.stderr
    assert calls == []


@pytest.mark.parametrize("name", ["backup.sh", "restore.sh"])
def test_scripts_need_a_target(project: Path, name: str) -> None:
    result, calls = run_script(project, name)
    assert result.returncode != 0
    assert calls == []


def restore(project: Path, snapshot: str, folder: str, check_exit: int = 0):
    answers = [
        {"match": ["info"], "stdout": ROOT + "\n"},
        {"match": ["run", "--entrypoint", "sh"], "exit": check_exit},
        {"match": ["run", "backup"], "stdout": "restore ok\nintegrity_check ok\n"},
    ]
    return run_script(project, "restore.sh", "local", snapshot, folder, scenario=answers)


def test_ac39_restore_runs_the_job_into_the_folder_as_root(project: Path) -> None:
    result, calls = restore(project, "latest", "/srv/restore/x")
    assert result.returncode == 0, result.stderr
    assert "integrity_check ok" in result.stdout
    assert compose_calls(calls) == [
        [
            *["run", "--rm", "--no-deps", "--user", "0", "-v", "/srv/restore/x:/restore"],
            *["backup", "python", "-m", JOB, "--restore", "latest", "/restore"],
        ]
    ]
    printed_and_secret_free(result, calls)


def test_ac39_restore_fails_when_the_job_fails(project: Path) -> None:
    answers = [
        {"match": ["info"], "stdout": ROOT + "\n"},
        {"match": ["run", "backup"], "stderr": "integrity_check failed\n", "exit": 1},
    ]
    result, _ = run_script(project, "restore.sh", "local", "latest", "/srv/x", scenario=answers)
    assert result.returncode == 1
    assert "integrity_check failed" in result.stderr


def test_ac40_restore_checks_the_folder_through_a_read_only_mount(project: Path) -> None:
    _, calls = restore(project, "1a2b3c4d", "/srv/restore/x")
    [check] = [c for c in docker_calls(calls) if "--entrypoint" in c]
    assert "--rm" in check and "assistant-app:current" in check
    assert any(re.fullmatch(r"/:[^:]+:ro", arg) for arg in check), check
    assert not any("/srv/restore" in arg and ":" in arg for arg in check), check
    assert check[-1] == "/srv/restore/x"
    assert check[check.index("--user") + 1] == "0", check


@pytest.mark.parametrize("folder", [ROOT, f"{ROOT}/", f"{ROOT}/volumes/assistant_db/_data"])
def test_ac40_restore_refuses_a_folder_inside_a_volume(project: Path, folder: str) -> None:
    result, calls = restore(project, "latest", folder)
    assert result.returncode == 2
    assert "restore needs an empty folder outside the volumes" in result.stderr
    assert compose_calls(calls) == []


def test_ac40_restore_refuses_a_folder_that_is_not_empty(project: Path) -> None:
    result, calls = restore(project, "latest", "/srv/restore/x", check_exit=3)
    assert result.returncode == 2
    assert "restore needs an empty folder outside the volumes" in result.stderr
    assert compose_calls(calls) == []


@pytest.mark.parametrize(
    "args",
    [
        ("latest", "relative/dir"),
        ("latest", "/srv/a b"),
        ("latest", "/srv/../etc"),
        ("latest", "/srv/a:b"),
        ("../x", "/srv/x"),
        ("latest;ls", "/srv/x"),
    ],
)
def test_restore_rejects_bad_arguments_before_docker(project: Path, args: tuple) -> None:
    result, calls = restore(project, *args)
    assert result.returncode == 1
    assert calls == []
