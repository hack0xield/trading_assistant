"""Tests of `.claude/hooks/verify-plan.py`: test-time-budgets AC-15 and AC-16, and the reuse of
a passing run (agent-workflow/review-round-time 2.1)."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "hooks" / "verify-plan.py"
spec = importlib.util.spec_from_file_location("verify_plan", SCRIPT)
assert spec and spec.loader
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)

BOTH = "ok   ruff-check 0.1 s\nok   pytest 12.3 s\nok   web 3.0 s\nok   pytest-slow 40.2 s\n"


def test_full_passed_needs_both_pytest_stages() -> None:
    assert vp.full_passed(BOTH)
    assert not vp.full_passed("ok   pytest 12.3 s\nok   web 3.0 s\n")
    assert not vp.full_passed("ok   pytest-slow 40.2 s\n")
    assert not vp.full_passed("ok   pytest 1.0 s\nFAIL pytest-slow\n")
    assert not vp.full_passed("")


def test_warnings_are_the_lines_starting_with_warn() -> None:
    output = (
        "ok   pytest 1.0 s\n"
        "WARN unmarked slow: tests/test_a.py::test_a call 0.3 s\n"
        "a WARN in the middle\n"
        "WARN budget: fast took 31.0 s, budget 30 s\n"
        "0.31s call tests/test_a.py::test_a\n"
    )

    assert vp.warnings(output) == [
        "WARN unmarked slow: tests/test_a.py::test_a call 0.3 s",
        "WARN budget: fast took 31.0 s, budget 30 s",
    ]
    assert vp.warnings(BOTH) == []


PLAN = """# Plan

- Project: backtester

## 2. Steps

### 2.1 [ ] One
- Check: `uv run pytest -q tests/test_a.py && ./check.sh`

### 2.2 [ ] Two
- Check: `./check.sh`

### 2.3 [ ] Three
- Check: `./check.sh --full`

## 3. Verification

- AC-1 — `uv run pytest -q tests/test_slow.py`
"""


def test_an_older_plans_check_sh_checks_fold_into_the_one_full_line() -> None:
    commands, _ = vp.collect(PLAN)

    assert commands == [
        ("step 2.1", "uv run pytest -q tests/test_a.py"),
        ("step 2.2", "./check.sh --full"),
        ("step 2.3", "./check.sh --full"),
        ("AC-1", "uv run pytest -q tests/test_slow.py"),
    ]


def test_a_covered_command_collects_only_and_a_slow_selection_is_still_covered() -> None:
    assert vp.covered("uv run --frozen pytest -q tests/test_slow.py") == [
        "uv",
        "run",
        "--frozen",
        "pytest",
        "--collect-only",
        "-q",
        "tests/test_slow.py",
    ]
    assert vp.covered("uv run pytest -q -m slow tests/test_a.py") is None


@pytest.mark.parametrize(
    ("command", "listed"),
    [
        (
            "cd web && npm run test -- src/features/launcher && npm run build"
            " && npm run e2e -- e2e/launch.spec.ts",
            "cd web && npm run test -- src/features/launcher"
            " && npx playwright test --list e2e/launch.spec.ts",
        ),
        (
            "cd web && npm run build && npm run e2e -- e2e/a.spec.ts e2e/b.spec.ts:12",
            "cd web && npx playwright test --list e2e/a.spec.ts e2e/b.spec.ts:12",
        ),
        ("cd web && npm run build && npm run e2e", "cd web && npx playwright test --list"),
    ],
)
def test_an_e2e_run_check_sh_covered_is_only_listed(command: str, listed: str) -> None:
    assert vp.e2e_listed(command) == listed


@pytest.mark.parametrize(
    "command",
    [
        "cd web && npm run build",
        "cd web && npm run test -- src/features/launcher",
        "cd web && npm run e2e -- --project=phone e2e/a.spec.ts",
        "cd web && npm run e2e -- -g zoom",
        "cd web && npm run e2e --silent",
        "cd web && npm run e2e -- e2e/../x.spec.ts",
        "cd web && npm run e2e -- e2e/a.spec.ts; rm -rf x",
        "cd web && npm run e2e -- e2e/a.spec.ts || true",
        "cd web && npm run e2e -- e2e/a.spec.ts > out",
        "cd web && && npm run e2e",
        "cd web && npx playwright test e2e/a.spec.ts",
        "npm run e2e -- 'e2e/a.spec.ts",
    ],
)
def test_any_other_command_is_not_listed(command: str) -> None:
    assert vp.e2e_listed(command) is None


E2E_PLAN = """# Plan

- Project: backtester

## 2. Steps

### 2.1 [ ] One
- Check: `cd web && npm run test -- src/a.test.ts && npm run build && npm run e2e -- e2e/a.spec.ts`

## 3. Verification

- AC-1 — `cd web && npm run build && npm run e2e -- e2e/b.spec.ts`
"""
STEP_E2E = (
    "cd web && npm run test -- src/a.test.ts && npm run build && npm run e2e -- e2e/a.spec.ts"
)
AC_E2E = "cd web && npm run build && npm run e2e -- e2e/b.spec.ts"


def test_main_only_lists_e2e_runs_when_check_sh_ran_the_e2e_stage(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    plan_dir = make_project(tmp_path, BOTH + "ok   e2e 75.0 s\n", plan=E2E_PLAN)

    code, out = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    assert code == 0
    step = "cd web && npm run test -- src/a.test.ts && npx playwright test --list e2e/a.spec.ts"
    assert repr(step) in out
    assert "'cd web && npx playwright test --list e2e/b.spec.ts'" in out
    assert "npm run e2e" not in out.split("\n[")[-1]
    assert out.count("(e2e ran in check.sh)") == 2
    assert "verify-plan: 3 ok (2 ran in check.sh), 0 failed, 0 manual" in out


def test_main_runs_e2e_commands_as_written_without_the_e2e_stage(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    plan_dir = make_project(tmp_path, BOTH + "FAIL e2e\n", plan=E2E_PLAN)

    code, out = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    assert code == 0
    assert repr(STEP_E2E) in out and repr(AC_E2E) in out
    assert "ran in check.sh)" not in out.replace("(0 ran in check.sh)", "")


def make_project(
    tmp_path: Path, check_output: str, *, in_git: bool = True, plan: str = PLAN
) -> Path:
    """A repo copy whose backtester/check.sh prints `check_output` and exits 0."""
    plan_dir = tmp_path / "docs" / "specs" / "p" / "x-y"
    plan_dir.mkdir(parents=True)
    (plan_dir / "plan.md").write_text(plan)
    project = tmp_path / "backtester"
    project.mkdir()
    script = project / "check.sh"
    script.write_text(
        f"#!/usr/bin/env bash\ncat <<'EOF'\n{check_output}EOF\nexit \"${{FAKE_EXIT:-0}}\"\n"
    )
    script.chmod(0o755)
    (project / "marker").write_text("")
    (project / "gone.py").write_text("")
    if in_git:
        git(tmp_path, "init", "-q")
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-q", "--no-verify", "-m", "init")
    return plan_dir


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        check=True,
    )


def run_main(plan_dir: Path, tmp_path: Path, monkeypatch, capsys, *flags: str) -> tuple[int, str]:
    monkeypatch.setattr(vp, "ROOT", tmp_path)
    monkeypatch.setattr(vp.sys, "argv", ["verify-plan.py", *flags, str(plan_dir)])
    calls: list[object] = []

    def fake_run(command, cwd):
        calls.append(command)
        if command == "./check.sh --full":
            return vp_real_run(command, cwd)
        return True, ""

    vp_real_run = vp.run
    monkeypatch.setattr(vp, "run", fake_run)
    code = vp.main()
    return code, capsys.readouterr().out + "\n" + repr(calls)


def test_main_runs_check_sh_full_once_and_shows_its_warn_lines(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    plan_dir = make_project(
        tmp_path,
        BOTH + "WARN unmarked slow: tests/test_a.py::test_a call 0.3 s\n"
        "WARN budget: full took 301.0 s, budget 300 s\n",
    )

    code, out = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    lines = out.splitlines()
    assert code == 0
    assert lines[0].startswith("ok     check.sh") and lines[0].endswith("./check.sh --full")
    assert lines[1] == "    WARN unmarked slow: tests/test_a.py::test_a call 0.3 s"
    assert lines[2] == "    WARN budget: full took 301.0 s, budget 300 s"
    assert out.count("'./check.sh --full'") == 1
    assert "'./check.sh'" not in out
    assert "(ran in check.sh)" in out


def test_main_runs_covered_commands_in_full_when_a_stage_is_missing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    plan_dir = make_project(tmp_path, "ok   pytest 1.0 s\n")

    code, out = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    assert code == 0
    assert "(ran in check.sh)" not in out
    assert "'uv run pytest -q tests/test_a.py'" in out


def test_main_shows_warn_lines_when_check_sh_fails(tmp_path: Path, monkeypatch, capsys) -> None:
    plan_dir = make_project(tmp_path, "WARN unmarked slow: tests/t.py::t call 0.4 s\nFAIL web\n")
    monkeypatch.setenv("FAKE_EXIT", "1")

    code, out = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    lines = out.splitlines()
    assert code == 1
    assert lines[0].startswith("FAIL") and lines[0].endswith("./check.sh --full")
    assert lines[1] == "    WARN unmarked slow: tests/t.py::t call 0.4 s"


def ran(out: str) -> bool:
    """True when the run executed check.sh rather than reusing the stored output."""
    return "'./check.sh --full'" in out


def test_a_second_run_on_the_same_tree_reuses_the_output(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    plan_dir = make_project(tmp_path, BOTH)
    code, first = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    code2, second = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    assert code == code2 == 0 and ran(first) and not ran(second)
    header, *rest = second.splitlines()
    assert header.startswith("verify-plan: same tree as the passing run of ")
    assert "output reused (fingerprint " in header
    assert "\n".join(rest).strip().removesuffix("[]").strip() == first.split("\n[")[0].strip()


def test_a_marker_only_plan_edit_reuses(tmp_path: Path, monkeypatch, capsys) -> None:
    plan_dir = make_project(tmp_path, BOTH)
    run_main(plan_dir, tmp_path, monkeypatch, capsys)
    plan = plan_dir / "plan.md"
    plan.write_text(plan.read_text().replace("### 2.1 [ ]", "### 2.1 [x]"))

    _, out = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    assert "output reused" in out and not ran(out)


def edit_tracked(root: Path) -> None:
    (root / "backtester" / "marker").write_text("edited")


def add_untracked(root: Path) -> None:
    (root / "backtester" / "new.py").write_text("")


def delete_tracked(root: Path) -> None:
    (root / "backtester" / "marker").unlink()


def change_command(root: Path) -> None:
    plan = root / "docs" / "specs" / "p" / "x-y" / "plan.md"
    plan.write_text(plan.read_text().replace("tests/test_slow.py", "tests/test_other.py"))


def change_manual_line(root: Path) -> None:
    plan = root / "docs" / "specs" / "p" / "x-y" / "plan.md"
    plan.write_text(plan.read_text() + "- AC-2 — the chart looks right\n")


@pytest.mark.parametrize(
    "change", [edit_tracked, add_untracked, delete_tracked, change_command, change_manual_line]
)
def test_a_change_reruns(tmp_path: Path, monkeypatch, capsys, change) -> None:
    plan_dir = make_project(tmp_path, BOTH)
    run_main(plan_dir, tmp_path, monkeypatch, capsys)
    change(tmp_path)

    _, out = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    assert ran(out) and "output reused" not in out


def test_a_failing_run_is_not_stored(tmp_path: Path, monkeypatch, capsys) -> None:
    plan_dir = make_project(tmp_path, BOTH)
    monkeypatch.setenv("FAKE_EXIT", "1")
    code, _ = run_main(plan_dir, tmp_path, monkeypatch, capsys)
    monkeypatch.delenv("FAKE_EXIT")

    code2, out = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    assert code == 1 and code2 == 0 and ran(out)
    assert (tmp_path / ".git" / "verify-plan-last.json").is_file()


def test_fresh_reruns_and_stores(tmp_path: Path, monkeypatch, capsys) -> None:
    plan_dir = make_project(tmp_path, BOTH)
    run_main(plan_dir, tmp_path, monkeypatch, capsys)

    _, out = run_main(plan_dir, tmp_path, monkeypatch, capsys, "--fresh")

    assert ran(out) and "output reused" not in out


def test_the_store_is_in_the_git_dir_and_not_listed(tmp_path: Path, monkeypatch, capsys) -> None:
    plan_dir = make_project(tmp_path, BOTH)
    run_main(plan_dir, tmp_path, monkeypatch, capsys)

    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=tmp_path, capture_output=True, text=True
    )
    assert (tmp_path / ".git" / "verify-plan-last.json").is_file()
    assert "verify-plan" not in status.stdout


def test_changed_lists_edited_new_and_deleted_files_only(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    plan_dir = make_project(tmp_path, BOTH)
    (tmp_path / "backtester" / "loose.py").write_text("")
    run_main(plan_dir, tmp_path, monkeypatch, capsys)
    edit_tracked(tmp_path)
    add_untracked(tmp_path)
    (tmp_path / "backtester" / "gone.py").unlink()
    (tmp_path / "backtester" / "loose.py").unlink()
    plan = plan_dir / "plan.md"
    plan.write_text(plan.read_text().replace("### 2.1 [ ]", "### 2.1 [x]"))

    code, out = run_main(plan_dir, tmp_path, monkeypatch, capsys, "--changed")

    assert code == 0
    assert out.split("\n[")[0].split() == [
        "backtester/gone.py",
        "backtester/loose.py",
        "backtester/marker",
        "backtester/new.py",
    ]
    assert out.rstrip().endswith("[]")


def test_changed_exits_2_with_no_store(tmp_path: Path, monkeypatch, capsys) -> None:
    plan_dir = make_project(tmp_path, BOTH)

    code, out = run_main(plan_dir, tmp_path, monkeypatch, capsys, "--changed")

    assert code == 2 and not ran(out)


def test_changed_exits_2_when_the_stored_run_ran_other_commands(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    plan_dir = make_project(tmp_path, BOTH)
    run_main(plan_dir, tmp_path, monkeypatch, capsys)
    change_command(tmp_path)

    code, out = run_main(plan_dir, tmp_path, monkeypatch, capsys, "--changed")

    assert code == 2 and "other commands" in out


def test_a_failed_fresh_run_drops_the_stored_pass(tmp_path: Path, monkeypatch, capsys) -> None:
    plan_dir = make_project(tmp_path, BOTH)
    run_main(plan_dir, tmp_path, monkeypatch, capsys)
    monkeypatch.setenv("FAKE_EXIT", "1")
    code, _ = run_main(plan_dir, tmp_path, monkeypatch, capsys, "--fresh")
    monkeypatch.delenv("FAKE_EXIT")

    _, out = run_main(plan_dir, tmp_path, monkeypatch, capsys)

    assert code == 1 and ran(out) and "output reused" not in out


def test_a_tree_that_changed_during_the_run_is_not_stored(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    plan_dir = make_project(tmp_path, BOTH)
    monkeypatch.setattr(vp, "ROOT", tmp_path)
    monkeypatch.setattr(vp.sys, "argv", ["verify-plan.py", str(plan_dir)])

    def editing_run(command, cwd):
        edit_tracked(tmp_path)
        return True, BOTH

    monkeypatch.setattr(vp, "run", editing_run)
    code = vp.main()

    assert code == 0
    assert "the tree changed during the run, result not stored" in capsys.readouterr().out
    assert not (tmp_path / ".git" / "verify-plan-last.json").exists()


def test_outside_git_it_runs_stores_nothing_and_changed_exits_2(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    plan_dir = make_project(tmp_path, BOTH, in_git=False)

    code, first = run_main(plan_dir, tmp_path, monkeypatch, capsys)
    code2, second = run_main(plan_dir, tmp_path, monkeypatch, capsys)
    code3, _ = run_main(plan_dir, tmp_path, monkeypatch, capsys, "--changed")

    assert code == code2 == 0 and ran(first) and ran(second)
    assert "not stored" not in first
    assert code3 == 2
