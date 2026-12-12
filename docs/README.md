# Docs

## 1. Layout

`docs/` is the architectural specification: what the product does and its overall structure. A feature gets a permanent spec (what and why) and a temporary plan (how), both under `specs/`.

| Path | Holds | IDs |
|---|---|---|
| `product.md` | What the assistant does and for whom | `BIZ` |
| `product-backtester.md` | What `backtester` does and for whom | `BTS` |
| `glossary.md` | Product and domain terms | — |
| `architecture.md` | Overall structure: projects and module boundaries, contracts, data flow, tech stack, deploy, invariants. Diagrams in Mermaid | `ARCH` |
| `roadmap.md` | Order of work and stage status | `DEV` |
| `roadmap-backtester.md`, `roadmap-agents.md` | Stages, their items and "Done when" | `B0.1`, `A0.1` |
| `specs/<project>/main-spec.md` | How one project (`backtester`, `agents`) is built: concepts, module map, decisions and the building blocks that become its feature specs. Permanent | `D-1` |
| `specs/<project>/<stage-id>-<slug>/spec.md` | Feature spec for one stage item or a tight group (§7). Permanent | `AC-1`, `D-1` |
| `specs/<project>/<stage-id>-<slug>/plan.md` | Implementation plan for that spec (§8). Temporary: deleted when the spec is `done` | — |
| `specs/agent-workflow/<slug>/` | One piece of repo tooling work (6.4): a temporary `plan.md`, and a permanent `spec.md` when the founder asks for one | `AC-1`, `D-1` |
| `specs/_template/` | Templates for `spec.md` and `plan.md` | — |
| `strategies/<type>/` | The founder's strategy descriptions, one folder per strategy type: `README.md` and the verbatim `source/` files (read-only). Conventions: [strategies/README.md](strategies/README.md) | — |
| `guides/<slug>.md` | How-to guides, one task each. Result doc (3.5) | — |
| `../<project>/README.md` | Project overview, API, env vars, ops and runbook commands. Result doc (3.5). API reference is generated from the OpenAPI schema (B4.15), not hand-written | — |
| `original_context/promt.txt` | The founder's original brief, in Russian. Read-only | — |
| `../INSIGHTS.md`, `../<project>/INSIGHTS.md` | Engineering findings (3.6) | — |

## 2. IDs

- **2.1** Items are numbered by section (3.1, 3.2…). Inside a doc, cite the bare number. From another doc, add the prefix: `BIZ-3.1`, `BTS-1.18`, `ARCH-3.1`, `DEV-7.1`. Stage items (`B1.27`, `A0.2`) are already unique. Spec items are cited with the spec's folder name: `B0-onion-layout AC-2`, `B0-onion-layout D-1`; a project's main spec with its path under `specs/`: `backtester/main-spec D-2`. Nothing cites a plan item, because plans are deleted.
- **2.2** IDs are stable from 2026-11-28. Never renumber. Add new items at the end of their section.
- **2.3** To remove an item, keep its ID and replace the text with `*Dropped YYYY-MM-DD.*`, plus the spec decision if one decided it. A moved item becomes `*Moved to <ID>.*`

## 3. One source

- **3.1** Each requirement, rule or decision is written in one doc. Other docs cite its ID instead of repeating it.
- **3.2** The product docs say what the product does and for whom. `architecture.md` says how the whole is built. A spec says what one feature does and why. A plan says how to build it and in what order.
- **3.3** `architecture.md` holds only what shapes the whole: module boundaries, contracts, data flow, tech stack and invariants. A feature detail goes there only if it changes one of these.
- **3.4** Requirement docs (the product docs, `glossary.md`, `architecture.md`, the roadmaps, `spec.md` files) change only when the founder asks. Subagents never edit them; they propose changes in their report. When the founder asks for a spec, `spec-creator` writes its `spec.md` and lists it in `roadmap.md` §7. When the founder says plan it, `implementation-planner` reviews the spec's requirements, writes its `plan.md` and sets the spec to `approved`; it never changes the spec's content. When the founder says implement, `implement` sets the spec's `Status:` line, works through the plan (markers and Open findings, 8.7), sets its stage's status (4.1–4.2), applies the `architecture.md` changes the spec's decisions call for (5.3) and deletes the plan when done.
- **3.5** Result docs (`guides/`, project READMEs) describe what is built. `implement` updates them once a review has no blocking findings. Exception: a skeleton plan's `Files` may list a new project `README.md`, created in that plan's steps. A project README is for running and operating the project: layout, services, env vars, commands, deploy and ops, and one line per feature linking its spec. It never restates criteria, outputs or error texts: those stay in the spec. `check-spec.py` refuses to pass a done spec while its project README is over 25 KB.
- **3.6** `INSIGHTS.md` files are neither requirement nor result docs. The main session, including one running `implement`, adds and edits entries with the `engineering-insights` skill. Subagents pass findings on in their report. Pruning and promoting entries needs the founder's approval.
- **3.7** `CLAUDE.md` may summarise a rule for agents. The doc it comes from stays the source.

## 4. Statuses

- **4.1** Stage (`roadmap.md` §7): `not started` · `in progress` (set by `implement` when work on the stage's first spec starts) · `done` (deployed and running on the server) · `later`.
- **4.2** Spec: `draft` (spec written) · `approved` (set by `implementation-planner`, which writes the plan; the founder telling Claude to plan the spec is the acceptance of the spec) · `in progress` (set when work starts; the founder telling Claude to implement the spec is the acceptance of the plan) · `done` (code done: every acceptance criterion passes, the review has no blocking findings, and the plan is deleted; set by `implement`). A `done` spec found broken later goes back to `in progress` with a new plan (8.8); if its stage was `done`, the stage goes back to `in progress` too.

## 5. Decisions

- **5.1** Record a decision when it is hard to reverse, spans more than one module or project, or picks between real options (e.g. the A0.2 runtime gate). Skip it when an acceptance criterion or an `architecture.md` item already says everything.
- **5.2** A feature's decisions go in its `spec.md` Decisions section as `**D-n**`: the decision, why, and the options rejected. Never in `plan.md`, which is deleted. Technical choices the code itself shows (versions, config values) stay in the plan.
- **5.3** A decision that changes the overall structure (3.3) also changes `architecture.md`. `implement` applies the change once the review has no blocking findings, and the `ARCH` item cites the decision (`B1-data-cache D-2`).
- **5.4** Never rewrite a decision in a `done` spec. A changed decision gets a new `D-n` in the spec that changes it, which names the old one. In the same change, append `*Replaced by <spec> D-n, YYYY-MM-DD.*` to the old one, name it on the new spec's `Supersedes:` line, and update `architecture.md`. The same goes for any other item of a `done` spec that a later spec changes (an acceptance criterion, an input): its text stays, and a note after it says what changed and which spec item changed it, e.g. `*Changed after this spec was done, by <spec> AC-n (D-n), YYYY-MM-DD: <what>.*`. The old spec's header gets one line, `- Changed later: <spec> (YYYY-MM-DD, after this spec was done): <which items>`. Why: old specs stay true to the system, and it stays clear the change came later (founder, 2026-12-07).
- **5.5** Decisions about doc conventions and repo tooling live as rules where they apply (this file, `.claude/`), each with a one-line why.
- **5.6** A spike (B0, A0) that decides something records it in its spec's Decisions. Facts it measures (a broker's time rule, how deep history goes) go in `INSIGHTS.md` and in the config files code reads them from, such as a broker profile; the spec names where, and `implement` writes them (`B0-mt5-bridge` D-7).

## 6. Flow

- **6.1** Founder brief → product items (`BIZ`, `BTS`) → stage item with "Done when" → interview and `spec.md` → spec check → founder says commit, spec committed → founder says plan it → `plan.md` → founder says implement → implementation → checks → review → result docs, `architecture.md`, plan deleted → founder merges → deploy → stage status `done`. Who does each step: `.claude/agents/README.md`.
- **6.2** A spike is a short experiment that answers one question before building (B0, A0). See 5.6.
- **6.3** Engineering findings go in `INSIGHTS.md`, not in specs. Rules and pruning: the `engineering-insights` skill.
- **6.4** Repo tooling (`.claude/`, scripts for agents) needs no stage row. Larger tooling work may keep a temporary `specs/agent-workflow/<slug>/plan.md`, one folder per piece of work; it is deleted when done (5.5). When the founder asks for a spec, the folder also gets a `spec.md` with `Stage: —`, written and planned by the usual flow (6.1).

## 7. Feature specs (`spec.md`)

- **7.1** Copy [specs/_template/spec.md](specs/_template/spec.md) to `specs/<project>/<stage-id>-<slug>/spec.md` (e.g. `specs/backtester/B1-data-cache/`; a stage usually has several). One spec per stage item or tight group of items.
- **7.2** A spec says what and why, not how: the problem and its user, goals and non-goals, user stories when they clarify behaviour, acceptance criteria, edge cases, the non-functional requirements that apply (performance, security, accessibility, observability), inputs with their provenance (7.11), untrusted inputs and how they are handled, decisions, open questions. Implementation details, file lists and the order of work go in the plan, unless they are part of the external contract (7.12).
- **7.3** A few pages is a guide, not a limit. If a spec keeps growing, check whether it mixes several features (split it) or the plan (move it).
- **7.4** Items are short and numbered by section, with no intros. Acceptance criteria are `**AC-n**`, decisions `**D-n**`, both numbered through the spec. Mark Claude's proposals **[P]**.
- **7.5** Each acceptance criterion is observable, can fail, is written in EARS (7.10), and names the IDs it covers: `(covers B1.5, BTS-1.16)`.
- **7.6** Every ID on the `Stage:` line, and every BTS/BIZ item those stage items cite, is in a criterion's `(covers …)` or in a Non-goals entry with a reason after `—`. Citing an ID covers its sub-items.
- **7.7** Open questions are `[NEEDS CLARIFICATION]` items. `spec-creator` asks them in one batch, grouped by its six interview categories, before the spec is planned. An answered question is removed and the answer is written where it belongs. A question with a **[P]** answer is accepted when the founder says plan it; one without blocks planning.
- **7.8** The spec describes the target, not the history. A real scope change edits the spec in place, then the affected plan steps.
- **7.9** `.claude/hooks/check-spec.py <spec folder>` checks 7.6, the sections, the status, that cited IDs exist, unanswered questions (7.7), the EARS form (7.10), provenance tags (7.11) and the plan (8.2). `--coverage` lists BTS/BIZ items no stage item cites (those in a roadmap's "Not planned" section are labelled so); `--stage B1` lists the stage's items no `done` spec covers.
- **7.10** Acceptance criteria use EARS (Mavin et al., Rolls-Royce 2009), in English: `The <subject> shall …` · `WHEN <trigger>, the <subject> shall …` · `WHILE <state>, …` · `IF <condition>, THEN …` · `WHERE <feature>, …`. Keywords in capitals, obligations always `shall`, one trigger and one response per criterion. Why: a vague verb ("works", "handles") becomes a trigger and a response a test can check.
- **7.11** Inputs (provenance) tags each input once: `[reused: <spec or module>]`, `[deterministic: <source>]`, `[new: <n> LLM call(s) per <unit>]`, `[external: <service>, <calls>]`. Why: what a feature pays for (tokens, load on the single MT5 terminal) is visible before it is planned.
- **7.12** The contract is what something outside the code depends on, and only that. A criterion pins it; the rest is the plan's or the implementer's.
  - Contract: the `agents` project and MCP clients; the versioned REST API from B4.15 on (before it, only an endpoint a spec's decision names as contract); CLI commands, options, exit codes and any output a script or the founder's procedure parses; files and config formats that people write or that outlast a code version (strategy configs, `runs/<run_id>/`, the Parquet cache layout, `.env.example` variables); what the trader or admin sees and does, at the level of what they see, not how it is drawn.
  - Not contract: process and thread model, module placement, function and class names; SQLite tables and columns no other service reads; algorithms, hashes and timers the founder set no number for; endpoints only our web UI calls (before B4.15); test data and fixtures; the wording of a human-readable message.
  - Observable result: a criterion states the result as the contract shows it. Where a mechanism matters to the business, it states the property: "two requests that differ only in `requester` get the same job", not "SHA-256 over the canonical JSON".
  - Exact text only where something parses it (`error_code`, exit codes, parsed CLI lines). Otherwise the criterion says what the text names: "`detail` names the field and the config path".
  - Rules before lists: a behaviour for a kind of input or action names the kind ("any admin action on the chart"). A list appears only when an outside source closes it, with what happens to a value not on it.
  - A number the founder set stays. One Claude made up is **[P]**, and only where the user sees it (a timeout, a limit); an internal interval (renewal, polling) is the plan's.
- **7.13** Questions, spec problems and deviations.
  - An open point about what the user or a contract (7.12) sees is a question `spec-creator` asks (7.7). One about how to build it is not: the planner or the implementer decides. A mechanism that is hard to reverse or spans services, such as a new service or a storage choice, is a decision `D-n`, and decisions bind.
  - A spec problem is only: a criterion that can't be met; two items that conflict; a requirement in scope that no criterion covers or proves; a contract change (7.12) or a change to a decision that the spec doesn't name; a new dependency that neither the spec nor the plan names. It goes to the founder.
  - Reaching every criterion's observable result by another mechanism than the spec's or the plan's wording is a deviation, not a spec problem. The implementer builds it, reports it under `Deviations` with a one-line reason and doesn't stop; `implement` accepts it and lists it in its final report; the reviewer doesn't count it as a finding. A step's `Files` limit stays, and so do the names, signatures and shapes its `Do:` fixes for a later step or a test-writer; the rest of `Do:` is guidance.
  - This holds for every spec, including those written before 7.12.

## 8. Plans (`plan.md`)

- **8.1** `implementation-planner` writes the plan once the founder says plan it, from [specs/_template/plan.md](specs/_template/plan.md), before implementation. It holds what a session needs to build the spec: constraints, branch, steps with files and checks, verification per criterion, open findings. It is temporary: `implement` deletes it when the spec is `done`. Git keeps it.
- **8.2** At most 8 steps. A bigger item gets split into two specs.
- **8.3** Each `Check` runs behaviour (tests, the CLI, a script) and passes or fails. Use `grep -F` for literal text. A `Check` or Verification command holds no backtick, since `verify-plan.py` reads it only up to the first one; `check-spec.py` checks it. A step's `Check` runs only that step's own tests and lint, never `./check.sh`, which each chunk's `implementer` runs once at the end of its chunk (8.11) and `verify-plan.py` once; `check-spec.py` checks it. Why: about 28 full-suite runs took 65 of the 142 min of the B1-execution session (2026-12-09). No Check that a later step in the same plan will break. `implementation-planner` repeats these rules in its conflict check. Every acceptance criterion has a Verification line.
- **8.4** Fixes found in review change code, not the plan's steps; they pass through Open findings (8.7).
- **8.5** Result docs and `INSIGHTS.md` are not plan steps; `implement` updates them once nothing blocks (3.5, 3.6).
- **8.6** After 4 rounds of review that still find blocking issues, stop and ask the founder.
- **8.7** Open findings (the plan's last section) is the to-do list for sending work back. Items are `- [ ] R<round>.<n> <kind>: <what is not met> — <location>`, with the reviewer's kinds (`spec`, `requirement`, `correctness`, `rule`, `test gap`, `scope`); a rejected item ends `— rejected: <reason>`. Markers: `[ ]` to fix, `[x]` fixed, `[!]` blocked, `[-]` rejected. `check-spec.py` checks the format; the skills that write items repeat it. `implement` appends the reviewer's blocking findings each round and fixes the `[ ]` items first. It may reject a finding about the code with `[-]` and a written reason, but not a missing or unmet requirement. The main session adds items as round 0 (`R0.<n>`) for a non-blocking finding the founder wants fixed. Rejected findings go into the final report before the plan is deleted.
- **8.8** Reopen: when a `done` spec turns out broken, the main session sets it back to `in progress` and writes a new `plan.md` from the template, with the problem as `R0.<n>` in Open findings.
- **8.9** The plan's `Workflow:` line is `single-agent` (steps run one after another, in chunks (8.11), test first) or `multi-agent` (steps that meet only at an interface run at the same time: for each wave, one test-writer subagent writes the wave's tests from the criteria on their `Covers:` lines, then one implementer subagent per step makes them pass without changing them; the other steps run in chunks (8.11)). `implementation-planner` picks `single-agent` without asking, unless the spec has parts worth building at the same time; only then the founder chooses. Every criterion is on some step's `Covers:` line.
- **8.10** Under `multi-agent`, a step's `After:` line names the steps it needs; without it, a step needs the one before. Steps that don't need each other run at the same time, at most 3: they come after a step that fixes their shared interface, share no file, and each step's `Check` runs only its own tests; `./check.sh` runs after each wave. `check-spec.py` fails on parallel steps that share a file.
- **8.11** The header's `Chunks:` line groups consecutive steps, each group run by one fresh `implementer` agent on Sonnet: `Chunks: 2.1–2.3 | 2.4–2.5 | 2.6–2.8`. A range ending with `opus` runs on Opus: the planner marks a chunk with a step that fixes something broken, has a performance criterion or has heavy algorithmic work (`sonnet` in older plans is accepted and ignored; no other model). Fix rounds always run on Opus, and the main session escalates a Sonnet chunk to Opus by the `implement` skill's rule (founder, 2026-12-11). Why: the six Opus chunk agents of B1-execution cost $17 of its $23, and Sonnet costs half as much (2026-12-09); on B2-run-viewer a Sonnet fix round with a speed target ran out of turns (2026-12-11). `main` means the main session does every step (a small plan, about 2 short steps); without the line (older plans) the main session does every step. Under `multi-agent` it covers only the steps that run alone, never a step in a wave of 2 or 3; `check-spec.py` checks it. Why: one session doing all 8 B1-strategy-sdk steps reached about 368k tokens and two compactions (2026-12-09), and each tool call resends the whole context.
  The planner splits where the files or skills change: a chunk is consecutive steps on the same modules, so its agent reads them once; no chunk of a single small step, and at most one large step or about 12 files, split only at an interface boundary (the `implementation-planner` skill gives the reasons); a step likely to raise a question for the founder ends its chunk.
