"""The deploy on the real local Docker daemon (A0-skeleton AC-11, AC-21, AC-34, AC-35, AC-39).

Deploys a git copy of the project with a `local.env` of its own, under the compose project name
`assistant-test` and on a free port, so it shares no container, volume or target file with a
`local` deploy of yours. It does move the `assistant-app:current` tag. The tests share one stack,
which holds one row from the start, so each test also runs alone.
"""

import json
import os
import socket
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from scripts import project_copy, set_target

pytestmark = [pytest.mark.docker, pytest.mark.slow]

NAME = "assistant-test"
DB = "/app/data/db/assistant.sqlite3"
WRITE = (
    f"import sqlite3; db = sqlite3.connect('{DB}'); "
    "db.execute('CREATE TABLE IF NOT EXISTS kept (value TEXT)'); "
    "db.execute(\"INSERT INTO kept VALUES ('row-1')\"); db.commit()"
)
READ = (
    "import sqlite3, sys; db = sqlite3.connect(sys.argv[1]); "
    "print(db.execute('SELECT value FROM kept').fetchall())"
)
GET = (
    "import urllib.request as u; "
    "print(u.urlopen('http://assistant:8000/api/health', timeout=10).status)"
)


class Stack:
    def __init__(self, project: Path, work: Path) -> None:
        self.project = project
        self.backups = work / "backups"
        self.restored = work / "restored"
        ours = (
            "DOCKER_",
            "APP_TAG",
            "COMPOSE_",
            "ASSISTANT_",
            "BACKUP_",
            "RESTIC_",
            "WAIT_",
            "MODEL",
            "ANTHROPIC_",
            "OPENROUTER_",
        )
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(ours)}
        self.env["COMPOSE_PROJECT_NAME"] = NAME

    def run(self, *command: str) -> subprocess.CompletedProcess[str]:
        env = self.env
        if command[0] == "docker":  # the scripts turn the profile on themselves
            env = env | {"COMPOSE_PROFILES": "backup"}
        done = subprocess.run(
            command, cwd=self.project, env=env, capture_output=True, text=True, timeout=1200
        )
        assert done.returncode == 0, done.stdout + done.stderr
        return done

    def compose(self, *args: str) -> str:
        env_file = str(self.project / "deploy/targets/local.env")
        return self.run("docker", "compose", "--env-file", env_file, *args).stdout

    def rows(self) -> str:
        return self.compose("exec", "-T", "assistant", "python", "-c", READ, DB).strip()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Stack]:
    project = project_copy(tmp_path_factory.mktemp("docker"))
    work = tmp_path_factory.mktemp("host")
    stack = Stack(project, work)
    stack.backups.mkdir()
    stack.restored.mkdir()
    set_target(
        project,
        ASSISTANT_PORT=str(free_port()),
        BACKUP_DIR=str(stack.backups),
        RESTIC_PASSWORD="test-only",
        MODEL_PROVIDER="anthropic",
        MODEL="claude-sonnet-5-6",
        ANTHROPIC_API_KEY="dummy-key",
    )
    try:
        stack.run("./deploy.sh", "local")
        stack.compose("exec", "-T", "assistant", "python", "-c", WRITE)
        yield stack
    finally:
        stack.compose("down", "--volumes", "--remove-orphans")
        # The repository and the restored files belong to the container's users, not the caller.
        stack.run(
            *["docker", "run", "--rm", "--network", "none", "--user", "0", "-v", f"{work}:/work"],
            *["assistant-app:current", "rm", "-rf", "/work/backups", "/work/restored"],
        )


def test_ac11_rows_survives_a_redeploy_and_a_restart(stack: Stack) -> None:
    before = stack.compose("ps", "-q", "assistant")
    # A change makes the second deploy build a new image and replace the container.
    (stack.project / "src/assistant/__init__.py").write_text("# redeploy\n")
    stack.run("./deploy.sh", "local")
    assert stack.compose("ps", "-q", "assistant") != before
    assert stack.rows() == "[('row-1',)]"
    stack.compose("restart", "assistant")
    stack.compose("up", "-d", "--wait", "assistant")
    assert stack.rows() == "[('row-1',)]"


def test_ac21_answers_on_trading(stack: Stack) -> None:
    done = stack.run(
        *["docker", "run", "--rm", "--network", "trading"],
        *["assistant-app:current", "python", "-c", GET],
    )
    assert done.stdout.strip() == "200"


def test_ac34_ac39_backup_then_restore(stack: Stack) -> None:
    assert "snapshot " in stack.run("./backup.sh", "local").stdout
    out = stack.run("./restore.sh", "local", "latest", str(stack.restored)).stdout
    assert "integrity_check ok" in out
    # The snapshot holds the database copy under the path the job backs up.
    done = stack.run(
        *["docker", "run", "--rm", "--network", "none", "--user", "0"],
        *["-v", f"{stack.restored}:/restored", "assistant-app:current"],
        *["python", "-c", READ, "/restored/tmp/backup/db/assistant.sqlite3"],
    )
    assert done.stdout.strip() == "[('row-1',)]"


def test_ac35_same_day_backups_from_other_containers_are_pruned(stack: Stack) -> None:
    # Each `./backup.sh` run is a new one-off container with a hostname of its own. restic keeps
    # the newest snapshot of the day and, while fewer days than the policy asks for exist, the
    # oldest one too ("oldest monthly snapshot"); every snapshot between them goes.
    ids = [stack.run("./backup.sh", "local").stdout.split()[1].rstrip(",") for _ in range(3)]
    out = stack.compose(
        *["run", "--rm", "--no-deps", "-T", "backup"],
        *["restic", "snapshots", "--json", "--no-lock"],
    )
    kept = [s["id"] for s in json.loads(out)]
    assert len(kept) == 2, out
    assert ids[2] in kept and ids[1] not in kept, (ids, out)
