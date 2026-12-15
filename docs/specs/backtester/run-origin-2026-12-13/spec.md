# Run origin: what a run was edited from, and Save as config moves the run

- Status: done
- Stage: — (a bug-fix spec has no stage item, `backtester/main-spec` 8.9). Fixes `bugs/bugs_2026-12-13.md` 3.1, 3.2, and the issues like them found in analysis.
- Supersedes: `B1-run-store` D-1, in part (D-3); `B2-run-panels` D-5, in part (D-3)
- Changed later: founder (2026-12-14, after this spec was done): AC-21
- Changed later: B3-live-launcher (2026-12-15, after this spec was done): AC-14
- Changed later: B3-drift-check (2026-12-15, after this spec was done): AC-2, AC-6

## 1. Problem and motivation

- 1.1 The founder (the only user, acting as admin) cannot see what a launched run changed from the config it was started from (bug 3.1). Run details lists the whole resolved config, with `params`, `risk` and `costs` each as one JSON text; runs `01M9PYJ8BDJYQ72VJK13BENNFM` and `01M9PXQARGP6MQ7AWS3A9BH89G` differ only in `params.early_exit` inside that text, and the founder compares by memory.
- 1.2 The record cannot answer it. It keeps the resolved config and the strategy name, not the base the run was edited from. Today's config file is no substitute: a repo config is edited and redeployed, a saved config can be edited by hand on the server, a type's new version changes a default the config leaves out, and a config can be deleted. A diff against it would change after the run.
- 1.3 The stored config has every type default filled in, while a config file leaves defaults out (`eurusd_a.json` sets two `params`; its runs' configs also hold the four others at the type's defaults). A diff must compare resolved values, or every default reads as a change.
- 1.4 A run saved as a new config stays under the config it was started from (bug 3.2). After Save as config… → `test1`, the run is still listed and counted under `eurusd_a`, and `test1` shows 0 runs, tier `untested`. The record's `strategy.name` is fixed because run folders are written once (`B1-run-store` D-1) and the name is inside `record_sha256`; the run index is rebuilt from records (`B1-run-store` AC-35).
- 1.5 Like 1.4, found in analysis: a later run of `test1` would not reuse the run saved as `test1` (its `record_sha256` holds `eurusd_a`), and a rerun of it would be listed under `eurusd_a` again (`B4-launcher` AC-22, `B1-run-store` AC-16 take the parent's `strategy.name`).

## 2. Goals

- 2.1 Every run stored from now on records the base it was compared with, as it was at launch, so Run details can say what the run changed and stays true for the run's life.
- 2.2 Run details opens with what the run changed from its strategy's config, then lists every parameter on its own line.
- 2.3 "Default" means the type's default, as in Launch (`fixes-2026-12-13` D-5).
- 2.4 Save as config… from a run moves that run to the new config: listed, counted and reused under it.
- 2.5 The Design canvas, `DESIGN.md` and the repo copy of the canvas show the new Run details before `implement` starts (D-6).
- 2.6 Changes items of done specs, each through a `docs/README.md` 5.4 note written by `implement`: `B1-run-store` AC-12, AC-13, AC-16, D-1; `B2-run-panels` AC-18, D-5; `B2-run-viewer` AC-4; `B4-api` AC-19; `B4-launcher` AC-29, AC-30.

## 3. Non-goals

- 3.1 A diff against a parent run — a run is compared with its strategy's config, never with the run it reran (founder, 2026-12-13); "rerun of" stays a fact in the Run record group (`B2-run-panels` AC-18).
- 3.2 Guessing an origin for runs stored before this spec — today's config may differ from the one they ran from (1.2); they show Parameters only (AC-11).
- 3.3 Marking edited runs in the Runs list, origin in the run summary or the MCP tools, and a Launch entry that starts from a run's stored base — Later, per the minimal-first rule; Rerun already opens Launch from the run.
- 3.4 The seed and the code and data versions in the diff — the Run record group shows them, and a rerun warns when one changed (`B1-run-store` AC-22).
- 3.5 Moving a run back, or renaming or deleting a saved config — Later (`B4-launcher` 3.4).
- 3.6 Bugs 2.1 and 4.1 — a separate spec (`fixes-2026-12-13` 3.1).

## 4. User stories

- 4.1 As the founder, I launch from `eurusd_a`, tick `params.early_exit` and set another period, open the run's Run details and read "Edited from `eurusd_a`", `params.early_exit: Off → On` and the period line, then every parameter on its own line.
- 4.2 As the founder, I save that run as `test1`; the run is now listed under `test1`, which shows 1 run, and its Run details still says "Edited from `eurusd_a`" and "Saved as `test1`".

## 5. Acceptance criteria

Terms used below: the run's **strategy** is the config named by its `strategy.name`, or, for a run with an empty name, the type's defaults. A run is **launched** when the API accepts its job, or when `bt run` or `bt rerun` starts. A config's **resolved values** are its values with the type's defaults filled in, as the run record stores a config.

### The base, recorded at launch (bug 3.1)

- **AC-1** WHEN a run is stored, its record shall hold its origin: the base kind (`config` or `defaults`), the config's name for `config`, the base's resolved values as they were at launch, which of those keys the base config itself set, and the base's period, or none for `defaults`. (covers `B1.27`, `BTS-1.10`)
- **AC-2** The base of a run shall be its strategy as read at launch: for a job from a config, with or without `overrides`, that config; for a rerun (`rerun_of`, `bt rerun`), the config named by the parent run's `strategy.name`; for `bt run <file>`, that file; for a job with a whole `config` or a rerun of a run with an empty name, the type's defaults. (covers `B1.27`, `BTS-1.10`) *Changed after this spec was done, by B3-drift-check AC-22 (D-2), 2026-12-15: the base of a replay is the replayed run's recorded config.*
- **AC-3** IF a rerun's strategy names a config that no longer exists at launch, THEN its base shall be the parent run's recorded base when that names the same config, and otherwise the record shall say the base was not found. (covers `B1.27`)
- **AC-4** The run record's `record_sha256` shall leave out the origin, so a run whose inputs match an earlier run's, stored before this spec or with another origin, still has that run's `record_sha256` and is reused (`B4-jobs` AC-29). (covers `B1.27`, `B4.8`)
- **AC-5** WHEN `GET /api/v1/runs/{run_id}` answers a run stored with an origin, its record shall hold that origin; for a run stored before this spec, none. (covers `B2.5`, `BTS-1.10`)

### Run details: Edited from (bug 3.1)

- **AC-6** WHEN the Run details tab is open on a run with an origin, the run viewer shall show, before the groups of `B2-run-panels` AC-18, a block naming the base ("Edited from `eurusd_a`", or from `<type>` defaults) and one line per leaf key, except the config's top-level `period` (AC-8 shows the period), whose value differs between the base's resolved values and the run's config, each with the key as a dotted path (as Launch rows name it), the base's value and the run's value. (covers `B2.5`, `BTS-1.10`) *Changed after this spec was done, by B3-drift-check AC-22 (D-2), 2026-12-15: on a replay the block is headed `Replay of <run_id>`, linking the replayed run.*
- **AC-7** WHERE a changed key's base value comes from a key the base config did not set, the line shall name that value as the type's default in the words of Launch rows (`fixes-2026-12-13` AC-6: `margin_zone_e50 default: On`); a key that has no value on one side shall show `—` there. (covers `B2.5`, `BTS-1.10`)
- **AC-8** WHERE the run's period (the record's `period`) differs from the base's period, or the base has none, the block shall show a period line with both periods. (covers `B2.5`, `BTS-1.10`)
- **AC-9** WHILE no key and no period differs, the block shall say the run has no changes from its base. (covers `B2.5`)
- **AC-10** WHEN the block shows a base of kind `config`, the run viewer shall compare the base's recorded resolved values with that config's resolved values today and say that the config has changed since the run when they differ, or that it no longer exists when it is gone; for kind `defaults`, it shall say so when the type's defaults today differ from the recorded ones. The diff lines stay those of the recorded base. (covers `B2.5`, `BTS-1.10`)
- **AC-11** WHEN the Run details tab is open on a run with no origin (stored before this spec, or AC-3's base not found), the block shall say the run's origin was not recorded, and show no diff. (covers `B2.5`)
- **AC-12** WHERE the run's `strategy.name` differs from the name of its recorded base, the block shall also say "Saved as `<strategy.name>`". (covers `B2.5`, `BTS-1.40`)
- **AC-13** The Parameters group, right after the block of AC-6 and before the other groups of `B2-run-panels` AC-18, shall list each leaf key of the run's config on its own line as a dotted path with its value, the keys AC-6 shows as changed marked `edited`, and no `period` (`fixes-2026-12-13` AC-12); no value shall be shown as JSON text but a list's or an object's that has no leaves. (covers `B2.5`, `BTS-1.10`)

### Save as config moves the run (bug 3.2)

- **AC-14** WHEN the admin saves a config with Save as config… in the run viewer, the API shall store the config as `B4-launcher` AC-29 says, and rename that run to the new config: its record's `strategy.name` set to the new name, the `period` inside its record's `config` set to the run's period, so that config equals the saved one, and `config_sha256` and `record_sha256` recomputed, with nothing else in its folder changed. (covers `B4.17`, `BTS-1.40`) *Changed after this spec was done, by B3-live-launcher AC-56 (D-9), 2026-12-15: for a live run whose record's config holds no `costs`, the saved config also holds the bar Costs while the record's config still holds none, so the two differ in `costs`.*
- **AC-15** WHEN a run has been renamed, `GET /api/v1/runs`, its `strategy` filter, the Runs page and `GET /api/v1/strategies` shall list and count it under the new name and no longer under the old one, so the new config shows 1 run and tier `rare`, and the run viewer shall show the new name and tier without a reload. (covers `B4.17`, `BTS-1.20`, `BTS-1.40`)
- **AC-16** WHEN `bt runs reindex` rebuilds the index, a renamed run shall be indexed under its new name. (covers `B1.29`, `BTS-1.40`)
- **AC-17** WHEN the admin saves a config with Save as config… on the page of a `queued` or `running` job, and the job later ends `done`, its run, a reused run included, shall be renamed to that config as AC-14 says. (covers `B4.17`, `BTS-1.40`)
- **AC-18** WHEN Save as config… is used on Launch, or on the page of a `failed` or `cancelled` job, the API shall store the config and rename no run. (covers `B4.17`)
- **AC-19** WHEN a renamed run is saved as a config again, it shall be renamed to the latest name. (covers `B4.17`)
- **AC-20** IF the run was deleted before the save, THEN the API shall still store the config and rename nothing. (covers `B4.17`)
- **AC-21** WHEN the Save as config… dialog is opened from a run or a running job, it shall say that the run will be listed under the new name. (covers `B4.17`, `BTS-1.40`) *Changed after this spec was done, by the founder, 2026-12-14: the dialog shows no explanatory text; the run still moves (AC-14, AC-17).*
- **AC-22** WHEN a job reruns a renamed run, or names the new config with no `overrides`, its run shall carry the new name, so a job that matches the renamed run in every input reuses it (`B4-jobs` AC-29). (covers `B4.17`, `B4.8`, `BTS-1.40`)

### Design

- **AC-23** WHEN the founder has approved the change on the Design canvas, the RunViewerDetails, RunViewerDetailsDark, RunViewerPhoneDetails and RunViewerPhoneDetailsDark artboards shall show the Run details of AC-6–AC-13, and the RunViewerSave artboard the dialog of AC-21 (Launch's LaunchRerunSave keeps its dialog, as AC-18 renames no run there). (covers `B2.5`, `B4.17`)
- **AC-24** WHEN the canvas change is approved, `backtester/web/DESIGN.md` (the run viewer's Run details, the Save as config dialog) shall describe it, and `backtester/web/design/canvas/` and `design/screens/` shall hold the approved artboards (`design-sync`). (covers `B2.5`, `B4.17`)
- **AC-25** The built Run details and Save as config… dialog shall match the approved artboards, in light and dark and on the phone layout, checked with screenshots (skill `ui-design`). (covers `B2.5`, `B4.17`)

### Save as config: a failed rename (bug 3.2)

- **AC-26** IF the config is stored but its run cannot be renamed, THEN the API shall keep the stored config, leave the run's record and index row unchanged, and answer 500 with a `detail` naming the run. (covers `B4.17`)

## 6. Edge cases

- 6.1 Launch from `eurusd_a`, Run with no edits and the config's period → "No changes" (AC-9).
- 6.2 Launch from `eurusd_a`, `costs.min_spread_points` 4 → 6 → one line, `4 → 6`.
- 6.3 Launch from `eurusd_a`, Set to default on `early_exit` → the `overrides` delete the key; the line reads `Off → On`, the run's value being the type's default.
- 6.4 Launch from `margin_zone_e50` defaults → "Edited from `margin_zone_e50` defaults"; keys the type gives no default for (`instruments`, `costs.spread_points`) show `— → <value>`; the period line shows `—` for the base.
- 6.5 A job from an agent with a whole `config` → base `defaults`, as 6.4.
- 6.6 A rerun of a run of `eurusd_a`, with `params.zigzag_depth` changed → its lines compare with `eurusd_a` at the rerun's launch, so they hold every difference from `eurusd_a`, not only `zigzag_depth`.
- 6.7 `risk.mode` switched from `fixed` to `money` → `risk.mode` and the keys of each mode that exist on one side only, with `—` on the other.
- 6.8 `eurusd_a.json` edited after the run → the diff is unchanged; the block says `eurusd_a` has changed since the run (AC-10).
- 6.9 A run of a type whose new version changed a default the config leaves out → the block says the config has changed since the run, as its resolved values differ.
- 6.10 A run saved as `test1` and then rerun with no edits → the rerun is named `test1`, its base is `test1`, "No changes"; run reuse may answer it with the renamed run (AC-22).
- 6.11 A run saved as `test1` while `eurusd_a` keeps other runs → only that run moves; `eurusd_a`'s count drops by one.
- 6.12 The job-finished event of a run later renamed → the event keeps the name it was sent with; events are not rewritten (`B4-api` AC-24).
- 6.13 A run renamed while another browser tab shows it → that tab shows the old name until it reloads.
- 6.14 Two runs with the same `record_sha256` under `eurusd_a`, one renamed → `eurusd_a` still counts the other; the renamed one counts under its new name.
- 6.15 A run whose record cannot be rewritten (disk full) → the config is stored and stays; the run keeps its name; the save answers 500 naming the run (AC-26).

## 7. Non-functional requirements

- 7.1 Integrity: a rename either changes the record and its index row together or changes neither; a crash in between leaves a record that `bt runs reindex` indexes as it reads.
- 7.2 Languages: every new text is in English and Russian (`?lang=ru`).
- 7.3 Accessibility: `edited` and the changed lines are told apart by text, not by colour alone (skill `ui-design`).

## 8. Inputs (provenance)

- 8.1 Bug reports and their analysis — [reused: `docs/specs/backtester/bugs/bugs_2026-12-13.md` 3.1, 3.2]
- 8.2 The run record, its hash and the hash's exclusions — [reused: `B1-run-store` AC-12, AC-13, D-1, D-4]
- 8.3 Config files, saved configs and the type schemas with their defaults — [reused: `B4-launcher` D-1, `B1-strategy-sdk`, `GET /api/v1/strategy-types`]
- 8.4 Jobs from a config, a whole config or a run, and run reuse — [reused: `B4-api` AC-17, AC-19, `B4-launcher` AC-19, AC-22, `B4-jobs` AC-29]
- 8.5 The run index and its rebuild — [reused: `B1-run-store` AC-35–AC-37]
- 8.6 Run details groups, the run's period only, and the meaning of "default" — [reused: `B2-run-panels` AC-18, `fixes-2026-12-13` AC-6, AC-12, D-4, D-5]
- 8.7 Save as config… — [reused: `B4-launcher` AC-28–AC-30]
- 8.8 Design canvas "Backtester web UI design" and its repo copy — [reused: `backtester/web/DESIGN.md`, `backtester/web/design/canvas/`]
- 8.9 The base's resolved values and today's comparison — [deterministic: config files and type schemas]; no MT5 request and no LLM call.
- 8.10 Deleting a run, until this spec the only write of `api` to run folders and the run index — [reused: `B2-run-panels` D-5, `B2-run-viewer` AC-4]

## 9. Untrusted inputs

- 9.1 Config values and names, saved by the admin or edited by hand on the server — validated by the type's schema and the config-name rule (`B4-launcher` AC-32); data: shown as plain text, never run.

## 10. Decisions

- **D-1** The origin is stored in the run's record at launch, as the base's resolved values plus the keys the base set, and left out of `record_sha256` (AC-1, AC-4). Why: only a copy kept with the run stays true when the config changes or goes (1.2); resolved values keep defaults from reading as changes (1.3) while the set keys still let a line name the type's default (D-5 of `fixes-2026-12-13`); outside the hash, runs stored before keep matching new ones for reuse. Rejected: storing the job's `overrides` — they hold the new values, not the old ones; storing the config file as read — every default it leaves out would read as a change; diffing against today's file — changes after the run.
- **D-2** A run is always compared with its strategy, the config its name gives, as read at launch, never with the run it reran (founder, 2026-12-13). Why: the founder thinks of a run as a variant of its config; a chain of reruns would otherwise show only the last step. Rejected: "Edited from run <id>" — it hides what differs from the config.
- **D-3** Save as config… from a run renames that run: its record's `strategy.name` is set to the new name and `record_sha256` recomputed; nothing else in the run folder changes (founder, 2026-12-13). The rename also sets the `period` inside the record's `config` to the run's period and recomputes `config_sha256`: Save as config… stores the run's period (`B4-launcher` AC-29), so the record's config then equals the new config, and a job of it with the same inputs has the run's `record_sha256` (AC-22) (founder, planning 2026-12-13). The API renames the run itself, as it deletes one: one SQLite transaction changes the run's index row, `record.json` is replaced whole, and the transaction commits only after that, so a failure leaves both as they were (7.1, AC-26). Partly replaces `B1-run-store` D-1 (run folders written once): `record.json` may change, only in these fields and only through a rename. Partly replaces `B2-run-panels` D-5 and changes `B2-run-viewer` AC-4: `api` writes a run folder and the run index to delete or rename a run (founder, planning 2026-12-13). `implement` updates ARCH-2.6 and `backtester/main-spec` 2.4 and 4.3.3 to say so. Why: the index, tiers, reindex, reruns and run reuse all follow the name with no other change; the origin (D-1) keeps where the run was started from, which was the reason the name had to stay. Rejected: a `saved_as` field outside the hash, or a separate file beside the record — reindex needs another rule, a rerun of the run goes back to the old name unless another rule says otherwise, and a run of the new config never reuses it, so the config counts two identical runs; a SQLite table — the index would stop being derived from the folders; keeping the base config's period in the renamed record — a job of the new config never matches the run unless the run used the base's own period, so the new config again counts two identical runs; the worker making every rename — it is asynchronous, so the run viewer would wait for it to show the new name (AC-15).
- **D-4** Every run saved as a config moves, changed or not (founder, 2026-12-13). Why: Save as config… from a run says "this run is that config's"; a run with no changes still has exactly the new config's values. Rejected: keeping unchanged runs under their base config — the new config would show 0 runs although a run of it exists.
- **D-5** The v1 contract keeps its shape: `contract/v1.json` and `contract/mcp-v1.json` are not changed. In v1 run lists, summaries, the `strategy` filter and tiers, `strategy` is the run's current name. The origin is in the record answer, which is outside the contract, and the save operation stays outside it (`B4-launcher` AC-48). Why: agents read the name a run is listed under; the origin is for the run viewer. Rejected: adding the origin to the summary now — no agent needs it yet (3.3).
- **D-6** The design changes first, in its own session before `implement`, as in `fixes-2026-12-13` D-2: a design round on the Design canvas changes the artboards of AC-23 (skill `ui-design`), the founder approves, then `DESIGN.md` and the repo copy (`design-sync`) are written and committed. `implement` builds from the approved `DESIGN.md` and `design/screens/`; a design gap it finds goes back to the canvas in a design session, not into the code (founder, planning 2026-12-13). Why: `DESIGN.md` changes only after the canvas is approved (skill `ui-design`), and `implement` runs its steps in subagents that can't edit the canvas or wait for the founder. Rejected: the implementing session changing the canvas and waiting for approval — the flow has no step for it (`fixes-2026-12-13` D-2).
- **D-7** Built after `fixes-2026-12-13` is done. Why: AC-7 uses its default wording (AC-6, D-5) and AC-13 extends its Parameters without `period` (AC-12, D-4).

## 11. Open questions

_None._
