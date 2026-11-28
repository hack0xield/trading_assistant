#!/usr/bin/env python3
"""Check that superseded and amended ADRs are marked on both sides (docs/README.md 5.3).

Run by hand: python3 .claude/hooks/check-adrs.py
As a PostToolUse hook: add --hook; it reads the hook JSON on stdin and checks only
after a write to docs/decisions/. Exit 2 shows the problems to Claude.
"""

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR", Path(__file__).resolve().parents[2]))
ADR_DIR = ROOT / "docs" / "decisions"
LINKED_FORMS = ("accepted, amended by ADR-", "superseded by ADR-")


def field(text: str, name: str) -> str:
    match = re.search(rf"^- {name}: *(.*)$", text, re.MULTILINE)
    return match.group(1).strip() if match else ""


def refs(value: str) -> set[str]:
    return set(re.findall(r"ADR-(\d{4})", value))


def problems() -> list[str]:
    adrs = {}
    for path in sorted(ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md")):
        number = path.name[:4]
        if number == "0000":
            continue
        text = path.read_text(encoding="utf-8")
        adrs[number] = {
            "status": field(text, "Status"),
            "supersedes": refs(field(text, "Supersedes")),
            "amends": refs(field(text, "Amends")),
        }

    found = []
    for number, adr in adrs.items():
        status = adr["status"]
        plain = status in ("proposed", "accepted", "deprecated")
        linked = status.startswith(LINKED_FORMS) and refs(status)
        if not (plain or linked):
            found.append(f"ADR-{number}: status '{status}' is not a form from docs/README.md 4.3")
        for old in sorted(adr["supersedes"] | adr["amends"]):
            if old not in adrs:
                found.append(f"ADR-{number} names ADR-{old}, which does not exist")
        for old in sorted(adr["supersedes"]):
            if old in adrs and not adrs[old]["status"].startswith(f"superseded by ADR-{number}"):
                found.append(f"ADR-{number} supersedes ADR-{old}: set ADR-{old}'s status to 'superseded by ADR-{number}'")
        for old in sorted(adr["amends"]):
            old_status = adrs.get(old, {}).get("status", "")
            if old in adrs and not (old_status.startswith("accepted, amended by") and number in refs(old_status)):
                found.append(f"ADR-{number} amends ADR-{old}: set ADR-{old}'s status to 'accepted, amended by ADR-{number} (<what changed>)'")
        if status.startswith("superseded by"):
            for new in refs(status):
                if new in adrs and number not in adrs[new]["supersedes"]:
                    found.append(f"ADR-{number} is superseded by ADR-{new}: add 'Supersedes: ADR-{number}' to ADR-{new}")
        if status.startswith("accepted, amended by"):
            for new in refs(status):
                if new in adrs and number not in adrs[new]["amends"]:
                    found.append(f"ADR-{number} is amended by ADR-{new}: add 'Amends: ADR-{number} (<what changed>)' to ADR-{new}")
    return found


def main() -> int:
    if "--hook" in sys.argv:
        tool_input = json.load(sys.stdin).get("tool_input", {})
        path = Path(tool_input.get("file_path", "")).resolve()
        if ADR_DIR.resolve() not in path.parents:
            return 0
    found = problems()
    for line in found:
        print(line, file=sys.stderr)
    if not found and "--hook" not in sys.argv:
        print("ADR marks OK")
    return 2 if found else 0


if __name__ == "__main__":
    sys.exit(main())
