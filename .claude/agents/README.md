# Project subagents

The agent files are the source of truth. This page shows only who does what. Why the setup looks like this: [ADR-0007](../../docs/decisions/0007-simplified-agent-workflow.md).

## Flow per dev spec

1. **Plan** (main session): read the stage item, ask the founder all open questions in one batch, then write the dev spec from `docs/dev/dev-spec-template.md` (`docs/README.md` §7) and list it in the stage's row in `docs/dev/dev-plan.md` §7. When the founder says to implement it, the main session creates its branch and sets the stage to `in progress` if it isn't yet.
2. **Implement**: the main session does small specs. For big ones it hands the spec path to `implementer`. If the report has "Needs a spec change" or a `[!]` step, the main session takes it to the founder, edits the spec in place once approved (`docs/README.md` 7.3), and hands it back.
3. **Checks**: lint, `lint-imports`, the full test suite (commands in the project's CLAUDE.md). The `implementer` runs them in its Verify step; for a small spec, the main session does.
4. **Review**: run `reviewer` with the spec path. Use `model: opus` for the last spec of a stage. The reviewer writes blocking findings into the spec's Open findings (`docs/README.md` 7.8); to send the work back, hand the same spec path to step 2. After 2 rounds with blocking findings, stop and ask the founder (`docs/README.md` 7.7). The main session fixes the non-blocking findings it agrees with, and tells the founder about the rest.
5. **Docs and done**: when a review has no blocking findings, the `reviewer` updates the result docs in the same run (`docs/README.md` 3.5). The main session sets the spec to `done` and resets its Open findings to `_None._` (`docs/README.md` 4.2, 7.8).
6. **Ship**: after each spec, the founder commits and merges. After a stage's last spec, the founder runs `./deploy.sh server`; the main session checks the stage's "Done when" on the server (`./status.sh server` and the checks it names), cleans up `INSIGHTS.md` with `engineering-insights`, and sets the stage to `done` in `docs/dev/dev-plan.md` §7 (`docs/README.md` 4.1).
7. **Reopen**: when a `done` spec turns out broken (a later review, the server check, the founder), the main session sets it back to `in progress`, adds the problem to its Open findings, sets the stage back to `in progress` if it was `done`, and goes to step 2. The 2-round count starts again.

`researcher` can be called at any step.

## Agents

| Agent | Does | Model | Writes |
|---|---|---|---|
| [researcher](researcher.md) | Answers a question from the repo or the web, with evidence | `sonnet` | nothing |
| [implementer](implementer.md) | Carries out a spec the founder said to implement, or fixes its open findings | `sonnet` | code, tests, `INSIGHTS.md`, docs its spec's `Files` lists (e.g. a skeleton's `CLAUDE.md`, `README.md`), its spec's `Status:` and `Dirty before start:` lines and markers |
| [reviewer](reviewer.md) | Checks spec criteria, architecture rules, test gaps and slop comments in a fresh context, then updates the result docs if nothing blocks | `sonnet` (`opus` at stage end) | its spec's Open findings; result docs: `docs/dev/architecture.md`, `docs/guides/`, project READMEs |

## Rules for this folder

- Each agent's limits come from its `tools` list and its prompt. Repo-wide limits are `permissions.deny` in `.claude/settings.json`. There are no per-role guard hooks; the one `PreToolUse` hook asks for approval before any git write.
- Agents run read-only git only. The main session creates branches; it commits, merges and pushes only when the founder asks (CLAUDE.md).
- Prompts don't restate CLAUDE.md, specs or skills. Subagents load CLAUDE.md themselves; skills are listed in `.claude/skills/README.md`.
- Subagents never edit requirement docs (`docs/README.md` 3.4); they propose changes in their report.
- Agents don't spawn agents. The main session passes reports on.
- To add an agent, first show that the main session or an existing agent can't do the job. Then add one row here.
