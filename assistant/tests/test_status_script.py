"""`status.sh` against the fake `docker` (A0-skeleton AC-23, AC-24, AC-27, AC-28, AC-42, AC-43;
`A0-calendar` AC-20, AC-21; `A2-accounts` AC-27, AC-37)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from scripts import (
    PASSWORD,
    compose_calls,
    docker_calls,
    project_copy,
    run_script,
    set_target,
)

pytestmark = pytest.mark.slow

ZONE = {"TZ": "America/New_York"}
STARTED = "2026-12-07T10:02:11.123456789Z"  # 05:02:11 -05:00 in New York
BACKUP_STARTED = "2026-07-07T10:02:11Z"  # 06:02:11 -04:00
FETCHED = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=1)


def health(calendar: str, polled: str = '"2026-12-07T10:00:00.000Z"', error: str = "null") -> str:
    return (
        '{"status":"ok","version":"1a2b3c4","db":"ok","backtester":"unreachable",'
        f'"calendar_fetched":{calendar},"accounts_polled":{polled},"accounts_poll_error":{error}}}'
    )


def fetched_at(when: datetime) -> str:
    return health(f'"{when:%Y-%m-%dT%H:%M:%S}.000Z"')


def in_new_york(when: datetime) -> str:
    local = when.astimezone(ZoneInfo(ZONE["TZ"]))
    return f"{local:%Y-%m-%d %H:%M:%S %:z}"


HEALTH = fetched_at(FETCHED)
ROOT_DF = (
    "Filesystem      Size  Used Avail Use% Mounted on\n"
    "/dev/vda1       120G   31G   84G  27% /host\n"
)
SYSTEM_DF = """Images space usage:

REPOSITORY      TAG       IMAGE ID       CREATED       SIZE    SHARED SIZE   UNIQUE SIZE   CONTAINERS
assistant-app   current   3f9e2c1aaaaa   2 days ago    200MB   0B            200MB         1

Local Volumes space usage:

VOLUME NAME     LINKS     SIZE
assistant_db    2         4.2MB
backtester_db   1         777MB

Build cache usage: 0B
"""  # noqa: E501


def service(name: str, state: str, health: str, started: str) -> list[dict]:
    cid = f"cid-{name}"
    return [
        {"match": ["ps", "-q", name], "stdout": f"{cid}\n"},
        {"match": ["inspect", cid], "stdout": f"{state} {health} {started} sha256:app\n"},
    ]


def scenario(
    assistant: tuple[str, str] = ("running", "healthy"),
    backup: tuple[str, str] | None = ("running", "healthy"),
    backup_status: str = "none",
    body_exit: int = 0,
    used: str = "27%",
    body: str = HEALTH,
) -> list[dict]:
    return [
        {"match": ["run", "df"], "stdout": ROOT_DF.replace("27%", used)},
        {"match": ["system", "df"], "stdout": SYSTEM_DF},
        {"match": ["exec", "assistant"], "stdout": body + "\n", "exit": body_exit},
        {"match": ["exec", "backup"], "stdout": backup_status + "\n"},
        {
            "match": ["image", "inspect", "sha256:app"],
            "stdout": "assistant-app:current assistant-app:1a2b3c4\n",
        },
        *service("assistant", *assistant, STARTED),
        *(service("backup", *backup, BACKUP_STARTED) if backup else []),
    ]


@pytest.fixture(scope="module")
def shared(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("status"))


@pytest.fixture
def project(shared: Path) -> Path:
    set_target(shared)
    return shared


@pytest.fixture
def backup_on(shared: Path) -> Path:
    set_target(shared, BACKUP_DIR="/srv/backups/assistant")
    return shared


def status(project: Path, answers: list[dict], target: str = "local"):
    return run_script(project, "status.sh", target, scenario=answers, env=ZONE)


def backup_lines(out: str) -> list[str]:
    return [x for x in out.splitlines() if x.startswith(("backup:", "WARNING backup"))]


def test_ac23_prints_tag_state_health_start_time_and_disk(project: Path) -> None:
    result, calls = status(project, scenario(backup=None))
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        "images: app 1a2b3c4",
        "assistant running healthy started 2026-12-07 05:02:11 -05:00",
        f"health: {HEALTH}",
        f"calendar: last fetch {in_new_york(FETCHED)}",
        "accounts: last poll 2026-12-07 05:00:00 -05:00",
        "disk: volume assistant_db 4.2MB",
        "disk: / size 120G used 31G (27%) avail 84G",
    ]
    [df] = [c for c in docker_calls(calls) if "run" in c and "df" in c]
    assert {"--rm", "/:/host:ro", "assistant-app:current"} <= set(df)


def test_ac23_lists_backup_with_backup_dir(backup_on: Path) -> None:
    result, _ = status(backup_on, scenario())
    assert "backup running healthy started 2026-07-07 06:02:11 -04:00" in result.stdout


def test_ac23_prints_the_health_body_on_503(project: Path) -> None:
    result, _ = status(project, scenario(assistant=("running", "unhealthy"), body_exit=1))
    assert f"health: {HEALTH}" in result.stdout


@pytest.mark.parametrize(
    ("assistant", "backup", "code"),
    [
        (("running", "healthy"), ("running", "healthy"), 0),
        (("running", "unhealthy"), ("running", "healthy"), 1),
        (("running", "starting"), ("running", "healthy"), 1),
        (("exited", "healthy"), ("running", "healthy"), 1),
        (("running", "healthy"), ("running", "unhealthy"), 1),
        (("running", "healthy"), None, 1),
    ],
)
def test_ac24_exit_code(backup_on: Path, assistant, backup, code: int) -> None:  # noqa: ANN001
    result, _ = status(backup_on, scenario(assistant=assistant, backup=backup))
    assert result.returncode == code, result.stdout + result.stderr


def test_ac24_exit_1_with_no_container(project: Path) -> None:
    result, _ = status(project, [])
    assert result.returncode == 1
    assert "assistant missing" in result.stdout
    assert "health: unavailable" in result.stdout


def test_ac42_backup_line_in_the_callers_zone(backup_on: Path) -> None:
    when = (datetime.now(UTC) - timedelta(hours=25)).replace(microsecond=0)
    answer = f"last {when:%Y-%m-%dT%H:%M:%SZ} 1a2b3c4d 1572864"
    result, _ = status(backup_on, scenario(backup_status=answer))
    [line] = backup_lines(result.stdout)
    assert line.startswith("backup: last ")
    assert line.endswith(", snapshot 1a2b3c4d, repository 1.5M")
    shown = datetime.strptime(line[len("backup: last ") :].split(",")[0], "%Y-%m-%d %H:%M:%S %z")
    assert shown == when
    assert shown.utcoffset() in (timedelta(hours=-5), timedelta(hours=-4))


def test_ac43_old_backup_warning(backup_on: Path) -> None:
    answer = "last 2020-01-01T03:00:00Z ab12 100"
    result, _ = status(backup_on, scenario(backup_status=answer))
    assert backup_lines(result.stdout)[1].startswith("WARNING backup")
    assert result.returncode == 0  # a warning is not an unhealthy service


@pytest.mark.parametrize("answer", ["none", "restic failed"])
def test_ac43_no_backup_warning(backup_on: Path, answer: str) -> None:
    result, _ = status(backup_on, scenario(backup_status=answer))
    last, warning = backup_lines(result.stdout)
    assert last == ("backup: none" if answer == "none" else "backup: unreadable")
    assert warning.startswith("WARNING backup")


def test_ac43_warning_when_the_backup_service_is_down(backup_on: Path) -> None:
    result, calls = status(backup_on, scenario(backup=("exited", "unhealthy")))
    assert "WARNING backup" in result.stdout
    assert not [c for c in compose_calls(calls, "exec") if "backup" in c]


def calendar_lines(out: str) -> list[str]:
    return [x for x in out.splitlines() if x.startswith(("calendar:", "WARNING calendar"))]


@pytest.mark.parametrize(("hours", "warns"), [(25, False), (27, True)])
def test_ac20_calendar_warning_past_26_h(project: Path, hours: int, warns: bool) -> None:
    when = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=hours)
    result, _ = status(project, scenario(backup=None, body=fetched_at(when)))
    warning = [f"WARNING calendar last fetch is {hours} h old"] if warns else []
    assert calendar_lines(result.stdout) == [
        f"calendar: last fetch {in_new_york(when)}",
        *warning,
    ]
    assert result.returncode == 0  # AC-21


def test_ac20_calendar_warning_before_the_first_fetch(project: Path) -> None:
    result, _ = status(project, scenario(backup=None, body=health("null")))
    assert calendar_lines(result.stdout) == ["calendar: none", "WARNING calendar no fetch yet"]
    assert result.returncode == 0  # AC-21


@pytest.mark.parametrize(
    ("answers", "code"),
    [
        (scenario(backup=None, body=""), 0),
        (scenario(backup=None, body='{"status":"ok","db":"ok"}'), 0),
        (scenario(backup=None, assistant=("running", "unhealthy"), body="", body_exit=1), 1),
        ([], 1),
    ],
)
def test_ac20_calendar_unknown_without_a_health_field(
    project: Path, answers: list[dict], code: int
) -> None:
    result, _ = status(project, answers)
    assert calendar_lines(result.stdout) == [
        "calendar: unknown",
        "WARNING calendar last fetch unknown",
    ]
    assert result.returncode == code  # AC-21: as without the calendar


POLLED = '"2026-12-07T10:00:00.000Z"'
LAST_POLL = "accounts: last poll 2026-12-07 05:00:00 -05:00"


@pytest.mark.parametrize(
    ("polled", "error", "lines"),
    [
        (
            POLLED,
            '"myfxbook_unavailable"',
            [LAST_POLL, "WARNING accounts myfxbook_unavailable"],
        ),
        (
            "null",
            '"credentials_missing"',
            ["accounts: none", "WARNING accounts credentials_missing"],
        ),
        ("null", "null", ["accounts: none", "WARNING accounts no poll yet"]),
    ],
)
def test_ac27_ac37_account_poll_lines(
    project: Path, polled: str, error: str, lines: list[str]
) -> None:
    body = health(f'"{FETCHED:%Y-%m-%dT%H:%M:%S}.000Z"', polled, error)
    result, _ = status(project, scenario(backup=None, body=body))
    found = result.stdout.splitlines()
    assert [x for x in found if x.startswith(("accounts:", "WARNING accounts"))] == lines
    assert result.returncode == 0  # AC-37


def test_ac37_account_poll_unknown_without_a_health_field(project: Path) -> None:
    result, _ = status(project, scenario(backup=None, body='{"status":"ok","db":"ok"}'))
    assert "accounts: unknown\nWARNING accounts last poll unknown\n" in result.stdout
    assert result.returncode == 0  # AC-37


def test_no_backup_lines_without_backup_dir(project: Path) -> None:
    result, _ = status(project, scenario(backup=None))
    assert backup_lines(result.stdout) == []


@pytest.mark.parametrize(("used", "warns"), [("85%", False), ("86%", True), ("100%", True)])
def test_disk_warning_above_85_percent(project: Path, used: str, warns: bool) -> None:
    result, _ = status(project, scenario(backup=None, used=used))
    found = [x for x in result.stdout.splitlines() if x.startswith("WARNING disk")]
    assert found == ([f"WARNING disk / {used.rstrip('%')} % used"] if warns else [])


def test_ac27_prints_every_docker_command_to_stderr_first(backup_on: Path) -> None:
    result, calls = status(backup_on, scenario(), target="server")
    assert docker_calls(calls)
    for call in docker_calls(calls):
        assert "+ " + " ".join(call) in result.stderr
        assert call[1:3] == ["--context", "server"]


def test_ac28_secret_in_no_output(backup_on: Path) -> None:
    result, calls = status(backup_on, scenario())
    assert PASSWORD not in result.stdout + result.stderr
    assert not any(PASSWORD in arg for call in calls for arg in call)
    assert compose_calls(calls, "config") == []


@pytest.mark.parametrize("args", [(), ("staging",)], ids=["none", "missing-file"])
def test_needs_a_target(project: Path, args: tuple) -> None:
    result, calls = run_script(project, "status.sh", *args)
    assert result.returncode == 1
    assert calls == []


def test_ac12_deploy_ends_with_the_status_output(backup_on: Path) -> None:
    answers = [
        {"match": ["info", "{{.DockerRootDir}}"], "stdout": "/var/lib/docker\n"},
        *scenario(),
    ]
    result, _ = run_script(backup_on, "deploy.sh", "local", scenario=answers, env=ZONE)
    assert result.returncode == 0, result.stdout + result.stderr
    assert status(backup_on, scenario())[0].stdout in result.stdout
