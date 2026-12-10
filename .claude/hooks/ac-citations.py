#!/usr/bin/env python3
"""List which acceptance criteria a tests directory cites, and what a rewrite stopped citing.

python3 .claude/hooks/ac-citations.py <tests dir> [--base <ref>]

Reads `<tests dir>/*.py` and resolves citations as `test-time-budgets` AC-12 defines them: a
citation is `AC-n`, or `acN` in a test name; it belongs to the nearest spec folder name before
it in the same file, else to the first spec folder name in the file's docstring; a range
(`AC-5–AC-22`, `AC-31–35`) cites each criterion in it. Spec names are the folder names under
`docs/specs/*/`. A citation that no spec name precedes and the docstring doesn't name is dropped.

Without `--base`: prints the sorted `<spec> AC-n` lines.
With `--base <ref>`: reads the directory at that git ref (`git ls-tree`, `git show`, run in the
current directory) as well, and prints `missing: <spec> AC-n` for each pair cited at the ref and
not now; exit 1 if any, else `ac-citations: <n> cited at <ref>, none missing` and exit 0.

Exit 2: wrong usage or a git error. It writes nothing.
"""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CITATION = re.compile(r"AC-(\d+)(?:(?:\s*[–—]\s*|-)(?:AC-)?(\d+))?(?!\d)")
TEST_NAME = re.compile(r"\bdef (\w+)")
NAME_CITATION = re.compile(r"(?<![A-Za-z])ac(\d+)(?!\d)")
MAX_RANGE = 500


def spec_names(root: Path) -> list[str]:
    """Folder names under `docs/specs/*/`, longest first so a prefix never shadows a longer name."""
    names = {p.name for p in (root / "docs" / "specs").glob("*/*") if p.is_dir()}
    return sorted(names, key=lambda name: (-len(name), name))


def expand(first: str, last: str | None) -> range:
    low = int(first)
    high = int(last) if last else low
    if high < low or high - low > MAX_RANGE:
        return range(low, low + 1)
    return range(low, high + 1)


def cited(text: str, specs: list[str]) -> set[tuple[str, int]]:
    """The (spec, criterion number) pairs one file's text cites."""
    if not specs:
        return set()
    name_pattern = re.compile(r"(?<![\w-])(" + "|".join(map(re.escape, specs)) + r")(?![\w-])")
    try:
        docstring = ast.get_docstring(ast.parse(text)) or ""
    except SyntaxError:
        docstring = ""
    first = name_pattern.search(docstring)
    docstring_spec = first.group(1) if first else None

    events: list[tuple[int, str, object]] = []
    events += [(m.start(), "spec", m.group(1)) for m in name_pattern.finditer(text)]
    for m in CITATION.finditer(text):
        events.append((m.start(), "cite", list(expand(m.group(1), m.group(2)))))
    for name in TEST_NAME.finditer(text):
        for m in NAME_CITATION.finditer(name.group(1)):
            events.append((name.start(1) + m.start(), "cite", [int(m.group(1))]))
    events.sort(key=lambda event: event[0])

    pairs: set[tuple[str, int]] = set()
    current = docstring_spec
    for _, kind, value in events:
        if kind == "spec":
            current = str(value)
        elif current:
            pairs |= {(current, number) for number in value}  # type: ignore[attr-defined]
    return pairs


def read_dir(directory: str) -> list[str]:
    return [p.read_text(encoding="utf-8") for p in sorted(Path(directory).glob("*.py"))]


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout


def read_dir_at(directory: str, ref: str) -> list[str]:
    """The `*.py` files directly in `directory` at a git ref; none if it didn't exist there."""
    relative = os.path.relpath(directory).replace(os.sep, "/")
    listing = git("ls-tree", "--name-only", ref, f"{relative}/").splitlines()
    names = sorted(
        name
        for name in listing
        if name.endswith(".py") and "/" not in name.removeprefix(f"{relative}/")
    )
    return [git("show", f"{ref}:./{name.removeprefix('./')}") for name in names]


def pairs_of(texts: list[str], specs: list[str]) -> set[tuple[str, int]]:
    pairs: set[tuple[str, int]] = set()
    for text in texts:
        pairs |= cited(text, specs)
    return pairs


def main(argv: list[str], root: Path = ROOT) -> int:
    args = argv[:]
    ref = None
    if "--base" in args:
        index = args.index("--base")
        if index + 1 >= len(args):
            print(__doc__)
            return 2
        ref = args[index + 1]
        del args[index : index + 2]
    if len(args) != 1 or args[0].startswith("-"):
        print(__doc__)
        return 2
    directory = args[0]
    if not Path(directory).is_dir():
        print(f"ac-citations: no directory {directory}")
        return 2

    specs = spec_names(root)
    now = pairs_of(read_dir(directory), specs)
    if ref is None:
        for spec, number in sorted(now):
            print(f"{spec} AC-{number}")
        return 0
    try:
        before = pairs_of(read_dir_at(directory, ref), specs)
    except RuntimeError as error:
        print(f"ac-citations: {error}")
        return 2
    missing = sorted(before - now)
    for spec, number in missing:
        print(f"missing: {spec} AC-{number}")
    if missing:
        return 1
    print(f"ac-citations: {len(before)} cited at {ref}, none missing")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
