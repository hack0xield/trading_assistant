---
name: engineering-insights
description: Records a confirmed, non-obvious engineering finding as an append-only entry in the INSIGHTS.md of the project being worked on (backtester/, agents/, or the root INSIGHTS.md for cross-project, deploy or server findings). Use proactively, without being asked, as soon as something is confirmed that a future session would otherwise rediscover the hard way. That includes an approach that worked after others failed, a dead end or antipattern, an undocumented convention, or a quirk of MT5, Wine, OpenClaw, Docker or another tool. It also includes an error that recurred and its verified fix, or a question left unresolved. Also use once at the end of any task that changed code, to add a dated session note, and when the user says "remember this", "note that", "add an insight" or "wrap up". Not for generic programming advice, or for anything a CLAUDE.md, README, spec, ADR or the code already states. Decisions that need an ADR go to `docs/decisions/` instead.
---

# Engineering insights

## Category → section of INSIGHTS.md
| Section | Record it when you… |
|---|---|
| What Works | landed an approach that worked, especially after another failed |
| What Doesn't Work | hit a dead end or antipattern (most skipped, most valuable) |
| Codebase Patterns | found a convention the code doesn't explain itself (a decision that needs an ADR goes to `docs/decisions/` instead) |
| Tool & Library Notes | hit a quirk of MT5/Wine, OpenClaw, uv, Docker, a CLI or the test runner |
| Recurring Errors & Fixes | saw an error (exact message) and confirmed its fix |
| Session Notes | finished a task that took real work (skip typo and config-only edits) |
| Open Questions | left something unexplained or unverified |

## Steps
1. **Gate.** Record only confirmed findings that pass the cold-read test. If it's obvious from the code, or already in a CLAUDE.md, README, spec or ADR, skip it. If it is a decision that `docs/README.md` §5 says needs an ADR, propose the ADR to the user instead.
2. **Route** by path: `backtester/**` → `backtester/INSIGHTS.md`; `agents/**` → `agents/INSIGHTS.md`. Findings about both projects, the server, deploy or repo tooling → root `INSIGHTS.md`.
3. **Dedupe.** Read the file first. If the finding is already there, add nothing. If it corrects an entry, add the new one and append ` (superseded YYYY-MM-DD)` to the old one.
4. **Append** one bullet at the end of its section (replacing `_None yet._`), with today's date and real names (file, function, command, error text, number). Write it in English.
5. **Never** reword, reorder or delete existing entries. Pruning is a human review step.
6. **Promote** when a finding bites twice: suggest a one-line Gotcha for that project's CLAUDE.md. Add it only after the user agrees, then append ` (promoted)` to the entry.
7. **Report** in one line which file and section you wrote to and what the entry says. Then carry on.

Not sure whether a finding clears the bar? See [examples.md](examples.md).
