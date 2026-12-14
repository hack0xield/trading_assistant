"""`status.sh`, `logs.sh` and `stop.sh` against the fake `docker` (B0-deploy-skeleton plan 2.4).

The fake answers by argv words (`tests/bin/docker`), so these tests fix how `status.sh` reads the
containers. Per long-running service (`mt5`, `api`) it may find the container either by
`dc ps -a -q <service>` or by its name (`backtester-mt5`, `backtester-api-1`), then:

- `docker --context <ctx> inspect --format '<template>' <container>` prints one line:
  `<State.Status> <State.Health.Status> <State.StartedAt> <Image>`; a missing container makes it
  exit 1 with `Error: No such object`;
- `docker --context <ctx> image inspect --format '<template>' <image>` prints the image's
  `RepoTags`, separated by whitespace;
- `dc exec -T api python -c …` prints the health endpoint's body (exit 1 on a 503);
- `docker --context <ctx> system df -v` prints Docker's own table;
- `docker --context <ctx> run --rm … backtester-app:current df -h /host` prints `df`'s table.
"""

import json
import re
from pathlib import Path

import pytest
from scripts import PASSWORD, project_copy, run_script

CONTEXTS = {"local": "default", "server": "server"}

MT5_STARTED = "2026-12-07T10:02:11.123456789Z"  # EST (UTC-5): 05:02:11 in New York
API_STARTED = "2026-07-07T10:02:11Z"  # EDT (UTC-4): 06:02:11 in New York
HEALTH_OK = json.dumps(
    {
        "status": "ok",
        "version": "1a2b3c4",
        "mt5": {"connected": True, "server": "MetaQuotes-Demo", "build": 6380, "mode": "demo"},
    }
)
HEALTH_DEGRADED = json.dumps(
    {"status": "degraded", "version": "1a2b3c4", "reason": "terminal not connected"}
)

SYSTEM_DF = """Images space usage:

REPOSITORY       TAG       IMAGE ID       CREATED       SIZE      SHARED SIZE   UNIQUE SIZE   CONTAINERS
backtester-mt5   current   3f9e2c1aaaaa   2 days ago    2.1GB     0B            2.1GB         1

Containers space usage:

CONTAINER ID   IMAGE                   COMMAND   LOCAL VOLUMES   SIZE      CREATED      STATUS    NAMES
cid-mt5        backtester-mt5:current  "init"    1               12MB      2 days ago   Up 2 days backtester-mt5

Local Volumes space usage:

VOLUME NAME               LINKS     SIZE
backtester_mt5-terminal   1         3.9GB
othervol_cache            0         777MB

Build cache usage: 0B
"""  # noqa: E501
ROOT_DF = (
    "Filesystem      Size  Used Avail Use% Mounted on\n"
    "/dev/vda1       120G   31G   84G  27% /host\n"
)


def service(
    name: str,
    container: str,
    cid: str,
    image: str,
    tags: list[str],
    state: str | None,
    health: str,
    started: str,
) -> list[dict]:
    """Fake answers for one service's container; `state=None`: no container exists."""
    if state is None:
        return [
            {"match": ["ps", name], "stdout": ""},
            {
                "match": ["inspect", container],
                "stderr": f"Error: No such object: {container}\n",
                "exit": 1,
            },
        ]
    line = f"{state} {health} {started} {image}\n"
    repo = tags[0].split(":")[0]
    return [
        {"match": ["ps", name], "stdout": f"{cid}\n"},
        {"match": ["image", "inspect", image], "stdout": "\n".join(tags) + "\n"},
        {"match": ["image", "inspect", f"{repo}:current"], "stdout": "\n".join(tags) + "\n"},
        {"match": ["inspect", container], "stdout": line},
        {"match": ["inspect", cid], "stdout": line},
    ]


def status_scenario(
    mt5: tuple[str | None, str] = ("running", "healthy"),
    api: tuple[str | None, str] = ("running", "healthy"),
    body: str = HEALTH_OK,
    refdata: tuple[str | None, str] = ("running", "healthy"),
    worker: tuple[str | None, str] = ("running", "healthy"),
    live: tuple[str | None, str] = ("running", "healthy"),
    runs: str = "2",
    body_exit: int = 0,
) -> list[dict]:
    return [
        {"match": ["run", "df"], "stdout": ROOT_DF},
        {"match": ["system", "df"], "stdout": SYSTEM_DF},
        {"match": ["exec", "api"], "stdout": body + "\n", "exit": body_exit},
        {"match": ["exec", "live"], "stdout": runs + "\n"},
        *service(
            "mt5",
            "backtester-mt5",
            "cid-mt5",
            "sha256:mt5image",
            ["backtester-mt5:3f9e2c1", "backtester-mt5:current"],
            *mt5,
            MT5_STARTED,
        ),
        *service(
            "api",
            "backtester-api-1",
            "cid-api",
            "sha256:appimage",
            ["backtester-app:current", "backtester-app:1a2b3c4"],
            *api,
            API_STARTED,
        ),
        *service(
            "refdata",
            "backtester-refdata-1",
            "cid-refdata",
            "sha256:appimage",
            ["backtester-app:current", "backtester-app:1a2b3c4"],
            *refdata,
            API_STARTED,
        ),
        *service(
            "worker",
            "backtester-worker-1",
            "cid-worker",
            "sha256:appimage",
            ["backtester-app:current", "backtester-app:1a2b3c4"],
            *worker,
            API_STARTED,
        ),
        *service(
            "live",
            "backtester-live-1",
            "cid-live",
            "sha256:appimage",
            ["backtester-app:current", "backtester-app:1a2b3c4"],
            *live,
            API_STARTED,
        ),
    ]


def labelled(stdout: str) -> list[dict]:
    """`docker ps` filtered on the project label prints these container IDs."""
    label = "label=com.docker.compose.project=backtester"
    return [
        {"match": ["ps", label], "stdout": stdout},
        {"match": ["ps", f"--filter={label}"], "stdout": stdout},
    ]


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return project_copy(tmp_path_factory.mktemp("ops"))


@pytest.fixture(autouse=True)
def caller_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    """The scripts run in this machine's zone; pin it (B1-walking-skeleton AC-45)."""
    monkeypatch.setenv("TZ", "America/New_York")


def docker_calls(calls: list[list[str]]) -> list[list[str]]:
    return [c for c in calls if c[0] == "docker"]


def compose_calls(calls: list[list[str]]) -> list[list[str]]:
    """The arguments after `compose --env-file <file>` of each compose call."""
    out = []
    for c in docker_calls(calls):
        if "compose" in c:
            rest = c[c.index("compose") + 1 :]
            if rest[:1] == ["--env-file"]:
                rest = rest[2:]
            out.append(rest)
    return out


def lines(text: str) -> list[str]:
    return [line.rstrip() for line in text.splitlines()]


# Every script (AC-17, AC-18, plan 1.6)

RUNS = [
    ("status.sh", (), status_scenario()),
    ("logs.sh", ("api", "--since", "1h"), [{"match": ["logs"], "stdout": "a log line\n"}]),
    ("logs.sh", (), []),
    (
        "stop.sh",
        (),
        labelled("cid-run\n"),
    ),
]
RUN_IDS = ["status", "logs-api", "logs-all", "stop"]


@pytest.mark.slow
@pytest.mark.parametrize("target", ["local", "server"])
@pytest.mark.parametrize(("name", "args", "scenario"), RUNS, ids=RUN_IDS)
def test_ac17_every_docker_command_printed_to_stderr_first(
    project: Path, target: str, name: str, args: tuple, scenario: list[dict]
) -> None:
    result, calls = run_script(project, name, target, *args, scenario=scenario)
    docker = docker_calls(calls)
    assert docker, result.stderr
    for call in docker:
        assert "+ " + " ".join(call) in result.stderr
        # Every command goes to the target's daemon.
        assert "--context" in call, call
        assert call[call.index("--context") + 1] == CONTEXTS[target]


@pytest.mark.slow
@pytest.mark.parametrize("target", ["local", "server"])
@pytest.mark.parametrize(("name", "args", "scenario"), RUNS, ids=RUN_IDS)
def test_ac18_password_in_no_output(
    project: Path, target: str, name: str, args: tuple, scenario: list[dict]
) -> None:
    result, calls = run_script(project, name, target, *args, scenario=scenario)
    assert PASSWORD not in result.stdout + result.stderr
    assert not any(PASSWORD in arg for call in calls for arg in call)


@pytest.mark.slow
@pytest.mark.parametrize(("name", "args", "scenario"), RUNS, ids=RUN_IDS)
def test_ac18_compose_config_never_called(
    project: Path, name: str, args: tuple, scenario: list[dict]
) -> None:
    _result, calls = run_script(project, name, "local", *args, scenario=scenario)
    assert not any("config" in call for call in docker_calls(calls))


@pytest.mark.slow
@pytest.mark.parametrize("name", ["status.sh", "logs.sh", "stop.sh"])
def test_scripts_need_a_target(project: Path, name: str) -> None:
    result, calls = run_script(project, name)
    assert result.returncode != 0
    assert calls == []


@pytest.mark.slow
@pytest.mark.parametrize("name", ["status.sh", "logs.sh", "stop.sh"])
def test_missing_target_file_runs_no_docker(project: Path, name: str) -> None:
    result, calls = run_script(project, name, "staging")
    assert result.returncode == 1
    assert "missing deploy/targets/staging.env" in result.stderr
    assert calls == []


# status.sh (AC-13, AC-14)


@pytest.mark.slow
def test_ac13_status_prints_tags_states_health_and_start_times(project: Path) -> None:
    result, _calls = run_script(project, "status.sh", "local", scenario=status_scenario())
    out = lines(result.stdout)
    assert "images: app 1a2b3c4 mt5 3f9e2c1" in out
    assert "mt5 running healthy started 2026-12-07 05:02:11 -05:00" in out
    assert "api running healthy started 2026-07-07 06:02:11 -04:00" in out
    assert "refdata running healthy started 2026-07-07 06:02:11 -04:00" in out
    assert f"health: {HEALTH_OK}" in out


@pytest.mark.slow
def test_status_start_times_follow_the_callers_zone(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TZ", "Europe/Kyiv")
    result, _calls = run_script(project, "status.sh", "local", scenario=status_scenario())
    out = lines(result.stdout)
    assert "mt5 running healthy started 2026-12-07 12:02:11 +02:00" in out
    assert "api running healthy started 2026-07-07 13:02:11 +03:00" in out


@pytest.mark.slow
def test_ac13_status_prints_disk_use_of_project_volumes_and_root(project: Path) -> None:
    result, calls = run_script(project, "status.sh", "local", scenario=status_scenario())
    disk = [line for line in lines(result.stdout) if line.startswith("disk:")]
    volume = [line for line in disk if "backtester_mt5-terminal" in line]
    assert len(volume) == 1 and "3.9GB" in volume[0], disk
    assert not any("othervol_cache" in line for line in disk)
    root = [line for line in disk if "120G" in line]
    assert len(root) == 1 and ("27%" in root[0] or "31G" in root[0]), disk
    # `/` is read in a throwaway container from the app image, mounted read-only.
    [df] = [c for c in docker_calls(calls) if "run" in c and "df" in c]
    assert "--rm" in df
    assert "backtester-app:current" in df
    assert any(re.search(r"^/:[^:]+:ro$", arg) or "readonly" in arg for arg in df), df


@pytest.mark.slow
def test_ac13_status_prints_health_body_on_503(project: Path) -> None:
    scenario = status_scenario(api=("running", "unhealthy"), body=HEALTH_DEGRADED, body_exit=1)
    result, _calls = run_script(project, "status.sh", "local", scenario=scenario)
    assert f"health: {HEALTH_DEGRADED}" in lines(result.stdout)
    assert "api running unhealthy started 2026-07-07 06:02:11 -04:00" in lines(result.stdout)


@pytest.mark.slow
def test_ac14_status_exits_0_when_mt5_and_api_are_healthy(project: Path) -> None:
    result, _calls = run_script(project, "status.sh", "local", scenario=status_scenario())
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.slow
@pytest.mark.parametrize("refdata", [("running", "unhealthy"), ("running", "starting"), (None, "")])
def test_status_exits_1_unless_refdata_is_healthy(project: Path, refdata: tuple) -> None:
    """B1-reference-data AC-52, plan 1.18."""
    scenario = status_scenario(refdata=refdata)
    result, _calls = run_script(project, "status.sh", "local", scenario=scenario)
    assert result.returncode == 1, result.stdout + result.stderr


@pytest.mark.slow
@pytest.mark.parametrize("worker", [("running", "unhealthy"), ("running", "starting"), (None, "")])
def test_status_lists_worker_and_exits_1_unless_it_is_healthy(project: Path, worker: tuple) -> None:
    """B4-jobs AC-40."""
    ok, _ = run_script(project, "status.sh", "local", scenario=status_scenario())
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "worker running healthy" in ok.stdout
    result, _calls = run_script(
        project, "status.sh", "local", scenario=status_scenario(worker=worker)
    )
    assert result.returncode == 1, result.stdout + result.stderr


@pytest.mark.slow
@pytest.mark.parametrize("live", [("running", "unhealthy"), ("running", "starting"), (None, "")])
def test_ac_50_status_lists_live_with_its_running_runs_and_exits_1_unless_healthy(
    project: Path, live: tuple
) -> None:
    """B3-live-runner AC-50."""
    ok, calls = run_script(project, "status.sh", "local", scenario=status_scenario())
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "live running healthy" in ok.stdout
    assert "live runs: 2 running" in ok.stdout
    result, _calls = run_script(project, "status.sh", "local", scenario=status_scenario(live=live))
    assert result.returncode == 1, result.stdout + result.stderr
    assert "live runs: " in result.stdout


@pytest.mark.slow
@pytest.mark.parametrize(
    ("mt5", "api"),
    [
        (("running", "unhealthy"), ("running", "healthy")),
        (("running", "starting"), ("running", "healthy")),
        (("running", "healthy"), ("running", "unhealthy")),
        (("running", "healthy"), ("running", "starting")),
        (("running", "healthy"), ("exited", "unhealthy")),
        (("exited", "healthy"), ("running", "healthy")),
        ((None, ""), ("running", "healthy")),
        (("running", "healthy"), (None, "")),
    ],
    ids=[
        "mt5-unhealthy",
        "mt5-starting",
        "api-unhealthy",
        "api-starting",
        "api-exited",
        "mt5-exited",
        "mt5-missing",
        "api-missing",
    ],
)
def test_ac14_status_exits_1_unless_every_service_is_healthy(
    project: Path, mt5: tuple, api: tuple
) -> None:
    scenario = status_scenario(mt5=mt5, api=api)
    result, _calls = run_script(project, "status.sh", "local", scenario=scenario)
    assert result.returncode == 1, result.stdout + result.stderr


@pytest.mark.slow
@pytest.mark.parametrize(("health", "code"), [("healthy", 0), ("unhealthy", 1)])
def test_status_shows_the_proxy_with_public_host(tmp_path: Path, health: str, code: int) -> None:
    """B2-run-viewer 6.14: without a certificate the proxy is unhealthy and status says so."""
    copy = project_copy(tmp_path)
    target = copy / "deploy/targets/local.env"
    target.write_text(target.read_text() + "PUBLIC_HOST=203.0.113.7.sslip.io\n")
    proxy = service(
        "proxy",
        "backtester-proxy-1",
        "cid-proxy",
        "sha256:caddyimage",
        ["caddy:2.10.2-alpine"],
        "running",
        health,
        API_STARTED,
    )
    result, _calls = run_script(copy, "status.sh", "local", scenario=status_scenario() + proxy)
    assert result.returncode == code, result.stdout + result.stderr
    assert f"proxy running {health} started" in result.stdout


ENV_TEMPLATE = "{{range .Config.Env}}{{println .}}{{end}}"


@pytest.mark.slow
@pytest.mark.parametrize(
    ("file_value", "container_env", "shown"),
    [
        ("", "TZ=UTC\nPUBLIC_ACCESS=open\nPUBLIC_HOST=h.example\n", "open"),
        ("open", "TZ=UTC\nPUBLIC_ACCESS=read-only\n", "read-only"),
        ("open", "TZ=UTC\n", "read-only"),
        (None, None, "read-only"),
        ("", None, "read-only"),
        ("open", None, "open"),
    ],
    ids=[
        "container-open",
        "container-wins",
        "no-var",
        "no-container-unset",
        "empty",
        "fallback-open",
    ],
)
def test_b6_ac6_status_prints_the_mode_of_the_public_proxy(
    tmp_path: Path, file_value: str | None, container_env: str | None, shown: str
) -> None:
    """B6-open-access AC-6: the running proxy's `PUBLIC_ACCESS`, else the target file's."""
    copy = project_copy(tmp_path)
    target = copy / "deploy/targets/local.env"
    access = "" if file_value is None else f"PUBLIC_ACCESS={file_value}\n"
    target.write_text(target.read_text() + "PUBLIC_HOST=203.0.113.7.sslip.io\n" + access)
    proxy = service(
        "proxy",
        "backtester-proxy-1",
        "cid-proxy",
        "sha256:caddyimage",
        ["caddy:2.10.2-alpine"],
        "running" if container_env is not None else None,
        "healthy",
        API_STARTED,
    )
    if container_env is not None:
        proxy.insert(0, {"match": ["inspect", ENV_TEMPLATE], "stdout": container_env})
    result, _calls = run_script(copy, "status.sh", "local", scenario=status_scenario() + proxy)
    assert f"public: {shown}\n" in result.stdout, result.stdout + result.stderr
    assert result.stdout.count("public:") == 1


@pytest.mark.slow
def test_b6_status_prints_no_public_line_without_public_host(project: Path) -> None:
    target = project / "deploy/targets/local.env"
    target.write_text(target.read_text() + "PUBLIC_ACCESS=open\n")
    result, _calls = run_script(project, "status.sh", "local", scenario=status_scenario())
    assert "public:" not in result.stdout


# logs.sh (AC-15)


@pytest.mark.slow
@pytest.mark.parametrize(
    ("args", "tail"),
    [
        ((), []),
        (("api",), ["api"]),
        (("mt5", "--since", "1h"), ["--since", "1h", "mt5"]),
        (("--since", "10m"), ["--since", "10m"]),
    ],
    ids=["all", "one-service", "service-since", "all-since"],
)
def test_ac15_logs_follows_the_last_200_lines(project: Path, args: tuple, tail: list) -> None:
    scenario = [{"match": ["logs"], "stdout": "mt5-1 | a log line\n"}]
    result, calls = run_script(project, "logs.sh", "local", *args, scenario=scenario)
    assert result.returncode == 0, result.stderr
    assert compose_calls(calls) == [["logs", "-f", "--tail", "200", *tail]]
    [call] = docker_calls(calls)
    assert call[call.index("--env-file") + 1] == str(project / "deploy/targets/local.env")
    assert "mt5-1 | a log line" in result.stdout


# stop.sh (AC-16)

FORBIDDEN = {"down", "rm", "volume", "prune", "-v", "--volumes", "kill"}


@pytest.mark.slow
def test_ac16_stop_stops_compose_then_labelled_containers(project: Path) -> None:
    scenario = labelled("cid-run-1\ncid-run-2\n")
    result, calls = run_script(project, "stop.sh", "local", scenario=scenario)
    assert result.returncode == 0, result.stderr
    docker = docker_calls(calls)
    assert compose_calls(calls)[0] == ["stop"]
    first_compose_stop = next(i for i, c in enumerate(docker) if "compose" in c)
    [ps] = [c for c in docker if "compose" not in c and "ps" in c]
    assert "-a" not in ps and "--all" not in ps  # running containers only
    stops = [c for c in docker if "compose" not in c and "stop" in c]
    stopped = {arg for c in stops for arg in c[c.index("stop") + 1 :]}
    assert {"cid-run-1", "cid-run-2"} <= stopped
    assert all(docker.index(c) > first_compose_stop for c in stops)


@pytest.mark.slow
def test_ac16_stop_with_no_other_container_running(project: Path) -> None:
    result, calls = run_script(project, "stop.sh", "local", scenario=[])
    assert result.returncode == 0, result.stderr
    assert compose_calls(calls) == [["stop"]]
    assert not [c for c in docker_calls(calls) if "compose" not in c and "stop" in c]


@pytest.mark.slow
def test_ac16_stop_removes_nothing(project: Path) -> None:
    scenario = labelled("cid-run\n")
    _result, calls = run_script(project, "stop.sh", "local", scenario=scenario)
    for call in docker_calls(calls):
        assert not FORBIDDEN & set(call), call


# B1-walking-skeleton AC-48: the price-cache, db and runs volumes survive deploy and stop.

VOLUME_REMOVAL = re.compile(
    r"down\b[^\n]*(-v\b|--volumes)|volume\s+(rm|prune)|system\s+prune|--volumes"
)


@pytest.mark.parametrize("name", ["deploy.sh", "stop.sh", "deploy/lib.sh"])
def test_ac48_scripts_never_remove_volumes(name: str) -> None:
    text = (Path(__file__).resolve().parent.parent / name).read_text()
    assert not VOLUME_REMOVAL.search(text), VOLUME_REMOVAL.search(text)


@pytest.mark.parametrize(
    "line",
    ["dc down -v", "dc down --remove-orphans --volumes", "d volume rm backtester_runs",
     "d volume prune -f", "d system prune -af"],
)  # fmt: skip
def test_volume_removal_pattern_catches(line: str) -> None:
    assert VOLUME_REMOVAL.search(line)
