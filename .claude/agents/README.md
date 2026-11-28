# Project subagents

The agent files are the source of truth. This page shows only who does what. Why the setup looks like this: [ADR-0007](../../docs/decisions/0007-simplified-agent-workflow.md).

## Flow per dev spec

1. **Plan** (main session): read the stage item, ask the founder all open questions in one batch, then write the dev spec from `docs/dev/dev-spec-template.md` (`docs/README.md` §7). The founder sets it to `accepted`.
2. **Implement**: the main session does small specs. For big ones it hands the spec path to `implementer`.
3. **Checks**: lint, `lint-imports`, the full test suite (commands in the project's CLAUDE.md).
4. **Review**: run `reviewer` once with the spec path and scope. Use `model: opus` for the last spec of a stage. Blocking findings go back to step 2. After 2 rounds with blocking findings, stop and ask the founder (`docs/README.md` 7.7).
5. **Docs**: when a review has no blocking findings, the `reviewer` updates the result docs in the same run (`docs/README.md` 3.5). The spec's last step updates `INSIGHTS.md`.
6. **Ship**: the founder commits and runs `./deploy.sh server`.

`researcher` can be called at any step.

## Agents

| Agent | Does | Model | Writes |
|---|---|---|---|
| [researcher](researcher.md) | Answers a question from the repo or the web, with evidence | `sonnet` | nothing |
| [implementer](implementer.md) | Carries out an accepted spec, or fixes a review's findings | `sonnet` | code, tests, its spec's status and step markers |
| [reviewer](reviewer.md) | Checks spec criteria, architecture rules and test gaps in a fresh context, then updates the result docs if nothing blocks | `sonnet` (`opus` at stage end) | result docs only: `docs/dev/architecture.md`, `docs/guides/`, project READMEs |

## Rules for this folder

- Each agent's limits come from its `tools` list and its prompt. Repo-wide limits are `permissions.deny` in `.claude/settings.json`; there is no guard hook.
- Prompts don't restate CLAUDE.md, specs or skills. Subagents load CLAUDE.md themselves; skills are listed in `.claude/skills/README.md`.
- Subagents never edit requirement docs (`docs/README.md` 3.4); they propose changes in their report.
- Agents don't spawn agents. The main session passes reports on.
- To add an agent, first show that the main session or an existing agent can't do the job. Then add one row here.
