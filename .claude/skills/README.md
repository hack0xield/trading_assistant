# Project skills

Skills checked into this repo. Claude Code loads each skill's `description` at startup and the body only when a task matches it. This table is the one place that says when a skill applies. `plan-spec`, plan steps and the `reviewer` all use it.

| Skill | What it does | Load when |
|---|---|---|
| [plan-spec](plan-spec/SKILL.md) | Writes one feature spec and its plan for stage items, checks them and stops | The founder asks to plan or spec a stage item, or to change a spec's scope |
| [implement-spec](implement-spec/SKILL.md) | Carries out a spec's plan: code, checks, review, fixes, result docs, then deletes the plan | The founder says to implement, continue or fix a spec; new session |
| [engineering-insights](engineering-insights/SKILL.md) | Records short findings in the right `INSIGHTS.md` (`backtester/`, `agents/` or root, by its Route step) and cleans the files up ([PRUNE.md](engineering-insights/PRUNE.md)) | After a confirmed finding, at the end of a code task; clean-up when a stage is done or a file passes 30 entries; or "remember this", "wrap up", "clean up insights" |
| [onion-architecture](onion-architecture/SKILL.md) | Project rules: layers, inward dependencies, ports only with two real implementations | Adding, moving or wiring code in `backtester/`; reviewing its structure |
| [codebase-design](codebase-design/SKILL.md) | Deep-module vocabulary: small interfaces, seams, testability | Creating or changing a module interface or a seam |
| [python-testing-patterns](python-testing-patterns/SKILL.md) | pytest fixtures, mocking, parametrization, TDD | Writing or changing tests |
| [uv](uv/SKILL.md) | Astral's guide to the uv package manager | Adding or removing dependencies, lockfile changes, running tools |
| [ruff](ruff/SKILL.md) | Astral's guide to the ruff linter and formatter | Lint or format failures, ruff config |
| [ty](ty/SKILL.md) | Astral's guide to the ty type checker | The project configures ty, or a step asks for type checks |
| [modern-python](modern-python/SKILL.md) | Project setup with uv, ruff, ty; `pyproject.toml`, PEP 723 scripts, prek | Creating a project skeleton, project config or a standalone script |
| [mcp-builder](mcp-builder/SKILL.md) | Building MCP servers (Python FastMCP), plus an evaluation harness in `scripts/` | MCP servers or tools |
| [comment-slop](comment-slop/SKILL.md) | Removes comments that restate code; keeps the ones that carry the why | The founder asks for a comment clean-up, or calls a comment useless or unclear |

## Notes on vendored skills

- **codebase-design**: where it says `GLOSSARY.md`, use `docs/glossary.md`. Skip `DESIGN-IT-TWICE.md` (3+ parallel subagents) unless the founder asks for it.
- **python-testing-patterns**: in `backtester`, the `onion-architecture` testing rules win: in-memory fakes at the ports, no `mock.patch` of internals.
- **comment-slop**: its `delete-comment` skill is not vendored here; ignore those references.
- **modern-python**: add only the tools the root `CLAUDE.md` stack or the spec names. ty, prek, Dependabot and the security tools it suggests need a spec item first.

## Third-party sources

Vendored copies, reviewed before adding. To update, re-download from the source and review the diff.

| Skill | Source | Commit |
|---|---|---|
| ruff, ty, uv | `astral-sh/claude-code-plugins` `plugins/astral/skills/` | 855418f |
| modern-python | `trailofbits/skills` `plugins/modern-python/skills/modern-python/` (hooks/shims not vendored) | 149d7b2 |
| codebase-design | `mattpocock/skills` `skills/engineering/codebase-design/` | d653911 |
| mcp-builder | `anthropics/skills` `skills/mcp-builder/` | e4bb5d9 |
| python-testing-patterns | `wshobson/agents` `plugins/python-development/skills/` | c96b5f6 |
| comment-slop | `dashed/claude-marketplace` `plugins/comment-slop/skills/comment-slop/` | 9697a12 |
