# Plan: specs pin outcomes and contracts, not mechanisms; implementers and the reviewer judge by outcome

Repo tooling plan, no `spec.md` (`docs/README.md` 6.4). Temporary: deleted when 4.3 is measured. The result lives in the docs, skills and agents named in the steps.

- Branch: `tooling/spec-outcomes`, from `main` · Workflow: single-agent, main session
- Status: draft, waiting for the founder's approval. Proposals 1–5 of 2026-12-12; proposal 6 (a size warning in `check-spec.py`) dropped by the founder.

## 1. Problem

- **1.1** Specs keep needing changes after approval: 54 commits changed spec text after the spec was first `approved`, `in progress` or `done`, over the 24 backtester specs (about 2.25 per spec; B2-run-viewer 10, B1-walking-skeleton 7, B1-strategy-sdk 6). Counted on 2026-12-12 with the command in 4.3, so status-only commits are excluded, and edits made before the first approved commit (such as `c5a0b32` on B4-jobs) are not counted.
- **1.2** In 12 sampled fix commits, 7 changed a mechanism or an internal detail, not a business need: `f5e3fac` (B2-run-viewer "sync with the code", 24 lines), `2f74649` (a field between our own UI and API), `31313b8` and `d79474e` (the chart answer's internal shape, pixel rules), `89b256c` (the module table), `5aaab4f` (the golden test's dates), `c5a0b32` (exact error strings per failure branch). 2 extended a closed list: `dae8677` (refusal labels) and `7df8782` with its follow-up `4e5a060` (actions that drop a waiting jump). 3 were real domain gaps: `ae94a00`, `1d24e55`, and the B6 bar-click interaction.
- **1.3** B4-jobs, written today, does the same throughout: "a child process of its own" (AC-8), "SHA-256 of the canonical JSON" (AC-27), 2^k hash lookups (AC-29, D-4), "renew its entry every 10 s" (AC-19), holds "in SQLite" (AC-18), and exact `detail` strings on every 422 (AC-3, AC-4).
- **1.4** The skills ask for this detail. Text by text:
  - `spec-creator` frames every open point as a defect: "each question … is a hole … an implementer would fill it with a guess". Its other rules push the same way: "nothing a reader could argue about", "Every edge case is a criterion", "word for word when it matters".
  - `.claude/agents/README.md` Why gives the same reasoning (2026-12-03).
  - `docs/README.md` 7.2 already says "what and why, not how … unless … the external contract". But "external contract" is not defined, so every endpoint, table and message gets read as contract.
- **1.5** The flow makes every mismatch expensive. Any difference from the spec's wording goes to the founder, and then to a separate `spec-creator` session:
  - `implement` Limits 3: "No new … public interface, data format or file layout unless the spec or plan names it".
  - `implement` Steps 5: "A spec problem … goes to the founder. Don't work around it".
  - `implementer.md` Rule 9: "Stop and report at … a spec problem".
  - `reviewer.md` Report: "`blocking` means a requirement or spec item is not met", judged against the letter of the criterion.

## 2. Target behaviour

- **2.1 The contract** (shared definition, `docs/README.md` 7.2; repeated in the skills and agents that act on it, per the rule-placement convention) **[P]**. The contract is what something outside the code depends on:
  - the `agents` project and MCP clients;
  - the versioned REST API from B4.15 on. Before that, only an endpoint a spec's decision names as contract counts;
  - CLI commands, their options, exit codes and any output a script or the founder's procedure parses;
  - files and config formats that people write or that outlast a code version: strategy configs, `runs/<run_id>/`, the Parquet cache layout, `.env.example` variables;
  - what the trader or admin sees and does, at the level of what they see, not of how it is drawn.

  Not the contract, so the plan suggests and the implementer chooses:
  - process and thread model, module placement, function and class names;
  - SQLite tables and columns that no other service reads;
  - algorithms, hashes and timers, unless the founder sets a number;
  - endpoints only our own web UI calls (before B4.15);
  - which test data and fixtures to use;
  - the exact wording of a human-readable message.
- **2.2 What a criterion pins.**
  - **Observable result at the contract.** A criterion states the result as the contract shows it. Where a mechanism matters to the business, the criterion states the property, not the mechanism. Example: "two requests that differ only in `requester` get the same job", not "SHA-256 over the canonical JSON of …".
  - **Exact text only where something parses it** (`error_code`, exit codes, parsed CLI lines). Otherwise the criterion says what the text must name. Example: "`detail` names the field and the config path".
  - **Rules before lists.** A behaviour that applies to a kind of input or action names the kind ("any admin action on the chart"). A list appears only when an outside source closes it, and then with what happens to a value not on it.
  - **A number the founder set stays.** A number Claude made up is still **[P]**, and only where the user can see it (a timeout, a limit). An internal interval (renewal, polling) is the plan's.
- **2.3 Questions.** An open point about what the user or a contract sees is a hole: `spec-creator` asks about it. An open point about how to build it is not a hole: `spec-creator` doesn't ask, and the planner or implementer decides. A mechanism that is hard to reverse or spans services, such as a new service or a storage choice, is still a decision `D-n`, and decisions stay binding.
- **2.4 Deviations.** A spec problem is one of:
  - a criterion that can't be met;
  - two items that conflict;
  - a needed change to the contract (2.1) or to a decision that the spec doesn't name;
  - a new dependency.

  Reaching every criterion's observable result by another mechanism than the spec's or the plan's wording is a **deviation**. The implementer builds it, reports it under `Deviations` with a one-line reason, and doesn't stop. `implement` accepts it and lists it in the final report. The step's `Files` limit stays as it is.
- **2.5 Review by outcome.** The reviewer judges a criterion by its observable result. A different mechanism with the result met is not a finding. A deviation from a step's `Do:` is not `scope` unless it changes a file outside `Files`. Breaking a decision `D-n` or changing the contract (2.1) is still blocking.
- **2.6 Planner as the guard** **[P]**. No script can tell an internal name from a contract field, so `implementation-planner`'s requirements review gets one more question, "Over-pinned?". It flags a criterion that pins a mechanism, an internal name or a non-parsed message, and recommends the outcome form. The founder decides, and `spec-creator` changes the spec.
- **2.7 Existing specs stay as written.** When `spec-creator` edits a spec, 2.1–2.3 apply to the criteria it writes or rewrites. The reviewer and implementers judge every spec by 2.4–2.5 from the merge on, including B4-jobs' remaining work **[P]**.

## 3. Steps

Markers: `[ ]` to do, `[x]` done, `[!]` blocked.

### 3.1 [x] Shared rule in `docs/README.md` and the root `CLAUDE.md`
- Do:
  - `docs/README.md` 7.2: keep the text. "External contract" now points to a new item 7.12 that holds 2.1 and 2.2, each part in one short line.
  - Add 7.13 for 2.3 and the deviation rule of 2.4, so `implement`, `implementer` and `reviewer` cite one source.
  - Root `CLAUDE.md`, the feature-spec rule: "unless part of the external contract" becomes "unless part of the contract (`docs/README.md` 7.12); criteria state observable results, not mechanisms".
- Files: `docs/README.md`, `CLAUDE.md`
- Check: `grep -F "7.12" CLAUDE.md docs/README.md` finds both; `grep -F "observable result" docs/README.md` finds the rule.

### 3.2 [x] `spec-creator`
- Do:
  - Intro: the "hole … guess" sentence follows 2.3.
  - Interview table: the Feedback row's "word for word when it matters" becomes "word for word only where something parses it (2.2)".
  - Method 3 (Actual state): code facts show what exists. Cite them as inputs; criteria don't name internals.
  - Method 7 (Self-check) adds three questions:
    - Would an implementation that gives the same observable result by another mechanism fail this criterion? Then rewrite it as the result.
    - Is a list closed by an outside source? If not, write the rule.
    - Is the exact text parsed by something? If not, name what it must contain.
  - Writing rules gets a short "What a criterion pins" subsection that repeats `docs/README.md` 7.12. Under the vague→EARS table, add a "pinned → outcome" table with 3 rows from B4-jobs (AC-19 renewal, AC-27 hash, AC-4 error strings).
  - Decisions: a mechanism appears only as a `D-n` that is hard to reverse or spans services.
  - Limits or Method 1: 2.7's rule for editing existing specs.
- Files: `.claude/skills/spec-creator/SKILL.md`, `docs/specs/_template/spec.md` (the comment line cites 7.12)
- Check: `grep -F "7.12" .claude/skills/spec-creator/SKILL.md docs/specs/_template/spec.md` finds both; `grep -F "pinned" .claude/skills/spec-creator/SKILL.md` finds the table.

### 3.3 [x] `implementation-planner`
- Do:
  - Requirements review: add **Over-pinned?** (2.6) beside Clear, Testable, Complete and the other questions. A finding is a recommendation, not a blocking question.
  - Method 6: a step's `Do:` is guidance below the contract. Its `Files` and `Check` bind; its mechanism doesn't (2.4).
- Files: `.claude/skills/implementation-planner/SKILL.md`
- Check: `grep -F "Over-pinned" .claude/skills/implementation-planner/SKILL.md` finds it.

### 3.4 [x] `implement` and `implementer`
- Do:
  - `implement` Limits 3: "No new dependency, contract change (`docs/README.md` 7.12) or persisted data format unless the spec or plan names it". Internal names, module placement and mechanisms are free.
  - `implement` Steps 5: the spec-problem list of 2.4. A deviation is accepted when every criterion it covers still holds, and goes in the final report's deviations.
  - `implement` Multi-agent 7 (test-writer prompt): tests assert the criterion's observable result, not internal calls or names.
  - `implementer.md` Rule 9: "a spec problem" is narrowed to 2.4's list; another mechanism with the result met is reported under `Deviations` with a reason, not a stop.
- Files: `.claude/skills/implement/SKILL.md`, `.claude/agents/implementer.md`
- Check: `grep -F "7.13" .claude/skills/implement/SKILL.md .claude/agents/implementer.md` finds both.

### 3.5 [x] `reviewer`
- Do:
  - Method 2: a criterion is met by its observable result (2.5).
  - Method 5 (Scope): a deviation from `Do:` inside `Files` is not `scope`.
  - The `blocking` paragraph: a mechanism differing from the spec's or plan's wording is not "a spec item not met"; breaking a `D-n` or the contract still is.
  - Method 4 stays: expected values come from the spec or a hand calculation.
- Files: `.claude/agents/reviewer.md`
- Check: `grep -F "observable result" .claude/agents/reviewer.md` finds it.

### 3.6 [x] Flow page
- Do:
  - `.claude/agents/README.md` Why: the 2026-12-03 line about holes gets a dated line under it, giving 1.1–1.2's numbers and the 2.3 split.
  - The spec-problem bullet under the flow table cites `docs/README.md` 7.13.
- Files: `.claude/agents/README.md`
- Check: `grep -F "7.13" .claude/agents/README.md` finds it; `cd backtester && uv run pytest -q -p no:cacheprovider ../.claude/tests` passes.

## 4. Done when

- **4.1** Every step's Check passes. `python3 .claude/hooks/check-spec.py` passes on every spec folder under `docs/specs/backtester/` as before, since no spec text changes.
- **4.2** On the next spec written after the merge, no criterion names a module, function, table no other service reads, process model, algorithm or internal timer, unless a decision makes it contract, and no exact message text appears that nothing parses. The planner's review of that spec lists no over-pinned criterion, or lists one and the founder decides.
- **4.3** Once the next 3 specs written after the merge are `done`: commits that change their spec text after approval average at most 1 per spec (baseline 2.25, 1.1). None of them only follows a mechanism, as `f5e3fac` did. Count each spec with:

  ```bash
  f=docs/specs/backtester/<folder>/spec.md; appr=; n=0
  for c in $(git log --reverse --format=%h -- "$f"); do
    st=$(git show "$c:$f" | grep -m1 '^- Status:')
    if [ -z "$appr" ]; then case "$st" in *approved*|*progress*|*done*) appr=$c;; esac; continue; fi
    git show "$c" --format= -U0 -- "$f" | grep '^[+-]' | grep -v '^+++\|^---\|Status:' | grep -q . && n=$((n+1))
  done; echo "$n"
  ```

  Then read each counted commit and sort it as in 1.2. `session-review` can carry the count in its report for that spec.

## 5. Rejected

- **5.1** A `check-spec.py` rule for over-pinned criteria. A script can't tell an internal name from a contract field or a parsed string from a message; the planner's review is the check (2.6).
- **5.2** A size warning in `check-spec.py` (proposal 6). Dropped by the founder, 2026-12-12.
- **5.3** Rewriting the existing specs now. They stay as written; 2.7 loosens criteria only as `spec-creator` touches them, and 2.4–2.5 remove the cost of the pinned ones meanwhile.
- **5.4** Letting `implement` edit the spec to match the code. The implementer must not grade against criteria it wrote (`spec-creator` Limits 3); with 2.4 a mechanism change needs no spec edit at all.
- **5.5** Dropping EARS. The pattern isn't the cause; what the response pins is.

## 6. Open findings

- [x] R1.1 spec: `implement` Limits 3's "persisted data format" (3.4) adds only internal SQLite tables, which 7.12 calls not contract, and is not on 7.13's spec-problem list that Steps 5 makes exclusive — `.claude/skills/implement/SKILL.md:15`
- [x] R1.2 spec: Limits 3 allows a dependency or contract change "the spec or plan names"; 7.13 and `implementer.md` Rule 9 make any new dependency a stop, even one the plan names — `docs/README.md` 7.13, `.claude/agents/implementer.md:31`
- [x] R1.3 spec: 7.13's "only" list drops "missing requirement / criterion too weak", but reviewer Method 1 still files those as blocking kind `spec` and `implement` Review 4 sends them to the founder — `.claude/agents/reviewer.md:26`
- [x] R1.4 spec: "a step's `Do:` mechanism doesn't bind" and "internal names are free" collide with interface steps and multi-agent test-writers that rely on the names, signatures and shapes a `Do:` fixes — `.claude/skills/implementation-planner/SKILL.md:36,64,75,92`, `.claude/skills/implement/SKILL.md:15,54`
- [x] R1.5 spec: the vague→EARS example still pinned unparsed text `MT5 unavailable` — `.claude/skills/spec-creator/SKILL.md:75`
- [x] R2.1 requirement: planner Conflict check 6 let the plan name a contract change, against the founder's R1.2 answer — `.claude/skills/implementation-planner/SKILL.md:91`

Founder's answers to R1.1–R1.4, 2026-12-12: drop "persisted data format"; a dependency is named by the spec or plan, a contract change by the spec; 7.13 adds a requirement no criterion covers or proves; interface names a `Do:` fixes for a later step or a test-writer bind.
