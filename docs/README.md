# Docs

## 1. Layout

| Path | Holds | ID prefix |
|---|---|---|
| `business/business-spec.md` | Product requirements for the assistant | `BIZ` |
| `business/backtester-spec.md` | Requirements for `backtester` | `BTS` |
| `business/glossary.md` | Product and domain terms | — |
| `dev/dev-plan.md` | Roadmap: projects, common rules, deploy, order of work, stage status | `DEV` |
| `dev/backtester-plan.md`, `dev/agents-plan.md` | Stages, their items and "Done when" | `B0.1`, `A0.1` |
| `dev/<stage-id>-<slug>.md` | Dev spec and plan for one stage item, written by the `planner` agent | file name + item |
| `decisions/NNNN-<slug>.md` | Decision records (ADRs) | `ADR-0001` |
| `dev/architecture.md` | Architecture overview: C4 context and container diagrams and the main runtime flows, in Mermaid. Written by the `doc-writer` agent ([ADR-0006](decisions/0006-docs-layout-architecture-guides.md)) | `ARCH` |
| `guides/<audience>-<slug>.md` | How-to guides for traders and admins, one task each. Written by the `doc-writer` agent | — |
| `../<project>/README.md` | Project overview, API, env vars, ops and runbook commands. Created with the project skeleton, then kept current by the `doc-writer` agent. API reference is generated from the OpenAPI schema (`B4.15`), not hand-written | — |
| `../promt.txt` | The founder's original brief, in Russian. Read-only. | — |

## 2. IDs

- **2.1** Items are numbered by section (3.1, 3.2…). Inside a doc, cite the bare number. From another doc, add the prefix: `BIZ-3.1`, `BTS-1.18`, `DEV-2.5`. Stage items (`B1.27`, `A0.2`) and ADRs (`ADR-0002`) are already unique.
- **2.2** IDs are stable from 2026-11-28. Never renumber. Add new items at the end of their section.
- **2.3** To remove an item, keep its ID and replace the text with `*Dropped YYYY-MM-DD.*`, plus the ADR if one decided it. A moved item becomes `*Moved to <ID>.*`

## 3. One source

- **3.1** Each requirement or rule is written in one doc. Other docs cite its ID instead of repeating it.
- **3.2** Business docs say what the product does and for whom. Dev docs say how and in what order.
- **3.3** `CLAUDE.md` may summarise a rule for agents. The doc it comes from stays the source.

## 4. Statuses

- **4.1** Stage (`dev-plan.md` §7): `not started` · `in progress` · `done` (deployed and running on the server) · `later`.
- **4.2** Dev spec: `draft` · `accepted` · `in progress` · `done`. Who sets each one: `.claude/agents/README.md`, "Plan file contract".
- **4.3** ADR: `proposed` · `accepted` · `superseded by ADR-NNNN` · `deprecated`.

## 5. Decisions

- **5.1** Write an ADR when a decision is hard to reverse, spans more than one module or project, or picks between real options (e.g. the A0.2 runtime gate). Skip it when a spec item already says everything.
- **5.2** One file per decision, `decisions/NNNN-<slug>.md`, copied from [0000-template.md](decisions/0000-template.md). The number is the highest so far plus one.
- **5.3** Never rewrite an accepted ADR. A changed decision gets a new ADR, and the old one's status becomes `superseded by ADR-NNNN`.
- **5.4** Specs state the result as items. The ADR holds the context, options and consequences that specs leave out.

## 6. Flow

- **6.1** Founder brief → requirement items (`BIZ`, `BTS`) → stage item with "Done when" → dev spec by the `planner` (`draft` → `accepted`) → `implementer` → deploy → stage status `done`.
- **6.2** A spike is a short experiment that answers one question before building (B0, A0). If its result decides something, write an ADR. Otherwise record it in `INSIGHTS.md`.
- **6.3** Engineering findings go in `INSIGHTS.md`, not in specs.
- **6.4** After the `implementer` and the reviews finish, the `doc-writer` updates the docs that §1 maps to the change. The API reference comes from the OpenAPI schema (`B4.15`).
