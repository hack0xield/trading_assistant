"""Tests of `.claude/hooks/verify-plan.py`: test-time-budgets AC-15 and AC-16."""

import importlib.util
from pathlib import Path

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


def make_project(tmp_path: Path, check_output: str) -> Path:
    """A repo copy whose backtester/check.sh prints `check_output` and exits 0."""
    plan_dir = tmp_path / "docs" / "specs" / "p" / "x-y"
    plan_dir.mkdir(parents=True)
    (plan_dir / "plan.md").write_text(PLAN)
    project = tmp_path / "backtester"
    project.mkdir()
    script = project / "check.sh"
    script.write_text(
        f"#!/usr/bin/env bash\ncat <<'EOF'\n{check_output}EOF\nexit \"${{FAKE_EXIT:-0}}\"\n"
    )
    script.chmod(0o755)
    (project / "marker").write_text("")
    return plan_dir


def run_main(plan_dir: Path, tmp_path: Path, monkeypatch, capsys) -> tuple[int, str]:
    monkeypatch.setattr(vp, "ROOT", tmp_path)
    monkeypatch.setattr(vp.sys, "argv", ["verify-plan.py", str(plan_dir)])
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
