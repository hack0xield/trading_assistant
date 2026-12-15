#!/usr/bin/env python3
"""PreToolUse hook for Bash: ask the founder before any git write (root CLAUDE.md Rules).

Reads the hook's JSON on stdin. Prints the `ask` decision for a git write, or nothing.
One exception (`.claude/agents/spec-editor.md`): the `spec-editor` subagent may run
`git add <paths>` with every path under `docs/`, and `git commit -m '…'` when only `docs/`
paths are staged; the command must be that one git call, with no shell operators or
expansions. The hook answers `allow` for it, since no permission rule allows `git commit`
and the founder already approved the change in the calling session.
"""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

WRITE = re.compile(
    r"\bgit( +-[Cc] +[^ ]+)* +(add|commit|push|pull|switch|checkout|merge|rebase|reset|restore"
    r"|tag|cherry-pick|revert|rm|mv|clean)( |$)|\bgit( +-[Cc] +[^ ]+)* +branch +(-[dDmMcCf]|[^- ])",
    re.MULTILINE,
)
ASK = {
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": (
            "Project rule (CLAUDE.md): git writes belong to the founder and need explicit approval."
        ),
    }
}
ALLOW = {
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow",
        "permissionDecisionReason": "spec-editor commits an approved spec change (docs/ only).",
    }
}
EXEMPT_AGENT = "spec-editor"
COMMIT_FLAGS = {"-q", "--quiet"}


def plain(command: str) -> bool:
    """True when the command has no shell operator or expansion outside single quotes."""
    quote = ""
    i = 0
    while i < len(command):
        c = command[i]
        if quote == "'":
            if c == "'":
                quote = ""
        elif c == "\\":
            i += 1
        elif c in "$`":
            return False
        elif quote == '"':
            if c == '"':
                quote = ""
        elif c in "'\"":
            quote = c
        elif c in ";&|<>()\n*?[{~":
            return False
        i += 1
    return not quote


def top_level(cwd: Path) -> Path | None:
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=cwd, capture_output=True, text=True
    )
    return Path(result.stdout.strip()) if result.returncode == 0 else None


def under_docs(path: str, cwd: Path, root: Path) -> bool:
    return (cwd / path).resolve().is_relative_to((root / "docs").resolve())


def add_allowed(args: list[str], cwd: Path, root: Path) -> bool:
    paths = [a for a in args if a != "--"]
    if not paths or any(p.startswith("-") for p in paths):
        return False
    return all(under_docs(p, cwd, root) for p in paths)


def commit_allowed(args: list[str], root: Path) -> bool:
    has_message = False
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-m" and i + 1 < len(args):
            has_message = True
            i += 1
        elif a.startswith("--message="):
            has_message = True
        elif a not in COMMIT_FLAGS:
            return False
        i += 1
    staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only"], cwd=root, capture_output=True, text=True
    )
    names = staged.stdout.split()
    return (
        has_message
        and staged.returncode == 0
        and bool(names)
        and all(n.startswith("docs/") for n in names)
    )


def exempt(command: str, cwd: Path) -> bool:
    """True for the one `git add` or `git commit` call spec-editor may run (plan 2.4)."""
    if not plain(command):
        return False
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False
    if len(tokens) < 2 or tokens[0] != "git":
        return False
    root = top_level(cwd)
    if root is None:
        return False
    if tokens[1] == "add":
        return add_allowed(tokens[2:], cwd, root)
    if tokens[1] == "commit":
        return commit_allowed(tokens[2:], root)
    return False


def decide(event: dict) -> dict | None:
    command = (event.get("tool_input") or {}).get("command") or ""
    if not WRITE.search(command):
        return None
    if event.get("agent_type") == EXEMPT_AGENT and exempt(command, Path(event.get("cwd") or ".")):
        return ALLOW
    return ASK


def main() -> None:
    try:
        decision = decide(json.load(sys.stdin))
    except Exception:  # a broken hook must ask, not let the write through
        decision = ASK
    if decision:
        print(json.dumps(decision))


if __name__ == "__main__":
    main()
