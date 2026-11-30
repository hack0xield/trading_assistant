#!/usr/bin/env python3
"""Check that a dev spec maps its requirements (docs/README.md 7.2, 7.9).

python3 .claude/hooks/check-spec.py docs/dev/<spec>.md   check one spec
python3 .claude/hooks/check-spec.py --coverage           BTS/BIZ items no stage item cites
python3 .claude/hooks/check-spec.py --stage B1           stage items no done spec covers

Exit 0: nothing found. Exit 1: something found. Exit 2: wrong usage.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "docs" / "dev"
BUSINESS = ROOT / "docs" / "business"
NUMBERED_DOCS = {
    "BTS": BUSINESS / "backtester-spec.md",
    "BIZ": BUSINESS / "business-spec.md",
    "DEV": DEV / "dev-plan.md",
    "ARCH": DEV / "architecture.md",
}
PLANS = (DEV / "backtester-plan.md", DEV / "agents-plan.md")
TEMPLATE = DEV / "dev-spec-template.md"
MAX_STEPS = 8

NUMBER = r"\d+a?(?:\.\d+)+"
ID = rf"(?:(?:BTS|BIZ|DEV|ARCH)-{NUMBER}|[AB]\d(?:\.\d+)+|ADR-\d{{4}})"
CITATION = re.compile(rf"(?<![\w.-])({ID})(?:`?[–-]`?({ID}|{NUMBER})(?![\w-]))?")
ITEM = re.compile(rf"^\s*- \*\*({NUMBER}|[AB]\d(?:\.\d+)+)\*\* ?(.*)$")
REMOVED = re.compile(r"^\*(Dropped|Moved)\b")


def cited(text: str) -> set[str]:
    """IDs in text, with ranges such as BTS-1.18–1.20 expanded."""
    found = set()
    for start, end in CITATION.findall(text):
        found.add(start)
        if not end:
            continue
        head, _, first = start.rpartition(".")
        end_head, _, last = end.rpartition(".")
        same_parent = end_head in (head, head.split("-")[-1], head.lstrip("AB"))
        if same_parent and first.isdigit() and last.isdigit() and int(last) >= int(first):
            found.update(f"{head}.{n}" for n in range(int(first), int(last) + 1))
        else:
            found.add(end)
    return found


def items(path: Path, prefix: str = "") -> dict[str, str]:
    """Numbered items of a doc: ID -> text, without removed items."""
    if not path.exists():
        return {}
    result: dict[str, str] = {}
    current = None
    for line in path.read_text(encoding="utf-8").splitlines():
        match = ITEM.match(line)
        if match:
            current = prefix + match.group(1)
            result[current] = match.group(2)
        elif line and not line.startswith(" "):
            current = None
        elif current:
            result[current] += "\n" + line
    return {key: text for key, text in result.items() if not REMOVED.match(text)}


def load_requirements() -> dict[str, str]:
    return {key: text for prefix in ("BTS", "BIZ") for key, text in items(NUMBERED_DOCS[prefix], f"{prefix}-").items()}


def load_stage_items() -> dict[str, str]:
    return {key: text for plan in PLANS for key, text in items(plan).items() if key[0] in "AB"}


def is_self_or_child(item: str, parent: str) -> bool:
    return item == parent or item.startswith(parent + ".")


def covered(item: str, cites: set[str], known: dict[str, str]) -> bool:
    """Cited itself, through a parent, or through all of its sub-items."""
    if any(is_self_or_child(item, cite) for cite in cites):
        return True
    depth = item.count(".") + 1
    children = [key for key in known if key.startswith(item + ".") and key.count(".") == depth]
    return bool(children) and all(covered(child, cites, known) for child in children)


def key_order(item: str) -> list:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", item)]


def sections(text: str) -> dict[str, str]:
    """Text per '## n. Name' heading."""
    parts = re.split(r"^## \d+\. (.+)$", text, flags=re.MULTILINE)
    return {name.strip(): body for name, body in zip(parts[1::2], parts[2::2])}


def entries(body: str) -> list[str]:
    """Top-level list entries, with their continuation lines joined."""
    result: list[str] = []
    for line in body.splitlines():
        if line.startswith("- "):
            result.append(line[2:])
        elif line.startswith(" ") and result:
            result[-1] += " " + line.strip()
    return result


def stage_ids(text: str) -> set[str]:
    match = re.search(r"^- Stage:(.*)$", text, re.MULTILINE)
    return cited(match.group(1).split("Done when")[0]) if match else set()


def criteria_ids(parts: dict[str, str]) -> set[str]:
    found = set()
    for entry in entries(parts.get("Acceptance criteria", "")):
        for group in re.findall(r"\(covers ([^)]*)\)", entry):
            found |= cited(group)
    return found


def check_spec(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    parts = sections(text)
    requirements = load_requirements()
    stages = load_stage_items()
    known = {**requirements, **stages}
    for prefix in ("DEV", "ARCH"):
        known |= items(NUMBERED_DOCS[prefix], f"{prefix}-")
    adrs = {f"ADR-{adr.name[:4]}" for adr in (ROOT / "docs" / "decisions").glob("[0-9]*.md")} - {"ADR-0000"}

    found = [f"cited ID {item} does not exist or was removed" for item in sorted(cited(text), key=key_order) if item not in known and item not in adrs]

    for name in sections(TEMPLATE.read_text(encoding="utf-8")):
        if name not in parts:
            found.append(f"section '{name}' is missing")
    steps = len(re.findall(r"^### ", parts.get("Steps", ""), re.MULTILINE))
    if steps > MAX_STEPS:
        found.append(f"{steps} steps; the limit is {MAX_STEPS}")

    on_stage_line = {item for item in stage_ids(text) if item in stages}
    if not on_stage_line:
        found.append("the 'Stage:' line names no stage item")
    required = set(on_stage_line)
    for stage in on_stage_line:
        for item, body in stages.items():
            if is_self_or_child(item, stage):
                required |= cited(body) & requirements.keys()

    out_ids = set()
    for entry in entries(parts.get("Scope", "")):
        match = re.match(r"[\d.]+ Out:(.*)$", entry)
        if not match:
            continue
        before, _, reason = match.group(1).partition("—")
        ids = cited(before)
        out_ids |= ids
        in_scope = [i for i in required if any(is_self_or_child(i, o) or is_self_or_child(o, i) for o in ids)]
        if in_scope and not reason.strip():
            found.append(f"Out entry for {', '.join(sorted(ids, key=key_order))} gives no reason")

    mapped = criteria_ids(parts) | out_ids
    for item in sorted(required, key=key_order):
        if not covered(item, mapped, known):
            found.append(f"{item} has neither an acceptance criterion nor an Out entry")
    return found


def coverage() -> list[str]:
    requirements = load_requirements()
    cites: set[str] = set()
    not_planned: set[str] = set()
    for body in load_stage_items().values():
        cites |= cited(body)
    for plan in PLANS:
        for entry in entries(sections(plan.read_text(encoding="utf-8")).get("Not planned", "")):
            not_planned |= cited(entry.partition("—")[0])
    found = []
    for item in sorted(requirements, key=key_order):
        if covered(item, cites, requirements):
            continue
        has_children = any(key.startswith(item + ".") for key in requirements)
        if has_children:
            continue
        label = "not planned" if covered(item, not_planned, requirements) else "NO STAGE"
        found.append(f"{item} [{label}] {requirements[item].splitlines()[0]}")
    return found


def stage(name: str) -> list[str]:
    stages = {key: text for key, text in load_stage_items().items() if key.startswith(name + ".")}
    if not stages:
        print(f"no stage items for {name}", file=sys.stderr)
        sys.exit(2)
    done: set[str] = set()
    for path in DEV.glob("[AB][0-9]*-*.md"):
        text = path.read_text(encoding="utf-8")
        if re.search(r"^- Status: done\b", text, re.MULTILINE):
            done |= criteria_ids(sections(text))
    top = [key for key in stages if key.count(".") == 1]
    return [f"{key} {stages[key].splitlines()[0]}" for key in sorted(top, key=key_order) if not covered(key, done, stages)]


def main() -> int:
    match sys.argv[1:]:
        case ["--coverage"]:
            found = coverage()
        case ["--stage", name]:
            found = stage(name)
        case [path] if Path(path).is_file():
            found = check_spec(Path(path))
        case _:
            print(__doc__, file=sys.stderr)
            return 2
    print("\n".join(found) if found else "OK")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
