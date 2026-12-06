#!/usr/bin/env python3
"""Run a plan's checks once, with compact output (docs/README.md 8.3).

python3 .claude/hooks/verify-plan.py docs/specs/<project>/<stage-id>-<slug>

Runs `./check.sh` in the plan's project, then each step's `Check` that is not plain pytest
(check.sh already ran the whole suite) and each Verification command, each once.
A Verification line that does not start with a backticked command is listed as manual.
It writes nothing itself.

Exit 0: nothing failed. Exit 1: something failed. Exit 2: wrong usage, no plan, Project or check.sh.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TIMEOUT = 600
TAIL = 30
PROJECT = re.compile(r"Project: `?([A-Za-z][\w-]*)")
SECTION = re.compile(r"^## \d+\. (.+)$")
STEP = re.compile(r"^### (\d+(?:\.\d+)+) ")
CHECK = re.compile(r"^- Check: `([^`]+)`")
VERIFICATION = re.compile(r"^- (AC-\d+) [—–-] (.*)$")
LEADING_COMMAND = re.compile(r"^`([^`]+)`")
PLAIN_PYTEST = re.compile(r"^uv run (?:--(?:frozen|locked) )?pytest\b[^;&|]*$")


def collect(plan: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Commands to run as (label, command), and manual Verification lines as (label, text)."""
    commands, manual = [], []
    section = step = ""
    for line in plan.splitlines():
        if match := SECTION.match(line):
            section = match.group(1).strip()
        elif match := STEP.match(line):
            step = match.group(1)
        elif section == "Steps" and (match := CHECK.match(line)):
            if not PLAIN_PYTEST.match(match.group(1)):
                commands.append((f"step {step}", match.group(1)))
        elif section == "Verification" and (match := VERIFICATION.match(line)):
            label, text = match.groups()
            if command := LEADING_COMMAND.match(text):
                commands.append((label, command.group(1)))
            else:
                manual.append((label, text))
    return commands, manual


def run(command: str, cwd: Path) -> tuple[bool, str]:
    try:
        result = subprocess.run(
            ["bash", "-c", command],
            check=False,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return False, f"timed out after {TIMEOUT} s"
    return result.returncode == 0, result.stdout


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    plan_path = Path(sys.argv[1]) / "plan.md"
    if not plan_path.is_file():
        plan_path = ROOT / sys.argv[1] / "plan.md"
    if not plan_path.is_file():
        print(f"verify-plan: no {plan_path}")
        return 2
    plan = plan_path.read_text(encoding="utf-8")
    match = PROJECT.search(plan)
    project = ROOT / match.group(1) if match else None
    if project is None or not (project / "check.sh").is_file():
        print(f"verify-plan: no `Project:` with a check.sh in {plan_path}")
        return 2

    commands, manual = collect(plan)
    labels = {"./check.sh": ["check.sh"]}
    for label, command in commands:
        labels.setdefault(command, []).append(label)

    failed = 0
    for command, names in labels.items():
        label = ",".join(names)
        ok, output = run(command, project)
        print(f"{'ok' if ok else 'FAIL':<6} {label:<9} {command}")
        if not ok:
            failed += 1
            for line in output.rstrip().splitlines()[-TAIL:]:
                print("    " + line)
    for label, text in manual:
        print(f"{'manual':<6} {label:<9} {text}")
    print(f"verify-plan: {len(labels) - failed} ok, {failed} failed, {len(manual)} manual")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
