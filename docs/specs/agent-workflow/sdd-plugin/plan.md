# Plan: the SDD harness as a Claude Code plugin in its own marketplace repo, used by this repo and others

Repo tooling plan, no `spec.md` (`docs/README.md` 6.4). Temporary: deleted when Part E is done. The result lives in the marketplace repo `../claude-sdd-marketplace` and in this repo's `.claude/`.

- Branch: `tooling/sdd-plugin` here, from `main`; `main` in the marketplace repo · Workflow: single-agent, main session, one phase per session
- Status: approved (2026-12-22, "implement"): 9.1–9.4 at their **[P]**. Founder answers (2026-12-22): this repo uses the plugin too; the plugin ships the Python scripts plus adapters, so a project on another stack can use it, and the harness picks what applies.
- Progress: Part A done and pushed (marketplace `d353009`); 8.1 checked: local and GitHub-through-alias installs work in a scratch repo, the git source writes `{"source": "git", "url": …}`. 6.1 done (marketplace `054ee6e`; this repo's `.claude/sdd.json` in `69b7a21`): `lib/sdd/`, `bin/`, `hooks/hooks.json`, `templates/{spec,plan}.md`, 203 tests on Python 3.10; this repo's `.claude/sdd.json`. Parity: `sdd-check-spec` identical on all 43 spec folders, `--coverage` and `--stage`; `sdd-verify-plan` identical on a scratch repo (run, reuse, `--changed`, failing check); `sdd-session-metrics` identical on B6-test-speed. `sdd.json` final shape differs from the 5.1 sketch: `stage_letters` (not `stage_id`), `requirements`, `stageless`, `git.exempt_agents` (keeps bare `spec-editor` until Part E). 6.2 done (marketplace `c99e65a`): `docs/{conventions,flow,RATIONALE}.md` (conventions keeps `docs/README.md` §2–§8 numbering, §1 is the generic layout with six project slots, §9 the harness: `sdd.json`, check contract, adapters, commands, git guard), five skills, four agents, `/sdd:commit-main`; templates cite conventions; `dev.sh` section dropped (no such script). Grep of 6.2 clean but for adapter names, `session_metrics.py`'s lint-command regex and test fixtures; `validate --strict` passes on both levels; 203 tests pass. Probe: a plugin agent's hook `agent_type` is `sdd:spec-editor`. Plan Checks keep the adapter's covered form (`uv run pytest …`); `sdd-test` always reruns, since `sdd-verify-plan` doesn't map it to an adapter's covered form. 6.3 done, uncommitted in the marketplace repo: `skills/init/SKILL.md`, `sdd-init detect|apply` (`lib/sdd/init.py`), templates `sdd.json`, `check.sh`, `INSIGHTS.md`, `skills-index.md`, `conventions-overlay.md` and `claude-md.md` (the `CLAUDE.md` snippet), adapters gain `check_stages()` and `needs`; 213 tests pass, `validate --strict` passes on both levels. Checked: `sdd-init` on a `pyproject.toml` repo (with a `web/` Vitest part) and a `package.json` repo, `sdd-check-spec` OK on a sample spec in each; the generated `check.sh --full` output satisfies both adapters' `covered`; a headless `claude -p --plugin-dir` run of `/sdd:init` wrote the five files. Init doesn't write the requirement docs or roadmap; it lists them as missing. 6.3 committed (marketplace `4671133`). 6.4 done: 0.1.0 released (`5bf189b`, tag `sdd--v0.1.0`, pushed). 7.1 and 7.2 done, uncommitted: `sdd@claude-sdd` 0.1.0 installed at project scope (`.claude/settings.json` gained `extraKnownMarketplaces` and `enabledPlugins`, lost the hook); `docs/README.md` cut to the overlay: §1 layout, then §9 Project specifics (numbered 9 so old `docs/README.md` 2–8 citations still mean `conventions <n.n>`, as its intro says); flow skills, agents, `/commit-main`, `.claude/hooks/`, `.claude/tests/` deleted; also `.claude/agents/README.md` (the plugin's `docs/flow.md` replaces it, stage-end detail moved to overlay 9.6) and `docs/specs/_template/` (the local `plan.md` was stale, `sonnet` for `opus`); `baselines.md` moved to `docs/specs/agent-workflow/`; `sdd.json` exempts only `sdd:spec-editor`; `CLAUDE.md`, skills index, `INSIGHTS.md` files and `roadmap-agents.md` 76 point at the plugin; `B6-test-speed` AC-5 and 8.2 got 5.4 notes. Checked: every spec passes the installed `sdd-check-spec`; a headless session here lists the six `sdd:` skills and four agents, finds `sdd-*` on PATH, and the plugin's git guard stops `git add`. 8.3 grep: only the two noted `B6-test-speed` lines. Committed in `1b619c5`. 6.5 done, uncommitted in the marketplace repo (only `plugins/sdd/`; the untracked `docs/`, `site/` and the `.gitignore` line there are other work): `check_spec.py` checks form and state only; `config.py` drops the five keys, warns when they remain, and defaults the overlay to `.claude/sdd-overlay.md`; `init.py` writes only the four-slot overlay; the spec template has `Sources:` instead of `Stage:`, and spec folders are `<specs>/<project>/<slug>/`; conventions 4.1 and 7.6 are *Dropped*, overlay slots renumbered 1–4 (contract, input cost, interview column, EARS); `reviewer` steps renumbered 1–5 with no Requirements table; RATIONALE R-27 (R-24 replaced); CHANGELOG `Unreleased`. Checked: 213 tests pass on Python 3.10; `validate --strict` passes on both levels; the 6.5 grep finds only RATIONALE, CHANGELOG, the compat key list in `config.py` and its tests; all 42 specs here pass the new `sdd-check-spec`, with the expected warning about the old keys. 6.6 in progress: sdd 0.2.0 is installed here; the five keys are removed from `.claude/sdd.json` (uncommitted). Checked: the JSON parses; nothing in this repo or the plugin reads the keys but `config.py`'s compat warning and its test; 0.2.0's `sdd-check-spec` on all 42 spec folders gives the same output as before, minus the warning. 6.6 overlay move done 2026-12-25: 9.2–9.5 in `.claude/sdd-overlay.md` with the new slot numbers, 9.6 in `CLAUDE.md`; `docs/README.md` stays as the docs index with the layout and 9.1 as its 1.1 (founder, 2026-12-25; replaces its removal in 6.6). Next: the rest of 6.6 (`CLAUDE.md` pointers), then 7.3 on 0.2.0.

## 1. Problem

- **1.1** The flow (`spec-creator` → `implementation-planner` → `implement`, the `implementer`, `reviewer`, `code-reviewer` and `spec-editor` agents, `check-spec.py`, `verify-plan.py`, `engineering-insights`, `session-review`) is wanted in another repo. Copying `.claude/` would drag in this project's details, and two copies drift apart.
- **1.2** The project details sit in six kinds of places, not across every line:
  - doc layout and IDs (`BTS`/`BIZ`/`ARCH`/`DEV`, two roadmaps, stage IDs `[AB]\d`), hard-coded in `check-spec.py` 19–32;
  - stack commands (`uv run ruff`, `npx biome` from `backtester/web`, `check.sh` stage lines `ok pytest`/`pytest-slow`/`e2e`, the pytest and Playwright skip rules in `verify-plan.py` 46–140);
  - domain examples (MT5, Parquet, trader, `runs/<run_id>/`), in the `spec-creator` Interview table and EARS examples and in `docs/README.md` 7.11–7.12;
  - repo shape (INSIGHTS routing to `backtester/`, `agents/`, root; `agent-workflow/`; `main-spec 8.8 row`);
  - history (dated incidents and costs in `docs/README.md` §8 and `.claude/agents/README.md` Why), and "founder", Kyiv (`session_metrics.py` 27);
  - plugin mechanics: every script finds the repo as `Path(__file__).parents[2]`, which breaks once the plugin is copied to the cache, and `git-guard.py` 40 exempts the agent `spec-editor`, which becomes `sdd:spec-editor`.

## 2. Decisions

- **2.1** One marketplace repo holds one plugin, `sdd`, under `plugins/sdd/`; more plugins can follow. Marketplace `name`: `claude-sdd` **[P]**, so the install ID is `sdd@claude-sdd`.
- **2.2** The plugin is the only source of the flow. This repo installs it and deletes its own copies of what the plugin ships (Part E). Harness work happens in the marketplace repo, tested here with `--plugin-dir`, which wins over the installed copy of the same plugin.
- **2.3** Scripts stay Python, stdlib only, Python ≥ 3.10 (this machine's `python3` is 3.10.12, so no `tomllib`). They live in `plugins/sdd/lib/sdd/` and run as `bin/` commands (`sdd-check-spec`, `sdd-verify-plan`, …). The plugin's `bin/` is on the Bash tool's PATH, so skills, agents, plan `Check` lines and the founder all write the same short command. Harness tooling isn't project code, so a Node or Go project still runs these with the system `python3`.
- **2.4** Each repo has one config file, `.claude/sdd.json` (JSON, because stdlib 3.10 has no TOML parser) **[P]**. Scripts read it; skills name the `bin/` command or the doc that holds the rule, never a project's command or path. Prose details stay in the project's conventions overlay (4.4).
- **2.5** Stack differences go through **adapters** in the plugin (Part C). Each project folder in `sdd.json` names one adapter. `/sdd:init` detects it from the folder's files, and the founder can change it. A project can bring its own adapter file.
- **2.6** The plugin uses a neutral word for the person who approves: **owner** **[P]**. This repo's `CLAUDE.md` says "owner = founder".
- **2.7** What a plugin can't ship stays in each repo: `CLAUDE.md`, `permissions.deny` (plugins can't ship permissions), `INSIGHTS.md` files, the project-rule skills. The plugin README gives a snippet to copy for each.
- **2.8** The plugin carries no personal data: author `hack0xield`, no real name or email, no Kyiv default (the time zone comes from `sdd.json`, default UTC).
- **2.9** The flow doesn't depend on a requirements doc, a roadmap or an architecture doc (owner, 2026-12-22). The plugin names none of them and `sdd.json` has no keys for them. The spec is the only standard the flow checks against.
- **2.10** `spec-creator` decides softly where a spec's requirements come from, by the repo's structure: what the root `CLAUDE.md` points to, a brief, an issue, or the owner's interview answers. The spec names its sources in its Inputs; `(covers …)` is optional free text no script checks (owner, 2026-12-22).
- **2.11** Each component decides softly where the repo's invariants and boundaries are: the root and project `CLAUDE.md`, and the docs they point to. `implement` decides on its own whether a spec's decisions call for a doc change, even where `CLAUDE.md` names no doc for it (owner, 2026-12-22).
- **2.12** `sdd:reviewer` checks that the code meets the spec, not the spec's sources. Its step 6 (done specs untouched) stays: it needs only git, the specs folder and `sdd-ac-citations`. `sdd-check-spec` keeps its spec-form, spec–plan state and plan-form checks and drops the tracing ones, with `--stage` and `--coverage` (owner, 2026-12-22).
- **2.13** The overlay is the flow's settings, not a docs map: it lives in `.claude/sdd-overlay.md`, beside `.claude/sdd.json`, and holds only the project slots (contract, input cost, the interview column, EARS examples). It never lives in a docs README, where a person editing the docs wouldn't expect skill settings (owner, 2026-12-22).

## 3. Part A: configure the marketplace repo first

Sources: §10. Each step ends with its check.

- **3.1 Identity and remote.** The remote is `git@github.com:hack0xield/claude-sdd-marketplace.git`, but plain `github.com` signs in as the other account and is refused (memory `github-remote-identity`). Set `git remote set-url origin git@github-as-anon:hack0xield/claude-sdd-marketplace.git` and the repo-local `user.name`/`user.email` to the hack0xield noreply identity, as in this repo. Check: `git config user.email` prints the noreply address; `git ls-remote origin` answers.
- **3.2 Layout** (the official layout: catalog at the root, each plugin in a subfolder, never a plugin at `./`, since a root plugin fetches every submodule):

  ```
  claude-sdd-marketplace/
    .claude-plugin/marketplace.json
    plugins/sdd/
      .claude-plugin/plugin.json        # only the manifest goes in .claude-plugin/
      skills/<name>/SKILL.md            # spec-creator, implementation-planner, implement,
                                        # engineering-insights, session-review, init
      agents/{implementer,reviewer,code-reviewer,spec-editor}.md
      commands/commit-main.md
      hooks/hooks.json                  # git guard, through ${CLAUDE_PLUGIN_ROOT}
      bin/sdd-*                         # thin launchers on PATH
      lib/sdd/                          # config, repo root, checks, adapters/
      docs/{conventions.md,flow.md,RATIONALE.md}
      templates/{spec.md,plan.md,sdd.json,check.sh,INSIGHTS.md,skills-index.md,conventions-overlay.md}
      tests/                            # pytest, with fixture repos
      README.md  CHANGELOG.md
    CLAUDE.md                           # rules for working on the marketplace repo itself
    README.md                           # install and update instructions
    .github/workflows/validate.yml
    .gitignore                          # __pycache__/, .pytest_cache/
  ```
  Everything the plugin uses sits inside `plugins/sdd/`: an installed plugin is copied to `~/.claude/plugins/cache/…`, and files outside its folder are not copied.
- **3.3 `marketplace.json`**: `$schema` (editor help only), `name: "claude-sdd"`, `owner: {"name": "hack0xield"}`, `description`, `metadata.pluginRoot: "./plugins"`, and `plugins: [{"name": "sdd", "source": "./plugins/sdd", "description": …}]`. Leave `strict` at its default: components come from the plugin's own folder. No `version` here (3.5). No `engines` field (it breaks Claude Code v2.0.15–v2.1.75). The entry's `name` must equal `plugin.json`'s `name`.
- **3.4 `plugin.json`**: `name: "sdd"`, `version: "0.1.0"`, `description`, `author: {"name": "hack0xield"}`, `repository`, `license: "MIT"` (owner, 2026-12-22; `LICENSE` at the repo root), `keywords`. Default folders need no component paths.
- **3.5 Versioning.** Set `version` in `plugin.json` only (in both files, `plugin.json` wins and validate warns). A project gets a new copy only when the string changes, so a release is: bump semver, add a `CHANGELOG.md` entry, commit, tag `sdd--v<version>` (the docs' tag form), push. Rule of thumb: a `sdd.json` field removed or renamed is a major bump, a new skill or adapter a minor bump, a fix a patch.
- **3.6 Validation.** `claude plugin validate .` and `claude plugin validate plugins/sdd`, with `--strict` so warnings fail. `.github/workflows/validate.yml` runs both plus `pytest plugins/sdd/tests` on every push and PR **[P]**. No official Action exists, so install the CLI in the job; if CI isn't worth it, run the same commands from a `check.sh` at the repo root.
- **3.7 Local development loop.**
  - One session: `claude --plugin-dir ../claude-sdd-marketplace/plugins/sdd`. Edits apply on `/reload-plugins` or in the next session, with no version bump.
  - Install flow without pushing: `claude plugin marketplace add ../claude-sdd-marketplace`, then `claude plugin install sdd@claude-sdd`, then check with `claude plugin list` and `claude plugin details sdd`. Reset with `claude plugin marketplace remove claude-sdd`.
- **3.8 Install source.** The repo is public (checked 2026-12-22: the GitHub API says `public`, and an anonymous HTTPS `git ls-remote` answers), so projects declare the marketplace with the HTTPS git URL `https://github.com/hack0xield/claude-sdd-marketplace.git`, which needs no credentials on any machine. The `github-as-anon` alias (3.1) is only for pushing. `CLAUDE_CODE_PLUGIN_KEEP_MARKETPLACE_ON_FAILURE=1` keeps the last checkout when GitHub is unreachable.
- **3.9 Project declaration** (each consuming repo, committed): run `claude plugin marketplace add <3.8 URL> --scope project` and `claude plugin install sdd@claude-sdd --scope project`, then commit the `.claude/settings.json` they write. Expected keys: `extraKnownMarketplaces.claude-sdd.source` and `enabledPlugins: {"sdd@claude-sdd": true}`. Take the exact shape from the written file, not by hand. Every clone still runs the install once: a plugin enabled only in project settings is not fetched.
- **3.10 Updates.** Auto-update is off by default for this marketplace. To update: `claude plugin update sdd@claude-sdd`, then `/reload-plugins`. A project that must not move pins `ref` (a tag) on its marketplace source.
- **3.11 Pitfalls to keep.** Never rename the plugin or the marketplace once projects install it (renames need a `renames` map). Component paths start with `./` and stay inside the plugin. Symlinks to files outside the plugin are skipped. `${CLAUDE_PLUGIN_ROOT}` changes on every update, so persistent state such as `verify-plan`'s last passing run goes in the consuming repo's git dir, as it does today, or in `${CLAUDE_PLUGIN_DATA}`, never in the plugin folder. No Git LFS. Both variables are substituted in skill, agent and command text and in `hooks.json`, but they are not set inside the Bash tool, which is why commands go through `bin/` (2.3).

## 4. Part B: components

- **4.1 As is or nearly** (copy, then a small edit):
  - `_template/plan.md`: none.
  - `_template/spec.md`: "trader, admin" → "the user".
  - `ac-citations.py`: repo root from the working directory.
  - `git-guard.py`: repo root, and exempt `sdd:spec-editor` once a `claude -p` probe shows the `agent_type` a plugin agent carries (not documented; method in root `INSIGHTS.md` 2026-12-15).
  - `spec-editor.md`: owner wording.
  - `implementer.md`, `code-reviewer.md`: lint and test commands become `sdd-lint`/`sdd-test` (Part C).
- **4.2 Generalise** (Part D):
  - `docs/README.md` §2–§8 → plugin `docs/conventions.md`; this repo keeps an overlay (4.4).
  - `.claude/agents/README.md` → plugin `docs/flow.md`; the dated reasons → `RATIONALE.md`.
  - `spec-creator`, `implementation-planner`, `implement`, `reviewer`, `engineering-insights` (routing by the nearest folder with an `INSIGHTS.md`, else the root; `examples.md` rewritten), `session-review` and `session_metrics.py`, `/commit-main`, `check-spec.py`, `verify-plan.py`, `.claude/tests/`.
  - `.claude/skills/README.md`: its index form becomes `templates/skills-index.md`; each repo fills in its own rows.
- **4.3 Stay in this repo**: `onion-architecture`, `strategy-type`, `react-spa`, `deploy-ops`, `ui-design`, `design-sync`, `CLAUDE.md`, the `INSIGHTS.md` files, `permissions.deny`, `session-review/baselines.md` (moved to `docs/specs/agent-workflow/`), the `agent-workflow/` history, `docs/strategies/`. The vendored third-party skills stay too; the other repo installs them from their upstream marketplaces (sources in `.claude/skills/README.md`).
- **4.4 Overlay.** The plugin's `conventions.md` is the base. A repo's overlay (here `docs/README.md`, cut to §1 layout plus a "Project specifics" section) may only add the items the base names as project slots:
  - doc layout and ID prefixes;
  - the 7.12 list of what counts as contract;
  - the 7.11 cost note;
  - the `spec-creator` Interview "In this project, check" column;
  - EARS examples.

  Skills read the base, then the overlay `sdd.json` names. Only one spec here cites `docs/README.md` by number, so renumbering is cheap.

## 5. Part C: adapters (any stack, Python included)

- **5.1** `sdd.json` (sketch, final in D):

  ```json
  {
    "owner_term": "founder", "timezone": "Europe/Kyiv",
    "docs": {"root": "docs", "overlay": "docs/README.md", "specs": "docs/specs",
             "numbered": {"BTS": "product-backtester.md", "BIZ": "product.md", "DEV": "roadmap.md", "ARCH": "architecture.md"},
             "roadmaps": ["roadmap-backtester.md", "roadmap-agents.md"], "stage_id": "[AB]\\d(?:\\.\\d+)+",
             "tooling_folder": "agent-workflow", "max_steps": 8, "readme_limit_kb": 25},
    "projects": {
      "backtester": {"adapter": "python-uv", "check": "./check.sh", "check_full": "./check.sh --full",
                     "parts": {"web": {"adapter": "node-biome-vitest"}}}
    },
    "git": {"guard": true, "never_stage": ["**/deploy/targets/*.env", ".claude/settings.local.json"]}
  }
  ```
- **5.2** An adapter is one Python module with one small interface: `lint(files) -> argv`, `test(selection) -> argv`, `covered(argv, check_output) -> argv | None` (the `--collect-only` / `--list` proof that `verify-plan` uses to skip a rerun), and `detect(folder) -> bool` for `/sdd:init`.
- **5.3** Built in:
  - `python-uv`: today's ruff, pytest and `--collect-only` rules;
  - `node-biome-vitest`: today's biome, vitest and Playwright `--list` rules, including the `npm run test -t` exit-0 trap in root `INSIGHTS.md` 2026-12-14;
  - `generic`: commands from `sdd.json` only, run as written, no skip optimisation.

  More adapters (eslint, jest, go) are added when a real repo needs one.
- **5.4** A project's own adapter: `"adapter": "file:.claude/sdd/adapters/<name>.py"`, loaded with the same interface. No plugin release needed.
- **5.5** Commands the harness uses, all in `bin/`:
  - `sdd-lint <files>`: picks the adapter per file by path, for project and part;
  - `sdd-test <selection>`;
  - `sdd-check-spec`;
  - `sdd-verify-plan`;
  - `sdd-ac-citations`;
  - `sdd-session-metrics`.

  Skill and agent text names only these. "The harness decides what to pick" means `sdd-lint` decides by file path and config, not the model.
- **5.6** The check script contract (`docs/conventions.md`): a project's `check`/`check_full` command exits non-zero on failure and prints one `ok <stage>` or `FAIL <stage>` line per stage and `WARN …` lines. `verify-plan` reads only that. `backtester/check.sh` already does; `templates/check.sh` gives the shape.

## 6. Part D: build the plugin (marketplace repo; one session per phase)

- **6.1 Scripts.** Port `check-spec.py`, `verify-plan.py`, `ac-citations.py`, `git-guard.py` and `session_metrics.py` to `lib/sdd/`, with `config.py` (load `sdd.json`, find the repo root by `git rev-parse --show-toplevel`) and the three adapters. Write this repo's `sdd.json`. Port `.claude/tests/` and add fixture repos for a second layout and the `generic` adapter. Check: for every folder in `docs/specs/**`, `sdd-check-spec <folder>` prints the same as `python3 .claude/hooks/check-spec.py <folder>`; the same for `--coverage`, `--stage B1` and `verify-plan --changed` on a stored run; `pytest plugins/sdd/tests` passes.
- **6.2 Text.** Write `docs/conventions.md` from `docs/README.md` §2–§8 with numbered project slots (4.4), `docs/flow.md`, `RATIONALE.md`. Port the skills, agents and `/commit-main`: plugin-scoped names (`sdd:implementer`, `/sdd:implement`), `bin/` commands, owner wording, generic examples. Check: `grep -rniE 'backtester|MT5|founder|Kyiv|uv run|biome|BTS|BIZ' plugins/sdd` finds only the adapters and the tests' fixtures; `claude plugin validate --strict` passes.
- **6.3 `/sdd:init`** (skill, run in a new repo): detect projects and adapters, write `.claude/sdd.json`, the overlay from `templates/conventions-overlay.md`, `docs/specs/_template/` only if the owner wants local templates, root `INSIGHTS.md`, the skills index, a `check.sh` per project from the template if none exists, and print the `permissions.deny` and `CLAUDE.md` snippets. Check: run it in an empty git repo with a `pyproject.toml`, then in one with a `package.json`; `sdd-check-spec` passes on a sample spec in each.
- **6.4 Release 0.1.0** by 3.5.
- **6.5 Decouple from the three docs** (2.9–2.12), in the marketplace repo.
  - `lib/sdd/check_spec.py`: drop the `Stage:` item check, the requirement mapping (stage items and the requirement items they cite, each covered by a criterion or a reasoned non-goal), the cited-ID existence check, `--coverage` and `--stage`. Keep sections, status, EARS, provenance, unanswered questions, duplicate IDs, the spec–plan state rules, every plan check and the README size check. A spec's `Stage:` line becomes optional; older specs keep theirs.
  - `config.py` and `sdd.json`: remove `docs.numbered`, `docs.requirements`, `docs.roadmaps`, `docs.stage_letters`, `docs.stageless`; an `sdd.json` that still has them loads with a one-line warning, so this repo doesn't break before its own update.
  - `init.py` and `skills/init/SKILL.md`: no doc prefixes, roadmaps, stage letters or "missing doc" report; the overlay goes to `.claude/sdd-overlay.md` by default (`docs.overlay`, 2.13) and `templates/conventions-overlay.md` keeps only the slot items, no layout table; next step after setup is `/sdd:spec-creator <feature>`.
  - `skills/spec-creator`: Sources step reads what the repo's structure and `CLAUDE.md` point to for requirements; no status-roadmap row; the header's `Stage:` is optional (`templates/spec.md`: `- Sources: <where the requirements come from>` **[P]**); Map step only for sources that have item IDs.
  - `skills/implementation-planner`, `agents/code-reviewer`, `skills/spec-creator` Limits 4: "invariants and boundaries in the root and project `CLAUDE.md` and the docs they point to", never `architecture.md` by name.
  - `skills/implement`: no stage status; at Finish, decide whether the spec's decisions call for a change to a doc of the repo's overall structure and make it, citing the decision (2.11).
  - `agents/reviewer`: drop step 1 (source requirements) and the "Requirements" report table; criteria, decisions, tests, scope (step 5, minus the status roadmap and `architecture.md` exceptions, which become "docs `implement` changed for a decision") and step 6 stay.
  - `docs/conventions.md`: rewrite 1.2 (layout without the three docs), 1.3 (drop slot 1's ID prefixes; slot 6 "what `done` means for a stage" goes), 2.1 (IDs: spec items and the repo's own prefixes, if any), 3.2–3.4, 4.1 (stage statuses go), 5.3, 6.1, 7.5, 7.6, 7.9; `docs/flow.md` loses Stage end and the status-roadmap mentions; `RATIONALE.md` notes why (2.9).
  - Tests: update `test_check_spec.py`, `test_layouts.py`, `test_init.py`; add a spec with no `Stage:` line that passes, and an old `sdd.json` that loads with the warning.
  - Check: `pytest plugins/sdd/tests` passes; `validate --strict` passes on both levels; `grep -rnE 'architecture\.md|roadmap|stage item|numbered|--coverage|--stage' plugins/sdd` finds only RATIONALE and CHANGELOG history.
- **6.6 Release 0.2.0 and update this repo.** 0.2.0 by 3.5 (breaking before 1.0 is a minor bump **[P]**). Here: `claude plugin update sdd@claude-sdd`; remove the five keys from `.claude/sdd.json`; root `CLAUDE.md` gains the pointers the plugin no longer has: invariants, boundaries and contracts → `docs/architecture.md`; requirements a spec traces to → `docs/product.md`, `docs/product-backtester.md` through the stage items of `roadmap-backtester.md` and `roadmap-agents.md`; stage status → `docs/roadmap.md` §7 (`spec-creator` lists a new spec in its stage's row; a stage is `done` after deploy, overlay 9.6). Overlay: `docs/README.md` 9.2–9.5 move to `.claude/sdd-overlay.md` (`docs.overlay` points at it); its intro keeps the note that old `docs/README.md <n.n>` citations of sections 2–8 mean `conventions <n.n>`; 9.1 (IDs, stage items, extra docs, fix-spec folders) and 9.6 (stage done) move to `CLAUDE.md`; then `docs/README.md` is deleted, its layout table being covered by `CLAUDE.md` "Where things live", and every reference to it (`CLAUDE.md`, `docs/architecture.md` 28, the skills index, memory) points at the new places. Check: every spec in `docs/specs/` passes `sdd-check-spec`; a headless session here lists the `sdd:` skills.

## 7. Part E: switch this repo to the plugin

- **7.1** Install by 3.9 at project scope. Add `.claude/sdd.json`, cut `docs/README.md` to the overlay, rewrite `.claude/agents/README.md` and `.claude/skills/README.md` to point at the plugin, and update root `CLAUDE.md` (commands, `.claude/` map, owner = founder).
- **7.2** Delete what the plugin now ships: the five flow skills, the four agents, `/commit-main`, `.claude/hooks/*.py`, `.claude/tests/`, the `PreToolUse` hook in `.claude/settings.json`. Keep `permissions.deny`.
- **7.3** After 6.6, run one small B6 item through the whole flow with the installed plugin (spec → plan → implement → review). Then run `/sdd:session-review` on it and compare with `baselines.md`. Check: same steps and markers, no hook or `bin/` failure, cost within the spread of the earlier rows.
- **7.4** Record what the switch showed with `engineering-insights` (root `INSIGHTS.md`), then delete this plan.

## 8. Verification

- 8.1 Part A: `claude plugin validate --strict` passes on both levels; install from the local path and from GitHub through the alias works in a scratch repo.
- 8.2 Part D: the output comparison of 6.1 is identical; the grep of 6.2 is clean; `/sdd:init` works on both sample repos.
- 8.3 Part E: 7.3 passes; `git grep -n '.claude/hooks/'` finds nothing outside `docs/specs/agent-workflow/` history.
- 8.4 6.5–6.6: the checks of 6.5 and 6.6 pass; 7.3 then runs on 0.2.0.

## 9. Open questions

- 9.1 [NEEDS CLARIFICATION] Marketplace name and plugin name — **[P]** `claude-sdd` and `sdd`, so commands read `/sdd:implement`.
- 9.2 [NEEDS CLARIFICATION] GitHub Actions CI for the marketplace repo, or a local `check.sh` only — **[P]** Actions (3.6), since the repo is small and checks are cheap.
- 9.3 [NEEDS CLARIFICATION] The other repo's stack, to know whether `python-uv` and `node-biome-vitest` cover it in 0.1.0 or a third adapter is needed — **[P]** ship the two plus `generic`, add more when that repo runs `/sdd:init`.
- 9.4 Repo visibility: public, MIT (owner, 2026-12-22); the earlier **[P]** "private" was never checked against GitHub (3.4, 3.8).

## 10. Sources (Part A, read 2026-12-22)

- Create and distribute a marketplace: https://code.claude.com/docs/en/plugins/create-marketplace
- Host a marketplace (auth, versions, updates): https://code.claude.com/docs/en/plugins/host-marketplace
- Marketplace reference: https://code.claude.com/docs/en/plugins/marketplace-reference
- Plugin manifest reference (`version`, `${CLAUDE_PLUGIN_ROOT}`, `${CLAUDE_PLUGIN_DATA}`, `bin/`): https://code.claude.com/docs/en/plugins/manifest-reference
- Loading, caching, `--plugin-dir`, project scope: https://code.claude.com/docs/en/plugins/loading
- Official marketplace as a layout example: https://github.com/anthropics/claude-plugins-official
- Community scaffold and release-automation write-up (third party): https://dev.to/nagell/build-your-own-claude-code-marketplace-scaffold-structure-and-auto-updates-4n3f
- Community CI validation pattern (third party): https://instagit.com/anthropics/claude-plugins-community/github-actions-plugin-validation-claude.md
