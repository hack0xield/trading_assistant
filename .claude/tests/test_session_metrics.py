"""Tests of `session-review/session_metrics.py`.

test-time-budgets AC-30 to AC-33, edge 6.9; the criteria and diff counts.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "session-review" / "session_metrics.py"
BRANCH = "feature/spec-a"
SESSION = "11111111-aaaa"
COST_STATE = {
    "type": "cost-state",
    "modelUsage": {"claude-x": {"inputTokens": 1000, "outputTokens": 100, "costUSD": 1.5}},
}


def line(record: dict) -> str:
    return json.dumps(record, separators=(",", ":"))


def at(minute: int) -> str:
    return f"2026-12-10T10:{minute:02d}:00Z"


def assistant(minute: int, mid: str, *content: dict) -> dict:
    return {
        "type": "assistant",
        "timestamp": at(minute),
        "gitBranch": BRANCH,
        "message": {
            "id": mid,
            "model": "claude-x",
            "usage": {"input_tokens": 10, "output_tokens": 5},
            "content": list(content),
        },
    }


def text(value: str) -> dict:
    return {"type": "text", "text": value}


def bash(tool_id: str, command: str) -> dict:
    return {"type": "tool_use", "id": tool_id, "name": "Bash", "input": {"command": command}}


def handback(message: str) -> dict:
    return {
        "type": "tool_use",
        "id": "h",
        "name": "SubagentHandback",
        "input": {"message": message},
    }


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(line(r) for r in records) + "\n")


def add_subagent(
    projects: Path, stem: str, description: str | None, records: list[dict] | None
) -> None:
    folder = projects / SESSION / "subagents"
    meta = {"agentType": "implementer"}
    if description:
        meta["description"] = description
    write_jsonl(folder / f"{stem}.meta.json", [meta])
    if records is not None:
        write_jsonl(folder / f"{stem}.jsonl", records)


@pytest.fixture
def run(tmp_path: Path):
    """Build a projects dir with one main session, then run the script on it."""
    repo = tmp_path / "repo"
    (repo / "docs/specs/p/spec-a").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    projects = tmp_path / "projects"
    main = [
        {
            "type": "user",
            "timestamp": at(0),
            "gitBranch": BRANCH,
            "message": {"role": "user", "content": "implement spec-a"},
        },
        assistant(1, "m1", text("starting")),
        assistant(30, "m2", text("done")),
    ]

    def go(*, subagents=(), cost_state: bool = False) -> tuple[subprocess.CompletedProcess, str]:
        write_jsonl(projects / f"{SESSION}.jsonl", [*main, *([COST_STATE] if cost_state else [])])
        for stem, description, records in subagents:
            add_subagent(projects, stem, description, records)
        out = tmp_path / "out"
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "docs/specs/p/spec-a",
                "--projects-dir",
                str(projects),
                "--branch",
                BRANCH,
                "--out",
                str(out),
            ],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
        details = out / "details.md"
        return result, details.read_text() if details.exists() else ""

    return go


def subagent_records(*steps: dict) -> list[dict]:
    return [assistant(5 + i, f"s{i}", *step.get("content", [])) for i, step in enumerate(steps)]


def row_of(stdout: str, name: str) -> list[str]:
    row = next(ln for ln in stdout.splitlines() if ln.startswith(f"| {name} |"))
    return [cell.strip() for cell in row.strip("|").split("|")]


def test_ac30_a_meta_without_a_transcript_is_skipped_and_the_run_goes_on(run) -> None:
    ok = subagent_records({"content": [text("hi")]})

    result, _ = run(
        subagents=[
            ("agent-a", "ghost", None),
            ("agent-b", None, None),
            ("agent-c", "real", ok),
        ]
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "skipped ghost: no transcript" in result.stdout.splitlines()
    assert "skipped agent-b: no transcript" in result.stdout.splitlines()
    assert row_of(result.stdout, "real")


@pytest.mark.parametrize(
    "command",
    [
        "echo hi > out.txt",
        "echo hi >> out.txt",
        "echo hi 2> err.txt",
        "cat <<'EOF' > notes.md\nx\nEOF",
        "cat <<EOF > notes.md\nx\nEOF",
        "cat > notes.md <<-'EOF'\nx\nEOF",
        "echo hi | tee out.txt",
        "sed -i 's/a/b/' f.py",
        "sed -n -i s/a/b/ f.py",
        'echo "1 << n"\nls > out.txt',
        "echo hi > /dev/nullx",
        "echo hi | tee /dev/null/x",
        "x >| out.txt",
        "echo hi | tee -a out.txt",
    ],
)
def test_ac31_a_bash_call_that_writes_a_file_counts_as_the_first_edit(run, command: str) -> None:
    records = subagent_records(
        {"content": [bash("t1", "ls")]},
        {"content": [bash("t2", command)]},
        {"content": [text("end")]},
    )

    result, _ = run(subagents=[("agent-a", "writer", records)])

    assert result.returncode == 0, result.stdout + result.stderr
    assert row_of(result.stdout, "writer")[10] == "2"


@pytest.mark.parametrize(
    "command",
    [
        "ls > /dev/null",
        "uv run pytest -q 2>&1 | tail -5",
        "echo hi >&2",
        "echo 'a -> b'",
        "sed -n 1,5p f.py",
        "grep -E 'a>b' f.py | tee /dev/null",
        "x=$(git rev-parse HEAD 2>/dev/null)",
        "cat f 2>/dev/null; echo hi",
        "cmd >/dev/null&& echo",
        "grep -c x f 2>/dev/null||true",
        "(echo hi | tee /dev/null)",
        "echo hi | tee /dev/null; ls",
        "echo hi | tee /dev/null&& ls",
        "echo x | tee -a /dev/null",
        "git diff",
        "python3 - <<'EOF'\nprint(1 > 0)\nEOF",
        "python3 - <<EOF\nif a > b:\n    pass\nEOF",
        'python3 - <<-"END"\n\tx = 2 >> 1\n\tEND',
    ],
)
def test_ac31_a_bash_call_that_only_reads_is_not_an_edit(run, command: str) -> None:
    records = subagent_records(
        {"content": [bash("t1", "ls")]},
        {"content": [bash("t2", command)]},
        {"content": [text("end")]},
    )

    result, _ = run(subagents=[("agent-a", "reader", records)])

    assert result.returncode == 0, result.stdout + result.stderr
    assert row_of(result.stdout, "reader")[10] == "3"


def test_ac32_the_final_report_is_the_last_subagent_handback_message(run) -> None:
    with_handback = subagent_records(
        {"content": [text("early chatter"), handback("REPORT ONE")]},
        {"content": [handback("REPORT FINAL")]},
        {"content": [text("trailing text")]},
    )
    without = subagent_records({"content": [text("first")]}, {"content": [text("LAST WORDS")]})

    result, details = run(
        subagents=[("agent-a", "with", with_handback), ("agent-b", "without", without)]
    )

    assert result.returncode == 0, result.stdout + result.stderr
    reports = details.split("## Final reports")[1]
    assert "REPORT FINAL" in reports
    assert "REPORT ONE" not in reports
    assert "trailing text" not in reports
    assert "LAST WORDS" in reports


def test_ac33_no_cost_state_says_to_end_the_session_first(run) -> None:
    records = subagent_records({"content": [text("hi")]})

    result, _ = run(subagents=[("agent-a", "real", records)], cost_state=False)

    total = next(ln for ln in result.stdout.splitlines() if ln.startswith("- Total:"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "no cost-state: end the session first" in total
    assert "$" not in total


def test_ac33_with_a_cost_state_the_total_line_has_a_dollar_cost(run) -> None:
    records = subagent_records({"content": [text("hi")]})

    result, _ = run(subagents=[("agent-a", "real", records)], cost_state=True)

    total = next(ln for ln in result.stdout.splitlines() if ln.startswith("- Total:"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "no cost-state" not in total
    assert "$" in total


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def commit(repo: Path, name: str) -> None:
    (repo / name).write_text(name)
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", name)


def summary(stdout: str) -> str:
    return next(ln for ln in stdout.splitlines() if ln.startswith("- Criteria:"))


def test_criteria_counts_only_the_criteria_the_spec_defines(run, tmp_path: Path) -> None:
    spec = tmp_path / "repo/docs/specs/p/spec-a/spec.md"
    spec.write_text(
        "- **AC-1** The tool shall run.\n"
        "- **AC-2** The tool shall stop within the limit of `spec-b` AC-45.\n"
        "- 6.1 An edge case (AC-1, AC-2).\n"
    )

    result, _ = run()

    assert result.returncode == 0, result.stdout + result.stderr
    assert summary(result.stdout).startswith("- Criteria: 2 ")


def test_the_diff_of_a_branch_merged_twice_spans_both_merges(run, tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    git(repo, "checkout", "-q", "-b", "main")
    commit(repo, "base")
    git(repo, "checkout", "-q", "-b", BRANCH)
    commit(repo, "work")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", f"Merge branch '{BRANCH}'", BRANCH)
    git(repo, "checkout", "-q", BRANCH)
    git(repo, "merge", "-q", "--ff-only", "main")
    commit(repo, "close")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", f"Merge branch '{BRANCH}'", BRANCH)

    result, _ = run()

    assert result.returncode == 0, result.stdout + result.stderr
    assert "git diff: 2 files changed" in summary(result.stdout)


REUSED_OUT = (
    "verify-plan: same tree as the passing run of 2026-12-12 18:36:00 +0200, "
    "output reused (fingerprint 0123456789ab)\nok     check.sh  ./check.sh --full\n"
)


def result(minute: int, tool_id: str, content: str) -> dict:
    return {
        "type": "user",
        "timestamp": at(minute),
        "gitBranch": BRANCH,
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": content}],
        },
    }


def commands_row(stdout: str, name: str) -> list[str]:
    """The agent's row of the Commands table, keyed by its header."""
    table = stdout.split("## Commands")[1]
    header = next(ln for ln in table.splitlines() if ln.startswith("| Agent |"))
    keys = [cell.strip() for cell in header.strip("|").split("|")]
    row = next(ln for ln in table.splitlines() if ln.startswith(f"| {name} |"))
    return dict(zip(keys, [cell.strip() for cell in row.strip("|").split("|")], strict=True))


def launched(job: str) -> str:
    return f"Command running in background with ID: {job}. Output is being written to: /t/{job}.out"


def test_a_verify_plan_call_that_reused_its_output_counts_apart_from_a_real_run(run) -> None:
    """review-round-time 3.4: real and reused runs, in the foreground and in the background."""
    verify = "python3 .claude/hooks/verify-plan.py docs/specs/p/spec-a"
    real = "ok     check.sh  ./check.sh --full\nverify-plan: 1 ok (0 ran in check.sh), 0 failed\n"

    def background(tool_id: str) -> dict:
        return {**bash(tool_id, verify), "input": {"command": verify, "run_in_background": True}}

    read = {"type": "tool_use", "id": "r1", "name": "Read", "input": {"file_path": "/t/aaa1.out"}}
    agent = {"type": "tool_use", "id": "g1", "name": "Agent", "input": {"prompt": "review"}}
    records = [
        assistant(5, "s1", bash("b1", verify)),
        result(12, "b1", real),
        assistant(13, "s2", bash("b2", verify)),
        result(13, "b2", REUSED_OUT),
        assistant(14, "s3", background("b3")),
        result(14, "b3", launched("aaa1")),
        assistant(14, "s4", background("b4")),
        result(14, "b4", launched("bbb2")),
        assistant(15, "s5", bash("b5", "cat /t/bbb2.out")),
        result(15, "b5", REUSED_OUT),
        assistant(16, "s6", bash("b6", "cat /t/bbb2.out")),
        result(16, "b6", REUSED_OUT),
        assistant(17, "s7", read),
        result(17, "r1", real),
        assistant(18, "s8", bash("b8", "grep -F 'output reused' .claude/agents/reviewer.md")),
        result(18, "b8", "output reused"),
        assistant(19, "s9", bash("b9", verify.replace(".py", ".py --changed"))),
        result(19, "b9", "backtester/tests/test_a.py\n"),
        assistant(20, "s10", agent),
        result(20, "g1", "the reviewer's run printed: " + REUSED_OUT),
    ]

    out, _ = run(subagents=[("agent-r", "reviewer", records)])

    assert out.returncode == 0, out.stdout + out.stderr
    row = commands_row(out.stdout, "reviewer")
    assert row["verify-plan"].split(" / ")[0] == "2"
    assert row["verify-plan reused"].split(" / ")[0] == "2"
    assert row["other"].split(" / ")[0] == "4"
