# Cleaning up INSIGHTS.md

Run this in the main session, not in a subagent. Moving an entry into CLAUDE.md, a skill, a script, `docs/README.md` or `docs/architecture.md` changes rules every session follows, so it needs the founder's approval (`docs/README.md` 3.4).

## When

- A stage is done: clean the files the stage touched, plus the root file.
- A file passes 30 entries.
- The user says "clean up insights", "prune insights" or similar.

## When in doubt, keep

If you're not sure whether to delete, merge or move an entry, keep it. Mark it `keep (unsure)` in the table, with the reason. The founder may decide otherwise. Deleting is reversible through git, but only if someone notices; a kept entry costs only a few tokens.

## Steps

1. **Read all three files**: `INSIGHTS.md`, `backtester/INSIGHTS.md`, `agents/INSIGHTS.md`. Duplicates and wrong routing show up only across files.
2. **Outdated?** For each entry, open its `Ref:` and check that the fact still holds. Use `git log --format='%cs %h %s' -- <path>` to see what changed since the entry's date. Delete only when it's clearly outdated:
   - the file, function or tool is gone and nothing replaced it;
   - the code now does the opposite of what the entry says;
   - a later entry corrects it.

   If the code changed but the fact may still hold, keep the entry and fix its `Ref:`.
3. **Already covered?** If a CLAUDE.md, README, spec, `docs/architecture.md`, skill, test or the code now states the fact, delete the entry and cite where it lives now.
4. **Duplicates**: when two entries state the same fact, in the same file or in different files, merge them into one. Keep the most specific wording, all useful refs and the earliest date.
5. **Promote** what every session needs, so it lives where it's read:

   | The entry is… | Move it to |
   |---|---|
   | a trap every session in that project must know | one line under Gotchas in that project's `CLAUDE.md` (root `CLAUDE.md` if cross-project) |
   | a repeatable "how we do X" | the skill that covers X |
   | a rule a script or hook can check | `check.sh`, `.claude/hooks/check-spec.py`, a hook or `permissions.deny` in `.claude/settings.json` |
   | a convention for docs, specs or the agent flow | `docs/README.md` or `.claude/agents/README.md` |
   | a structural fact or choice that shapes the whole | `docs/architecture.md` (`docs/README.md` 3.3) |
   | a description of how the built system works | `docs/architecture.md` if it shapes the whole, else the result doc for it (`docs/README.md` 3.3, 3.5) |
   | a bug that must not come back | a regression test in the project's `tests/` |

   Never promote into a product doc (`product*.md`, `glossary.md`, roadmaps) or a feature spec: those change only when the founder asks for a product change.

   Write the moved text in the target's own style and length. Delete the entry only after the move is done.
6. **Re-route**: move an entry that sits in the wrong file (see "Route" in `SKILL.md`) or the wrong section.
7. **Open Questions**: if a question is answered, delete it or rewrite it as an entry in the right section. If it has stayed open for more than one stage, ask the founder whether it still matters; keep it by default.
8. **Over the cap**: if a file still has more than 30 entries, propose dropping the least useful ones, such as one-off quirks of a tool that's no longer used, or facts a grep finds in seconds. Propose these only; when unsure, keep.
9. **Ask once**: show the founder one table for all files, then wait for approval.

   | # | File | Entry (date, first words) | Action | Target or reason |
   |---|---|---|---|---|
   | 1 | `backtester/INSIGHTS.md` | 2026-12-03 "Bridge copy_rates…" | promote | `backtester/CLAUDE.md` Gotchas: bites every data task |

   Actions: `delete` · `merge with #n` · `promote → <path>` · `move → <file>#<section>` · `fix ref` · `keep` · `keep (unsure)`. Leave out entries that are a plain `keep` with nothing to report; give only their count.
10. **Apply** what was approved, and only that. Put `_None yet._` back in any section left empty. Every entry stays at most 2 lines.
11. **Report** one line per file: entries before → after, and the docs, skills, scripts or tests changed.
