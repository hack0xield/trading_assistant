"""`deploy.sh` against the fake `docker`, in a git copy of the project (B0-deploy-skeleton 2.5).

The fake answers by argv words (`tests/bin/docker`): an entry matches when its words appear in
argv in that order. Entries are tried in order, so the more specific ones come first.
"""

import shutil
from pathlib import Path

import pytest
from scripts import PASSWORD, PROJECT, SKIP, TARGETS, git, run_script

CONTEXTS = {"local": "default", "server": "server"}
# Besides the top-level files: what the scripts source, and one file of each other folder whose
# `git status` sets a dirty tag (`deploy.sh`), the ones the tests change.
SCRIPT_PARTS = [
    "deploy",
    "mt5bridge",
    "brokers",
    "datasets/instrument_specs.json",
    "src/backtester/__init__.py",
    "web/src/routes.tsx",
]


def script_copy(tmp_path: Path) -> Path:
    """A git copy at `<tmp>/repo/backtester` of what the deploy and ops scripts read, with the
    target files of `TARGETS`; `scripts.project_copy` without the files no script reads."""
    repo = tmp_path / "repo"
    project = repo / "backtester"
    project.mkdir(parents=True)
    for path in PROJECT.iterdir():
        if path.is_file() and not path.name.endswith(".env"):
            shutil.copy(path, project / path.name)
    for part in SCRIPT_PARTS:
        if (PROJECT / part).is_dir():
            shutil.copytree(PROJECT / part, project / part, ignore=SKIP)
        else:
            (project / part).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(PROJECT / part, project / part)
    shutil.copy(PROJECT.parent / ".gitignore", repo / ".gitignore")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "copy")
    for target, text in TARGETS.items():
        path = project / "deploy" / "targets" / f"{target}.env"
        path.write_text(text)
        path.chmod(0o600)
    return project


def healthy_status() -> list[dict]:
    """Answers that make the final `status.sh` report both services healthy."""
    return [
        {"match": ["compose", "ps", "-a", "-q", "mt5"], "stdout": "cid-mt5\n"},
        {"match": ["compose", "ps", "-a", "-q", "api"], "stdout": "cid-api\n"},
        {"match": ["compose", "ps", "-a", "-q", "refdata"], "stdout": "cid-refdata\n"},
        {
            "match": ["inspect", "cid-refdata"],
            "stdout": "running healthy 2026-12-07T10:02:11Z sha256:a\n",
        },
        {"match": ["compose", "ps", "-a", "-q", "worker"], "stdout": "cid-worker\n"},
        {
            "match": ["inspect", "cid-worker"],
            "stdout": "running healthy 2026-12-07T10:02:11Z sha256:a\n",
        },
        {"match": ["compose", "ps", "-a", "-q", "live"], "stdout": "cid-live\n"},
        {
            "match": ["inspect", "cid-live"],
            "stdout": "running healthy 2026-12-07T10:02:11Z sha256:a\n",
        },
        {"match": ["exec", "live"], "stdout": "2\n"},
        {
            "match": ["inspect", "cid-mt5"],
            "stdout": "running healthy 2026-12-07T10:02:11Z sha256:m\n",
        },
        {
            "match": ["inspect", "cid-api"],
            "stdout": "running healthy 2026-12-07T10:02:11Z sha256:a\n",
        },
        {"match": ["image", "inspect", "sha256:m"], "stdout": "backtester-mt5:current\n"},
        {"match": ["image", "inspect", "sha256:a"], "stdout": "backtester-app:current\n"},
        {"match": ["exec", "-T", "api"], "stdout": '{"status": "ok"}\n'},
    ]


def missing_images() -> list[dict]:
    return [{"match": ["image", "inspect", "--format"], "exit": 1}]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return script_copy(tmp_path)


def deploy(project: Path, target: str, scenario: list[dict], path_first: Path | None = None):
    return run_script(project, "deploy.sh", target, scenario=scenario, path_first=path_first)


def tags(project: Path) -> tuple[str, str]:
    return (
        git(project, "rev-parse", "--short", "HEAD").strip(),
        git(project, "rev-parse", "--short", "HEAD:./mt5bridge").strip(),
    )


def docker_calls(calls: list[list[str]]) -> list[list[str]]:
    return [c for c in calls if c[0] == "docker"]


def compose_calls(calls: list[list[str]], word: str) -> list[list[str]]:
    """Compose calls whose subcommand (the word after `--env-file <file>`) is `word`."""
    found = []
    for c in docker_calls(calls):
        if "compose" in c and "--env-file" in c:
            rest = c[c.index("--env-file") + 2 :]
            if rest and rest[0] == word:
                found.append(rest)
    return found


@pytest.mark.parametrize("target", ["local", "server"])
@pytest.mark.slow
def test_deploy_exits_with_status_code(project: Path, target: str) -> None:
    """B3-live-runner AC-50: the `live` service is up and status shows its running runs."""
    result, calls = deploy(project, target, healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert "images: app" in result.stdout
    assert "mt5 running healthy" in result.stdout
    assert "live running healthy" in result.stdout
    assert "live runs: 2 running" in result.stdout
    up = compose_calls(calls, "up")
    assert up == [["up", "-d", "--remove-orphans", "--wait", "--wait-timeout", "300"]]


@pytest.mark.slow
def test_ac2_missing_target_file(project: Path) -> None:
    (project / "deploy/targets/server.env").unlink()
    result, calls = deploy(project, "server", [])
    assert result.returncode == 1
    assert (
        "missing deploy/targets/server.env (copy deploy/targets/server.env.example)"
        in result.stderr
    )
    assert calls == []


@pytest.mark.slow
def test_ac3_target_file_readable_by_others(project: Path) -> None:
    (project / "deploy/targets/local.env").chmod(0o640)
    result, calls = deploy(project, "local", [])
    assert result.returncode == 1
    assert "deploy/targets/local.env must be chmod 600" in result.stderr
    assert calls == []


@pytest.mark.slow
def test_ac4_missing_variable_stops_the_deploy_before_any_image_moves(project: Path) -> None:
    error = "required variable MT5_PASSWORD is missing a value: MT5_PASSWORD is missing or empty\n"
    scenario = [{"match": ["compose", "ps", "-a", "-q"], "exit": 1, "stderr": error}]
    result, calls = deploy(project, "server", [*scenario, *healthy_status()])
    assert result.returncode != 0
    assert "MT5_PASSWORD is missing or empty" in result.stderr
    for word in ("build", "up"):
        assert compose_calls(calls, word) == []
    assert not [c for c in calls if c[3:4] == ["tag"]]


@pytest.mark.slow
def test_ac11_prunes_untagged_project_images(project: Path) -> None:
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    prune = ["image", "prune", "-f", "--filter", "label=backtester.image"]
    assert ["docker", "--context", "default", *prune] in calls
    cache = ["builder", "prune", "-f", "--max-used-space", "10g"]
    assert ["docker", "--context", "default", *cache] in calls


def test_compose_labels_every_build_for_the_prune() -> None:
    text = (PROJECT / "compose.yaml").read_text()
    assert "backtester.image: app" in text
    assert "backtester.image: mt5" in text


@pytest.mark.parametrize("host", ["", "PUBLIC_HOST=1.2.3.4.sslip.io\n"])
@pytest.mark.slow
def test_b6_ac5_bad_public_access_stops_the_deploy_before_any_docker_call(
    project: Path, host: str
) -> None:
    target = project / "deploy" / "targets" / "local.env"
    target.write_text(target.read_text() + host + "PUBLIC_ACCESS=public\n")
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode != 0
    assert "PUBLIC_ACCESS" in result.stderr and "open, read-only or empty" in result.stderr
    assert calls == []


@pytest.mark.slow
def test_removes_containers_of_profiles_the_target_turns_off(project: Path) -> None:
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose_calls(calls, "rm") == [["rm", "-s", "-f", "backup", "proxy"]]


@pytest.mark.slow
def test_keeps_containers_of_profiles_the_target_turns_on(project: Path) -> None:
    target = project / "deploy" / "targets" / "local.env"
    target.write_text(target.read_text() + "PUBLIC_HOST=1.2.3.4.sslip.io\n")
    proxy = [
        {"match": ["compose", "ps", "-a", "-q", "proxy"], "stdout": "cid-proxy\n"},
        {
            "match": ["inspect", "cid-proxy"],
            "stdout": "running healthy 2026-12-07T10:02:11Z sha256:a\n",
        },
    ]
    result, calls = deploy(project, "local", [*proxy, *healthy_status()])
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose_calls(calls, "rm") == [["rm", "-s", "-f", "backup"]]


@pytest.mark.slow
def test_builds_the_proxy_image_on_every_deploy_with_public_host_only(project: Path) -> None:
    """B2-run-viewer AC-45: the Caddyfile is built into the proxy image, so a changed one ships."""
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert ["build", "proxy"] not in compose_calls(calls, "build")

    target = project / "deploy" / "targets" / "local.env"
    target.write_text(target.read_text() + "PUBLIC_HOST=1.2.3.4.sslip.io\n")
    proxy = [
        {"match": ["compose", "ps", "-a", "-q", "proxy"], "stdout": "cid-proxy\n"},
        {
            "match": ["inspect", "cid-proxy"],
            "stdout": "running healthy 2026-12-07T10:02:11Z sha256:a\n",
        },
    ]
    result, calls = deploy(project, "local", [*proxy, *healthy_status()])
    assert result.returncode == 0, result.stdout + result.stderr
    steps = [c[0] for c in compose_calls(calls, "build") + compose_calls(calls, "up")]
    assert ["build", "proxy"] in compose_calls(calls, "build")
    build_at = calls.index(next(c for c in calls if c[-2:] == ["build", "proxy"]))
    up_at = calls.index(next(c for c in calls if "compose" in c and "up" in c))
    assert build_at < up_at, steps


@pytest.mark.slow
def test_ac5_creates_the_missing_docker_context(project: Path) -> None:
    scenario = [{"match": ["context", "inspect", "server"], "exit": 1}, *healthy_status()]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 0, result.stdout + result.stderr
    create = ["docker", "context", "create", "server", "--docker", "host=ssh://vultr-trading-app"]
    assert create in calls
    assert calls.index(create) < next(i for i, c in enumerate(calls) if "info" in c)


@pytest.mark.slow
def test_ac5_existing_context_is_kept(project: Path) -> None:
    result, calls = deploy(project, "server", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert not [c for c in calls if c[1:3] == ["context", "create"]]


@pytest.mark.slow
def test_ac5_local_uses_the_default_context(project: Path) -> None:
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert not [c for c in calls if c[1:2] == ["context"]]
    assert all(c[1:3] == ["--context", "default"] for c in docker_calls(calls))


@pytest.mark.parametrize("target", ["local", "server"])
@pytest.mark.slow
def test_ac6_docker_not_answering(project: Path, target: str) -> None:
    scenario = [{"match": ["info"], "exit": 1}, *missing_images(), *healthy_status()]
    result, calls = deploy(project, target, scenario)
    assert result.returncode == 1
    assert f"cannot reach Docker on {target}" in result.stdout + result.stderr
    assert compose_calls(calls, "build") == []
    assert compose_calls(calls, "up") == []


@pytest.mark.parametrize("change", ["modified", "untracked"])
@pytest.mark.slow
def test_ac7_server_refuses_uncommitted_changes(project: Path, change: str) -> None:
    if change == "modified":
        (project / "README.md").write_text("changed\n")
    else:
        (project / "notes.txt").write_text("new\n")
    result, calls = deploy(project, "server", missing_images())
    assert result.returncode == 1
    assert "working tree not clean" in result.stdout + result.stderr
    assert compose_calls(calls, "build") == []
    assert docker_calls(calls) == []


@pytest.mark.slow
def test_ac7_change_outside_the_project_also_refused(project: Path) -> None:
    (project.parent / "other.txt").write_text("new\n")
    result, _ = deploy(project, "server", missing_images())
    assert result.returncode == 1
    assert "working tree not clean" in result.stdout + result.stderr


@pytest.mark.slow
def test_ac8_local_tags_only_the_changed_image_dirty(project: Path) -> None:
    app, tree = tags(project)
    (project / "mt5bridge" / "mt5ctl.py").write_text("# changed\n")
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    out = result.stdout + result.stderr
    assert f"deploying uncommitted changes as {tree}-dirty" in out
    assert "deploying uncommitted changes as " + app not in out
    # The dirty mt5 image is always rebuilt; the app image is reused from its plain tag.
    assert compose_calls(calls, "build") == [["build", "mt5"]]
    assert [
        "docker",
        "--context",
        "default",
        "tag",
        f"backtester-app:{app}",
        "backtester-app:current",
    ] in calls


@pytest.mark.slow
def test_ac8_local_app_change_tags_the_app_image_dirty(project: Path) -> None:
    app, tree = tags(project)
    (project / "src" / "backtester" / "__init__.py").write_text("# changed\n")
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"deploying uncommitted changes as {app}-dirty" in result.stdout + result.stderr
    assert compose_calls(calls, "build") == [["build", "api"]]
    assert [
        "docker",
        "--context",
        "default",
        "tag",
        f"backtester-mt5:{tree}",
        "backtester-mt5:current",
    ] in calls


@pytest.mark.slow
def test_ac8_local_web_change_tags_the_app_image_dirty(project: Path) -> None:
    """B1-minimal-chart plan 2.8: the app image holds the built UI."""
    app, tree = tags(project)
    (project / "web" / "src" / "routes.tsx").write_text("// changed\n")
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"deploying uncommitted changes as {app}-dirty" in result.stdout + result.stderr
    assert "deploying uncommitted changes as " + tree not in result.stdout + result.stderr
    assert compose_calls(calls, "build") == [["build", "api"]]


@pytest.mark.slow
def test_ac8_local_dataset_definition_change_tags_the_app_image_dirty(project: Path) -> None:
    """B1-reference-data plan 1.18: the app image holds the dataset definitions."""
    app, _tree = tags(project)
    (project / "datasets" / "instrument_specs.json").write_text("{}\n")
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"deploying uncommitted changes as {app}-dirty" in result.stdout + result.stderr
    assert compose_calls(calls, "build") == [["build", "api"]]


@pytest.mark.slow
def test_ac8_local_change_outside_the_images_tags_nothing_dirty(project: Path) -> None:
    (project / "README.md").write_text("changed\n")
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert "deploying uncommitted changes" not in result.stdout + result.stderr
    assert compose_calls(calls, "build") == []


@pytest.mark.slow
def test_ac9_tags_are_the_commit_and_the_mt5bridge_tree(project: Path) -> None:
    app, tree = tags(project)
    result, calls = deploy(project, "server", [*missing_images(), *healthy_status()])
    assert result.returncode == 0, result.stdout + result.stderr
    inspected = [c[-1] for c in calls if c[3:5] == ["image", "inspect"] and "--format" in c]
    assert f"backtester-app:{app}" in inspected
    assert f"backtester-mt5:{tree}" in inspected
    assert f"building backtester-app:{app}" in result.stdout
    assert f"building backtester-mt5:{tree}" in result.stdout
    assert sorted(compose_calls(calls, "build")) == [["build", "api"], ["build", "mt5"]]


@pytest.mark.slow
def test_ac9_build_gets_the_tags_in_its_environment(project: Path, tmp_path: Path) -> None:
    """The fake docker records argv only, so a wrapper records the tag variables of `build`."""
    app, tree = tags(project)
    log = tmp_path / "build-env.txt"
    wrapper = tmp_path / "bin" / "docker"
    wrapper.parent.mkdir()
    fake = Path(__file__).resolve().parent / "bin" / "docker"
    wrapper.write_text(
        "#!/usr/bin/env bash\n"
        f'[[ " $* " == *" build "* ]] && echo "${{APP_TAG:-}} ${{MT5_TAG:-}}" >> {log}\n'
        f'[[ " $* " == *" up "* ]] && echo "up ${{APP_TAG:-}}${{MT5_TAG:-}}" >> {log}\n'
        f'exec {fake} "$@"\n'
    )
    wrapper.chmod(0o755)
    scenario = [*missing_images(), *healthy_status()]
    result, _ = deploy(project, "server", scenario, path_first=wrapper.parent)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = log.read_text().splitlines()
    assert f"{app} {tree}" in lines
    assert "up " in lines  # `up` runs without the tag variables (plan 1.3)


@pytest.mark.slow
def test_ac10_existing_tags_are_reused_not_built(project: Path) -> None:
    app, tree = tags(project)
    result, calls = deploy(project, "server", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert compose_calls(calls, "build") == []
    ctx = ["docker", "--context", "server"]
    assert [*ctx, "tag", f"backtester-app:{app}", "backtester-app:current"] in calls
    assert [*ctx, "tag", f"backtester-mt5:{tree}", "backtester-mt5:current"] in calls


@pytest.mark.slow
def test_ac11_prunes_beyond_the_3_newest_tags_but_never_one_in_use(project: Path) -> None:
    images = (
        "current sha256:a5\n"
        "t5 sha256:a5\n"
        "t4 sha256:a4\n"
        "<none> sha256:x\n"
        "t3 sha256:a3\n"
        "t2 sha256:a2\n"
        "t1 sha256:a1\n"
    )
    scenario = [
        {"match": ["image", "ls", "backtester-app"], "stdout": images},
        {"match": ["image", "ls", "backtester-mt5"], "stdout": "current sha256:m1\nm1 sha256:m1\n"},
        {"match": ["inspect", "--format", "{{.Image}}"], "stdout": "sha256:a5\nsha256:a1\n"},
        {"match": ["--context", "server", "ps", "-a", "-q"], "stdout": "cid-api\ncid-run\n"},
        *healthy_status(),
    ]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 0, result.stdout + result.stderr
    removed = [c[5:] for c in calls if c[3:5] == ["image", "rm"]]
    assert removed == [["backtester-app:t2"]]


@pytest.mark.slow
def test_ac11_no_prune_when_the_deploy_fails(project: Path) -> None:
    scenario = [
        {"match": ["compose", "up"], "exit": 1},
        {"match": ["image", "ls", "backtester-app"], "stdout": "t5 a\nt4 b\nt3 c\nt2 d\nt1 e\n"},
        *healthy_status(),
    ]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 1
    assert not [c for c in calls if c[3:5] == ["image", "rm"]]
    assert not [c for c in calls if c[3:5] == ["image", "prune"]]


@pytest.mark.slow
def test_ac12_unhealthy_after_wait_timeout(project: Path) -> None:
    scenario = [
        {"match": ["compose", "up"], "exit": 1, "stderr": "backtester-api-1 is unhealthy\n"},
        {"match": ["compose", "ps", "-a", "-q", "mt5"], "stdout": "cid-mt5\n"},
        {"match": ["compose", "ps", "-a", "-q", "api"], "stdout": "cid-api\n"},
        {"match": ["inspect", "cid-mt5"], "stdout": "healthy\n"},
        {"match": ["inspect", "cid-api"], "stdout": "unhealthy\n"},
        {"match": ["compose", "ps", "-a", "-q", "refdata"], "stdout": "cid-refdata\n"},
        {"match": ["inspect", "cid-refdata"], "stdout": "healthy\n"},
        {"match": ["compose", "ps", "-a", "-q", "worker"], "stdout": "cid-worker\n"},
        {"match": ["inspect", "cid-worker"], "stdout": "healthy\n"},
        {"match": ["compose", "ps", "-a", "-q", "live"], "stdout": "cid-live\n"},
        {"match": ["inspect", "cid-live"], "stdout": "healthy\n"},
        {"match": ["compose", "logs", "api"], "stdout": "api log line\n"},
    ]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 1
    assert ["ps", "-a"] in compose_calls(calls, "ps")
    assert compose_calls(calls, "logs") == [["logs", "--no-color", "--tail", "100", "api"]]
    assert "api log line" in result.stdout
    for word in ("stop", "down", "rm", "kill"):
        assert compose_calls(calls, word) == []
    assert not [c for c in calls if c[3:4] in (["stop"], ["rm"], ["kill"])]
    assert "images: app" not in result.stdout  # status.sh is not run


@pytest.mark.slow
def test_ac12_missing_container_counts_as_unhealthy(project: Path) -> None:
    scenario = [
        {"match": ["compose", "up"], "exit": 1},
        {"match": ["compose", "ps", "-a", "-q", "mt5"], "stdout": "cid-mt5\n"},
        {"match": ["inspect", "cid-mt5"], "stdout": "unhealthy\n"},
    ]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 1
    assert compose_calls(calls, "logs") == [
        ["logs", "--no-color", "--tail", "100", "mt5"],
        ["logs", "--no-color", "--tail", "100", "api"],
        ["logs", "--no-color", "--tail", "100", "refdata"],
        ["logs", "--no-color", "--tail", "100", "worker"],
        ["logs", "--no-color", "--tail", "100", "live"],
    ]


RESTARTS = ["inspect", "--format", "{{.Name}} {{.RestartCount}}"]
STARTING_MT5 = {
    "match": ["inspect", "cid-mt5"],
    "stdout": "running starting 2026-12-07T10:03:00Z sha256:m\n",
    "times": 1,
}
PROJECT_CONTAINERS = {"match": ["compose", "ps", "-a", "-q"], "stdout": "cid-mt5\ncid-api\n"}


@pytest.mark.slow
def test_a_service_restarted_after_the_wait_is_waited_for_again(project: Path) -> None:
    """An MT5 terminal update restarts `mt5` once after `up --wait` saw it healthy."""
    scenario = [
        {"match": RESTARTS, "stdout": "/backtester-mt5 0\n/backtester-api-1 0\n", "times": 1},
        {"match": RESTARTS, "stdout": "/backtester-mt5 1\n/backtester-api-1 0\n"},
        STARTING_MT5,
        *healthy_status(),
        PROJECT_CONTAINERS,
    ]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "restarted after it was healthy: backtester-mt5; waiting" in result.stdout
    assert "mt5 running starting" in result.stdout  # the first status
    assert result.stdout.rstrip().count("mt5 running healthy") == 1  # the second
    up = compose_calls(calls, "up")
    assert up[1:] == [["up", "-d", "--wait", "--wait-timeout", "300"]]


@pytest.mark.slow
def test_an_unhealthy_service_with_no_restart_fails_with_no_second_wait(project: Path) -> None:
    scenario = [
        {"match": RESTARTS, "stdout": "/backtester-mt5 0\n/backtester-api-1 0\n"},
        {**STARTING_MT5, "times": 5},
        *healthy_status(),
        PROJECT_CONTAINERS,
    ]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 1
    assert "restarted after it was healthy" not in result.stdout
    assert len(compose_calls(calls, "up")) == 1


@pytest.mark.slow
def test_a_container_removed_after_the_wait_is_no_restart(project: Path) -> None:
    """`backup` of a profile the target turns off is removed after the wait; a status failing for
    another reason then fails the deploy with no second wait."""
    scenario = [
        {"match": RESTARTS, "stdout": "/backtester-mt5 0\n/backtester-backup-1 3\n", "times": 1},
        {"match": RESTARTS, "stdout": "/backtester-mt5 0\n"},
        {**STARTING_MT5, "times": 5},
        *healthy_status(),
        PROJECT_CONTAINERS,
    ]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 1
    assert "restarted after it was healthy" not in result.stdout
    assert len(compose_calls(calls, "up")) == 1


@pytest.mark.slow
def test_a_restarted_service_still_unhealthy_after_the_second_wait_fails(project: Path) -> None:
    scenario = [
        {"match": ["compose", "up"], "times": 1},
        {"match": ["compose", "up"], "exit": 1},
        {"match": RESTARTS, "stdout": "/backtester-mt5 0\n", "times": 1},
        {"match": RESTARTS, "stdout": "/backtester-mt5 1\n"},
        STARTING_MT5,
        *healthy_status(),
        PROJECT_CONTAINERS,
    ]
    result, calls = deploy(project, "server", scenario)
    assert result.returncode == 1
    assert "services not healthy within 300 s" in result.stdout
    assert len(compose_calls(calls, "up")) == 2
    assert ["ps", "-a"] in compose_calls(calls, "ps")  # AC-12, as after the first wait
    assert ["logs", "--no-color", "--tail", "100", "mt5"] in compose_calls(calls, "logs")


@pytest.mark.parametrize("target", ["local", "server"])
@pytest.mark.parametrize("outcome", ["ok", "build", "failed"])
@pytest.mark.slow
def test_ac17_every_docker_command_printed_to_stderr_first(
    project: Path, target: str, outcome: str
) -> None:
    scenario = healthy_status()
    if outcome == "build":
        scenario = [*missing_images(), *scenario]
    if outcome == "failed":
        scenario = [{"match": ["compose", "up"], "exit": 1}, *scenario]
    result, calls = deploy(project, target, scenario)
    printed = [line[2:] for line in result.stderr.splitlines() if line.startswith("+ ")]
    for call in docker_calls(calls):
        command = " ".join(call)
        assert any(p == command or p.endswith(" " + command) for p in printed), command
    assert all(
        c[1:3] == ["--context", CONTEXTS[target]]
        for c in docker_calls(calls)
        if c[1:2] != ["context"]
    )


@pytest.mark.parametrize("target", ["local", "server"])
@pytest.mark.parametrize("outcome", ["ok", "build", "failed"])
@pytest.mark.slow
def test_ac18_password_in_no_output(project: Path, target: str, outcome: str) -> None:
    scenario = healthy_status()
    if outcome == "build":
        scenario = [*missing_images(), *scenario]
    if outcome == "failed":
        scenario = [{"match": ["compose", "up"], "exit": 1}, *scenario]
    result, calls = deploy(project, target, scenario)
    assert PASSWORD not in result.stdout + result.stderr
    assert compose_calls(calls, "config") == []
    assert all(PASSWORD not in " ".join(c) for c in calls)


@pytest.mark.slow
def test_public_host_unhealthy_proxy_logs_are_printed_and_the_deploy_fails(project: Path) -> None:
    """B2-run-viewer AC-45: a deploy that can't get a certificate fails with the proxy's logs."""
    target = project / "deploy" / "targets" / "local.env"
    target.write_text(target.read_text() + "PUBLIC_HOST=1.2.3.4.sslip.io\n")
    scenario = [
        {"match": ["compose", "up"], "exit": 1},
        {"match": ["compose", "ps", "-a", "-q", "mt5"], "stdout": "cid-mt5\n"},
        {"match": ["compose", "ps", "-a", "-q", "api"], "stdout": "cid-api\n"},
        {"match": ["compose", "ps", "-a", "-q", "refdata"], "stdout": "cid-refdata\n"},
        {"match": ["compose", "ps", "-a", "-q", "worker"], "stdout": "cid-worker\n"},
        {"match": ["compose", "ps", "-a", "-q", "live"], "stdout": "cid-live\n"},
        {"match": ["compose", "ps", "-a", "-q", "proxy"], "stdout": "cid-proxy\n"},
        {"match": ["inspect", "cid-proxy"], "stdout": "starting\n"},
        *[
            {"match": ["inspect", f"cid-{name}"], "stdout": "healthy\n"}
            for name in ("mt5", "api", "refdata", "worker", "live")
        ],
        {"match": ["compose", "logs", "proxy"], "stdout": "proxy log line\n"},
    ]
    result, calls = deploy(project, "local", scenario)
    assert result.returncode == 1
    assert compose_calls(calls, "logs") == [["logs", "--no-color", "--tail", "100", "proxy"]]
    assert "proxy log line" in result.stdout


def network_calls(calls: list[list[str]], word: str) -> list[list[str]]:
    return [c for c in docker_calls(calls) if c[3:5] == ["network", word]]


@pytest.mark.parametrize("target", ["local", "server"])
@pytest.mark.slow
def test_ac24_missing_trading_network_is_created_once_before_compose_up(
    project: Path, target: str
) -> None:
    scenario = [{"match": ["network", "inspect", "trading"], "exit": 1}, *healthy_status()]
    result, calls = deploy(project, target, scenario)
    assert result.returncode == 0, result.stdout + result.stderr
    create = [c for c in calls if "network" in c and "create" in c]
    assert [c[-2:] for c in create] == [["create", "trading"]]
    up_at = next(i for i, c in enumerate(calls) if "compose" in c and "up" in c)
    assert calls.index(create[0]) < up_at


@pytest.mark.slow
def test_ac28_existing_trading_network_is_left_alone(project: Path) -> None:
    result, calls = deploy(project, "local", healthy_status())
    assert result.returncode == 0, result.stdout + result.stderr
    assert any(c[-3:] == ["network", "inspect", "trading"] for c in calls)
    for word in ("create", "rm", "remove", "disconnect", "prune"):
        assert not network_calls(calls, word), word
