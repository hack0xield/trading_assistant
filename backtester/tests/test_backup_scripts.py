"""`backup.sh`, `restore.sh`, and the backup parts of `deploy.sh` and `status.sh` against the fake
`docker` (B1-run-store AC-44–AC-46, AC-48–AC-50, AC-52, plan 1.10–1.12)."""

import json
import re
from pathlib import Path

import pytest
from scripts import PASSWORD, project_copy, run_script
from test_ops_scripts import ROOT_DF, status_scenario

SECRET = "restic-secret-4417"
BACKUP_DIR = "/srv/backups/ta"
ROOT = "/var/lib/docker"
JOB = "backtester.entrypoints.backup"


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("backup"))


def set_target(project: Path, **extra: str) -> None:
    """Rewrite local.env with the backup settings in `extra`."""
    path = project / "deploy/targets/local.env"
    base = [
        line
        for line in path.read_text().splitlines()
        if not line.startswith(("BACKUP_DIR=", "RESTIC_PASSWORD="))
    ]
    path.write_text("\n".join([*base, *(f"{k}={v}" for k, v in extra.items())]) + "\n")
    path.chmod(0o600)


@pytest.fixture
def backup_on(project: Path) -> Path:
    set_target(project, BACKUP_DIR=BACKUP_DIR, RESTIC_PASSWORD=SECRET)
    return project


@pytest.fixture(autouse=True)
def zone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "Europe/Kyiv")


def docker_calls(calls: list[list[str]]) -> list[list[str]]:
    return [c for c in calls if c[0] == "docker"]


def no_secret(result, calls) -> None:  # noqa: ANN001
    assert SECRET not in result.stdout + result.stderr
    assert not any(SECRET in arg for call in calls for arg in call)


# backup.sh (AC-44, AC-52)


@pytest.mark.slow
def test_ac44_backup_runs_the_once_job_and_passes_its_output_on(backup_on: Path) -> None:
    scenario = [{"match": ["run", "backup"], "stdout": "snapshot 1a2b3c4d, repository 4096\n"}]
    result, calls = run_script(backup_on, "backup.sh", "local", scenario=scenario)
    assert result.returncode == 0, result.stderr
    assert "snapshot 1a2b3c4d, repository 4096" in result.stdout
    [call] = docker_calls(calls)
    rest = call[call.index("compose") + 1 :]
    assert rest[:2] == ["--env-file", str(backup_on / "deploy/targets/local.env")]
    assert rest[2:] == ["run", "--rm", "--no-deps", "backup", "python", "-m", JOB, "--once"]
    assert "+ " + " ".join(call) in result.stderr
    no_secret(result, calls)


@pytest.mark.slow
def test_ac52_backup_failure_prints_the_error_and_exits_1(backup_on: Path) -> None:
    scenario = [
        {"match": ["run", "backup"], "stderr": "restic backup exited 1: disk full\n", "exit": 1}
    ]
    result, _calls = run_script(backup_on, "backup.sh", "local", scenario=scenario)
    assert result.returncode == 1
    assert "restic backup exited 1: disk full" in result.stderr


@pytest.mark.slow
def test_backup_without_backup_dir_runs_nothing(project: Path) -> None:
    set_target(project)
    result, calls = run_script(project, "backup.sh", "local")
    assert result.returncode == 1
    assert "BACKUP_DIR is not set" in result.stderr
    assert calls == []


@pytest.mark.slow
@pytest.mark.parametrize("name", ["backup.sh", "restore.sh"])
def test_backup_scripts_need_a_target(project: Path, name: str) -> None:
    result, calls = run_script(project, name)
    assert result.returncode != 0
    assert calls == []


# restore.sh (AC-45, AC-46)


def restore_scenario(*, root: str = ROOT, check_exit: int = 0) -> list[dict]:
    return [
        {"match": ["info"], "stdout": root + "\n"},
        {"match": ["run", "--entrypoint", "sh"], "exit": check_exit},
        {"match": ["run", "backup"], "stdout": "restore ok\nintegrity_check ok\n"},
    ]


@pytest.mark.slow
def test_ac45_restore_runs_the_job_into_the_folder_as_root(backup_on: Path) -> None:
    result, calls = run_script(
        backup_on, "restore.sh", "local", "latest", "/srv/restore/x", scenario=restore_scenario()
    )
    assert result.returncode == 0, result.stderr
    assert "integrity_check ok" in result.stdout
    docker = docker_calls(calls)
    [restore] = [c for c in docker if "compose" in c]
    rest = restore[restore.index("compose") + 3 :]
    assert rest == [
        *["run", "--rm", "--no-deps", "--user", "0", "-v", "/srv/restore/x:/restore", "backup"],
        *["python", "-m", JOB, "--restore", "latest", "/restore"],
    ]
    no_secret(result, calls)


@pytest.mark.slow
def test_ac46_check_reads_the_host_through_a_read_only_mount(backup_on: Path) -> None:
    _result, calls = run_script(
        backup_on, "restore.sh", "local", "1a2b3c4d", "/srv/restore/x", scenario=restore_scenario()
    )
    [check] = [c for c in docker_calls(calls) if "--entrypoint" in c]
    assert "--rm" in check
    assert any(re.fullmatch(r"/:[^:]+:ro", arg) for arg in check), check
    assert not any("/srv/restore" in arg and ":" in arg for arg in check), check
    assert check[-1] == "/srv/restore/x"
    # as uid 10001 a folder under a 0700 parent looks absent, so a full one passed (AC-46)
    assert check[check.index("--user") + 1] == "0", check


@pytest.mark.slow
@pytest.mark.parametrize("dir", [ROOT, f"{ROOT}/volumes/backtester_runs/_data", f"{ROOT}/"])
def test_ac46_refuses_a_folder_inside_the_docker_root(backup_on: Path, dir: str) -> None:
    result, calls = run_script(
        backup_on, "restore.sh", "local", "latest", dir, scenario=restore_scenario()
    )
    assert result.returncode == 2
    assert "restore needs an empty folder outside the volumes" in result.stderr
    assert not any("compose" in c for c in docker_calls(calls))


@pytest.mark.slow
def test_ac46_refuses_a_folder_that_is_not_empty(backup_on: Path) -> None:
    result, calls = run_script(
        backup_on,
        "restore.sh",
        "local",
        "latest",
        "/srv/restore/x",
        scenario=restore_scenario(check_exit=3),
    )
    assert result.returncode == 2
    assert "restore needs an empty folder outside the volumes" in result.stderr
    assert not any("compose" in c for c in docker_calls(calls))


@pytest.mark.slow
def test_a_folder_with_a_name_like_the_docker_root_prefix_is_fine(backup_on: Path) -> None:
    result, _calls = run_script(
        backup_on, "restore.sh", "local", "latest", f"{ROOT}-restore", scenario=restore_scenario()
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.slow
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
def test_restore_rejects_bad_arguments_before_docker(backup_on: Path, args: tuple) -> None:
    result, calls = run_script(backup_on, "restore.sh", "local", *args)
    assert result.returncode == 1
    assert calls == []


# deploy.sh with BACKUP_DIR

DEPLOY_SCENARIO = [
    {"match": ["info", "{{.DockerRootDir}}"], "stdout": ROOT + "\n"},
    {"match": ["info"], "stdout": "27.0\n"},
]


@pytest.mark.slow
def test_deploy_refuses_an_empty_password_without_printing_it(project: Path) -> None:
    set_target(project, BACKUP_DIR=BACKUP_DIR, RESTIC_PASSWORD="")
    result, calls = run_script(project, "deploy.sh", "local", scenario=DEPLOY_SCENARIO)
    assert result.returncode == 1
    assert "RESTIC_PASSWORD is empty" in result.stderr
    assert calls == []


@pytest.mark.slow
def test_deploy_creates_the_backup_dir_as_uid_10001_before_up(backup_on: Path) -> None:
    result, calls = run_script(backup_on, "deploy.sh", "local", scenario=DEPLOY_SCENARIO)
    docker = docker_calls(calls)
    [mk] = [c for c in docker if f"{BACKUP_DIR}:/backup" in c]
    assert mk[mk.index("--user") + 1] == "0"
    assert "chown 10001:10001 /backup" in mk[-1]
    up = next(i for i, c in enumerate(docker) if "up" in c)
    assert docker.index(mk) < up
    no_secret(result, calls)


@pytest.mark.slow
@pytest.mark.parametrize("dir", [ROOT, f"{ROOT}/volumes/x", f"{ROOT}/"])
def test_ac41_deploy_refuses_a_backup_dir_inside_the_docker_root(project: Path, dir: str) -> None:
    set_target(project, BACKUP_DIR=dir, RESTIC_PASSWORD=SECRET)
    result, calls = run_script(project, "deploy.sh", "local", scenario=DEPLOY_SCENARIO)
    assert result.returncode == 1
    assert "inside the Docker root folder" in result.stderr
    assert not any(":/backup" in arg for c in docker_calls(calls) for arg in c)
    assert not any("up" in c or "build" in c for c in docker_calls(calls))


@pytest.mark.slow
@pytest.mark.parametrize("dir", ["/", "/var", "/var/lib", "/var/lib/"])
def test_deploy_refuses_a_backup_dir_holding_the_docker_root(project: Path, dir: str) -> None:
    # deploy chowns and chmods BACKUP_DIR as root: `/` or a parent of the root must never get there
    set_target(project, BACKUP_DIR=dir, RESTIC_PASSWORD=SECRET)
    result, calls = run_script(project, "deploy.sh", "local", scenario=DEPLOY_SCENARIO)
    assert result.returncode == 1
    assert "holds the Docker root folder" in result.stderr
    assert not any(":/backup" in arg for c in docker_calls(calls) for arg in c)
    assert not any("up" in c or "build" in c for c in docker_calls(calls))


@pytest.mark.slow
def test_deploy_without_backup_dir_makes_no_folder(project: Path) -> None:
    set_target(project)
    _result, calls = run_script(project, "deploy.sh", "local", scenario=DEPLOY_SCENARIO)
    assert not any(":/backup" in arg for c in docker_calls(calls) for arg in c)


# status.sh with BACKUP_DIR (AC-48, AC-49, AC-50)

BACKUP_STATUS = "backup:"


def with_backup(
    status_out: str | None, *, state: str | None = "running", root_used: str = "27%"
) -> list[dict]:
    from test_ops_scripts import service  # noqa: PLC0415

    scenario = status_scenario()
    scenario.insert(0, {"match": ["run", "df"], "stdout": ROOT_DF.replace("27%", root_used)})
    scenario += service(
        "backup",
        "backtester-backup-1",
        "cid-backup",
        "sha256:appimage",
        ["backtester-app:current", "backtester-app:1a2b3c4"],
        state,
        "healthy",
        "2026-12-07T10:02:11Z",
    )
    if status_out is not None:
        scenario.insert(0, {"match": ["exec", "backup"], "stdout": status_out + "\n"})
    return scenario


def backup_lines(out: str) -> list[str]:
    return [ln for ln in out.splitlines() if ln.startswith(("backup:", "WARNING"))]


@pytest.mark.slow
def test_ac48_status_prints_the_last_backup_in_the_callers_zone(backup_on: Path) -> None:
    from datetime import UTC, datetime, timedelta  # noqa: PLC0415
    from zoneinfo import ZoneInfo  # noqa: PLC0415

    when = (datetime.now(UTC) - timedelta(hours=3)).replace(microsecond=0)
    iso = when.strftime("%Y-%m-%dT%H:%M:%SZ")
    result, calls = run_script(
        backup_on, "status.sh", "local", scenario=with_backup(f"last {iso} 1a2b3c4d 1572864")
    )
    local = when.astimezone().strftime("%Y-%m-%d %H:%M:%S")  # TZ is Kyiv in the child only
    assert result.returncode == 0, result.stdout + result.stderr
    [line] = [ln for ln in backup_lines(result.stdout) if ln.startswith(BACKUP_STATUS)]
    kyiv = when.astimezone(ZoneInfo("Europe/Kyiv"))
    offset = kyiv.strftime("%z")
    expected = (
        f"{BACKUP_STATUS} last {kyiv:%Y-%m-%d %H:%M:%S} {offset[:3]}:{offset[3:]}, "
        "snapshot 1a2b3c4d, repository 1"
    )
    assert re.fullmatch(re.escape(expected) + r"\.5M", line), (line, local)
    assert not any(ln.startswith("WARNING") for ln in backup_lines(result.stdout))
    assert any("backup" in ln for ln in result.stdout.splitlines() if " running " in ln)
    no_secret(result, calls)


@pytest.mark.slow
def test_ac49_old_backup_warns(backup_on: Path) -> None:
    result, _calls = run_script(
        backup_on, "status.sh", "local", scenario=with_backup("last 2020-01-01T03:00:00Z ab12 100")
    )
    assert any(ln.startswith("WARNING backup") for ln in backup_lines(result.stdout))


@pytest.mark.slow
def test_ac49_no_backup_warns(backup_on: Path) -> None:
    result, _calls = run_script(backup_on, "status.sh", "local", scenario=with_backup("none"))
    out = backup_lines(result.stdout)
    assert "backup: none" in out
    assert any(ln.startswith("WARNING backup") for ln in out)


@pytest.mark.slow
def test_ac49_unreadable_status_warns(backup_on: Path) -> None:
    scenario = with_backup(None)
    scenario.insert(0, {"match": ["exec", "backup"], "stderr": "restic failed\n", "exit": 1})
    result, _calls = run_script(backup_on, "status.sh", "local", scenario=scenario)
    assert any(ln.startswith("WARNING backup") for ln in backup_lines(result.stdout))


@pytest.mark.slow
def test_a_missing_backup_service_warns_and_exits_1(backup_on: Path) -> None:
    result, _calls = run_script(
        backup_on, "status.sh", "local", scenario=with_backup(None, state=None)
    )
    assert result.returncode == 1
    assert any(ln.startswith("WARNING backup") for ln in backup_lines(result.stdout))


@pytest.mark.slow
def test_ac49_fresh_backup_does_not_warn_about_age(backup_on: Path) -> None:
    from datetime import UTC, datetime, timedelta  # noqa: PLC0415

    iso = (datetime.now(UTC) - timedelta(hours=25)).strftime("%Y-%m-%dT%H:%M:%SZ")
    result, _calls = run_script(
        backup_on, "status.sh", "local", scenario=with_backup(f"last {iso} ab12 100")
    )
    assert not any(ln.startswith("WARNING") for ln in backup_lines(result.stdout))


@pytest.mark.slow
def test_no_backup_lines_without_backup_dir(project: Path) -> None:
    set_target(project)
    result, _calls = run_script(project, "status.sh", "local", scenario=status_scenario())
    assert "backup" not in result.stdout.replace("backtester", "")


@pytest.mark.slow
@pytest.mark.parametrize(("used", "warns"), [("86%", True), ("85%", False), ("100%", True)])
def test_ac50_disk_warning_above_85_percent(project: Path, used: str, warns: bool) -> None:
    set_target(project)
    scenario = [
        {"match": ["run", "df"], "stdout": ROOT_DF.replace("27%", used)},
        *status_scenario(),
    ]
    result, _calls = run_script(project, "status.sh", "local", scenario=scenario)
    warning = [ln for ln in result.stdout.splitlines() if ln.startswith("WARNING disk")]
    assert warning == ([f"WARNING disk / {used.rstrip('%')} % used"] if warns else [])


def test_password_constant_is_distinct() -> None:
    assert SECRET != PASSWORD
    assert json.dumps(SECRET)
