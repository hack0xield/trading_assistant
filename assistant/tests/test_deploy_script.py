"""`deploy.sh` against the fake `docker`, in a git copy of the project (A0-skeleton AC-12–AC-20,
AC-27, AC-28, AC-36). `status.sh` is a stub here; it has tests of its own.

The fake answers by argv words (`tests/bin/docker`): an entry matches when its words appear in
argv in that order. Entries are tried in order, so the more specific ones come first.
"""

from pathlib import Path

import pytest
from scripts import (
    API_KEY,
    PASSWORD,
    compose_calls,
    docker_calls,
    git,
    project_copy,
    run_script,
    set_target,
)

pytestmark = pytest.mark.slow

STATUS_STUB = '#!/usr/bin/env bash\necho "status of $1"\nexit "${STUB_STATUS:-0}"\n'
CONTEXTS = {"local": "default", "server": "server"}
ROOT = "/var/lib/docker"
BACKUP_DIR = "/srv/backups/assistant"
DOCKER_ROOT = {"match": ["info", "{{.DockerRootDir}}"], "stdout": ROOT + "\n"}
NO_IMAGE = {"match": ["image", "inspect", "--format"], "exit": 1}
UP_FAILS = {"match": ["compose", "up"], "exit": 1}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return project_copy(tmp_path, stubs={"status.sh": STATUS_STUB})


def deploy(project: Path, target: str, scenario: list[dict] | None = None, **env: str):
    return run_script(project, "deploy.sh", target, scenario=scenario, env=env)


def head(project: Path) -> str:
    return git(project, "rev-parse", "--short", "HEAD").strip()


def assert_nothing_changed(calls: list[list[str]]) -> None:
    for word in ("build", "up", "rm", "stop", "down"):
        assert compose_calls(calls, word) == [], word
    assert not [c for c in docker_calls(calls) if c[3:4] in (["tag"], ["run"])]


@pytest.mark.parametrize("target", ["local", "server"])
def test_ac27_a_deploy_runs_no_eval(project: Path, target: str) -> None:
    result, calls = deploy(project, target)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not [c for c in calls if "eval" in c]


@pytest.mark.parametrize("target", ["local", "server"])
def test_ac12_deploys_and_prints_the_status(project: Path, target: str) -> None:
    result, calls = deploy(project, target)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"status of {target}" in result.stdout
    up = ["up", "-d", "--remove-orphans", "--wait", "--wait-timeout", "300"]
    assert compose_calls(calls, "up") == [up]


def test_ac12_wait_timeout_from_the_target_file(project: Path) -> None:
    set_target(project, WAIT_TIMEOUT="45")
    result, calls = deploy(project, "local")
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose_calls(calls, "up")[0][-2:] == ["--wait-timeout", "45"]


def test_ac12_exit_code_is_the_status(project: Path) -> None:
    result, _ = deploy(project, "local", STUB_STATUS="1")
    assert result.returncode == 1


def test_ac13_missing_target_file(project: Path) -> None:
    (project / "deploy/targets/server.env").unlink()
    result, calls = deploy(project, "server")
    assert result.returncode == 1
    assert "missing deploy/targets/server.env" in result.stderr
    assert calls == []


def test_ac13_target_file_readable_by_others(project: Path) -> None:
    (project / "deploy/targets/local.env").chmod(0o640)
    result, calls = deploy(project, "local")
    assert result.returncode == 1
    assert "must be chmod 600" in result.stderr
    assert calls == []


def test_ac13_missing_variable_stops_before_any_image_moves(project: Path) -> None:
    error = "required variable X is missing a value: X is missing or empty\n"
    scenario = [{"match": ["compose", "ps", "-a", "-q"], "exit": 1, "stderr": error}]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode != 0
    assert "X is missing or empty" in result.stderr
    assert_nothing_changed(calls)


@pytest.mark.parametrize("target", ["local", "server"])
def test_ac13_docker_not_answering(project: Path, target: str) -> None:
    result, calls = deploy(project, target, [{"match": ["info"], "exit": 1}, NO_IMAGE])
    assert result.returncode == 1
    assert f"cannot reach Docker on {target}" in result.stderr
    assert_nothing_changed(calls)


def test_ac14_creates_the_missing_docker_context(project: Path) -> None:
    result, calls = deploy(project, "server", [{"match": ["context", "inspect"], "exit": 1}])
    assert result.returncode == 0, result.stdout + result.stderr
    create = ["docker", "context", "create", "server", "--docker", "host=ssh://vultr-trading-app"]
    assert create in calls
    assert calls.index(create) < next(i for i, c in enumerate(calls) if "info" in c)


def test_ac14_existing_context_is_kept(project: Path) -> None:
    result, calls = deploy(project, "server")
    assert result.returncode == 0, result.stdout + result.stderr
    assert not [c for c in calls if c[1:3] == ["context", "create"]]


def test_ac14_local_touches_no_context(project: Path) -> None:
    result, calls = deploy(project, "local")
    assert result.returncode == 0, result.stdout + result.stderr
    assert all(c[1:3] == ["--context", "default"] for c in docker_calls(calls))


@pytest.mark.parametrize("path", ["README.md", "notes.txt", "../other.txt"])
def test_ac15_server_refuses_a_tree_that_is_not_clean(project: Path, path: str) -> None:
    (project / path).write_text("changed\n")
    result, calls = deploy(project, "server", [NO_IMAGE])
    assert result.returncode == 1
    assert "working tree not clean" in result.stderr
    assert docker_calls(calls) == []


def test_ac16_local_deploys_uncommitted_changes_as_dirty(project: Path) -> None:
    (project / "src" / "assistant" / "__init__.py").write_text("# changed\n")
    result, calls = deploy(project, "local")
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"deploying uncommitted changes as {head(project)}-dirty" in result.stdout
    # A dirty image is always rebuilt.
    assert compose_calls(calls, "build") == [["build", "assistant"]]


def test_ac17_build_is_tagged_with_the_short_sha(project: Path, tmp_path: Path) -> None:
    """The fake docker records argv only, so a wrapper records `APP_TAG` of `build` and `up`."""
    log = tmp_path / "tags.txt"
    wrapper = tmp_path / "bin" / "docker"
    wrapper.parent.mkdir()
    fake = Path(__file__).resolve().parent / "bin" / "docker"
    wrapper.write_text(
        "#!/usr/bin/env bash\n"
        f'[[ " $* " == *" build assistant "* ]] && echo "build ${{APP_TAG:-}}" >> {log}\n'
        f'[[ " $* " == *" up "* ]] && echo "up ${{APP_TAG:-}}" >> {log}\n'
        f'exec {fake} "$@"\n'
    )
    wrapper.chmod(0o755)
    bin_dirs = f"{wrapper.parent}:{fake.parent}:/usr/local/bin:/usr/bin:/bin"
    result, _ = deploy(project, "server", [NO_IMAGE], PATH=bin_dirs)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"building assistant-app:{head(project)}" in result.stdout
    assert log.read_text().splitlines() == [f"build {head(project)}", "up "]


def test_ac17_an_existing_tag_is_reused(project: Path) -> None:
    result, calls = deploy(project, "server")
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose_calls(calls, "build") == []
    tag = f"assistant-app:{head(project)}"
    assert ["docker", "--context", "server", "tag", tag, "assistant-app:current"] in calls


def test_ac18_prunes_beyond_the_3_newest_tags_but_never_one_in_use(project: Path) -> None:
    images = (
        "current sha256:a5\nt5 sha256:a5\nt4 sha256:a4\n<none> sha256:x\n"
        "t3 sha256:a3\nt2 sha256:a2\nt1 sha256:a1\n"
    )
    scenario = [
        {"match": ["image", "ls", "assistant-app"], "stdout": images},
        {"match": ["inspect", "--format", "{{.Image}}"], "stdout": "sha256:a5\nsha256:a1\n"},
        {"match": ["--context", "server", "ps", "-a", "-q"], "stdout": "cid-a\ncid-run\n"},
    ]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 0, result.stdout + result.stderr
    assert [c[5:] for c in calls if c[3:5] == ["image", "rm"]] == [["assistant-app:t2"]]
    prune = ["image", "prune", "-f", "--filter", "label=assistant.image"]
    assert ["docker", "--context", "server", *prune] in calls


def test_ac18_no_prune_when_the_deploy_fails(project: Path) -> None:
    images = {"match": ["image", "ls"], "stdout": "t5 a\nt4 b\nt3 c\nt2 d\nt1 e\n"}
    result, calls = deploy(project, "server", [UP_FAILS, images])
    assert result.returncode == 1
    assert not [c for c in calls if c[3:5] in (["image", "rm"], ["image", "prune"])]


def test_ac19_not_healthy_prints_ps_and_the_logs_of_unhealthy_services(project: Path) -> None:
    set_target(project, BACKUP_DIR=BACKUP_DIR)
    scenario = [
        DOCKER_ROOT,
        UP_FAILS,
        {"match": ["compose", "ps", "-a", "-q", "assistant"], "stdout": "cid-a\n"},
        {"match": ["compose", "ps", "-a", "-q", "backup"], "stdout": "cid-b\n"},
        {"match": ["inspect", "cid-a"], "stdout": "unhealthy\n"},
        {"match": ["inspect", "cid-b"], "stdout": "healthy\n"},
        {"match": ["compose", "logs", "assistant"], "stdout": "a log line\n"},
    ]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 1
    assert "services not healthy within 300 s" in result.stdout
    assert ["ps", "-a"] in compose_calls(calls, "ps")
    assert compose_calls(calls, "logs") == [["logs", "--no-color", "--tail", "100", "assistant"]]
    assert "a log line" in result.stdout
    for word in ("stop", "down", "rm", "kill"):
        assert compose_calls(calls, word) == []
    assert "status of" not in result.stdout


def test_ac19_a_missing_container_counts_as_not_healthy(project: Path) -> None:
    result, calls = deploy(project, "local", [UP_FAILS])
    assert result.returncode == 1
    assert compose_calls(calls, "logs") == [["logs", "--no-color", "--tail", "100", "assistant"]]


@pytest.mark.parametrize("target", ["local", "server"])
def test_ac20_missing_trading_network_is_created_before_up(project: Path, target: str) -> None:
    scenario = [{"match": ["network", "inspect", "trading"], "exit": 1}]
    result, calls = deploy(project, target, scenario)
    assert result.returncode == 0, result.stdout + result.stderr
    create = [c for c in calls if c[3:5] == ["network", "create"]]
    assert [c[5:] for c in create] == [["trading"]]
    assert calls.index(create[0]) < next(i for i, c in enumerate(calls) if "up" in c)


def test_ac20_existing_trading_network_is_left_alone(project: Path) -> None:
    result, calls = deploy(project, "local")
    assert result.returncode == 0, result.stdout + result.stderr
    words = [c[4] for c in docker_calls(calls) if c[3:4] == ["network"]]
    assert words == ["inspect"]


def test_ac27_prints_every_docker_command_to_stderr_first(project: Path) -> None:
    result, calls = deploy(project, "server", [NO_IMAGE])
    printed = [line[2:] for line in result.stderr.splitlines() if line.startswith("+ ")]
    for call in docker_calls(calls):
        command = " ".join(call)
        assert any(p == command or p.endswith(" " + command) for p in printed), command
        assert call[1] == "context" or call[1:3] == ["--context", CONTEXTS["server"]]


@pytest.mark.parametrize("outcome", [[], [NO_IMAGE], [UP_FAILS]], ids=["ok", "build", "failed"])
def test_ac28_secret_in_no_output(project: Path, outcome: list[dict]) -> None:
    set_target(project, BACKUP_DIR=BACKUP_DIR)
    result, calls = deploy(project, "local", [DOCKER_ROOT, *outcome])
    for secret in (PASSWORD, API_KEY):
        assert secret not in result.stdout + result.stderr
        assert all(secret not in " ".join(c) for c in calls)
    assert compose_calls(calls, "config") == []


def test_ac36_empty_password_with_backup_dir(project: Path) -> None:
    set_target(project, BACKUP_DIR=BACKUP_DIR, RESTIC_PASSWORD="")
    result, calls = deploy(project, "local", [DOCKER_ROOT])
    assert result.returncode == 1
    assert "RESTIC_PASSWORD is empty" in result.stderr
    assert calls == []


@pytest.mark.parametrize(
    ("folder", "message"),
    [
        (ROOT, "is inside the Docker root folder"),
        (f"{ROOT}/volumes/x", "is inside the Docker root folder"),
        ("/var/lib", "holds the Docker root folder"),
        ("/", "holds the Docker root folder"),
    ],
)
def test_ac36_backup_dir_at_the_docker_root(project: Path, folder: str, message: str) -> None:
    set_target(project, BACKUP_DIR=folder)
    result, calls = deploy(project, "local", [DOCKER_ROOT])
    assert result.returncode == 1
    assert f"BACKUP_DIR {folder} {message}" in result.stderr
    assert_nothing_changed(calls)


def test_backup_folder_is_given_to_uid_10001_before_up(project: Path) -> None:
    set_target(project, BACKUP_DIR=BACKUP_DIR)
    result, calls = deploy(project, "local", [DOCKER_ROOT])
    assert result.returncode == 0, result.stdout + result.stderr
    [mk] = [c for c in docker_calls(calls) if f"{BACKUP_DIR}:/backup" in c]
    assert mk[mk.index("--user") + 1] == "0"
    assert "chown 10001:10001 /backup" in mk[-1]
    assert calls.index(mk) < next(i for i, c in enumerate(calls) if "up" in c)
    assert compose_calls(calls, "rm") == []


def test_without_backup_dir_the_backup_container_is_removed(project: Path) -> None:
    result, calls = deploy(project, "local")
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose_calls(calls, "rm") == [["rm", "-s", "-f", "backup"]]
    assert not any(":/backup" in arg for c in docker_calls(calls) for arg in c)


ISOLATION = ["exec", "-T", "assistant", "asst", "isolation-check"]


@pytest.mark.parametrize("target", ["local", "server"])
def test_rt_ac41_runs_the_isolation_check_once_the_services_are_up(
    project: Path, target: str
) -> None:
    result, calls = deploy(project, target)
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose_calls(calls, "exec") == [ISOLATION]
    words = [c[0] for c in compose_calls(calls)]
    assert words[words.index("up") + 1] == "exec"


def test_rt_ac41_a_failing_check_fails_the_deploy_and_keeps_the_new_version(
    project: Path,
) -> None:
    fails = {"match": ["compose", "exec", "isolation-check"], "exit": 1}
    result, calls = deploy(project, "server", [fails])
    assert result.returncode == 1
    assert "isolation check failed on server" in result.stderr
    assert "status of" not in result.stdout
    for word in ("stop", "down", "rm", "kill"):
        assert compose_calls(calls, word) == [], word


def test_rt_ac41_no_check_when_the_services_are_not_healthy(project: Path) -> None:
    result, calls = deploy(project, "local", [UP_FAILS])
    assert result.returncode == 1
    assert compose_calls(calls, "exec") == []


@pytest.mark.parametrize("value", ["openrouter", '"openrouter"', "openrouter # for now"])
def test_rt_ac34_server_refuses_openrouter(project: Path, value: str) -> None:
    set_target(project, "server", MODEL_PROVIDER=value)
    result, calls = deploy(project, "server")
    assert result.returncode == 1
    assert "MODEL_PROVIDER=openrouter" in result.stderr
    assert calls == []


def test_rt_ac34_local_takes_openrouter(project: Path) -> None:
    set_target(project, MODEL_PROVIDER="openrouter", OPENROUTER_API_KEY="dummy-or-key")
    result, calls = deploy(project, "local")
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose_calls(calls, "up")


MISSING = [
    ({"CHAT_BASE_URL": ""}, "CHAT_BASE_URL"),
    ({"MODEL_PROVIDER": ""}, "MODEL_PROVIDER"),
    ({"MODEL": '""'}, "MODEL"),
    ({"ANTHROPIC_API_KEY": ""}, "ANTHROPIC_API_KEY"),
]


@pytest.mark.parametrize(
    ("target", "values", "missing"),
    [
        *(("server", v, m) for v, m in MISSING),
        *(("local", v, m) for v, m in MISSING),
        ("local", {"MODEL_PROVIDER": "openrouter"}, "OPENROUTER_API_KEY"),
    ],
)
def test_ac13_a_missing_model_setting_stops_before_anything_changes(
    project: Path, target: str, values: dict[str, str], missing: str
) -> None:
    set_target(project, target, **values)

    result, calls = deploy(project, target)

    assert result.returncode == 1
    assert f"{missing} is missing or empty" in result.stderr
    assert calls == []


def test_ac13_a_line_left_out_counts_as_missing(project: Path) -> None:
    text = (project / "deploy/targets/server.env").read_text()
    lines = [x for x in text.splitlines() if not x.startswith("MODEL=")]
    (project / "deploy/targets/server.env").write_text("\n".join(lines) + "\n")

    result, calls = deploy(project, "server")

    assert result.returncode == 1
    assert "MODEL is missing or empty" in result.stderr
    assert calls == []


@pytest.mark.parametrize("target", ["local", "server"])
@pytest.mark.parametrize("value", ["", '""', None], ids=["empty", "quotes", "no-line"])
def test_rl_ac7_a_missing_default_budget_stops_before_anything_changes(
    project: Path, target: str, value: str | None
) -> None:
    if value is None:
        path = project / f"deploy/targets/{target}.env"
        lines = path.read_text().splitlines()
        kept = [x for x in lines if not x.startswith("TRADER_MONTHLY_BUDGET_USD=")]
        path.write_text("\n".join(kept) + "\n")
    else:
        set_target(project, target, TRADER_MONTHLY_BUDGET_USD=value)

    result, calls = deploy(project, target, TRADER_MONTHLY_BUDGET_USD="200")

    assert result.returncode == 1
    assert "TRADER_MONTHLY_BUDGET_USD is missing or empty" in result.stderr
    assert calls == []
