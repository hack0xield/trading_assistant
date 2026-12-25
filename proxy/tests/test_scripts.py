"""The proxy's `deploy.sh`, `status.sh`, `logs.sh`, `stop.sh` and target examples against the fake
`docker`, in a git copy of the project (A0-skeleton AC-44, AC-48-AC-53).

The fake answers by argv words (`tests/bin/docker`): an entry matches when its words appear in
argv in that order. Entries are tried in order, so the more specific ones come first. AC-56 and
AC-57 are checked on the server after the deploys.
"""

import re
from pathlib import Path

import pytest
from scripts import (
    PROJECT,
    compose_calls,
    git,
    project_copy,
    run_script,
    set_target,
    write_target,
)

pytestmark = pytest.mark.slow

CONTEXTS = {"local": "default", "server": "server"}
ENV_FORMAT = "{{range .Config.Env}}{{println .}}{{end}}"
NO_IMAGE = {"match": ["image", "inspect", "{{.Id}}"], "exit": 1}
UP_FAILS = {"match": ["compose", "up"], "exit": 1}
SCRIPTS = ["deploy.sh", "status.sh", "logs.sh", "stop.sh"]


def container(state: str = "running healthy", access: str = "read-only") -> list[dict]:
    """Answers for a proxy container `cid1` of the image `sha256:abc`."""
    info = f"{state} 2026-12-25T10:00:00.5Z sha256:abc\n"
    return [
        {"match": ["compose", "ps", "-a", "-q", "proxy"], "stdout": "cid1\n"},
        {"match": ["inspect", ENV_FORMAT, "cid1"], "stdout": f"TZ=UTC\nPUBLIC_ACCESS={access}\n"},
        {"match": ["inspect", "--format", "cid1"], "stdout": info},
        {"match": ["image", "inspect", "sha256:abc"], "stdout": "proxy-caddy:current x:1a2b3c\n"},
    ]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return project_copy(tmp_path)


def script(project: Path, name: str, *args: str, scenario: list[dict] | None = None):
    return run_script(project, name, *args, scenario=scenario)


def deploy(project: Path, target: str = "local", scenario: list[dict] | None = None):
    return script(project, "deploy.sh", target, scenario=(scenario or []) + container())


def output(result) -> str:
    return result.stdout + result.stderr


def head(project: Path) -> str:
    return git(project, "rev-parse", "--short", "HEAD").strip()


def assert_nothing_changed(calls: list[list[str]]) -> None:
    for word in ("build", "up", "rm", "stop", "down"):
        assert compose_calls(calls, word) == [], word
    assert not [c for c in calls if c[3:4] in (["tag"], ["run"], ["stop"], ["rm"])]


@pytest.mark.parametrize("target", ["local", "server"])
def test_ac44_deploys_and_prints_the_status(project: Path, target: str) -> None:
    result, calls = deploy(project, target)
    assert result.returncode == 0, output(result)
    up = ["up", "-d", "--remove-orphans", "--wait", "--wait-timeout", "300"]
    assert compose_calls(calls, "up") == [up]
    assert "images: proxy 1a2b3c" in result.stdout
    assert "proxy running healthy started " in result.stdout
    assert "public: read-only" in result.stdout


@pytest.mark.parametrize("unset", ["PUBLIC_HOST", "CHAT_HOST"])
def test_ac44_one_host_is_enough(project: Path, unset: str) -> None:
    set_target(project, **{unset: ""})
    result, calls = deploy(project)
    assert result.returncode == 0, output(result)
    assert compose_calls(calls, "up")
    assert ("public:" in result.stdout) is (unset == "CHAT_HOST")


def test_ac48_no_host_starts_nothing(project: Path) -> None:
    set_target(project, PUBLIC_HOST="", CHAT_HOST="")
    result, calls = deploy(project)
    assert result.returncode == 1
    assert "no host to serve" in result.stderr
    assert calls == []


def test_ac49_wrong_public_access_changes_nothing(project: Path) -> None:
    set_target(project, PUBLIC_ACCESS="public")
    result, calls = deploy(project)
    assert result.returncode != 0
    assert "PUBLIC_ACCESS" in result.stderr and "open, read-only or empty" in result.stderr
    assert calls == []


@pytest.mark.parametrize("key", ["PUBLIC_HOST", "CHAT_HOST"])
def test_a_host_that_is_no_host_name_is_refused(project: Path, key: str) -> None:
    set_target(project, **{key: "a b;c"})
    result, calls = deploy(project)
    assert result.returncode == 1
    assert key in result.stderr
    assert calls == []


@pytest.mark.parametrize("chat", ["a.test", "A.Test"])
def test_one_host_for_both_sites_is_refused(project: Path, chat: str) -> None:
    # Caddy would refuse the config and take both public addresses down.
    set_target(project, PUBLIC_HOST="a.test", CHAT_HOST=chat)
    result, calls = deploy(project)
    assert result.returncode == 1
    assert "PUBLIC_HOST and CHAT_HOST must be different hosts" in result.stderr
    assert calls == []


@pytest.mark.parametrize("access", ["open", "read-only"])
def test_ac50_public_line_prints_the_mode_the_container_serves(project: Path, access: str) -> None:
    result, _ = script(project, "status.sh", "local", scenario=container(access=access))
    assert f"public: {access}\n" in result.stdout


@pytest.mark.parametrize(("access", "mode"), [("open", "open"), ("", "read-only")])
def test_ac50_public_line_without_a_container_is_the_target_files_mode(
    project: Path, access: str, mode: str
) -> None:
    set_target(project, PUBLIC_ACCESS=access)
    result, _ = script(project, "status.sh", "local")
    assert f"public: {mode}\n" in result.stdout


def test_ac51_missing_target_file(project: Path) -> None:
    (project / "deploy/targets/server.env").unlink()
    result, calls = deploy(project, "server")
    assert result.returncode == 1
    assert "missing deploy/targets/server.env" in result.stderr
    assert calls == []


def test_ac51_target_file_readable_by_others(project: Path) -> None:
    (project / "deploy/targets/local.env").chmod(0o640)
    result, calls = deploy(project)
    assert result.returncode == 1
    assert "must be chmod 600" in result.stderr
    assert calls == []


def test_ac51_target_file_is_not_run_as_shell_code(project: Path, tmp_path: Path) -> None:
    marker = tmp_path / "ran"
    set_target(project, WAIT_TIMEOUT=f"$(touch {marker})")
    result, _ = deploy(project)
    assert result.returncode == 1
    assert "WAIT_TIMEOUT must be an integer" in result.stderr
    assert not marker.exists()


@pytest.mark.parametrize("key", ["DOCKER_CONTEXT", "SSH_TARGET"])
def test_ac51_server_needs_its_context_and_ssh_target(project: Path, key: str) -> None:
    set_target(project, "server", **{key: ""})
    result, calls = deploy(project, "server")
    assert result.returncode == 1
    assert f"{key} is missing or empty" in result.stderr
    assert calls == []


@pytest.mark.parametrize("target", ["local", "server"])
def test_ac51_docker_not_answering(project: Path, target: str) -> None:
    result, calls = deploy(project, target, [{"match": ["info"], "exit": 1}])
    assert result.returncode == 1
    assert f"cannot reach Docker on {target}" in result.stderr
    assert_nothing_changed(calls)


def test_ac51_creates_the_missing_docker_context(project: Path) -> None:
    result, calls = deploy(project, "server", [{"match": ["context", "inspect"], "exit": 1}])
    assert result.returncode == 0, output(result)
    create = ["docker", "context", "create", "server", "--docker", "host=ssh://vultr-trading-app"]
    assert create in calls


def test_ac51_server_refuses_a_tree_that_is_not_clean(project: Path) -> None:
    (project / "notes.txt").write_text("x")
    result, calls = deploy(project, "server")
    assert result.returncode == 1
    assert "working tree not clean" in result.stderr
    assert_nothing_changed(calls)


def test_local_deploys_uncommitted_changes_as_dirty(project: Path) -> None:
    (project / "notes.txt").write_text("x")
    result, calls = deploy(project)
    assert result.returncode == 0, output(result)
    assert f"deploying uncommitted changes as {head(project)}-dirty" in result.stdout
    assert compose_calls(calls, "build") == [["build", "proxy"]]


def test_ac51_builds_a_missing_image_with_the_short_sha(project: Path) -> None:
    result, calls = deploy(project, "local", [NO_IMAGE])
    assert result.returncode == 0, output(result)
    assert f"building proxy-caddy:{head(project)}" in result.stdout
    assert compose_calls(calls, "build") == [["build", "proxy"]]


def test_ac51_an_existing_tag_is_reused(project: Path) -> None:
    result, calls = deploy(project)
    assert result.returncode == 0, output(result)
    assert compose_calls(calls, "build") == []
    tag = ["tag", f"proxy-caddy:{head(project)}", "proxy-caddy:current"]
    assert ["docker", "--context", "default", *tag] in calls


def test_ac51_prunes_beyond_the_3_newest_tags_but_never_one_in_use(project: Path) -> None:
    listed = "current i5\ne i5\nd i4\nc i3\nb i2\na i1\n"
    scenario = [
        {"match": ["image", "ls"], "stdout": listed},
        {"match": ["compose", "ps", "-a", "-q", "proxy"], "stdout": "cid1\n"},
        {"match": ["compose", "ps", "-a", "-q"]},
        {"match": ["ps", "-a", "-q"], "stdout": "c1\n"},
        {"match": ["inspect", "{{.Image}}", "c1"], "stdout": "i2\n"},
    ]
    result, calls = deploy(project, "local", scenario)
    assert result.returncode == 0, output(result)
    removed = [c[-1] for c in calls if c[3:5] == ["image", "rm"]]
    assert removed == ["proxy-caddy:a"]
    assert any(c[3:5] == ["image", "prune"] and c[-1] == "label=proxy.image" for c in calls)


def test_ac51_not_healthy_prints_ps_and_logs_and_prunes_nothing(project: Path) -> None:
    result, calls = deploy(project, "local", [UP_FAILS])
    assert result.returncode == 1
    assert "services not healthy within 300 s" in result.stdout
    assert compose_calls(calls, "ps")[-1] == ["ps", "-a"]
    assert compose_calls(calls, "logs") == [["logs", "--no-color", "--tail", "100", "proxy"]]
    assert not [c for c in calls if "prune" in c]
    assert compose_calls(calls, "down") == []


@pytest.mark.parametrize("target", ["local", "server"])
def test_ac51_missing_trading_network_is_created_before_up(project: Path, target: str) -> None:
    result, calls = deploy(project, target, [{"match": ["network", "inspect"], "exit": 1}])
    assert result.returncode == 0, output(result)
    create = ["docker", "--context", CONTEXTS[target], "network", "create", "trading"]
    assert calls.index(create) < next(i for i, c in enumerate(calls) if "up" in c)


def test_ac51_existing_trading_network_is_left_alone(project: Path) -> None:
    _, calls = deploy(project)
    assert not [c for c in calls if c[3:5] in (["network", "create"], ["network", "rm"])]


@pytest.mark.parametrize("port", ["80", "443"])
@pytest.mark.parametrize(
    ("holder", "name"),
    [("backtester-proxy-1 backtester\n", "backtester-proxy-1"), ("web \n", "web")],
    ids=["compose", "plain"],
)
def test_ac52_port_taken_names_it_and_the_container(
    project: Path, port: str, holder: str, name: str
) -> None:
    result, calls = deploy(project, "server", [{"match": [f"publish={port}"], "stdout": holder}])
    assert result.returncode == 1
    assert f"port {port} " in result.stderr and name in result.stderr
    assert_nothing_changed(calls)


def test_ac52_port_taken_by_the_projects_own_container_is_fine(project: Path) -> None:
    scenario = [{"match": ["ps", "--filter"], "stdout": "proxy-proxy-1 proxy\n"}]
    result, calls = deploy(project, "local", scenario)
    assert result.returncode == 0, output(result)
    assert compose_calls(calls, "up")


def test_ac53_examples_name_every_variable() -> None:
    names = {"DOCKER_CONTEXT", "SSH_TARGET", "WAIT_TIMEOUT"}
    names |= {"PUBLIC_HOST", "CHAT_HOST", "PUBLIC_ACCESS"}
    for target in ("local", "server"):
        text = (PROJECT / "deploy/targets" / f"{target}.env.example").read_text()
        assert set(re.findall(r"^([A-Z_]+)=", text, re.MULTILINE)) == names
        assert "\nPUBLIC_ACCESS=\n" in text
        assert "`open` passes every request" in text
        assert "`read-only` (or empty) keeps the read-only allowlist" in text
    server = (PROJECT / "deploy/targets/server.env.example").read_text()
    assert "\nPUBLIC_HOST=<server-ip>.sslip.io\n" in server
    assert "\nCHAT_HOST=chat.<server-ip>.sslip.io\n" in server


def test_ac53_the_local_example_loads(project: Path) -> None:
    example = (PROJECT / "deploy/targets/local.env.example").read_text()
    write_target(project, "local", example)
    result, _ = script(project, "stop.sh", "local")
    assert result.returncode == 0, output(result)


def test_status_healthy_exits_0_with_volume_and_disk(project: Path) -> None:
    df = "Filesystem Size Used Available Use% Mounted on\n/dev/x 50G 45G 5G 90% /host\n"
    usage = "Local Volumes space usage:\n\nVOLUME NAME LINKS SIZE\nproxy_caddy-data 1 12kB\n"
    usage += "backtester_runs 1 3GB\n\nBuild cache usage: 0B\n"
    scenario = [
        {"match": ["system", "df"], "stdout": usage},
        {"match": ["run", "df"], "stdout": df},
        *container(),
    ]
    result, _ = script(project, "status.sh", "local", scenario=scenario)
    assert result.returncode == 0, output(result)
    assert "disk: volume proxy_caddy-data 12kB" in result.stdout
    assert "backtester_runs" not in result.stdout
    assert "disk: / size 50G used 45G (90%) avail 5G" in result.stdout
    assert "WARNING disk / 90 % used" in result.stdout
    assert "health:" not in result.stdout


@pytest.mark.parametrize("state", ["running unhealthy", "running starting", "exited healthy"])
def test_status_not_healthy_exits_1(project: Path, state: str) -> None:
    result, _ = script(project, "status.sh", "local", scenario=container(state))
    assert result.returncode == 1
    assert f"proxy {state} started" in result.stdout


def test_status_without_a_container_exits_1(project: Path) -> None:
    result, _ = script(project, "status.sh", "local")
    assert result.returncode == 1
    assert "proxy missing" in result.stdout


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), ["logs", "-f", "--tail", "200"]),
        (("proxy", "--since", "1h"), ["logs", "-f", "--tail", "200", "--since", "1h", "proxy"]),
    ],
)
def test_logs(project: Path, args: tuple[str, ...], expected: list[str]) -> None:
    result, calls = script(project, "logs.sh", "local", *args)
    assert result.returncode == 0, output(result)
    assert compose_calls(calls) == [expected]


def test_stop_stops_every_container_and_removes_nothing(project: Path) -> None:
    label = "label=com.docker.compose.project=proxy"
    scenario = [{"match": ["ps", "-q", "--filter", label], "stdout": "c9\n"}]
    result, calls = script(project, "stop.sh", "local", scenario=scenario)
    assert result.returncode == 0, output(result)
    assert compose_calls(calls) == [["stop"]]
    assert calls[-1] == ["docker", "--context", "default", "stop", "c9"]
    assert not [c for c in calls if {"down", "rm", "prune", "-v"} & set(c)]


@pytest.mark.parametrize("name", SCRIPTS)
def test_prints_every_docker_command_to_stderr_first(project: Path, name: str) -> None:
    result, calls = script(project, name, "server", scenario=container())
    assert result.returncode == 0, output(result)
    printed = [x for x in result.stderr.splitlines() if x.startswith("+ ")]
    # `deploy.sh` runs `status.sh`, so its calls are printed too.
    assert len(printed) == len(calls)


@pytest.mark.parametrize("name", SCRIPTS)
def test_an_unknown_line_of_the_target_file_is_in_no_output(project: Path, name: str) -> None:
    target = project / "deploy/targets/local.env"
    target.write_text(target.read_text() + "SOME_KEY=dummy-secret-42\n")
    result, _ = script(project, name, "local", scenario=container())
    assert "dummy-secret-42" not in output(result)
