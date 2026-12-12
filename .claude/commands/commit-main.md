---
description: Commit the current branch's work (spec in its own commit), then merge it into main; never pushes
disable-model-invocation: true
---

# Commit the changes and merge them to main

The founder's go-ahead to commit the current branch's work and merge the branch into `main` (root `CLAUDE.md` Rules). It never pushes.

## Steps

1. **Branch.** `git branch --show-current`. Note it as `<branch>`.
2. **What belongs.** `git status --short`, and read `git diff <file>` for any file you didn't change yourself. Take everything that belongs to this branch's work: this session's changes, and related changes left by earlier sessions, such as the feature's spec or `plan.md` edited in a previous session. Leave out only changes that clearly belong to other work, such as another feature's files. If you can't tell, ask before committing.
3. **Never stage** `deploy/targets/*.env`, other secrets, runtime output (price cache, run results), or `.claude/settings.local.json`. Warn if any of them changed.
4. **Group into commits:**
   1. **Spec first, alone.** Each changed `spec.md` gets its own commit. The requirement-doc edits made for that spec go in the same commit: its `roadmap.md` row, roadmap items, change notes in older specs, `main-spec.md`. Message: `Spec <folder>: <title>` (`spec-creator` step 10).
   2. **Then the rest** in one commit: plan, code, tests, tooling, other docs. Message in the style of `git log --oneline -10`: one imperative summary line under 72 characters. Add a short body only for changes the summary doesn't name.
   3. End every message with the attribution trailer given in the session.
5. **Commit** each group: `git add <files>` by name (never `-A` or `.`), then `git commit -q -F -` with a heredoc. Right before each commit, check `git branch --show-current` again. If it is no longer `<branch>`, stop and report: another session may share this folder.
6. **Merge.** If `<branch>` is `main`, there is nothing to merge; go to step 7. If nothing was committed and `<branch>` has no commits `main` lacks, say so and stop. Otherwise:
   1. Run `git switch main`. If git refuses because an uncommitted change conflicts, stop and report; never stash, reset or force.
   2. Run `git merge --no-ff <branch> -m "Merge branch '<branch>'"`, as earlier merges in the log do.
   3. On a conflict, run `git merge --abort`, switch back to `<branch>`, and report the conflicting files. Don't resolve them unasked.
   4. Stay on `main` and keep `<branch>`; delete it only when the founder asks.
7. **Report:**
   - each commit's hash and summary line, with its files;
   - the merge commit's hash, or "no merge: already on main";
   - the files left out and why;
   - the branch now checked out;
   - that nothing is pushed.

## Limits

- Commits as in step 4 and one merge. No `push`, `rebase`, `reset`, `amend`, force or hook bypass (`--no-verify`).
- If a pre-commit hook fails, fix the cause and make a new commit. Never amend.
