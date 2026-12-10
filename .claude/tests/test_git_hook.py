"""Tests of the git-write hook in `.claude/settings.json`: test-time-budgets AC-26 and AC-27."""

import json
import subprocess
from pathlib import Path

import pytest

SETTINGS = Path(__file__).resolve().parents[1] / "settings.json"


def hook_command() -> str:
    hooks = json.loads(SETTINGS.read_text())["hooks"]["PreToolUse"]
    commands = [
        h["command"] for entry in hooks if entry["matcher"] == "Bash" for h in entry["hooks"]
    ]
    (command,) = [c for c in commands if "permissionDecision" in c]
    return command


def hook_output(command: str) -> str:
    result = subprocess.run(
        ["bash", "-c", hook_command()],
        input=json.dumps({"tool_input": {"command": command}}),
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


@pytest.mark.parametrize(
    "command",
    [
        "git stash",
        "git stash list",
        "git stash -q && uv run pytest -q; git stash pop -q",
        "git -C backtester stash pop",
    ],
)
def test_ac26_git_stash_never_asks(command: str) -> None:
    assert hook_output(command) == ""


@pytest.mark.parametrize(
    "command",
    [
        "git add .",
        "git commit -m x",
        "git push origin main",
        "git pull",
        "git switch main",
        "git checkout -b x",
        "git merge x",
        "git rebase main",
        "git reset --hard",
        "git restore f",
        "git tag v1",
        "git cherry-pick abc",
        "git revert abc",
        "git rm f",
        "git mv a b",
        "git clean -fd",
        "git branch -d x",
        "git branch newname",
        "git -C backtester add f",
        "git stash -q && git commit -m x",
    ],
)
def test_ac27_every_other_git_write_still_asks(command: str) -> None:
    assert '"permissionDecision": "ask"' in hook_output(command)


@pytest.mark.parametrize(
    "command", ["git status", "git diff", "git log -1", "git show HEAD", "git branch", "ls"]
)
def test_ac27_reads_do_not_ask(command: str) -> None:
    assert hook_output(command) == ""
