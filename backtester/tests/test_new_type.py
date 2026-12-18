"""`bt new-type` (B1-shared-parts AC-37–AC-40)."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from string import Template

import pytest

from backtester.entrypoints import cli
from backtester.entrypoints.new_type import NewTypeError, new_type

PROJECT = Path(__file__).parents[1]
REGISTRY = "src/backtester/domain/strategy/registry.py"
REGISTRY_TEXT = """from backtester.domain.strategy.base import Strategy
from backtester.domain.strategy.margin_zone_e50.strategy import MarginZoneE50
from backtester.domain.strategy.sample_ma_cross import SampleMaCross

REGISTERED: tuple[type[Strategy], ...] = (
    SampleMaCross,
    MarginZoneE50,
)
"""
LONG = "ab_" * 13 + "a"  # 40 characters, the longest valid name


def layout(tmp: Path) -> Path:
    """A minimal checkout: the template, the registry, the model case and config."""
    (tmp / "pyproject.toml").write_text("")
    (tmp / "templates").mkdir()
    shutil.copy(PROJECT / "templates/strategy_type.py.tmpl", tmp / "templates")
    (tmp / REGISTRY).parent.mkdir(parents=True)
    (tmp / REGISTRY).write_text(REGISTRY_TEXT)
    case = tmp / "tests/golden/sample_ma_cross/case"
    shutil.copytree(PROJECT / "tests/golden/sample_ma_cross/case", case)
    (tmp / "strategies/sample_ma_cross").mkdir(parents=True)
    shutil.copy(
        PROJECT / "strategies/sample_ma_cross/eurusd_h1.json", tmp / "strategies/sample_ma_cross"
    )
    return tmp


def files(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}


def test_the_generated_module_passes_ruff_for_every_name_length(tmp_path: Path) -> None:
    """Names of 1-40 characters, with and without underscores: the module's lines and wrapping
    do not depend on the name, so `ruff check` and `ruff format --check` pass for all."""
    template = Template((PROJECT / "templates/strategy_type.py.tmpl").read_text())
    shutil.copy(PROJECT / "pyproject.toml", tmp_path / "pyproject.toml")
    package = tmp_path / "src/backtester/domain/strategy"
    package.mkdir(parents=True)
    for length in range(1, 41):
        for name in ("x" * length, ("ab_" * length)[:length].rstrip("_")):
            cls = "".join(part.capitalize() for part in name.split("_"))
            source = template.substitute(type_id=name, class_name=cls)
            (package / f"{name}.py").write_text(source)
    ruff = str(Path(sys.executable).parent / "ruff")
    for args in (
        ["check", "--no-cache", "--config", "lint.isort.known-first-party=['backtester']"],
        ["format", "--check", "--no-cache"],
    ):
        done = subprocess.run([ruff, *args, "src"], cwd=tmp_path, capture_output=True, text=True)
        assert done.returncode == 0, f"{args}\n{done.stdout[-1500:]}"


def test_it_writes_the_type_config_case_and_registry(tmp_path: Path) -> None:
    root = layout(tmp_path)
    command = new_type("demo_probe", root)
    assert command == "uv run python tests/golden.py write demo_probe"
    source = (root / "src/backtester/domain/strategy/demo_probe.py").read_text()
    assert 'TYPE_ID = "demo_probe"' in source and "type_id = TYPE_ID" in source
    assert "class DemoProbe(Strategy):" in source
    assert "version = 1" in source and "sizes_by_risk = True" in source
    registry = (root / REGISTRY).read_text()
    lines = registry.splitlines()
    assert lines[1] == "from backtester.domain.strategy.demo_probe import DemoProbe"
    assert "    DemoProbe,\n)" in registry
    example = json.loads((root / "strategies/demo_probe/example.json").read_text())
    assert example["type"] == "demo_probe"
    case = root / "tests/golden/demo_probe/case"
    assert json.loads((case / "config.json").read_text())["type"] == "demo_probe"
    assert (case / "m1.parquet").is_file() and (case / "broker.json").is_file()


@pytest.mark.parametrize("name", ["", "Demo", "1demo", "de-mo", "../x", "a" * 41, "demo\n"])
def test_a_bad_name_writes_nothing(tmp_path: Path, name: str) -> None:
    root = layout(tmp_path)
    before = files(root)
    with pytest.raises(NewTypeError, match="invalid type name"):
        new_type(name, root)
    assert files(root) == before


def test_an_existing_type_or_path_writes_nothing(tmp_path: Path) -> None:
    root = layout(tmp_path)
    (root / "strategies/taken").mkdir()
    before = files(root) | {"strategies/taken"}
    for name in ("sample_ma_cross", "taken"):
        with pytest.raises(NewTypeError, match=f"type {name} exists"):
            new_type(name, root)
    assert files(root) | {"strategies/taken"} == before
    assert (root / REGISTRY).read_text() == REGISTRY_TEXT


def test_a_python_keyword_writes_nothing(tmp_path: Path) -> None:
    root = layout(tmp_path)
    before = files(root)
    with pytest.raises(NewTypeError, match="invalid type name: break"):
        new_type("break", root)
    assert files(root) == before


@pytest.mark.parametrize("name", ["none"])
def test_a_name_whose_class_is_a_keyword_writes_nothing(tmp_path: Path, name: str) -> None:
    root = layout(tmp_path)
    before = files(root)
    with pytest.raises(NewTypeError, match=f"invalid type name: {name}"):
        new_type(name, root)
    assert files(root) == before
    assert (root / REGISTRY).read_text() == REGISTRY_TEXT


def test_a_class_name_that_shadows_a_builtin_writes_nothing(tmp_path: Path) -> None:
    root = layout(tmp_path)
    before = files(root)
    with pytest.raises(NewTypeError, match="type value_error exists"):
        new_type("value_error", root)
    assert files(root) == before
    assert (root / REGISTRY).read_text() == REGISTRY_TEXT


def test_a_package_or_a_class_name_clash_writes_nothing(tmp_path: Path) -> None:
    root = layout(tmp_path)
    (root / "src/backtester/domain/strategy/parts").mkdir()
    (root / "src/backtester/domain/strategy/taken.py").write_text("")
    before = files(root) | {"src/backtester/domain/strategy/parts"}
    # `sample_ma_cross_` gives the class SampleMaCross, which the registry imports already.
    for name in ("parts", "taken", "sample_ma_cross_"):
        with pytest.raises(NewTypeError, match=f"type {name} exists"):
            new_type(name, root)
    assert files(root) | {"src/backtester/domain/strategy/parts"} == before
    assert (root / REGISTRY).read_text() == REGISTRY_TEXT


@pytest.mark.parametrize("name", ["sma", "type_params"])  # an imported name, a defined class
def test_a_class_name_that_the_template_binds_writes_nothing(tmp_path: Path, name: str) -> None:
    root = layout(tmp_path)
    before = files(root)
    with pytest.raises(NewTypeError, match=f"type {name} exists"):
        new_type(name, root)
    assert files(root) == before
    assert (root / REGISTRY).read_text() == REGISTRY_TEXT


def test_the_registry_import_is_in_ruff_order(tmp_path: Path) -> None:
    root = layout(tmp_path)
    for name in ("type10", "type2", "type_a", "type1"):
        shutil.copy(PROJECT / "templates/strategy_type.py.tmpl", root / "templates")
        new_type(name, root)
    done = subprocess.run(
        [
            str(Path(sys.executable).parent / "ruff"),
            "check",
            "--select",
            "I",
            "--isolated",
            "--config",
            "lint.isort.known-first-party=['backtester']",
            "registry.py",
        ],
        cwd=root / REGISTRY.rsplit("/", 1)[0],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout


def test_a_long_name_is_imported_wrapped_and_a_second_type_fits_after_it(tmp_path: Path) -> None:
    root = layout(tmp_path)
    new_type(LONG, root)
    new_type("zeta", root)
    registry = (root / REGISTRY).read_text()
    cls = "".join(p.capitalize() for p in LONG.split("_"))
    assert f"strategy.{LONG} import (\n    {cls},\n)\n" in registry
    assert f"    {cls},\n    Zeta,\n)\n" in registry


def test_outside_a_source_checkout_writes_nothing(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("")  # no tests/golden
    with pytest.raises(NewTypeError, match="bt new-type runs in a source checkout"):
        new_type("demo_probe", tmp_path)
    assert files(tmp_path) == {"pyproject.toml"}


def test_the_command_exits_1_with_the_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["new-type", "Bad"]) == 1
    assert capsys.readouterr().err.strip() == "invalid type name: Bad"


def run(args: list[str], cwd: Path, env: dict[str, str]) -> None:
    done = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)
    assert done.returncode == 0, f"{args}\n{done.stdout[-1500:]}\n{done.stderr[-1500:]}"


@pytest.mark.slow
def test_a_new_type_passes_the_checks_in_a_copy(tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    copy.mkdir()
    ignore = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache")
    for item in ("src", "tests", "templates", "strategies", "brokers", "datasets", "mt5bridge"):
        shutil.copytree(PROJECT / item, copy / item, ignore=ignore)
    for item in ("pyproject.toml", "uv.lock"):
        shutil.copy(PROJECT / item, copy / item)
    bin_dir = Path(sys.executable).parent  # this venv's tools, not a new one made in the copy
    env = {**os.environ, "PYTHONPATH": str(copy / "src"), "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    done = subprocess.run(
        ["bt", "new-type", LONG], cwd=copy, env=env, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    command = done.stdout.strip().split()
    assert command == ["uv", "run", "python", "tests/golden.py", "write", LONG]
    run(command[2:], copy, env)  # the printed command, with the venv's python
    run(["ruff", "check", "."], copy, env)
    run(["ruff", "format", "--check", "."], copy, env)
    run(["lint-imports"], copy, env)
    # The fast tier of the files that check every registered type and config, and the new type's
    # golden result; the other types' results are `test_golden`'s own.
    tests = [
        "tests/test_strategy_types.py",
        "tests/test_strategy_configs.py",
        "tests/test_api_strategy_types.py",
    ]
    fast = ["-m", "not slow and not mt5"]
    run(["python", "-m", "pytest", "-q", "-x", "--tb=short", *fast, *tests], copy, env)
    run(["python", "-c", GOLDEN_CHECK, LONG], copy, env)


GOLDEN_CHECK = """
import sys
sys.path.insert(0, "tests")
import golden
from backtester.domain.strategy.registry import REGISTERED
[new] = [t for t in REGISTERED if t.type_id == sys.argv[1]]
problems = golden.problems((new,), golden.ROOT)
print(problems)
sys.exit(1 if problems else 0)
"""
