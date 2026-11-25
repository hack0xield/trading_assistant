# Project skills

Skills checked into this repo. Claude Code loads each skill's `description` at startup and the body only when a task matches it.

| Skill | What it does | Triggers |
|---|---|---|
| [engineering-insights](engineering-insights/SKILL.md) | Appends confirmed, non-obvious findings to the nearest `INSIGHTS.md` (root, `backtester/`, `agents/`) | Automatically after a confirmed finding or at the end of a code task; or "remember this", "note that", "add an insight", "wrap up" |
| [ruff](ruff/SKILL.md), [ty](ty/SKILL.md), [uv](uv/SKILL.md) | Astral's guides for the ruff linter/formatter, ty type checker, uv package manager | Linting, type checking, dependency and project commands |
| [modern-python](modern-python/SKILL.md) | Project setup with uv, ruff, ty; `pyproject.toml`, PEP 723 scripts, prek | Creating projects or scripts, configuring tooling |
| [codebase-design](codebase-design/SKILL.md) | Deep-module vocabulary: small interfaces, seams, testability | Designing or improving a module's interface |
| [python-testing-patterns](python-testing-patterns/SKILL.md) | pytest fixtures, mocking, parametrization, TDD | Writing or organizing tests |
| [mcp-builder](mcp-builder/SKILL.md) | Building MCP servers (Python FastMCP), plus an evaluation harness in `scripts/` | Building the `backtester` MCP |
| [onion-architecture](onion-architecture/SKILL.md) | Project rules: layers, inward dependencies, ports only with two real implementations | Adding or moving code in `backtester/`, designing modules, wiring, reviewing structure |
| [comment-slop](comment-slop/SKILL.md) | Removes comments that restate code; keeps the ones that carry the why | Auditing comments/docstrings, before review |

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
