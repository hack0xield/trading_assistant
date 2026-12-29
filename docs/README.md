# Docs

The architectural specification of Trading Assistant v2, an AI assistant for prop-firm traders: what the product does, how it is built, and the spec of each feature. Start with [product.md](product.md), [architecture.md](architecture.md) and [roadmap.md](roadmap.md).

The rules for writing docs and specs are the `sdd` plugin's [`docs/conventions.md`](https://github.com/hack0xield/claude-sdd-marketplace/blob/main/plugins/sdd/docs/conventions.md), cited as `conventions <n.n>`; this repo's settings for them are in [`.claude/sdd-overlay.md`](../.claude/sdd-overlay.md). Older docs that cite `docs/README.md <n.n>` mean `conventions <n.n>` for sections 2–8 and `overlay <n.n>` for section 9.

## 1. Layout

`docs/` is the architectural specification: what the product does and its overall structure. A feature gets a permanent spec (what and why) and a temporary plan (how), both under `specs/`.

| Path | Holds | IDs |
|---|---|---|
| `product.md` | What the assistant does and for whom | `BIZ` |
| `product-backtester.md` | What `backtester` does and for whom | `BTS` |
| `glossary.md` | Product and domain terms | — |
| `assistant-features.md` | Overview of `assistant` as built: features on request, every message it writes first and its trigger, test recipes, model spending map. Cites the specs, restates none | — |
| `architecture.md` | Overall structure: projects and module boundaries, contracts, data flow, tech stack, deploy, invariants. Diagrams in Mermaid | `ARCH` |
| `roadmap.md` | Order of work and stage status | `DEV` |
| `roadmap-backtester.md`, `roadmap-assistant.md` | Stages, their items and "Done when" | `B0.1`, `A0.1` |
| `specs/<project>/main-spec.md` | How one project (`backtester`, `assistant`) is built: concepts, module map, decisions and the building blocks that become its feature specs. Permanent | `D-1` |
| `specs/<project>/<stage-id>-<slug>/spec.md` | Feature spec for one stage item or a tight group (conventions §7). Permanent | `AC-1`, `D-1` |
| `specs/<project>/<stage-id>-<slug>/plan.md` | Implementation plan for that spec (conventions §8). Temporary: deleted when the spec is `done` | — |
| `specs/agent-workflow/<slug>/` | One piece of repo tooling work (conventions 6.4): a temporary `plan.md`, and a permanent `spec.md` when the founder asks for one | `AC-1`, `D-1` |
| `strategies/<type>/` | The founder's strategy descriptions, one folder per strategy type: `README.md` and the verbatim `source/` files (read-only). Conventions: [strategies/README.md](strategies/README.md) | — |
| `specs/<project>/bugs/bugs_<YYYY-MM-DD>.md` | Bugs found in use in one project on one day, not yet fixed, until each moves to a B6 item or a spec fix | — |
| `guides/<slug>.md` | How-to guides, one task each. Result doc (conventions 3.5) | — |
| `../<project>/README.md` | Project overview, API, env vars, ops and runbook commands. Result doc (conventions 3.5). API reference is generated from the OpenAPI schema (B4.15), not hand-written | — |
| `original_context/promt.txt` | The founder's original brief, in Russian. Read-only | — |
| `../INSIGHTS.md`, `../<project>/INSIGHTS.md` | Engineering findings (conventions 3.6) | — |

- **1.1** IDs and extra docs. Prefixes: `BIZ` (`product.md`), `BTS` (`product-backtester.md`), `ARCH`, `DEV` (`roadmap.md`, whose §7 is the stage status table). Stage items are `B<n>.<m>` (`roadmap-backtester.md`) and `A<n>.<m>` (`roadmap-assistant.md`); the spikes are B0 and A0 (conventions 5.6, 6.2). IDs are stable from 2026-11-28. The extra doc kinds are the strategy descriptions, the bug lists and the founder's brief (the table above). A fix spec for bugs found in use is a folder directly under its project, `specs/<project>/<slug>-<date>/` (`backtester/main-spec` 8.8).
