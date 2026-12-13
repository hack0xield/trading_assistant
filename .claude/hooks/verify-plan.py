#!/usr/bin/env python3
"""Run a plan's checks once, with compact output (docs/README.md 8.3).

python3 .claude/hooks/verify-plan.py [--fresh | --changed] docs/specs/<project>/<stage-id>-<slug>

Runs `./check.sh --full` in the plan's project, then each step's `Check` and each Verification
command, each once. A command is covered when it is `uv run [--frozen|--locked] pytest` with
only `-q`, `-x`, `--tb=<style>`, `-k <expr>` and paths under `tests/`: it selects tests that
the full run's two pytest stages (fast and `slow`) already ran. If check.sh printed both
`ok   pytest` and `ok   pytest-slow`, a covered command runs only with `--collect-only`, to
prove it still selects tests, and prints `(ran in check.sh)`. Likewise, when check.sh printed
`ok   e2e` (the whole Playwright suite, after a build), a command whose `&&` parts include
`npm run e2e` with only `-- e2e/<file>` paths runs without its `npm run build` part and with that
part as `npx playwright test --list <paths>`, to prove the paths still select tests; its other
parts run as written, and it prints `(e2e ran in check.sh)`. Every `WARN` line check.sh printed
shows indented under its line, pass or fail.
A step Check ending in `&& ./check.sh` (older plans) keeps only the part before it, since
check.sh has just run; a step Check that is only `./check.sh` folds into the check.sh line.
A Verification line that does not start with a backticked command is listed as manual.

Reuse: a run that exits 0 is stored in `$(git rev-parse --git-path verify-plan-last.json)`,
the only file it writes. Its fingerprint hashes HEAD, the path and content of every file
`git ls-files -c -o --exclude-standard` lists except the plan file (its markers change between
runs), and what the plan makes it run and print: `Project:`, commands, manual lines. When
the next run has the same fingerprint it runs nothing and prints the stored output under an
`output reused` line. Not seen: node_modules, .venv, caches, MT5
and Docker state. `--fresh` runs and stores anyway. `--changed` runs nothing and prints the
paths whose content differs from the stored run, one per line. A failed run drops the store.

Exit 0: nothing failed. Exit 1: something failed. Exit 2: wrong usage, no plan, Project or
check.sh, or `--changed` with no stored run or one the plan no longer matches.
"""

import hashlib
import json
import re
import shlex
import subprocess
import sys
import time  # noqa: TID251 (a repo script, not backtester domain code)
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
E2E_STAGE_OK = re.compile(r"^ok\s+e2e\s", re.MULTILINE)
E2E_PATH = re.compile(r"e2e/[\w./-]+\.spec\.ts(?::\d+)?")
SHELL_SYNTAX = re.compile(r"[;|&<>$`()\\*?{}\[\]~'\"]")
COVERED_FLAGS = {"-q", "-x"}
STORE = "verify-plan-last.json"
ABSENT = "absent"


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


def e2e_listed(command: str) -> str | None:
    """The command with the e2e run check.sh's e2e stage covered only listed, else None.

    Splits on `&&` only. `npm run build` is dropped, `npm run e2e` or `npm run e2e -- <e2e/ paths>`
    becomes `npx playwright test --list [paths]`, every other part stays. None when no part is
    such an e2e run, when an e2e run has any other argument (it may select beyond the whole-suite
    run), or when a token holds other shell syntax.
    """
    try:
        tokens = shlex.split(command)
    except ValueError:
        return None
    if any(t != "&&" and SHELL_SYNTAX.search(t) for t in tokens):
        return None
    parts: list[list[str]] = [[]]
    for token in tokens:
        if token == "&&":
            parts.append([])
        else:
            parts[-1].append(token)
    if not all(parts):
        return None
    out, listed = [], False
    for part in parts:
        if part == ["npm", "run", "build"]:
            continue
        if part[:3] == ["npm", "run", "e2e"]:
            paths = part[3:]
            if paths[:1] == ["--"]:
                paths = paths[1:]
            elif paths:
                return None
            if not all(E2E_PATH.fullmatch(p) and ".." not in p for p in paths):
                return None
            out.append(["npx", "playwright", "test", "--list", *paths])
            listed = True
        else:
            out.append(part)
    return " && ".join(shlex.join(part) for part in out) if listed else None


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


def git(*args: str) -> str | None:
    """A git command's stdout in ROOT, or None when it fails."""
    try:
        result = subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, check=False, timeout=60
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.decode("utf-8", "surrogateescape") if result.returncode == 0 else None


def tree_hashes(plan_path: Path) -> dict[str, str] | None:
    """Path to content hash of every file git lists (tracked, untracked not ignored), the
    plan excepted; a listed file that is gone hashes as `absent`. None outside a git repo."""
    listing = git("ls-files", "-z", "-c", "-o", "--exclude-standard")
    if listing is None:
        return None
    try:
        plan_rel = plan_path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        plan_rel = None
    hashes = {}
    for rel in sorted(set(filter(None, listing.split("\0")))):
        if rel == plan_rel:
            continue
        path = ROOT / rel
        if path.is_symlink():
            hashes[rel] = hashlib.sha256(str(path.readlink()).encode()).hexdigest()
        elif path.is_file():
            hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        elif not path.exists():
            hashes[rel] = ABSENT
    return hashes


def fingerprint(plan_path: Path, checked: list, files: dict[str, str] | None = None) -> str | None:
    """SHA-256 over HEAD, the tree (`tree_hashes`) and `checked` (the plan's Project, commands
    and manual lines); None outside git."""
    head = git("rev-parse", "HEAD")
    files = tree_hashes(plan_path) if files is None else files
    if head is None or files is None:
        return None
    digest = hashlib.sha256(head.strip().encode())
    for rel, value in files.items():
        digest.update(f"\0{rel}\0{value}".encode("utf-8", "surrogateescape"))
    digest.update(json.dumps(checked).encode())
    return digest.hexdigest()


def store_path() -> Path | None:
    """The store file in this worktree's git dir, or None outside git."""
    path = git("rev-parse", "--git-path", STORE)
    return ROOT / path.strip() if path else None


def load() -> dict | None:
    path = store_path()
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path else None
    except (OSError, ValueError):
        return None


def save(key: str, files: dict[str, str], checked: list, output: str) -> None:
    path = store_path()
    if path is None:
        return
    finished = time.strftime("%Y-%m-%d %H:%M:%S %z")
    record = {"fingerprint": key, "finished": finished, "files": files, "checked": checked}
    path.write_text(json.dumps({**record, "output": output}), encoding="utf-8")


def forget() -> None:
    """Drop the stored pass, so a run that failed on a tree it can't see change (caches,
    node_modules, MT5) is never reused."""
    if path := store_path():
        path.unlink(missing_ok=True)


def changed(stored: dict, files: dict[str, str]) -> list[str]:
    """Paths added, edited or deleted since the stored run."""
    before = stored.get("files", {})
    return sorted(p for p in before.keys() | files.keys() if before.get(p) != files.get(p))


def main() -> int:
    args = sys.argv[1:]
    mode = args.pop(0) if args and args[0] in ("--fresh", "--changed") else ""
    if len(args) != 1:
        print(__doc__)
        return 2
    plan_path = Path(args[0]) / "plan.md"
    if not plan_path.is_file():
        plan_path = ROOT / args[0] / "plan.md"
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
    checked = json.loads(json.dumps([match.group(1), commands, manual]))
    files = tree_hashes(plan_path)
    stored = load()
    if mode == "--changed":
        if files is None or stored is None:
            print("verify-plan: no stored passing run")
            return 2
        if stored.get("checked") != checked:
            print("verify-plan: the stored passing run ran another plan or other commands")
            return 2
        for path in changed(stored, files):
            print(path)
        return 0
    before = fingerprint(plan_path, checked, files) if files is not None else None
    if mode != "--fresh" and before and stored and stored.get("fingerprint") == before:
        print(
            f"verify-plan: same tree as the passing run of {stored.get('finished')}, "
            f"output reused (fingerprint {before[:12]})"
        )
        print(stored.get("output", ""), end="")
        return 0

    lines: list[str] = []

    def say(line: str) -> None:
        print(line, flush=True)
        lines.append(line)

    labels = {CHECK_SH: ["check.sh"]}
    for label, command in commands:
        labels.setdefault(command, []).append(label)

    failed = skipped = 0
    pytest_ok = e2e_ok = False
    for command, names in labels.items():
        label = ",".join(names)
        collect_argv = covered(command) if pytest_ok else None
        listed = e2e_listed(command) if e2e_ok and not collect_argv else None
        ok, output = run(collect_argv or listed or command, project)
        if command == CHECK_SH:
            pytest_ok = full_passed(output)
            e2e_ok = bool(E2E_STAGE_OK.search(output))
        suffix = " (ran in check.sh)" if collect_argv and ok else ""
        suffix = " (e2e ran in check.sh)" if listed and ok else suffix
        skipped += bool(suffix)
        say(f"{'ok' if ok else 'FAIL':<6} {label:<9} {command}{suffix}")
        if command == CHECK_SH:
            for line in warnings(output):
                say("    " + line)
        if not ok:
            failed += 1
            for line in output.rstrip().splitlines()[-TAIL:]:
                say("    " + line)
    for label, text in manual:
        say(f"{'manual':<6} {label:<9} {text}")
    say(
        f"verify-plan: {len(labels) - failed} ok ({skipped} ran in check.sh), "
        f"{failed} failed, {len(manual)} manual"
    )
    if failed:
        forget()
        return 1
    after = tree_hashes(plan_path)
    if before and after is not None and fingerprint(plan_path, checked, after) == before:
        save(before, after, checked, "\n".join(lines) + "\n")
    elif before:
        print("verify-plan: the tree changed during the run, result not stored")
    return 0


if __name__ == "__main__":
    sys.exit(main())
