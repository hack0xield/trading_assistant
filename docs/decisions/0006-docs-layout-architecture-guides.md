# 0006: Docs layout for the architecture overview, guides, runbooks and API reference

- Status: accepted, amended by ADR-0007 (the `doc-writer` and guard-hook consequences no longer apply)
- Date: 2026-11-28
- Related: B4.15, ADR-0001, `docs/dev/T1-agent-suite-reviewers-writers.md` 6.1 (removed in `c76a92c`)

## Context

- The `doc-writer` agent needs a fixed place for each doc kind it writes.
- `docs/README.md` §1 has no home for an architecture overview with diagrams, how-to guides for traders and admins, runbooks or API reference.
- The repo has no diagrams yet. GitHub renders Mermaid in Markdown, so diagrams can live inside the docs as text.
- The agents↔backtester contract is a versioned OpenAPI schema (B4.15, ADR-0001), so API reference has a natural source already.

## Options

- **a** `docs/dev/architecture.md` for the overview, `docs/guides/<audience>-<slug>.md` for guides, runbooks in `<project>/README.md`, API reference generated from OpenAPI: one new folder; the overview sits next to the other dev docs.
- **b** A new `docs/architecture/` folder for the overview and diagrams, the rest as in a: room for many diagram files, but one more folder for what is one doc today.
- **c** Everything in the project READMEs: no new docs paths, but cross-project architecture and audience guides have no natural project.

## Decision

- Option **a** (founder decision 2026-11-28).

## Consequences

- `docs/README.md` §1 gets rows for `dev/architecture.md` (ID prefix `ARCH`), `guides/<audience>-<slug>.md` and `../<project>/README.md`; §6.4 says when the `doc-writer` runs.
- The guard hook pattern `re_doc_path` in `.claude/hooks/agent-guard.sh` allows the `doc-writer` to write only these paths. A layout change needs that pattern updated too.
- API reference is generated from the OpenAPI schema (B4.15), not hand-written. Hand-written text covers only what the schema lacks.
- More diagrams than one overview can hold would need a new ADR, for example for option b.
