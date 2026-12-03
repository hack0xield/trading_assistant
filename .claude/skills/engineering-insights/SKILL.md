---
name: engineering-insights
description: Records a confirmed, non-obvious engineering finding as a short entry in the INSIGHTS.md of the project being worked on (backtester/ or agents/ for a finding about one project, including its deploy; the root INSIGHTS.md for findings about both projects, the server or repo tooling), and prunes those files. Use proactively, without being asked, as soon as something is confirmed that a future session would otherwise rediscover the hard way. That includes an approach that worked after others failed, a dead end or antipattern, an undocumented convention, or a quirk of MT5, Wine, OpenClaw, Docker or another tool. It also includes an error that recurred and its verified fix, or a question left unresolved. Also use at the end of a task that changed code, to check whether anything is worth recording; to clean up the files when a stage is done or a file passes 30 entries; and when the user says "remember this", "note that", "add an insight", "wrap up", "clean up insights" or "prune insights". Not for generic programming advice, task logs, or anything a CLAUDE.md, README, spec, docs/architecture.md, git history or the code already states. A decision is not an insight (docs/README.md §5). Insights are promoted to abstract docs and infra rules, never to product docs or feature specs.
---

# Engineering insights

## Read
Before working in a folder, read only that folder's `INSIGHTS.md`, "What Doesn't Work" and "Recurring Errors & Fixes" first:
- Inside one project → `<project>/INSIGHTS.md`.
- Repo tooling, the server, or work across both projects (including the API/MCP contract) → the root `INSIGHTS.md`.
- A spec that spans both projects → both.

Why: entries are routed by folder (Record, step 2), so another folder's entries rarely apply, and every read costs context. Clean-up is the exception: it reads all three ([PRUNE.md](PRUNE.md)).

## Category → section of INSIGHTS.md
| Section | Record it when you… |
|---|---|
| What Works | landed an approach that worked, especially after another failed |
| What Doesn't Work | hit a dead end or antipattern (most skipped, most valuable) |
| Codebase Patterns | found a convention the code doesn't explain itself, or the founder set one in an answer that overrides what a future session would assume (a decision is not an insight, `docs/README.md` §5) |
| Tool & Library Notes | hit a quirk of MT5/Wine, OpenClaw, uv, Docker, a CLI or the test runner |
| Recurring Errors & Fixes | saw an error (exact message) and confirmed its fix |
| Open Questions | left something unexplained or unverified |

No session notes or task logs: the git log, the spec and its plan already record what was done.

## Record
1. **Gate.** Record only confirmed findings that pass the cold-read test. If it's obvious from the code, or already in a CLAUDE.md, README, `docs/architecture.md` or the git log, skip it. A founder's answer written into one spec still gets an entry when it applies beyond that spec; the entry cites the spec item. If it is a decision that `docs/README.md` 5.1 says to record, it is not an insight: propose it to the user (`docs/README.md` §5).
2. **Route** by what the finding is about, not by the folder you were working in:
   - Only `backtester`: its code, tests, Docker files, config or `deploy/` → `backtester/INSIGHTS.md`.
   - Only `agents`: the same → `agents/INSIGHTS.md`.
   - Both projects or the API/MCP contract between them, the server host (OS, Docker engine, firewall, SSH, bootstrap), or repo tooling (`.claude/`, `docs/` conventions) → root `INSIGHTS.md`.
   - If it fits more than one, use the root file and name the projects it affects in the entry.
3. **Dedupe.** Read the file first. If the finding is already there, add nothing. If it corrects or extends an entry, edit that entry in place. Git keeps the history.
4. **Write** one bullet of at most 2 lines at the end of its section (replacing `_None yet._`), with today's date and real names (file, function, command, error text). Write it in English.
5. **Promote** when a finding bites twice or every session needs it: suggest a target from the promotion table in [PRUNE.md](PRUNE.md) step 5: a CLAUDE.md Gotcha, a skill edit, a check in a script, a `docs/architecture.md` or `docs/README.md` change, or a test. Never a product doc or a feature spec. Make the change only after the user agrees, then delete the entry. A subagent can't ask: it keeps the entry and puts the suggestion, and any decision proposal from step 1, in its report.
6. **Report** in one line which file and section you changed and what the entry says. Then carry on.

## Clean up
When a stage is done, a file passes 30 entries, or the user asks: follow [PRUNE.md](PRUNE.md). It removes outdated, duplicate and covered entries, promotes the ones every session needs, and applies changes only after the founder approves one table. When unsure, keep the entry.

Not sure whether a finding clears the bar? See [examples.md](examples.md).
