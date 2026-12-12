"""Measure one implement run from Claude Code transcripts.

Usage: python3 session_metrics.py <spec folder> [--branch B] [--out DIR] [--row]

Finds every top-level transcript with records on the spec's branch (default
`feature/<folder name in lower case>`), cuts each to the window from the prompt
that names the spec folder (or the first record on the branch) to the last
record on the branch, and adds the subagents started in that window. Prints
markdown tables to stdout; writes the founder's prompts, each subagent's prompt
and final report, failed commands and git writes to DIR/details.md.

Cost: each session's own `cost-state` record gives a dollar total per model;
it is split across agents by token weight at Anthropic's price ratios (input 1,
5-minute cache write 1.25, 1-hour cache write 2, cache read 0.1, output 5).
"""

import argparse
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

KYIV = ZoneInfo("Europe/Kyiv")
EDIT_TOOLS = {"Edit", "Write", "NotebookEdit"}
GIT_WRITE = re.compile(
    r"\bgit\s+(?:-C\s+\S+\s+)?(add|rm|mv|commit|restore|reset|checkout|switch|stash|merge|push|rebase|cherry-pick|tag|branch\s+-[dDmM])(?=\s|$|;|&|\|)"
)
HEREDOC = re.compile(r"(?<!<)<<-?\s*['\"]?([A-Za-z_]\w*)['\"]?")
QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")
REDIRECT = re.compile(r"(?<![-=<>])\d?>[>|]?\s*(?!&\d?-?(?:\s|$)|/dev/null(?=[\s;&|<>()]|$))[^\s;&|<>()]")
TEE = re.compile(r"(?:^|[\s|;&(])tee\s+(?:-\S+\s+)*(?!/dev/null(?=[\s;&|<>()]|$))[^\s|;&-]")
SED_INPLACE = re.compile(r"\bsed\b[^|;&\n]*\s(?:-[a-zA-Z]*i\S*|--in-place\S*)(?:\s|$)")
CATEGORIES = [
    ("verify-plan", re.compile(r"python3?\s+\S*verify-plan\.py(?!\s+--changed)")),
    ("check.sh", re.compile(r"(^|[\s;&|(])(\./|bash\s+\S*)check\.sh")),
    ("pytest", re.compile(r"\bpytest\b")),
    ("lint", re.compile(r"\b(ruff|biome|lint-imports)\b")),
    ("git", re.compile(r"\bgit\b")),
]
# A verify-plan.py call that printed this ran nothing (review-round-time 2.1): it counts as
# "verify-plan reused", so suite calls stay comparable with older rows; `--changed` runs nothing
# and is "other". A background call's output shows in the first later tool result whose call
# names its task ID (a read of its output file); a real run's summary line settles it as run.
REUSED = "verify-plan reused"
REUSED_OUTPUT = re.compile(
    r"same tree as the passing run of [^\n]*?, output reused \(fingerprint [0-9a-f]{12}\)"
)
REAL_OUTPUT = re.compile(r"verify-plan: \d+ ok \(")
BACKGROUND_ID = re.compile(r"running in background with ID: (\w+)")


def unquoted(row):
    """`row` with quoted text blanked, except a quoted heredoc delimiter (`<<'EOF'`)."""

    def blank(m):
        return m.group(0) if re.search(r"<<-?\s*$", row[: m.start()]) else '""'

    return QUOTED.sub(blank, row)


def without_heredoc_bodies(cmd):
    """`cmd` without the lines a heredoc holds, so a `>` in a script body is no redirect. The
    line that opens the heredoc stays: `cat <<EOF > out.txt` writes `out.txt`."""
    kept, ends = [], []
    for row in cmd.split("\n"):
        if ends:
            if row.strip() == ends[0]:
                ends.pop(0)
            continue
        kept.append(row)
        ends = HEREDOC.findall(unquoted(row))
    return "\n".join(kept)


def writes_file(cmd):
    """True when a shell command writes a file: `>`/`>>` to a path, `tee`, `sed -i`.

    A heredoc into a file is a redirect. `>/dev/null`, `2>&1` and quoted text don't count.
    """
    bare = QUOTED.sub('""', without_heredoc_bodies(cmd))
    return bool(REDIRECT.search(bare) or TEE.search(bare) or SED_INPLACE.search(bare))


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: FURB162 (system python3 may be < 3.11)


def kyiv(t):
    return f"{t.astimezone(KYIV):%Y-%m-%d %H:%M} Kyiv ({t:%H:%M} UTC)"


def load(path):
    out = []
    for line in path.open():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def content_list(d):
    c = (d.get("message") or {}).get("content")
    return c if isinstance(c, list) else []


def text_of(d):
    c = (d.get("message") or {}).get("content")
    if isinstance(c, str):
        return c
    return "\n".join(x.get("text", "") for x in content_list(d) if x.get("type") == "text")


def weight(u):
    cc = u.get("cache_creation") or {}
    w5 = cc.get("ephemeral_5m_input_tokens")
    w1 = cc.get("ephemeral_1h_input_tokens")
    if w5 is None and w1 is None:
        w5, w1 = u.get("cache_creation_input_tokens") or 0, 0
    return (
        (u.get("input_tokens") or 0)
        + 1.25 * (w5 or 0)
        + 2 * (w1 or 0)
        + 0.1 * (u.get("cache_read_input_tokens") or 0)
        + 5 * (u.get("output_tokens") or 0)
    )


def model_rates(records):
    """Dollars per weight unit, per model, from the session's last cost-state record."""
    state = [d for d in records if d.get("type") == "cost-state"]
    if not state:
        return {}
    rates = {}
    for model, m in (state[-1].get("modelUsage") or {}).items():
        w = (
            m.get("inputTokens", 0)
            + 1.25 * m.get("cacheCreationEphemeral5mInputTokens", 0)
            + 2 * m.get("cacheCreationEphemeral1hInputTokens", 0)
            + 0.1 * m.get("cacheReadInputTokens", 0)
            + 5 * m.get("outputTokens", 0)
        )
        if w:
            rates[model] = m.get("costUSD", 0) / w
    return rates


def max_turns(agent_type, repo):
    f = repo / ".claude/agents" / f"{agent_type}.md"
    if f.exists():
        m = re.search(r"^maxTurns:\s*(\d+)", f.read_text(), re.MULTILINE)
        if m:
            return int(m.group(1))
    return None


def measure(name, kind, records, start, end, rates, details, seen):
    """One row of metrics for the records of one agent inside [start, end].

    `seen` holds message ids already counted: a resumed session copies its parent's records.
    """
    usages, models, ctx = {}, Counter(), []
    tools, cmd_n, cmd_min, cmd_fail = Counter(), Counter(), defaultdict(float), Counter()
    pending, times, first_edit_turn, last_text, handback = {}, [], None, "", None
    background, git_writes, approvals = 0, [], []
    inputs, bg_verify, bg_jobs = {}, set(), set()
    for d in records:
        t = d.get("timestamp")
        if not t or not (start <= ts(t) <= end):
            continue
        times.append(ts(t))
        msg = d.get("message") or {}
        if d.get("type") == "assistant":
            mid = msg.get("id") or d.get("uuid")
            if msg.get("usage") and mid not in seen:
                seen.add(mid)
                u = msg["usage"]
                usages[mid] = (u, msg.get("model"))
                ctx.append((u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0))
            if text_of(d).strip():
                last_text = text_of(d)
            for c in content_list(d):
                if c.get("type") != "tool_use":
                    continue
                tools[c["name"]] += 1
                inputs[c.get("id")] = json.dumps(c.get("input"))
                if c["name"] == "SubagentHandback":
                    handback = (c.get("input") or {}).get("message") or ""
                if c["name"] == "Monitor":
                    background += 1
                if c["name"] in EDIT_TOOLS and first_edit_turn is None:
                    first_edit_turn = len(usages)
                if c["name"] == "Bash":
                    cmd = c["input"].get("command", "")
                    if first_edit_turn is None and writes_file(cmd):
                        first_edit_turn = len(usages)
                    cat = next((k for k, p in CATEGORIES if p.search(cmd)), "other")
                    cmd_n[cat] += 1
                    if c["input"].get("run_in_background"):
                        background += 1
                        if cat == "verify-plan":
                            bg_verify.add(c["id"])
                    if GIT_WRITE.search(cmd):
                        git_writes.append((ts(t), cmd))
                    pending[c["id"]] = (ts(t), cat, cmd)
        elif d.get("type") == "user":
            for c in content_list(d):
                if c.get("type") != "tool_result":
                    continue
                body = json.dumps(c.get("content"))
                reused = bool(REUSED_OUTPUT.search(body))
                if c.get("tool_use_id") in bg_verify:
                    bg_jobs.update(BACKGROUND_ID.findall(body))
                for job in [j for j in bg_jobs if j in inputs.get(c.get("tool_use_id"), "")]:
                    if reused or REAL_OUTPUT.search(body):
                        bg_jobs.discard(job)
                        cmd_n["verify-plan"] -= reused
                        cmd_n[REUSED] += reused
                if c.get("tool_use_id") not in pending:
                    continue
                t0, cat, cmd = pending.pop(c["tool_use_id"])
                if reused and cat == "verify-plan" and c["tool_use_id"] not in bg_verify:
                    cat = REUSED
                    cmd_n["verify-plan"] -= 1
                    cmd_n[REUSED] += 1
                cmd_min[cat] += (ts(t) - t0).total_seconds() / 60
                if c.get("is_error"):
                    cmd_fail[cat] += 1
                    out = c.get("content")
                    out = out if isinstance(out, str) else json.dumps(out)
                    details["failed"].append(f"- {name} {kyiv(ts(t))}: `{cmd[:160]}` → {' '.join(out.split())[-300:]!r}")
                pd = d.get("permissionDecision") or {}
                if pd.get("source") == "user_temporary":
                    approvals.append(cmd[:120])
    agg = Counter()
    cost = 0.0
    for u, model in usages.values():
        models[model] += 1
        for k in (
            "input_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
            "output_tokens",
        ):
            agg[k] += u.get(k) or 0
        cost += weight(u) * rates.get(model, 0)
    for when, cmd in git_writes:
        details["git"].append(f"- {name} ({kind}) {kyiv(when)}: `{cmd[:200]}`")
    for cmd in approvals:
        details["approvals"].append(f"- {name}: `{cmd}`")
    report = handback if handback is not None else last_text
    details["reports"].append(f"### {name} ({kind})\n\n{report.strip()[:4000]}\n")
    turns = len(usages)
    return {
        "name": name,
        "kind": kind,
        "model": "/".join(m.replace("claude-", "") for m in models if m),
        "turns": turns,
        "start": min(times) if times else None,
        "minutes": round((max(times) - min(times)).total_seconds() / 60, 1) if times else 0,
        "cache_read": agg["cache_read_input_tokens"],
        "cache_write": agg["cache_creation_input_tokens"],
        "output": agg["output_tokens"],
        "ctx_mean": round(sum(ctx) / len(ctx)) if ctx else 0,
        "ctx_max": max(ctx, default=0),
        "ctx_first": ctx[0] if ctx else 0,
        "cold_turns": first_edit_turn if first_edit_turn is not None else turns,
        "cost": cost if rates else None,
        "tools": tools,
        "cmd_n": cmd_n,
        "cmd_min": cmd_min,
        "cmd_fail": cmd_fail,
        "background": background,
        "git_writes": len(git_writes),
        "approvals": len(approvals),
    }


def window(records, branch, folder_name):
    on_branch = [ts(d["timestamp"]) for d in records if d.get("gitBranch") == branch and d.get("timestamp")]
    if not on_branch:
        return None
    first, last = min(on_branch), max(on_branch)
    start = first
    for d in records:
        t = d.get("timestamp")
        if t and ts(t) < first and d.get("type") == "user" and not d.get("isMeta") and folder_name in text_of(d):
            start = ts(t)
    return start, last


def human_prompts(records, start, end, details, sid):
    prev, out = None, []
    for d in records:
        t = d.get("timestamp")
        if not t or not (start <= ts(t) <= end):
            continue
        if d.get("type") == "assistant":
            prev = ts(t)
        is_human = (d.get("origin") or {}).get("kind") == "human" or d.get("promptSource") == "typed"
        if d.get("type") == "user" and is_human and not d.get("isMeta"):
            gap = round((ts(t) - prev).total_seconds() / 60, 1) if prev else 0
            out.append(gap)
            details["prompts"].append(f"- {sid[:8]} {kyiv(ts(t))}, {gap} min after the last turn: {text_of(d)[:300]!r}")
    return out


def git_stats(repo, branch):
    def run(*a):
        return subprocess.run(["git", "-C", str(repo), *a], check=False, capture_output=True, text=True).stdout.strip()

    # A branch merged more than once (a Close commit after the merge) spans its first merge's
    # parent on main to its last merge.
    grep = f"Merge branch '{branch}'"
    merges = run("log", "--merges", "--format=%H", "--grep", grep, "main").split()
    rng = [f"{merges[-1]}^1", merges[0]] if merges else ["main..." + branch]
    return run("diff", "--shortstat", *rng)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--branch")
    ap.add_argument("--out", default=".")
    ap.add_argument("--row", action="store_true", help="also print one baselines.md row")
    ap.add_argument("--projects-dir")
    a = ap.parse_args()

    repo = Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], check=True, capture_output=True, text=True).stdout.strip())
    folder = Path(a.folder)
    branch = a.branch or f"feature/{folder.name.lower()}"
    pdir = Path(a.projects_dir) if a.projects_dir else Path.home() / ".claude/projects" / re.sub(r"[^A-Za-z0-9]", "-", str(repo))
    needle = f'"gitBranch":"{branch}"'
    sessions = [p for p in sorted(pdir.glob("*.jsonl")) if needle in p.read_text(errors="ignore")]
    if not sessions:
        sys.exit(f"no transcript in {pdir} has records on {branch}")

    details = defaultdict(list)
    seen, seen_agents = set(), set()
    rows, prompt_gaps, compactions, spans, skipped = [], [], 0, [], []
    for path in sessions:
        records = load(path)
        win = window(records, branch, folder.name)
        if not win:
            continue
        start, end = win
        spans.append((start, end, path.stem))
        rates = model_rates(records)
        cmds = [
            re.search(r"(?:<command-name>/?|\n/|^/)([\w:-]+)", text_of(d))
            for d in records
            if d.get("type") == "user" and d.get("timestamp") and start <= ts(d["timestamp"]) <= end
        ]
        label = next((m.group(1) for m in cmds if m and m.group(1) != "clear"), "main")
        row = measure(f"{label} {path.stem[:8]}", "main", records, start, end, rates, details, seen)
        if row["turns"]:
            rows.append(row)
        prompt_gaps += human_prompts(records, start, end, details, path.stem)
        compactions += sum(
            1 for d in records if d.get("type") == "system" and "compact" in str(d.get("subtype")) and start <= ts(d["timestamp"]) <= end
        )
        prompts = {}
        for d in records:
            for c in content_list(d):
                if c.get("type") == "tool_use" and c["name"] == "Agent":
                    prompts.setdefault(c["input"].get("description", ""), c["input"].get("prompt", ""))
        for meta in sorted((path.with_suffix("") / "subagents").glob("*.meta.json")):
            if meta.stem in seen_agents:
                continue
            seen_agents.add(meta.stem)
            m = json.loads(meta.read_text())
            transcript = meta.with_name(meta.name.replace(".meta.json", ".jsonl"))
            if not transcript.exists():
                skipped.append(f"skipped {m.get('description') or meta.name.removesuffix('.meta.json')}: no transcript")
                continue
            sub = load(transcript)
            t0 = next((ts(d["timestamp"]) for d in sub if d.get("timestamp")), None)
            if not t0 or not (start <= t0 <= end):
                continue
            name = m.get("description") or meta.stem
            kind = m.get("agentType", "?")
            row = measure(name, kind, sub, t0, datetime.max.replace(tzinfo=t0.tzinfo), rates, details, seen)
            row["max_turns"] = max_turns(kind, repo)
            rows.append(row)
            details["agent_prompts"].append(f"### {name} ({kind})\n\n{prompts.get(name, '(not found)')[:3000]}\n")

    spec = folder / "spec.md"
    # Only criteria the spec defines (`**AC-n**`), not ones it cites from other specs.
    ids = re.findall(r"\*\*AC-(\d+)\*\*", spec.read_text()) if spec.exists() else []
    criteria = len(set(ids))
    total = Counter()
    for r in rows:
        for k in ("turns", "cache_read", "cache_write", "output"):
            total[k] += r[k]
    cost = sum(r["cost"] or 0 for r in rows) if all(r["cost"] is not None for r in rows) else None
    start, end = min(s for s, _, _ in spans), max(e for _, e, _ in spans)
    wall = round((end - start).total_seconds() / 60)
    wait = round(sum(prompt_gaps))

    M = lambda n: f"{n / 1e6:.1f} M"
    K = lambda n: f"{n / 1e3:.0f} k"
    usd = lambda c: "n/a" if c is None else f"${c:.2f}"
    print(f"# Metrics: {folder.name} on `{branch}`\n")
    print(f"- Window: {kyiv(start)} → {kyiv(end)}, {wall} min wall; founder prompts: {len(prompt_gaps)}, {wait} min since the turn before each")
    print(f"- Sessions: {', '.join(s for _, _, s in spans)} in `{pdir}`")
    print(f"- Criteria: {criteria} · compactions: {compactions} · git diff: {git_stats(repo, branch) or 'n/a'}")
    print(
        f"- Total: {total['turns']} turns, {M(total['cache_read'])} cache read, {M(total['cache_write'])} cache write, "
        f"{K(total['output'])} output, cost "
        + ("no cost-state: end the session first" if cost is None else usd(cost))
        + (f", {usd(cost / criteria)} per criterion" if cost and criteria else "")
    )
    for line in skipped:
        print(line)
    print("\n## Agents\n")
    print(
        "| Agent | Type | Model | Turns (max) | Min | Cache read | Cache write | Output | Ctx mean / max | First ctx | Turns before first edit | Cost |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        mt = f" ({r['max_turns']})" if r.get("max_turns") else ""
        print(
            f"| {r['name']} | {r['kind']} | {r['model']} | {r['turns']}{mt} | {r['minutes']} | {M(r['cache_read'])} | "
            f"{M(r['cache_write'])} | {K(r['output'])} | {K(r['ctx_mean'])} / {K(r['ctx_max'])} | {K(r['ctx_first'])} | "
            f"{r['cold_turns']} | {usd(r['cost'])} |"
        )
    print("\n## Commands (runs / minutes / failed)\n")
    cats = [k for k, _ in CATEGORIES] + [REUSED, "other"]
    print("| Agent | " + " | ".join(cats) + " | Background | Git writes | Founder approvals |")
    print("|---|" + "---|" * (len(cats) + 3))
    for r in rows:
        cells = [f"{r['cmd_n'][c]} / {r['cmd_min'][c]:.0f} / {r['cmd_fail'][c]}" if r["cmd_n"][c] else "–" for c in cats]
        print(f"| {r['name']} | " + " | ".join(cells) + f" | {r['background']} | {r['git_writes']} | {r['approvals']} |")
    print("\n## Tools\n")
    for r in rows:
        print(f"- {r['name']}: " + ", ".join(f"{k} {v}" for k, v in r["tools"].most_common()))
    if a.row:
        cs = sum(r["cmd_n"]["check.sh"] + r["cmd_n"]["verify-plan"] for r in rows)
        print("\n## Baseline row (fill review rounds, escalations)\n")
        print(
            f"| {folder.name} | {start.astimezone(KYIV):%Y-%m-%d} | {criteria} | {wall} | {wait} | {usd(cost)} | "
            f"{usd(cost / criteria) if cost and criteria else 'n/a'} | {M(total['cache_read'])} | {cs} | {compactions} | ? | ? |"
        )

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sections = [
        ("Founder prompts", "prompts"),
        ("Git writes", "git"),
        ("Founder approvals", "approvals"),
        ("Failed commands", "failed"),
        ("Subagent prompts", "agent_prompts"),
        ("Final reports", "reports"),
    ]
    body = "\n\n".join(f"## {title}\n\n" + ("\n".join(details[k]) or "none") for title, k in sections)
    (out / "details.md").write_text(f"# Details: {folder.name}\n\n{body}\n")
    print(f"\nDetails: {out / 'details.md'}")


if __name__ == "__main__":
    main()
