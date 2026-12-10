"""Tests of `.claude/hooks/ac-citations.py`: test-time-budgets AC-12 (how citations resolve)."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "hooks" / "ac-citations.py"
spec = importlib.util.spec_from_file_location("ac_citations", SCRIPT)
assert spec and spec.loader
ac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ac)

SPECS = ["B1-run-store", "B1-costs-margin", "test-time-budgets"]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for name in SPECS:
        (tmp_path / "root" / "docs" / "specs" / "proj" / name).mkdir(parents=True)
    return tmp_path / "root"


def test_ac_n_belongs_to_the_nearest_spec_name_before_it() -> None:
    text = (
        '"""Tests of B1-run-store."""\n'
        "# B1-costs-margin AC-3\n"
        "def test_a() -> None: ...\n"
        "# test-time-budgets covers AC-4 and, in a test name, below\n"
        "def test_ac9_thing() -> None: ...\n"
    )

    assert ac.cited(text, SPECS) == {
        ("B1-costs-margin", 3),
        ("test-time-budgets", 4),
        ("test-time-budgets", 9),
    }


def test_a_citation_before_any_spec_name_belongs_to_the_docstrings_first() -> None:
    text = '"""AC-2 and AC-3 of B1-run-store, with B1-costs-margin."""\n'

    assert ac.cited(text, SPECS) == {("B1-run-store", 2), ("B1-run-store", 3)}


def test_a_citation_with_no_spec_at_all_is_dropped() -> None:
    assert ac.cited('"""No spec."""\n# AC-2\ndef test_ac3() -> None: ...\n', SPECS) == set()


def test_ranges_cite_each_criterion_in_them() -> None:
    text = "# B1-run-store AC-5–AC-8, AC-31–33 and AC-40-AC-41, AC-50-52\n"

    numbers = {n for _, n in ac.cited(text, SPECS)}

    assert numbers == {5, 6, 7, 8, 31, 32, 33, 40, 41, 50, 51, 52}


def test_ac_12_is_not_read_as_ac_1() -> None:
    assert ac.cited("# B1-run-store AC-12\n", SPECS) == {("B1-run-store", 12)}


def test_a_spec_name_inside_a_longer_name_is_not_a_spec_name() -> None:
    assert ac.cited("# B1-run-store-extra AC-2\n", SPECS) == set()


def test_without_base_it_prints_the_sorted_pairs(
    root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_b.py").write_text('"""B1-run-store."""\n# AC-10 AC-2\n')
    (tests / "test_a.py").write_text('"""B1-costs-margin."""\ndef test_ac7() -> None: ...\n')

    code = ac.main([str(tests)], root)

    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "B1-costs-margin AC-7",
        "B1-run-store AC-2",
        "B1-run-store AC-10",
    ]


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_x.py").write_text('"""B1-run-store."""\n# AC-1 AC-2 AC-3\n')
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    monkeypatch.chdir(repo)
    return repo


def test_with_base_a_dropped_citation_is_missing_and_exits_one(
    root: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "tests" / "test_x.py").write_text('"""B1-run-store."""\n# AC-1 AC-3 AC-4\n')

    code = ac.main(["tests", "--base", "HEAD"], root)

    assert code == 1
    assert capsys.readouterr().out.splitlines() == ["missing: B1-run-store AC-2"]


def test_with_base_a_moved_citation_leaves_none_missing(
    root: Path, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "tests" / "test_x.py").unlink()
    (repo / "tests" / "test_y.py").write_text('"""B1-run-store."""\n# AC-1–AC-3\n')

    code = ac.main(["tests", "--base", "HEAD"], root)

    assert code == 0
    assert capsys.readouterr().out.splitlines() == ["ac-citations: 3 cited at HEAD, none missing"]


def test_a_bad_ref_exits_two(root: Path, repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ac.main(["tests", "--base", "no-such-ref"], root) == 2
    assert "no-such-ref" in capsys.readouterr().out


def test_the_script_runs_from_the_command_line(repo: Path) -> None:
    result = subprocess.run(
        ["python3", str(SCRIPT), "tests", "--base", "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "ac-citations: 3 cited at HEAD, none missing"
