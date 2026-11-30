# Docs

## 1. Layout

| Path | Holds | ID prefix |
|---|---|---|
| `business/business-spec.md` | Product requirements for the assistant | `BIZ` |
| `business/backtester-spec.md` | Requirements for `backtester` | `BTS` |
| `business/glossary.md` | Product and domain terms | — |
| `dev/dev-plan.md` | Roadmap: projects, common rules, deploy, order of work, stage status | `DEV` |
| `dev/backtester-plan.md`, `dev/agents-plan.md` | Stages, their items and "Done when" | `B0.1`, `A0.1` |
| `dev/<stage-id>-<slug>.md` | Dev spec and plan for one stage item, from [dev-spec-template.md](dev/dev-spec-template.md) (§7) | file name + item |
| `decisions/NNNN-<slug>.md` | Decision records (ADRs) | `ADR-0001` |
| `dev/architecture.md` | Architecture overview: C4 context and container diagrams and the main runtime flows, in Mermaid ([ADR-0006](decisions/0006-docs-layout-architecture-guides.md)). Result doc (3.5) | `ARCH` |
| `guides/<audience>-<slug>.md` | How-to guides for traders and admins, one task each. Result doc (3.5) | — |
| `../<project>/README.md` | Project overview, API, env vars, ops and runbook commands. Created with the project skeleton, then a result doc (3.5). API reference is generated from the OpenAPI schema (`B4.15`), not hand-written | — |
| `original_context/promt.txt` | The founder's original brief, in Russian. Read-only. | — |
| `../INSIGHTS.md`, `../<project>/INSIGHTS.md` | Engineering findings (3.6, 6.3) | — |

## 2. IDs

- **2.1** Items are numbered by section (3.1, 3.2…). Inside a doc, cite the bare number. From another doc, add the prefix: `BIZ-3.1`, `BTS-1.18`, `DEV-2.5`. Stage items (`B1.27`, `A0.2`) and ADRs (`ADR-0002`) are already unique.
- **2.2** IDs are stable from 2026-11-28. Never renumber. Add new items at the end of their section.
- **2.3** To remove an item, keep its ID and replace the text with `*Dropped YYYY-MM-DD.*`, plus the ADR if one decided it. A moved item becomes `*Moved to <ID>.*`

## 3. One source

- **3.1** Each requirement or rule is written in one doc. Other docs cite its ID instead of repeating it.
- **3.2** Business docs say what the product does and for whom. Dev docs say how and in what order.
- **3.3** `CLAUDE.md` may summarise a rule for agents. The doc it comes from stays the source.
- **3.4** Requirement docs (`business/`, `decisions/`, `dev/dev-plan.md`, the project plans, dev specs) change only when the founder asks. Subagents never edit them; they propose changes in their report. When the founder asks for a spec, `plan-spec` writes it and lists it in `dev-plan.md` §7. When the founder says implement, `implement-spec` sets the spec's `Status:` line, markers and Open findings (7.8) and its stage's status (4.1–4.2).
- **3.5** Result docs (`dev/architecture.md`, `guides/`, project READMEs) describe what is built. `implement-spec` updates them once a review has no blocking findings. Exception: a skeleton spec's `Files` may list a new project `README.md`, created in that spec's steps.
- **3.6** `INSIGHTS.md` files are neither requirement nor result docs. The main session, including one running `implement-spec`, adds and edits entries with the `engineering-insights` skill. Subagents pass findings on in their report. Pruning and promoting entries needs the founder's approval.

## 4. Statuses

- **4.1** Stage (`dev-plan.md` §7): `not started` · `in progress` (set by `implement-spec` when work on the stage's first spec starts) · `done` (deployed and running on the server) · `later`.
- **4.2** Dev spec: `draft` (written) · `in progress` (set when work starts; the founder telling Claude to implement the spec is the acceptance) · `done` (code done: all acceptance criteria pass, the review has no blocking findings and every Open findings item is `[x]` or `[-]`; set by `implement-spec`). A `done` spec found broken later goes back to `in progress`, with the problem in Open findings; if its stage was `done`, the stage goes back to `in progress` too.
- **4.3** ADR: `proposed` · `accepted` · `accepted, amended by ADR-NNNN (<what changed>)` (the decision stands, some consequences changed) · `superseded by ADR-NNNN` (the decision was replaced) · `deprecated`.

## 5. Decisions

- **5.1** Write an ADR when a decision is hard to reverse, spans more than one module or project, or picks between real options (e.g. the A0.2 runtime gate). Skip it when a spec item already says everything.
- **5.2** One file per decision, `decisions/NNNN-<slug>.md`, copied from [0000-template.md](decisions/0000-template.md). The number is the highest so far plus one.
- **5.3** Never rewrite an accepted ADR. A changed decision gets a new ADR, whose `Supersedes:` or `Amends:` line names the old one and whose Consequences say what it replaces. In the same change, the old ADR's status becomes `superseded by ADR-NNNN`, or `accepted, amended by ADR-NNNN (…)` if only part of it changed. The metadata lines (`Status`, `Supersedes`, `Amends`) are the only edits allowed to an accepted ADR, plus marking a dead link in `Related` as removed.
- **5.4** Specs state the result as items. The ADR holds the context, options and consequences that specs leave out.
- **5.5** `.claude/hooks/check-adrs.py` checks 5.3 both ways. A hook runs it after every write to `decisions/`; run it by hand after editing ADRs outside Claude Code.

## 6. Flow

- **6.1** Founder brief → requirement items (`BIZ`, `BTS`) → stage item with "Done when" → dev spec → spec check → founder says implement → implementation → checks → review → result docs → founder merges → deploy → stage status `done`. Who does each step: `.claude/agents/README.md`.
- **6.2** A spike is a short experiment that answers one question before building (B0, A0). If its result decides something, write an ADR. Otherwise record it in `INSIGHTS.md`.
- **6.3** Engineering findings go in `INSIGHTS.md`, not in specs. Rules and pruning: the `engineering-insights` skill.
- **6.4** *Moved to 3.5 and §1.*
- **6.5** Repo tooling (`.claude/`, scripts for agents) needs no dev spec and no stage row. Record a significant tooling decision as an ADR.

## 7. Dev specs

- **7.1** Copy [dev/dev-spec-template.md](dev/dev-spec-template.md). One spec per stage item or tight group of items.
- **7.2** At most 8 steps. A bigger item gets split into two specs.
- **7.3** The spec describes the target, not the history. Fixes found in review change code, not the spec's steps (they pass through Open findings, 7.8); a real scope change edits the affected steps in place.
- **7.4** Each `Check` runs behaviour (tests, the CLI, a script) and passes or fails. Use `grep -F` for literal text. No Check that a later step in the same spec will break.
- **7.5** Open questions go to the founder in one batch before work starts. An unconfirmed choice stays a **[P]** item; saying implement accepts the **[P]** items. A blocking question with no **[P]** answer is asked first.
- **7.6** Result docs and `INSIGHTS.md` are not spec steps; `implement-spec` updates them once nothing blocks (3.5, 3.6).
- **7.7** After 2 review rounds that still find blocking issues, stop and ask the founder.
- **7.8** Open findings (the spec's last section) is the to-do list for sending work back. Items are `- [ ] R<round>.<n> <kind>: <what is not met> — <location>`. `implement-spec` appends the reviewer's blocking findings each round and fixes the `[ ]` items first. It may reject a finding about the code with `[-]` and a written reason, but not a missing or unmet requirement. The main session adds items as round 0 (`R0.<n>`) when a `done` spec is reopened, or for a non-blocking finding the founder wants fixed. When the spec is set to `done`, the section is reset to its `[-]` items, or `_None._`; git keeps the history, and nothing else cites these IDs.
- **7.9** Every ID on the `Stage:` line, and every BTS/BIZ item those stage items cite, is in a criterion's `(covers …)` or in an Out entry with a reason. `.claude/hooks/check-spec.py <spec>` checks this, 7.2, the sections and that cited IDs exist; citing an ID covers its sub-items. `--coverage` lists BTS/BIZ items no stage item cites (those in a project plan's "Not planned" section are labelled so), `--stage B1` the stage's items no `done` spec covers.
