"""Tests of the git-write hook `.claude/hooks/git-guard.py`: test-time-budgets AC-26 and AC-27,
and the `spec-editor` exception (spec-editor plan 2.4)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

CLAUDE_DIR = Path(__file__).resolve().parents[1]
SCRIPT = CLAUDE_DIR / "hooks" / "git-guard.py"
ASK = '"permissionDecision": "ask"'
ALLOW = '"permissionDecision": "allow"'


def hook_output(command: str, agent_type: str | None = None, cwd: Path | None = None) -> str:
    event: dict = {"tool_input": {"command": command}, "cwd": str(cwd or CLAUDE_DIR.parent)}
    if agent_type:
        event["agent_type"] = agent_type
        event["agent_id"] = "a1"
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def test_settings_runs_the_script() -> None:
    hooks = json.loads((CLAUDE_DIR / "settings.json").read_text())["hooks"]["PreToolUse"]
    commands = [
        h["command"] for entry in hooks if entry["matcher"] == "Bash" for h in entry["hooks"]
    ]
    assert any("git-guard.py" in c for c in commands)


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
    assert ASK in hook_output(command)


@pytest.mark.parametrize(
    "command", ["git status", "git diff", "git log -1", "git show HEAD", "git branch", "ls"]
)
def test_ac27_reads_do_not_ask(command: str) -> None:
    assert hook_output(command) == ""


def test_broken_input_asks() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT)], input="not json", capture_output=True, text=True
    )
    assert ASK in result.stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "docs" / "specs").mkdir(parents=True)
    (tmp_path / "docs" / "specs" / "spec.md").write_text("x\n")
    (tmp_path / "docs" / "README.md").write_text("x\n")
    (tmp_path / "src.py").write_text("x\n")
    return tmp_path


def stage(repo: Path, *paths: str) -> None:
    subprocess.run(["git", "add", *paths], cwd=repo, check=True)


COMMIT = "git commit -m 'Spec B3-x: reword `AC-2`' -m 'Co-Authored-By: C <n@a.com>'"


@pytest.mark.parametrize(
    "command",
    [
        "git add docs/specs/spec.md",
        "git add docs/specs/spec.md docs/README.md",
        "git add -- docs/specs/spec.md",
        "git add 'docs/specs/spec.md'",
    ],
)
def test_spec_editor_may_add_docs_paths(repo: Path, command: str) -> None:
    assert ALLOW in hook_output(command, "spec-editor", repo)


def test_spec_editor_may_add_from_a_subfolder(repo: Path) -> None:
    assert ALLOW in hook_output("git add spec.md", "spec-editor", repo / "docs" / "specs")


@pytest.mark.parametrize(
    "command",
    [
        COMMIT,
        "git commit -q -m 'Spec x: it'\\''s fixed'",
        "git commit --message='Spec x: y'",
        "git commit -m 'Spec x: y\n\nCo-Authored-By: C <n@a.com>'",
    ],
)
def test_spec_editor_may_commit_staged_docs(repo: Path, command: str) -> None:
    stage(repo, "docs/specs/spec.md")
    assert ALLOW in hook_output(command, "spec-editor", repo)


@pytest.mark.parametrize(
    "command",
    [
        "git add src.py",
        "git add docs/specs/spec.md src.py",
        "git add docs/../src.py",
        "git add .",
        "git add -A",
        "git add -u docs",
        "git add docs/*",
        "git add",
        "git add docs/specs/spec.md && git push",
        "git add docs/specs/spec.md; git push",
        "git add $(echo src.py)",
        "git -C docs add specs/spec.md",
        "git push origin main",
        "git switch main",
        "git checkout -b x",
        "git reset --hard",
    ],
)
def test_spec_editor_other_writes_still_ask(repo: Path, command: str) -> None:
    assert ASK in hook_output(command, "spec-editor", repo)


@pytest.mark.parametrize(
    "command",
    [
        "git commit -a -m 'Spec x: y'",
        "git commit --all -m 'Spec x: y'",
        "git commit -am 'Spec x: y'",
        "git commit --amend -m 'Spec x: y'",
        "git commit --no-verify -m 'Spec x: y'",
        "git commit -m 'Spec x: y' src.py",
        "git commit",
        'git commit -m "Spec $(id)"',
        "git commit -m 'Spec x: y' && git push",
    ],
)
def test_spec_editor_risky_commits_ask(repo: Path, command: str) -> None:
    stage(repo, "docs/specs/spec.md")
    assert ASK in hook_output(command, "spec-editor", repo)


def test_spec_editor_commit_asks_when_a_file_outside_docs_is_staged(repo: Path) -> None:
    stage(repo, "docs/specs/spec.md", "src.py")
    assert ASK in hook_output(COMMIT, "spec-editor", repo)


def test_spec_editor_commit_asks_when_nothing_is_staged(repo: Path) -> None:
    assert ASK in hook_output(COMMIT, "spec-editor", repo)


@pytest.mark.parametrize("agent_type", [None, "implementer", "reviewer", "general-purpose"])
def test_the_exception_is_only_for_spec_editor(repo: Path, agent_type: str | None) -> None:
    stage(repo, "docs/specs/spec.md")
    assert ASK in hook_output("git add docs/specs/spec.md", agent_type, repo)
    assert ASK in hook_output(COMMIT, agent_type, repo)
