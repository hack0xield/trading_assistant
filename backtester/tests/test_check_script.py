import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.slow

PROJECT = Path(__file__).resolve().parent.parent

CHECKS = ["ruff-check", "ruff-format", "lint-imports", "pytest", "web"]
FULL = [*CHECKS, "pytest-slow", "e2e"]

PLANTED = {
    "ruff-check": ("src/backtester/domain/planted.py", "import os\n"),
    "ruff-format": ("src/backtester/domain/planted.py", "NAME = 'single quotes'\n"),
    "lint-imports": (
        "src/backtester/domain/planted.py",
        "import backtester.app\n\nLAYER = backtester.app\n",
    ),
    "pytest": ("tests/test_planted.py", "def test_planted() -> None:\n    assert 1 == 2\n"),
    "web": ("web/src/planted.ts", 'export const planted: number = "not a number";\n'),
}
PASSING_TEST = ("tests/test_ok.py", "def test_ok() -> None:\n    assert True\n")
SLOW_PASSING = (
    "tests/test_slow_ok.py",
    "import pytest\n\n\n@pytest.mark.slow\ndef test_slow_ok() -> None:\n    assert True\n",
)
SLOW_FAILING = (
    "tests/test_slow_planted.py",
    "import pytest\n\n\n@pytest.mark.slow\ndef test_slow_planted() -> None:\n    assert 1 == 2\n",
)
UNMARKED_SLOW = (
    "tests/test_sleepy.py",
    "import time\n\n\ndef test_sleepy() -> None:\n    time.sleep(0.3)\n",
)
OK_LINE = r"ok   {} \d+\.\d s"
LAST_LINE = r"check\.sh {}: \d+\.\d s \(budget {} s\)"


def make_project(tmp_path: Path, *, real_web: bool) -> Path:
    """A copy of the project. Its `web/` is a stub whose `check`, `build` and `e2e` only echo,
    unless the test is about the web stage: every real check.sh run already runs the real web
    check, and the stub saves its 15 s per test (review-round-time 2.4)."""
    for name in ["pyproject.toml", "uv.lock", "check.sh"]:
        shutil.copy(PROJECT / name, tmp_path)
    shutil.copytree(PROJECT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    if real_web:
        skip = shutil.ignore_patterns("node_modules", "dist", "test-results", "playwright-report")
        shutil.copytree(PROJECT / "web", tmp_path / "web", ignore=skip)
        (tmp_path / "web" / "node_modules").symlink_to(PROJECT / "web" / "node_modules")
    else:
        (tmp_path / "web" / "node_modules").mkdir(parents=True)
        stub_web(tmp_path)
    return tmp_path


def stub_web(project: Path, **overrides: str) -> None:
    """A `web/package.json` whose scripts echo, `scripts` replacing any of them."""
    scripts = {"check": "echo stub web check", "build": "echo stub build", "e2e": "echo stub e2e"}
    scripts |= overrides
    (project / "web" / "package.json").write_text(json.dumps({"private": True, "scripts": scripts}))


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return make_project(tmp_path, real_web=False)


@pytest.fixture
def web_project(tmp_path: Path) -> Path:
    return make_project(tmp_path, real_web=True)


def plant(project: Path, *files: tuple[str, str]) -> None:
    for path, content in files:
        (project / path).parent.mkdir(exist_ok=True)
        (project / path).write_text(content)


def assert_ok_lines(lines: list[str], names: list[str]) -> None:
    assert len(lines) >= len(names)
    for line, name in zip(lines, names, strict=False):
        assert re.fullmatch(OK_LINE.format(re.escape(name)), line), line


def run_check_script(project: Path, cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [project / "check.sh", *args],
        cwd=cwd,
        env={
            **os.environ,
            "PYTHONPATH": str(project / "src"),
            "UV_PROJECT_ENVIRONMENT": sys.prefix,
            "UV_NO_SYNC": "1",
        },
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("failing", CHECKS)
def test_stops_at_the_first_failed_check(tmp_path: Path, failing: str) -> None:
    project = make_project(tmp_path, real_web=failing == "web")
    path, content = PLANTED[failing]
    if CHECKS.index(failing) > CHECKS.index("pytest"):
        ok_path, ok_content = PASSING_TEST
        (project / ok_path).parent.mkdir(exist_ok=True)
        (project / ok_path).write_text(ok_content)
    planted = project / path
    planted.parent.mkdir(exist_ok=True)
    planted.write_text(content)

    result = run_check_script(project, cwd=project.parent)

    lines = result.stdout.splitlines()
    position = CHECKS.index(failing)
    assert result.returncode == 1, result.stdout + result.stderr
    assert_ok_lines(lines[:position], CHECKS[:position])
    assert lines[-1] == f"FAIL {failing}"
    assert len(lines) > position + 1, "the failed check's output is missing"
    for later in CHECKS[position + 1 :]:
        assert not any(line.startswith(f"ok   {later} ") for line in lines)
        assert f"FAIL {later}" not in lines


def test_a_failed_check_stops_the_web_check_running_beside_it(project: Path) -> None:
    """The web check starts beside the Python checks; a pytest failure kills it unreported."""
    stub_web(project, check="echo $$ > pid && sleep 60 && touch ran")
    plant(project, PLANTED["pytest"])

    result = run_check_script(project, cwd=project)

    lines = result.stdout.splitlines()
    assert result.returncode == 1, result.stdout + result.stderr
    assert lines[-1] == "FAIL pytest"
    assert not any("web" in line for line in lines if line.startswith(("ok", "FAIL")))
    pid = int((project / "web" / "pid").read_text())
    end = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < end:
        time.sleep(0.05)
    assert not _alive(pid), "the web check outlived check.sh"
    assert not (project / "web" / "ran").exists()


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_web_check_needs_node_modules(web_project: Path) -> None:
    """B1-minimal-chart plan 1.17: check-only, so it never installs anything itself."""
    project = web_project
    (project / "web" / "node_modules").unlink()
    ok_path, ok_content = PASSING_TEST
    (project / ok_path).parent.mkdir(exist_ok=True)
    (project / ok_path).write_text(ok_content)

    result = run_check_script(project, cwd=project)

    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines()[-2:] == ["run npm ci in web/", "FAIL web"]
    assert not (project / "web" / "node_modules").exists()


def test_fast_tier_passes_on_a_clean_copy_and_skips_slow_tests(project: Path) -> None:
    plant(project, PASSING_TEST, SLOW_FAILING)

    result = run_check_script(project, cwd=project)

    lines = result.stdout.splitlines()
    assert result.returncode == 0, result.stdout + result.stderr
    assert_ok_lines(lines[:-1], CHECKS)
    assert len(lines) == len(CHECKS) + 1
    assert re.fullmatch(LAST_LINE.format("fast", 50), lines[-1]), lines[-1]


def test_full_tier_adds_the_slow_stage_and_counts_no_slow_test_as_passed(project: Path) -> None:
    plant(project, PASSING_TEST)

    result = run_check_script(project, project, "--full")

    lines = result.stdout.splitlines()
    assert result.returncode == 0, result.stdout + result.stderr
    assert_ok_lines(lines[:-1], FULL)
    assert len(lines) == len(FULL) + 1
    assert re.fullmatch(LAST_LINE.format("full", 500), lines[-1]), lines[-1]


def test_full_tier_runs_slow_tests_after_web(project: Path) -> None:
    plant(project, PASSING_TEST, SLOW_PASSING)

    result = run_check_script(project, project, "--full")

    lines = result.stdout.splitlines()
    assert result.returncode == 0, result.stdout + result.stderr
    assert_ok_lines(lines[:-1], FULL)


def test_full_tier_builds_then_runs_the_whole_e2e_suite_once_in_web(project: Path) -> None:
    """The e2e stage builds first, runs every e2e test (no file selection) with the line
    reporter, from `web/`."""
    stub_web(
        project,
        build="echo build >> calls",
        e2e="echo e2e >> calls",  # npm appends the arguments
    )
    plant(project, PASSING_TEST)

    result = run_check_script(project, project.parent, "--full")

    assert result.returncode == 0, result.stdout + result.stderr
    calls = (project / "web" / "calls").read_text().splitlines()
    assert calls == ["build", "e2e --reporter=line"]


def test_fast_tier_runs_no_build_and_no_e2e(project: Path) -> None:
    stub_web(project, build="touch built", e2e="touch e2e-ran")
    plant(project, PASSING_TEST)

    result = run_check_script(project, project)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "e2e" not in result.stdout
    assert not (project / "web" / "built").exists()
    assert not (project / "web" / "e2e-ran").exists()


@pytest.mark.parametrize("failing", ["build", "e2e"])
def test_full_tier_fails_e2e_on_a_failed_build_or_e2e_test(project: Path, failing: str) -> None:
    stub_web(project, **{failing: "echo planted e2e failure && exit 1"})
    plant(project, PASSING_TEST)

    result = run_check_script(project, project, "--full")

    lines = result.stdout.splitlines()
    assert result.returncode == 1, result.stdout + result.stderr
    assert_ok_lines(lines, FULL[:-1])
    assert lines[-2:] == ["planted e2e failure", "FAIL e2e"]
    assert not any(line.startswith("check.sh ") for line in lines)


def test_full_tier_stops_at_a_failed_slow_test(project: Path) -> None:
    plant(project, PASSING_TEST, SLOW_FAILING)

    result = run_check_script(project, project, "--full")

    lines = result.stdout.splitlines()
    assert result.returncode == 1, result.stdout + result.stderr
    assert_ok_lines(lines[: len(CHECKS)], CHECKS)
    assert lines[-1] == "FAIL pytest-slow"
    assert "e2e" not in result.stdout
    assert not any(line.startswith("check.sh ") for line in lines)


@pytest.mark.parametrize("argument", ["--fast", "full", "-f", "--full --full"])
def test_any_other_argument_is_a_usage_error_and_runs_no_check(
    project: Path, argument: str
) -> None:
    result = run_check_script(project, project, *argument.split())

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.strip() == "usage: ./check.sh [--full]"


def test_a_passing_unmarked_slow_test_warns_and_still_passes(project: Path) -> None:
    plant(project, UNMARKED_SLOW)

    result = run_check_script(project, project)

    lines = result.stdout.splitlines()
    assert result.returncode == 0, result.stdout + result.stderr
    warnings = [line for line in lines if line.startswith("WARN")]
    assert len(warnings) == 1
    assert re.fullmatch(
        r"WARN unmarked slow: tests/test_sleepy\.py::test_sleepy call \d\.\d s", warnings[0]
    )
    assert re.fullmatch(LAST_LINE.format("fast", 50), lines[-1])


def test_a_tier_over_its_budget_warns_with_the_slowest_phases_and_exits_zero(
    project: Path,
) -> None:
    plant(project, UNMARKED_SLOW)
    script = project / "check.sh"
    script.write_text(re.sub(r"(?m)^FAST_BUDGET=.*$", "FAST_BUDGET=0", script.read_text()))

    result = run_check_script(project, project)

    lines = result.stdout.splitlines()
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.fullmatch(LAST_LINE.format("fast", 0), lines[-1]), lines[-1]
    at = next(i for i, line in enumerate(lines) if line.startswith("WARN budget: "))
    assert re.fullmatch(r"WARN budget: fast took \d+\.\d s, budget 0 s", lines[at])
    slowest = lines[at + 1 : -1]
    assert 1 <= len(slowest) <= 10
    # The sleeping phase is listed first; a loaded host may make it longer than 0.3 s.
    assert float(slowest[0].split()[0].rstrip("s")) >= 0.3
    assert "tests/test_sleepy.py::test_sleepy" in slowest[0]
    assert "WARN budget" not in "".join(lines[:at])


MANY_PHASES = (
    "tests/test_many.py",
    "import time\n\nimport pytest\n\n\n"
    '@pytest.mark.parametrize("i", [f"{n}" + "x" * 250 for n in range(500)])\n'
    "def test_many(i: str) -> None:\n    time.sleep(0.006)\n",
)


def test_a_long_duration_list_does_not_break_the_budget_warning(project: Path) -> None:
    """`sort | head` under pipefail ends the script with exit 141 once sort writes over 64 KB."""
    plant(project, MANY_PHASES)
    script = project / "check.sh"
    script.write_text(re.sub(r"(?m)^FAST_BUDGET=.*$", "FAST_BUDGET=0", script.read_text()))

    result = run_check_script(project, project)

    lines = result.stdout.splitlines()
    assert result.returncode == 0, result.stdout[-500:] + result.stderr
    at = next(i for i, line in enumerate(lines) if line.startswith("WARN budget: "))
    assert len(lines[at + 1 : -1]) == 10
    assert re.fullmatch(LAST_LINE.format("fast", 0), lines[-1]), lines[-1]


def test_a_tier_within_its_budget_prints_no_budget_warning(project: Path) -> None:
    plant(project, PASSING_TEST)

    result = run_check_script(project, project)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "WARN budget" not in result.stdout


SLOW_SLEEPING = (
    "tests/test_slow_sleepy.py",
    "import time\n\nimport pytest\n\n\n"
    "@pytest.mark.slow\ndef test_slow_sleepy() -> None:\n    time.sleep(0.5)\n",
)


FAST_NAPPING = (
    "tests/test_nap.py",
    "import time\n\n\ndef test_nap() -> None:\n    time.sleep(0.05)\n",
)


def test_full_tier_budget_warning_lists_the_slowest_phases_of_both_pytest_stages(
    project: Path,
) -> None:
    plant(project, FAST_NAPPING, SLOW_SLEEPING)
    script = project / "check.sh"
    script.write_text(re.sub(r"(?m)^FULL_BUDGET=.*$", "FULL_BUDGET=0", script.read_text()))

    result = run_check_script(project, project, "--full")

    lines = result.stdout.splitlines()
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.fullmatch(LAST_LINE.format("full", 0), lines[-1]), lines[-1]
    at = next(i for i, line in enumerate(lines) if line.startswith("WARN budget: "))
    assert re.fullmatch(r"WARN budget: full took \d+\.\d s, budget 0 s", lines[at])
    slowest = lines[at + 1 : -1]
    assert 2 <= len(slowest) <= 10
    assert "tests/test_slow_sleepy.py::test_slow_sleepy" in slowest[0]
    assert any("tests/test_nap.py::test_nap" in line for line in slowest)


def test_full_tier_stops_at_a_failed_check_before_web_and_starts_no_slow_stage(
    project: Path,
) -> None:
    """Spec 6.1: the slow stage runs only after every fast check, `web` included, passed."""
    plant(project, PASSING_TEST, SLOW_PASSING, PLANTED["ruff-check"])

    result = run_check_script(project, project, "--full")

    lines = result.stdout.splitlines()
    assert result.returncode == 1, result.stdout + result.stderr
    assert lines[-1] == "FAIL ruff-check"
    assert "pytest-slow" not in result.stdout
    assert not any(line.startswith("check.sh ") for line in lines)


def test_full_tier_without_node_modules_fails_web_and_starts_no_slow_stage(project: Path) -> None:
    """Spec 6.2: the slow stage never runs when `web` cannot."""
    (project / "web" / "node_modules").rmdir()
    plant(project, PASSING_TEST, SLOW_PASSING)

    result = run_check_script(project, project, "--full")

    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines()[-2:] == ["run npm ci in web/", "FAIL web"]
    assert "pytest-slow" not in result.stdout
