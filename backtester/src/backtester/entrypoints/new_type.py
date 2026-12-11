"""`bt new-type`: writes a strategy type built from the shared parts, its example config and its
golden case (B1-shared-parts AC-37, AC-39, AC-40).

The name is data: it is checked before any path is built or file written (spec 9.2).
"""

from __future__ import annotations

import ast
import builtins
import json
import keyword
import re
import shutil
from collections import Counter
from pathlib import Path
from string import Template

from backtester.domain.strategy.registry import STRATEGY_TYPES

NAME = re.compile(r"^[a-z][a-z0-9_]*$")
MAX_NAME = 40
LINE = 100  # ruff line-length in pyproject.toml
MODEL = "sample_ma_cross"
IMPORT = "from backtester.domain.strategy."
REGISTRY = Path("src/backtester/domain/strategy/registry.py")
TEMPLATE = Path("templates/strategy_type.py.tmpl")


class NewTypeError(Exception):
    """The command cannot run; one line of text."""


def new_type(name: str, root: Path) -> str:
    """Writes the type `name` under `root`, a source checkout; returns the golden command."""
    if not NAME.fullmatch(name) or len(name) > MAX_NAME or keyword.iskeyword(name):
        raise NewTypeError(f"invalid type name: {name}")
    class_name = "".join(part.capitalize() for part in name.split("_"))
    if keyword.iskeyword(class_name):
        raise NewTypeError(f"invalid type name: {name}")
    _checkout(root)
    strategy = root / "src/backtester/domain/strategy"
    module = strategy / f"{name}.py"
    config = root / "strategies" / name / "example.json"
    case = root / "tests/golden" / name / "case"
    taken = (module, strategy / name, config.parent, case.parent)
    source = Template((root / TEMPLATE).read_text()).substitute(type_id=name, class_name=class_name)
    try:
        rebinds = _rebinds(source)
    except SyntaxError:
        raise NewTypeError(f"invalid type name: {name}") from None
    if (
        hasattr(builtins, class_name)
        or name in STRATEGY_TYPES
        or any(p.exists() for p in taken)
        or class_name in _imported(root)
        or rebinds
    ):
        raise NewTypeError(f"type {name} exists")
    model = root / "tests/golden" / MODEL / "case"
    registry = _registered(root, name, class_name)
    example = json.loads((root / "strategies" / MODEL / "eurusd_h1.json").read_text())
    example["type"] = name
    golden = json.loads((model / "config.json").read_text())
    golden["type"] = name

    module.write_text(source)
    (root / REGISTRY).write_text(registry)
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps(example, indent=2) + "\n")
    case.mkdir(parents=True)
    for file in ("m1.parquet", "broker.json"):
        shutil.copyfile(model / file, case / file)
    (case / "config.json").write_text(json.dumps(golden, indent=2) + "\n")
    return f"uv run python tests/golden.py write {name}"


def _checkout(root: Path) -> None:
    here = Path(__file__).resolve()
    if here.parents[2].name != "src" or not (
        (root / "pyproject.toml").is_file() and (root / "tests/golden").is_dir()
    ):
        raise NewTypeError("bt new-type runs in a source checkout")


def _rebinds(source: str) -> bool:
    """True when the module binds one top-level name twice (the class name met an import)."""
    bound: list[str] = []
    for node in ast.parse(source).body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            bound += [(a.asname or a.name).split(".")[0] for a in node.names]
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            bound.append(node.name)
        else:
            targets = (
                node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
            )
            bound += [n.id for t in targets if t for n in ast.walk(t) if isinstance(n, ast.Name)]
    return any(count > 1 for count in Counter(bound).values())


def _blocks(lines: list[str]) -> list[tuple[int, int]]:
    """The first and last line of each strategy import; ruff wraps a long one in parentheses."""
    blocks = []
    for i, line in enumerate(lines):
        if line.startswith(IMPORT):
            end = lines.index(")", i) if line.endswith("(") else i
            blocks.append((i, end))
    return blocks


def _imported(root: Path) -> set[str]:
    """The names the registry imports from the strategy modules."""
    lines = (root / REGISTRY).read_text().splitlines()
    names: set[str] = set()
    for start, end in _blocks(lines):
        tail = " ".join(lines[start : end + 1]).split(" import ", 1)[1]
        names |= {n.strip() for n in tail.strip("() ").split(",") if n.strip()}
    return names


def _order(line: str) -> list[str | int]:
    """The import line in ruff's natural order: digit runs compare as numbers (`a2` < `a10`)."""
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", line)]


def _registered(root: Path, name: str, class_name: str) -> str:
    """The registry text with the import in sorted place and the class as the last entry."""
    lines = (root / REGISTRY).read_text().splitlines()
    new = f"{IMPORT}{name} import {class_name}"
    blocks = _blocks(lines)
    at = next(
        (start for start, _ in blocks if _order(lines[start]) > _order(new)), blocks[-1][1] + 1
    )
    # ruff format wraps an import over the line length in parentheses.
    wrapped = [f"{IMPORT}{name} import (", f"    {class_name},", ")"]
    lines[at:at] = [new] if len(new) <= LINE else wrapped
    opened = next(i for i, line in enumerate(lines) if line.startswith("REGISTERED"))
    close = next(i for i in range(opened, len(lines)) if lines[i] == ")")
    lines.insert(close, f"    {class_name},")
    return "\n".join(lines) + "\n"
