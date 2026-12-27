import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.slow

CHECKS = ["ruff-check", "ruff-format", "lint-imports", "pytest", "web"]

PLANTED = {
    "ruff-check": ("src/assistant/domain/planted.py", "import os\n"),
    "ruff-format": ("src/assistant/domain/planted.py", "NAME = 'single quotes'\n"),
    "lint-imports": (
        "src/assistant/domain/planted.py",
        "import assistant.app\n\nLAYER = assistant.app\n",
    ),
    "pytest": ("tests/test_planted.py", "def test_planted() -> None:\n    assert 1 == 2\n"),
}
PASSING_TEST = ("tests/test_ok.py", "def test_ok() -> None:\n    assert True\n")
FAILING_MARKED = (
    "tests/test_{mark}_planted.py",
    "import pytest\n\n\n@pytest.mark.{mark}\ndef test_{mark}_planted() -> None:\n"
    "    assert 1 == 2\n",
)
OK_LINE = r"ok   {} \d+\.\d s"
LAST_LINE = r"check\.sh {}: \d+\.\d s \(budget {} s\)"


def failing(mark: str) -> tuple[str, str]:
    path, content = FAILING_MARKED
    return path.format(mark=mark), content.format(mark=mark)


def stub_web(project: Path, check: str = "echo stub web check") -> None:
    """A `web/` whose scripts only echo: every real check.sh run already runs the real ones."""
    (project / "web" / "node_modules").mkdir(parents=True, exist_ok=True)
    (project / "web" / "package.json").write_text(
        json.dumps(
            {
                "private": True,
                "scripts": {
                    "check": check,
                    "build": "echo stub web build",
                    "e2e": "echo stub web e2e",
                },
            }
        )
    )


def plant(project: Path, *files: tuple[str, str]) -> None:
    for path, content in files:
        (project / path).parent.mkdir(exist_ok=True)
        (project / path).write_text(content)


def assert_ok_lines(lines: list[str], names: list[str]) -> None:
    assert len(lines) >= len(names)
    for line, name in zip(lines, names, strict=False):
        assert re.fullmatch(OK_LINE.format(re.escape(name)), line), line


@pytest.mark.parametrize("stage", CHECKS)
def test_stops_at_the_first_failed_check_and_fixes_nothing(
    project: Path, run_in, stage: str
) -> None:
    if stage == "web":
        stub_web(project, check="echo planted web failure && exit 1")
        planted = PASSING_TEST
    else:
        stub_web(project)
        planted = PLANTED[stage]
    plant(project, planted)

    result = run_in(project, project / "check.sh")

    lines = result.stdout.splitlines()
    position = CHECKS.index(stage)
    assert result.returncode == 1, result.stdout + result.stderr
    assert_ok_lines(lines[:position], CHECKS[:position])
    assert lines[-1] == f"FAIL {stage}"
    assert len(lines) > position + 1, "the failed check's output is missing"
    assert (project / planted[0]).read_text() == planted[1]


def test_web_without_its_packages_fails(project: Path, run_in) -> None:
    plant(project, PASSING_TEST)

    result = run_in(project, project / "check.sh")

    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines()[-2:] == ["run npm ci in web/", "FAIL web"]


def test_fast_tier_skips_slow_and_docker_tests(project: Path, run_in) -> None:
    stub_web(project)
    plant(project, PASSING_TEST, failing("slow"), failing("docker"))

    result = run_in(project, project / "check.sh")

    lines = result.stdout.splitlines()
    assert result.returncode == 0, result.stdout + result.stderr
    assert_ok_lines(lines[:-1], CHECKS)
    assert len(lines) == len(CHECKS) + 1
    assert re.fullmatch(LAST_LINE.format("fast", 30), lines[-1]), lines[-1]


def test_full_tier_adds_the_slow_tests_and_still_no_docker_test(project: Path, run_in) -> None:
    stub_web(project)
    plant(project, PASSING_TEST, failing("docker"))

    result = run_in(project, project / "check.sh", "--full")

    lines = result.stdout.splitlines()
    assert result.returncode == 0, result.stdout + result.stderr
    assert_ok_lines(lines[:-1], [*CHECKS, "pytest-slow", "e2e"])
    assert len(lines) == len(CHECKS) + 3
    assert re.fullmatch(LAST_LINE.format("full", 300), lines[-1]), lines[-1]


def test_full_tier_fails_on_a_failed_slow_test(project: Path, run_in) -> None:
    stub_web(project)
    plant(project, PASSING_TEST, failing("slow"))

    result = run_in(project, project / "check.sh", "--full")

    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines()[-1] == "FAIL pytest-slow"


def test_any_other_argument_is_a_usage_error(project: Path, run_in) -> None:
    result = run_in(project, project / "check.sh", "full")

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.strip() == "usage: ./check.sh [--full]"
