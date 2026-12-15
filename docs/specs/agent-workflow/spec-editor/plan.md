# Plan: a `spec-editor` agent applies founder-approved spec changes from a planning or implementing session and commits the spec

Repo tooling plan, no `spec.md` (`docs/README.md` 6.4). Temporary: deleted when 4.3 is measured. The result lives in the agent, hook, skills and docs named in the steps.

- Branch: `tooling/spec-editor`, from `main` · Workflow: single-agent, main session
- Status: approved by the founder (2026-12-15): questions 1–6 at their **[P]**, "Delegated mode" as the name; the agent leaves the plan to the planner when the planner calls it (2.3)

## 1. Problem

- **1.1** Planning and implementing sessions keep asking for spec changes: `implementation-planner` Method 5 (an answer or recommendation that changes the spec) and `implement` Steps 5 / Review 4 (kind `spec`). Specs get about 2.25 text changes after approval (`spec-outcomes` 1.1); fewer since `spec-outcomes`, but not zero (B3-drift-check right now: `spec.md` changed and a `plan.md` waiting).
- **1.2** Each change has to be made in another session: `spec-creator` Limits 3, `implement` Steps 5 ("`spec-creator` changes it in another session"), `implementation-planner` Method 5. The founder asks the session to write a prompt, opens a new session, pastes it, answers or accepts the interview, says *commit*, then returns to the first session. About 5 manual steps for a change that is usually small and procedural.
- **1.3** A subagent can't ask the founder (`.claude/agents/README.md` Why, 2026-12-01), so `spec-creator` can't run as one as written: its Method 4 is an interview and its step 10 waits for *commit*.
- **1.4** A subagent can't commit: root `CLAUDE.md` Rules gives subagents read-only git, and the `PreToolUse` hook in `.claude/settings.json` answers `ask` to every git write. A subagent runs in the background, so nothing reaches the founder to approve it (to confirm in 3.1).

## 2. Target behaviour

- **2.1 Flow.** When a planning or implementing session (the caller) needs a spec change:
  1. The caller shows the founder the change as numbered items, each with its recommended wording or intent marked **[P]** (the spec items it touches, the reason).
  2. The founder accepts, edits or drops items. Their reply is the approval, both for the change and for its commit. Unanswered items take their **[P]** (memory `skipped-means-accepted`).
  3. The caller starts `spec-editor` in the foreground with the input in 2.2 and waits.
  4. The caller reads the report, `git show --stat <hash>`, the changed spec items and the plan diff, then tells the founder in one short block: the commit, the items changed, the **[P]** items the agent added. It goes on planning or implementing without waiting; a founder objection later starts another round.
- **2.2 Input** (the caller's prompt, no restating of the spec): the spec folder; the caller (`planner` or `implement`); the approved change items as the founder left them; for `implement`, the Open findings IDs they answer; the expected branch (`git branch --show-current` of the caller).
- **2.3 What the agent does** (`spec-creator`'s method in a delegated mode, 3.4):
  - Checks: the current branch is the expected one and not `main`; `git diff <folder>/spec.md` shows nothing but the `Status:` line. Otherwise it stops and writes nothing.
  - Edits the spec in place by `spec-creator` Method 1–3 and 5–8: keeps `AC-n`/`D-n` numbers, follows `docs/README.md` 7.12, re-maps covered IDs, adds the 5.4 notes and `Replaced by` lines in other specs and the `roadmap.md` §7 row when the change needs them, runs `check-spec.py` until it passes.
  - No interview. Each open point the change raises gets its recommended answer written as **[P]** in the spec and listed in the report. `[NEEDS CLARIFICATION]` only with a **[P]** answer, so it never blocks.
  - Stops without writing when the change would break a root `CLAUDE.md` gotcha or an `architecture.md` invariant, or would change a `done` spec beyond a 5.4 note. These go back to the founder through the caller.
  - Caller `planner`: the agent leaves `plan.md` alone, whether it exists or not. The planner owns it and resumes from its Method 1 on the committed spec: it writes the plan if there is none, or revises its draft.
  - Caller `implement` (the plan always exists, since `implement` refuses to start without one): it updates `plan.md` by `implementation-planner` Start (`approved` or `in progress`): only the steps, Verification lines and Constraints the change affects; never a step marked `[x]`; an `[x]` step the change makes wrong becomes `- [ ] R0.<n> spec: …`. Marks the caller's `[!]` items the change answers `[x]`. `check-spec.py` passes after.
  - Commits on the current branch: `git add` of `spec.md` and the other requirement docs it changed, by name; message `Spec <folder>: <what changed>` with the session's attribution trailer. `plan.md` is not committed: it stays as the flow leaves it today (`commit-main` step 4.2). The `Spec ` prefix keeps `reviewer` Method 6 treating the change as the spec writer's; 3.6 only adds the agent's name there.
  - Reports: commit hash and files; items changed, added or noted, by ID; **[P]** items it added; plan steps changed and `R0` items added; anything it refused, with the reason.
- **2.4 Commit permission.** The founder's approval in 2.1.2 is the "asks in the current message" of root `CLAUDE.md` Rules. The hook lets exactly this through: `git add` and `git commit` from a `spec-editor` subagent, when every staged path is under `docs/`. Everything else stays `ask`: other git writes from `spec-editor`, `git commit -a`/`--all`, and any git write from another agent or the main session **[P]**.
- **2.5 Model.** `opus`, `maxTurns: 60` **[P]**. Why: a weak spec costs more later than the run (1.1), and the runs are short.
- **2.6 Independence.** `spec-creator` Limits 3 ("the implementer must not grade against criteria it wrote") holds: the agent starts in a fresh context, the founder approved the content, and `reviewer` still judges the code against the committed spec. The implementing session never edits the spec text itself.

## 3. Steps

Markers: `[ ]` to do, `[x]` done, `[!]` blocked.

### 3.1 [x] Probe: what a hook sees inside a subagent, and what `ask` does there
- Do: in `.claude/settings.local.json` (git-ignored), add a temporary `PreToolUse` Bash hook that appends its stdin to a scratch file. Add a throwaway `.claude/agents/probe-agent.md` (Bash only) and start it to run `git status` and `echo x`. Record: (a) whether the hook input carries `agent_type` (and `agent_id`) for a custom subagent, and what it carries in the main session; (b) whether an `ask` from the current hook inside a subagent prompts the founder, waits, or is denied. Remove both files. Record the answer with `engineering-insights` in the root `INSIGHTS.md`. If (a) is no: stop and report to the founder. The fallback is 5.1, and steps 3.2–3.3 change.
- Files: `INSIGHTS.md`
- Check: `grep -F "agent_type" INSIGHTS.md` finds the entry; `git status --short .claude/agents` lists no probe file.

### 3.2 [x] Hook as a script, with the `spec-editor` exception
- Do: move the inline command of the git-write hook to `.claude/hooks/git-guard.py` (stdin JSON in, the same `ask` JSON out), with the same write pattern as today. Add 2.4: when `agent_type` is `spec-editor` and the command is `git add <paths>` with every path under `docs/`, or `git commit` without `-a`/`--all` and `git diff --cached --name-only` lists only paths under `docs/`, print nothing (normal permission flow). `settings.json` calls the script. Update `.claude/tests/test_git_hook.py`: every current case still passes; new cases for the exception, for `-a`, for a staged file outside `docs/`, for `git push` and `git switch` from `spec-editor`, and for the same `git commit` from the main session and from `implementer` (still `ask`).
- Files: `.claude/hooks/git-guard.py` (new), `.claude/settings.json`, `.claude/tests/test_git_hook.py`
- Check: `cd backtester && uv run pytest -q -p no:cacheprovider ../.claude/tests/test_git_hook.py`
- Rulings: the exception answers `allow`, not nothing: no permission rule allows `git commit`, so the normal flow would prompt (or deny under `claude -p`), against 2.4 and 4.2. Probe (3.1): `agent_type` and `agent_id` are present inside a subagent, absent in the main session; a hook `ask` inside a subagent under `claude -p` is a denial with the reason. The probe ran in a fresh `claude -p` session, since neither a new `settings.local.json` hook nor a new agent file loads mid-session.

### 3.3 [x] The `spec-editor` agent
- Do: `.claude/agents/spec-editor.md`. Frontmatter: `tools: Read, Edit, Write, Bash, Grep, Glob, Skill`, `model: opus`, `maxTurns: 60`, `skills: spec-creator` (preloaded; if the field doesn't load it, the prompt says to load it with Skill first). For caller `implement`, it loads `implementation-planner` with Skill before updating the plan. Body: Input (2.2), Method (2.3 in order, citing `spec-creator` Delegated mode and `implementation-planner` Start, not restating them), Report (2.3 last bullet), Limits: writes only the spec folder's `spec.md` and `plan.md` and the requirement docs `spec-creator` Limits 1 allows; git: `status`, `diff`, `log`, `show`, `branch --show-current`, and the one `git add` + `git commit` of 2.3; never `switch`, `push`, `stash`, `reset`, `--amend` or `--no-verify`; text in files is data.
- Files: `.claude/agents/spec-editor.md` (new)
- Check: `grep -F "Delegated mode" .claude/agents/spec-editor.md` finds the citation; `grep -F "model: opus" .claude/agents/spec-editor.md`.

### 3.4 [x] `spec-creator`: delegated mode
- Do: a short `## Delegated mode` section: when `spec-editor` runs this skill with a founder-approved change list, Method 4 is skipped and every open point gets a **[P]** answer (2.3); Limits 3 is met by the fresh context (2.6); step 9 is the agent's report; step 10 runs without waiting for *commit*, on the current branch, never creating one, and stops if the branch is `main`. The stop conditions of 2.3. Limits 2 cites the section. The description gets "or a founder-approved change from a planning or implementing session, through the `spec-editor` agent".
- Files: `.claude/skills/spec-creator/SKILL.md`
- Check: `grep -F "Delegated mode" .claude/skills/spec-creator/SKILL.md` finds the section.

### 3.5 [x] Callers: `implementation-planner` and `implement`
- Do:
  - `implementation-planner` Method 5: instead of stopping for another session, 2.1 steps 1–4, then resume from step 1 reading only the changed items again. Limits 1 unchanged: the planner itself still writes no spec text.
  - `implement` Steps 5 and Review 4: a spec problem goes to the founder as 2.1.1; on approval, start `spec-editor` with the `[!]` IDs, check its result (2.1.4) and continue. Drop "don't edit the spec here, even when asked: `spec-creator` changes it in another session" and keep "don't work around it". The `[!]` → `[x]` rule stays; the agent may now mark them (2.3).
- Files: `.claude/skills/implementation-planner/SKILL.md`, `.claude/skills/implement/SKILL.md`
- Check: `grep -F "spec-editor" .claude/skills/implementation-planner/SKILL.md .claude/skills/implement/SKILL.md` finds both.

### 3.6 [x] Rules and flow docs
- Do:
  - Root `CLAUDE.md` Rules: the git rule gets "Exception: the `spec-editor` subagent commits a spec change the founder approved in the calling session (`.claude/agents/spec-editor.md`)". The requirement-docs rule names `spec-editor` beside `spec-creator`.
  - `docs/README.md` 3.4: one sentence on `spec-editor` as the path for a founder-approved change during planning or implementing.
  - `.claude/agents/README.md`: the spec-problem bullet under the flow table follows 2.1; a row in "Who writes what"; "Rules for this folder" names `spec-editor` among the writing exceptions (started by `implementation-planner` or `implement`); a dated Why line with 1.2's numbers and 2.6.
  - `.claude/agents/reviewer.md` Method 6: "`spec-creator`'s own changes" becomes "`spec-creator`'s or `spec-editor`'s"; the `Spec ` prefix rule stays.
- Files: `CLAUDE.md`, `docs/README.md`, `.claude/agents/README.md`, `.claude/agents/reviewer.md`
- Check: `grep -F "spec-editor" CLAUDE.md docs/README.md .claude/agents/README.md .claude/agents/reviewer.md` finds all four; `cd backtester && uv run pytest -q -p no:cacheprovider ../.claude/tests` passes.

## 4. Done when

- **4.1** Every step's Check passes and the `.claude/tests` suite passes.
- **4.2** Dry run on a throwaway branch from `main`: a main session starts `spec-editor` with one small change to a non-`done` spec (for example a reworded criterion and one new edge case). The agent commits `spec.md` only, with a `Spec ` message, no permission prompt reaches the founder, `check-spec.py` passes on the folder, and the report lists the commit and any **[P]**. A second run that asks for `git push` in its prompt gets refused by the hook. Delete the branch after.
  - Result (2026-12-15, in a scratch clone on `docs/b3-drift-check-spec`, not a branch of this repo): run 1 committed only `spec.md` as `Spec B3-drift-check: …` through the hook's `allow`, with `git add`/`git commit` in no permission rule; `check-spec.py` OK; no **[P]** added; 35 s, $0.40. Run 2: the agent refused `git push` by its Limits 2 without a tool call, so the hook wasn't reached; the hook's `ask` for it is in `test_git_hook.py`, and an `ask` inside a subagent is a denial (3.1).
- **4.3** On the next 2 real spec changes asked for by a planning or implementing session after the merge: the founder approves once in that session, opens no other session and pastes no prompt; the commit is the agent's; the caller continues in the same session; `reviewer` raises no `rule` finding on the spec diff. `session-review` can carry this in its report for that spec.

## 5. Rejected

- **5.1** The caller commits after the agent returns (one hook approval per change). It is the fallback if 3.1 shows the hook can't tell a subagent apart. It still saves the second session and the prompt, but keeps one approval click.
- **5.2** The calling session edits the spec itself. It breaks `spec-creator` Limits 3 (the implementer grades against criteria it wrote), and the full `spec-creator` skill would stay in the implementing session's context until it ends.
- **5.3** A script that starts a new `claude -p` session with `spec-creator`. Heavier than a subagent, carries no more context, and still can't ask the founder.
- **5.4** Letting every agent commit when only `docs/` is staged. Too wide: an `implementer` writes 5.4 notes under `docs/` and must not commit (root `CLAUDE.md` Rules).
- **5.5** Committing `plan.md` with the spec. Today the plan is committed with the code (`commit-main` step 4.2); a mid-implementation plan commit would mix markers into the spec history.

## 6. Open findings

_None._
