#!/usr/bin/env python3
"""Run a plan's checks once, with compact output (docs/README.md 8.3).

python3 .claude/hooks/verify-plan.py docs/specs/<project>/<stage-id>-<slug>

Runs `./check.sh --full` in the plan's project, then each step's `Check` and each Verification
command, each once. A command is covered when it is `uv run [--frozen|--locked] pytest` with
only `-q`, `-x`, `--tb=<style>`, `-k <expr>` and paths under `tests/`: it selects tests that
the full run's two pytest stages (fast and `slow`) already ran. If check.sh printed both
`ok   pytest` and `ok   pytest-slow`, a covered command runs only with `--collect-only`, to
prove it still selects tests, and prints `(ran in check.sh)`. Every `WARN` line check.sh
printed shows indented under its line, pass or fail.
A step Check ending in `&& ./check.sh` (older plans) keeps only the part before it, since
check.sh has just run; a step Check that is only `./check.sh` folds into the check.sh line.
A Verification line that does not start with a backticked command is listed as manual.
It writes nothing itself.

Exit 0: nothing failed. Exit 1: something failed. Exit 2: wrong usage, no plan, Project or check.sh.
"""

import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TIMEOUT = 600
TAIL = 30
PROJECT = re.compile(r"Project: `?([A-Za-z][\w-]*)")
SECTION = re.compile(r"^## \d+\. (.+)$")
STEP = re.compile(r"^### (\d+(?:\.\d+)+) ")
# check-spec.py copies CHECK, VERIFICATION and LEADING_COMMAND to refuse commands they cut
# off; change both.
CHECK = re.compile(r"^- Check: `([^`]+)`")
VERIFICATION = re.compile(r"^- (AC-\d+) [—–-] (.*)$")
LEADING_COMMAND = re.compile(r"^`([^`]+)`")
CHECK_SH_SUFFIX = re.compile(r"^(?:(.*?)\s*&&\s*)?\./check\.sh(?:\s+--full)?\s*$")
CHECK_SH = "./check.sh --full"
FAST_STAGE_OK = re.compile(r"^ok\s+pytest\s", re.MULTILINE)
SLOW_STAGE_OK = re.compile(r"^ok\s+pytest-slow\s", re.MULTILINE)
COVERED_FLAGS = {"-q", "-x"}


def full_passed(output: str) -> bool:
    """True when check.sh's output shows both pytest stages passed."""
    return bool(FAST_STAGE_OK.search(output) and SLOW_STAGE_OK.search(output))


def warnings(output: str) -> list[str]:
    """The `WARN ` lines of check.sh's output."""
    return [line for line in output.splitlines() if line.startswith("WARN ")]


def covered(command: str) -> list[str] | None:
    """The collect-only argv of a command that check.sh's pytest run covers, else None.

    An allowlist: any flag or token not known to keep the selection inside check.sh's run
    (`-m`, `-o`, `-p`, `&&`, `cd`, ...) makes the command not covered.
    """
    try:
        argv = shlex.split(command)
    except ValueError:
        return None
    start = 3 if argv[2:3] in (["--frozen"], ["--locked"]) else 2
    if argv[:2] != ["uv", "run"] or argv[start : start + 1] != ["pytest"]:
        return None
    args = argv[start + 1 :]
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in COVERED_FLAGS or re.fullmatch(r"--tb=\w+", arg):
            index += 1
        elif arg == "-k" and index + 1 < len(args):
            index += 2
        elif re.fullmatch(r"tests/[\w./-]+(::[\w\[\].-]+)*", arg) and ".." not in arg:
            index += 1
        else:
            return None
    return argv[: start + 1] + ["--collect-only"] + args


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
            command = match.group(1).strip()
            if suffix := CHECK_SH_SUFFIX.match(command):
                command = suffix.group(1) or CHECK_SH
            commands.append((f"step {step}", command))
        elif section == "Verification" and (match := VERIFICATION.match(line)):
            label, text = match.groups()
            if command := LEADING_COMMAND.match(text):
                commands.append((label, command.group(1)))
            else:
                manual.append((label, text))
    return commands, manual


def run(command: str | list[str], cwd: Path) -> tuple[bool, str]:
    """Run a shell command string, or an argv list without a shell."""
    try:
        result = subprocess.run(
            ["bash", "-c", command] if isinstance(command, str) else command,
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
    labels = {CHECK_SH: ["check.sh"]}
    for label, command in commands:
        labels.setdefault(command, []).append(label)

    failed = skipped = 0
    pytest_ok = False
    for command, names in labels.items():
        label = ",".join(names)
        collect_argv = covered(command) if pytest_ok else None
        ok, output = run(collect_argv or command, project)
        if command == CHECK_SH:
            pytest_ok = full_passed(output)
        suffix = " (ran in check.sh)" if collect_argv and ok else ""
        skipped += bool(suffix)
        print(f"{'ok' if ok else 'FAIL':<6} {label:<9} {command}{suffix}")
        if command == CHECK_SH:
            for line in warnings(output):
                print("    " + line)
        if not ok:
            failed += 1
            for line in output.rstrip().splitlines()[-TAIL:]:
                print("    " + line)
    for label, text in manual:
        print(f"{'manual':<6} {label:<9} {text}")
    print(
        f"verify-plan: {len(labels) - failed} ok ({skipped} ran in check.sh), "
        f"{failed} failed, {len(manual)} manual"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
