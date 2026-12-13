# Project skills

Skills checked into this repo. Claude Code loads each skill's `description` at startup and the body only when a task matches it. These tables are the one place that says when a skill applies. `spec-creator`, `implementation-planner`, plan steps, `reviewer` and `code-reviewer` all use them.

Claude Code finds skills only one folder deep (`.claude/skills/<name>/SKILL.md`), so the groups live here, not in subfolders.

## Flow

Skills that run the feature-spec flow (`.claude/agents/README.md`).

| Skill | What it does | Load when |
|---|---|---|
| [spec-creator](spec-creator/SKILL.md) | Interviews the founder in six categories and writes one feature spec: EARS criteria, input provenance, untrusted inputs; checks it and stops | The founder asks to spec or define a stage item, or to change a spec's scope or requirements |
| [implementation-planner](implementation-planner/SKILL.md) | Reviews a spec's requirements, asks what is unclear, recommends improvements, asks about parallel steps only when they are worth it, writes the plan, checks it and stops; no spec work | The founder says to plan a spec ("plan it"), or a spec in progress changed and its plan must follow |
| [implement](implement/SKILL.md) | Carries out a spec's plan: code, checks, review, fixes, result docs, then deletes the plan | The founder says to implement, continue or fix a spec; new session |
| [session-review](session-review/SKILL.md) | Measures a finished implement run from its transcripts (`session_metrics.py`): time, tokens and cost per agent, agent quality, workflow issues, against earlier runs (`baselines.md`) and open tooling targets; writes a report with proposals | The founder asks to review or measure an implement run, or whether a tooling change paid off; new session after implement's Finish |
| [engineering-insights](engineering-insights/SKILL.md) | Records short findings in the right `INSIGHTS.md` (`backtester/`, `agents/` or root, by its Route step) and cleans the files up ([PRUNE.md](engineering-insights/PRUNE.md)) | After a confirmed finding, at the end of a code task; clean-up when a stage is done or a file passes 30 entries; or "remember this", "wrap up", "clean up insights" |

## Project rules

Rules the model can't know from anywhere else. A plan step names each one that matches its work.

| Skill | What it does | Load when |
|---|---|---|
| [onion-architecture](onion-architecture/SKILL.md) | Project rules: layers, inward dependencies, ports only with two real implementations, how core code is tested | Adding, moving or wiring code in `backtester/`, or testing it; reviewing its structure |
| [strategy-type](strategy-type/SKILL.md) | Adding a strategy type: `bt new-type`, the catalogue of shared parts (indicators, filters, sizing, exits), parameter metadata, version bump and golden result | Adding or changing a strategy type in `backtester/`, or building on the shared parts |
| [react-spa](react-spa/SKILL.md) | Web UI rules: stack, folders, API client generated from OpenAPI, chart and live-update patterns, tests, serving and deploy | Adding or changing code in `backtester/web/`, the FastAPI code that serves it, or an endpoint the UI calls |
| [deploy-ops](deploy-ops/SKILL.md) | Deploy and run rules: one compose file per project, SHA-tagged images over Docker contexts, `deploy.sh` steps, restart and health settings, the MT5 container, ports and secrets, backups, rollback, server bootstrap; copy-ready shapes in [TEMPLATES.md](deploy-ops/TEMPLATES.md) | Writing or changing Dockerfiles, compose files, the deploy and ops scripts or the bootstrap; specifying or planning a deploy item (B0.7, A0.6, B1.30, B5.4); a failed deploy or a service down on a target |
| [ui-design](ui-design/SKILL.md) | How the UI looks and how its design is made: domain design rules, the Design artifact in Claude, `backtester/web/DESIGN.md`, building screens that match it | Designing or restyling a screen; specifying or planning a spec with UI; building a screen in `backtester/web/` |
| [design-sync](design-sync/SKILL.md) | Copies the approved Design canvas into `backtester/web/design/canvas/` and renders one PNG per artboard to `design/screens/` with a local stand-in for the canvas runtime | The founder approved a canvas change or asks to sync the design screens; an artboard renders wrong |

## References

Generic guides to tools and practices the model mostly knows. A plan step names one only when the step's main work is that skill's subject; running the tool, or writing ordinary code and tests with it, doesn't count. Why: a loaded skill stays in the session's context until the session ends, and every later turn re-sends it (2026-12-04).

| Skill | What it does | Load when |
|---|---|---|
| [codebase-design](codebase-design/SKILL.md) | Deep-module vocabulary: small interfaces, seams, testability | The step designs a new module interface or seam, not one that only uses an existing one |
| [python-testing-patterns](python-testing-patterns/SKILL.md) | pytest fixtures, mocking, parametrization, TDD | A test needs more than plain pytest functions, fixtures and `parametrize`: async code, time, property-based tests, a fixture shared across many files |
| [uv](uv/SKILL.md) | Astral's guide to the uv package manager | Adding or removing dependencies; uv settings in `pyproject.toml` |
| [ruff](ruff/SKILL.md) | Astral's guide to the ruff linter and formatter | Changing the ruff config |
| [ty](ty/SKILL.md) | Astral's guide to the ty type checker | The project configures ty, or a step asks for type checks |
| [modern-python](modern-python/SKILL.md) | Project setup with uv, ruff, ty; `pyproject.toml`, PEP 723 scripts, prek | Creating a project or a standalone script, or changing a project's tooling config or layout; it covers the uv commands, so leave `uv` off that step |
| [mcp-builder](mcp-builder/SKILL.md) | Building MCP servers (Python FastMCP), plus an evaluation harness in `scripts/` | Building or changing an MCP server or its tools |
| [lightweight-charts](lightweight-charts/SKILL.md) | TradingView's guide to Lightweight Charts v5: series, scales, panes, markers, realtime updates, wrappers | The step builds or changes the chart |
| [lightweight-charts-plugin-authoring](lightweight-charts-plugin-authoring/SKILL.md) | Custom series and primitives: zones, bands, anything drawn on the chart canvas | The step draws something the built-in series, markers and price lines can't |
| [shadcn](shadcn/SKILL.md) | Official shadcn/ui guide: CLI, composition, forms, styling, theming from a `DESIGN.md` | Setting up the UI kit, adding components, or applying `DESIGN.md` to the theme |
| [react-best-practices](react-best-practices/SKILL.md) | Vercel's React performance rules: re-renders, bundle size, rendering | The step's main work is UI performance: the live view, the long-run chart, large tables |
| [web-design-guidelines](web-design-guidelines/SKILL.md) | Vercel's Web Interface Guidelines (accessibility, focus, forms, typography, mobile) as a `file:line` review | A step that built or changed a screen, before it reports |
| [comment-slop](comment-slop/SKILL.md) | Removes comments that restate code; keeps the ones that carry the why | The founder asks for a comment clean-up, or calls a comment useless or unclear |

## Notes on vendored skills

- **codebase-design**: where it says `GLOSSARY.md`, use `docs/glossary.md`. Skip `DESIGN-IT-TWICE.md` (3+ parallel subagents) unless the founder asks for it.
- **python-testing-patterns**: in `backtester`, the `onion-architecture` testing rules win: in-memory fakes at the ports, no `mock.patch` of internals.
- **comment-slop**: its `delete-comment` skill is not vendored here; ignore those references.
- **lightweight-charts**: skip the Next.js and plain-HTML recipes; the UI is a Vite SPA.
- **react-best-practices**: the UI is a Vite SPA with no server rendering, so skip the `server-*` rules and Next.js-only advice (`next/dynamic` → `React.lazy`, SWR → TanStack Query). `AGENTS.md`, a compiled copy of `rules/`, is not vendored. Its frontmatter name is `vercel-react-best-practices`.
- **shadcn**: local change: its load-time `npx shadcn@latest info --json` ran at the repo root, so it became an instruction with `--cwd backtester/web`. `evals/`, `agents/` and the PNG assets are not vendored. Skip `rules/chat.md` (no chat UI). Its design-system flow scaffolds a new app; here it applies to the existing `backtester/web` (`ui-design`).
- **web-design-guidelines**: the rules are pinned in `references/command.md`, with the SHA-256 in its `SKILL.md`; to update, follow that file's "Updating" section.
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
| lightweight-charts, lightweight-charts-plugin-authoring | `tradingview/lightweight-charts` `.github/skills/` | 5d84360 |
| shadcn | `shadcn-ui/ui` `skills/shadcn/` | 28ec0d7 |
| react-best-practices, web-design-guidelines | `vercel-labs/agent-skills` `skills/` (rules from `vercel-labs/web-interface-guidelines` 434b7f9) | 5a37a63 |
