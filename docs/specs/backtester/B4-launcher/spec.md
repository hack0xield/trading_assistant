# B4: Launcher: start a backtest from the UI, job page and jobs list, rerun, save as config

- Status: done
- Stage: `B4.16`, `B4.17` — Done when: "the founder runs a backtest from the UI and sees its result; Claude/OpenClaw can run a backtest through MCP and return the run link; two sessions asking for the same run get one job."
- Supersedes: — (settles the part `B4-api` D-5 left open, jobs from a whole config, in D-2; D-6 changes `B4-api` AC-17)
- Changed later: fixes-2026-12-13 (2026-12-13, after this spec was done): AC-2, AC-4, AC-6, AC-7
- Changed later: run-origin-2026-12-13 (2026-12-13, after this spec was done): AC-29, AC-30
- Changed later: B6-open-access (2026-12-14, after this spec was done): AC-47, 7.3
- Changed later: B3-live-launcher (2026-12-15, after this spec was done): AC-20, AC-21, AC-22, AC-29
- Changed later: B3-live-view (2026-12-14, after this spec was done): 3.2

## 1. Problem and motivation

- 1.1 The founder can start a backtest only through `bt run` or `POST /api/v1/jobs` behind the SSH tunnel; the web UI, the main interface (BTS-1.29), has no Launch page, no Rerun and no Save as config, though the approved design has them (`backtester/web/DESIGN.md`, Launch and LaunchRerunSave artboards; found 2026-12-13: no `/launch` route).
- 1.2 A job has no run ID until it is `done` (`B4-jobs` D-1), so the design's running state at `/runs/<id>` cannot show a queued or running job, and nothing in the UI shows a job that failed.
- 1.3 Strategy configs are copied into the image at build time from the founder's working tree (`backtester/Dockerfile`), and the server has no repo checkout, so nothing on a target can write a config.
- 1.4 Rerun exists only as `bt rerun` (`B1-run-store` 3.10); B4.17 asks for it in the UI and the API.
- 1.5 User: the admin (the founder), on desktop, through the SSH tunnel (BTS-1.23, BTS-1.43).

## 2. Goals

- 2.1 Pick a strategy type's defaults or a config, see every setting grouped by category with its default and range, change some, press Run and see the result in the viewer (B4.16, BTS-1.38).
- 2.2 Follow a job from Run to its result, and find a failed or cancelled job again after closing its page, until the admin removes it (D-4).
- 2.3 Rerun a run from the viewer: the same Launch form, filled from the run (B4.17, D-3).
- 2.4 Save the form's values, or a run's, as a named config that survives redeploys (B4.17, D-1).

## 3. Non-goals

- 3.1 `BTS-1.24` — traders reach runs through the assistant, whose MCP tools stay as `B4-mcp` built them: `run_backtest` with overrides already covers changed parameters (BTS-1.4), and saving configs is the admin's (BTS-1.23). The API's rerun (AC-22) is open to any API caller.
- 3.2 `B3.11`, `BTS-1.39` — the Live and Signal segments of the Launch form are not shown until `B3-live-view`. *Changed after this spec was done, by B3-live-view 1.4, 2026-12-14: row 31 of `backtester/main-spec` was split (founder); the Live and Signal segments come with `B3-live-launcher`.*
- 3.3 Phone layouts of Launch, the job page and the Jobs block — the control panel is desktop-first (BTS-1.43), and on the public proxy they are hidden (AC-44).
- 3.4 Later, per the minimal-first rule (founder, 2026-12-13): the Price data panel beside the form, stage ticks on the job page (✓ Price data ✓ Simulation), a config JSON preview, renaming or deleting saved configs, copying saved configs into the git repo, adding or removing datasets in the form, a warning on leaving Launch with edits, and a seed field.
- 3.5 `bt run` on a saved config — `bt run` takes a file path; saved configs run through the UI and the API.

## 4. User stories

- 4.1 As the admin, I pick `margin_zone_e50/eurusd_c`, switch `take_profit` to `mz100`, press Run, watch the job page reach `Running · 46%`, and land on the new run's viewer when it finishes.
- 4.2 As the admin, I open a run from last week, press Rerun, change `risk.volume`, run it, and save the new values as `eurusd_c_vol2`.
- 4.3 As the admin, I come back the next day, see a failed job in the Jobs block on Runs, read its error, press Edit and run again, fix the period and run it; then I remove the failed job.

## 5. Acceptance criteria

### Launch form (B4.16)

- **AC-1** WHEN the admin opens Launch, the launcher shall list every strategy type of `GET /api/v1/strategies`, each with a defaults entry and its configs (saved ones included, D-1) with their tiers, filterable by a text that matches the type or the config name. (covers `B4.16`, `BTS-1.38`, `BTS-1.21`)
- **AC-2** WHEN the admin picks a type's defaults entry, the form shall show every field of the type's config schema (`GET /api/v1/strategy-types`) except `type`, each filled with its schema default, and empty where the schema gives none. (covers `B4.16`, `BTS-1.38`) *Changed after this spec was done, by fixes-2026-12-13 AC-1, 2026-12-13: a field the schema allows only one value for starts at that value (`margin_zone_e50` `timeframes` M1 and H4).*
- **AC-3** WHEN the admin picks a config, the form shall show the fields of AC-2 filled with the config's values, and with the schema default for a field the config leaves out. (covers `B4.16`, `BTS-1.38`)
- **AC-4** The form shall group its fields as Instrument and period, Risk, Costs, Account, Datasets, then one group per `params` category (`x-category`) in the schema's order, and show in each row the field's dotted key, its schema description, its control, its default or "No default", and its allowed range or choices. (covers `B4.16`, `BTS-1.38`) *Changed after this spec was done, by fixes-2026-12-13 AC-6 (D-5), 2026-12-13: the row names the type's default with the type's name (`margin_zone_e50 default: 12`), or says the type gives none (`margin_zone_e50 default: none`).*
- **AC-5** The form shall give a number a numeric input with its unit, a boolean an on/off control, a field with a closed set of values (an enum, or a `oneOf` of constants or of modes) a choice among them, a field that takes a number or one of a closed set of constants (`costs.spread_points`: an integer or `"bar"`) a choice among each constant and a number, with the numeric input and its unit shown while the number is chosen (the Launch artboard's Fixed | Per M1 bar), and `instruments` a choice among the symbols of the Data page's price table plus the current value. (covers `B4.16`)
- **AC-6** IF a schema field has a kind AC-5 gives no control for, THEN the form shall show its current value as JSON text, not editable, and send it unchanged **[P]**. (covers `B4.16`) *Changed after this spec was done, by fixes-2026-12-13 AC-2, 2026-12-13: a field the schema allows only one value for is shown as that value in plain text with "Fixed by `<type>`", not as JSON text.*
- **AC-7** WHILE a field's value differs from the value the form started from, its row shall show `edited` and a Reset action naming the starting value, and the header shall offer Reset edits, which puts back every field. (covers `B4.16`, `BTS-1.38`) *Changed after this spec was done, by fixes-2026-12-13 AC-8–AC-11 (D-5, D-6), 2026-12-13: Reset splits into Undo edit (back to the value the page opened with) and Set to default (the type's default), each naming its value in its tooltip and label; the header's Reset edits becomes Undo all edits, which also puts back the period and the dataset choices.*
- **AC-8** IF a field the schema requires is empty, a value is outside its range or not one of its choices, or `period.to` is before `period.from`, THEN the form shall show what is wrong under that field and keep Run disabled until no field is wrong. (covers `B4.16`)
- **AC-9** WHILE the admin types a valid day in `period.from` or `period.to`, the form shall show under it the run's start (00:00 of the from day) or end (00:00 of the day after the to day) in broker server time and in the browser's time zone, each with its UTC offset (`backtester/main-spec` 4.7.5, `B1-walking-skeleton` D-2). (covers `B4.16`)
- **AC-10** The form shall offer, for each dataset in the config's `datasets`, "Latest when the run starts" with the latest version's number, or any stored version of that dataset as the Data page lists them, and send the choice as `<name>` or `<name>@<n>` (`B1-reference-data` AC-21). (covers `B4.16`)
- **AC-11** The summary panel shall show the strategy type and version, the config name or "defaults", the instrument and timeframes, the period, the risk, the number of edited fields and what they were edited from (a config, the defaults or a run), and the Run button. (covers `B4.16`, `BTS-1.38`)

### Starting a job (B4.16)

- **AC-12** WHEN the admin presses Run on a form started from a config, the launcher shall send one job with that config's `strategy`, `from` and `to` from the period fields, and `overrides` holding exactly the fields that differ from the config file, each key the form dropped from it (a risk mode switch, a Remove of AC-26) as `null`, and never `config`, so the run keeps the config's name and counts toward its tier (`B4-api` AC-17, AC-19, D-6). (covers `B4.16`, `BTS-1.38`)
- **AC-13** WHEN the admin presses Run on a form started from a type's defaults, the launcher shall send one job carrying the form's whole config (AC-17, D-2). (covers `B4.16`, `BTS-1.38`)
- **AC-14** WHEN the admin presses Run again with the same values, by a double click or after an answer was lost, the launcher shall get the job of the first press and start no second one (`B4-jobs` AC-28, AC-30). (covers `B4.16`)
- **AC-15** WHEN the API answers the job, the UI shall open that job's page, `/jobs/<job_id>` (D-4). (covers `B4.16`, `BTS-1.38`)
- **AC-16** IF the API refuses the job (422 or 429), THEN the summary panel shall show the answer's `detail`, the form shall keep its values, and no page shall open. (covers `B4.16`)

### Jobs from a whole config (D-2)

- **AC-17** WHEN `POST /api/v1/jobs` gets `config`, a whole config object, in place of `strategy`, the API shall validate it by its type's schema and ranges as `bt run` validates a config file, take `from` and `to` from the body or else from the config's `period`, and store the job; its run shall have an empty strategy name and count toward no strategy's tier. (covers `B4.16`, `BTS-1.38`)
- **AC-18** IF a job body holds none or more than one of `strategy`, `config` and `rerun_of`, or holds `config` with `overrides`, or its `config` fails its type's schema, THEN the API shall answer 422 with a `detail` naming the field, and store no job. (covers `B4.16`, `B4.17`)
- **AC-19** The job answer (`B4-jobs` AC-6) shall also hold `config` (the resolved config the job runs), `overrides` (as sent, or null) and `rerun_of` (a run ID, or null); for a job from `config`, its `strategy` shall be the type alone, `<type>`. (covers `B4.16`, `B4.17`)

### Rerun (B4.17)

- **AC-20** WHEN the admin presses Rerun in the run viewer, the UI shall open the Launch form filled from the run's stored config and period, with each dataset pinned to the version the run read, and a note naming the run it reruns (D-3). (covers `B4.17`, `BTS-1.40`) *Changed after this spec was done, by B3-live-launcher AC-54 (D-9), 2026-12-15: for a live run whose record's config holds no `costs`, the form's Costs are the bar Costs (`spread_points` `"bar"`, every other Costs field at its default).*
- **AC-21** WHEN the admin presses Run on a rerun form, the launcher shall send one job with `rerun_of` the run's ID, `from` and `to` from the period fields, and `overrides` holding exactly the fields that differ from the run's config, each key the form dropped from it (a risk mode switch, a Remove of AC-26) as `null`, and never `config` (D-6). (covers `B4.17`, `BTS-1.40`) *Changed after this spec was done, by B3-live-launcher AC-55 (D-9), 2026-12-15: for such a run, `overrides` hold the fields that differ from its config with the bar Costs.*
- **AC-22** WHEN `POST /api/v1/jobs` gets `rerun_of` naming a stored run, the job's run shall be made as `bt rerun` makes it (`B1-run-store` AC-16–AC-21): from that run's config with `overrides` merged per `B4-api` AC-17 and AC-50, its period and seed unless the body gives `from`, `to` or `seed`, the month and dataset versions it read, its strategy name, and `rerun_of` in its record. (covers `B4.17`, `BTS-1.40`) *Changed after this spec was done, by B3-live-launcher AC-52 (D-9), 2026-12-15: for such a run, the base config is its config with the bar Costs.*
- **AC-23** WHERE a rerun job's `overrides` sets `datasets`, its run shall read each dataset as that list says, the pinned version or the latest one, not the version the original run read **[P]**. (covers `B4.17`)
- **AC-24** IF `rerun_of` is not a run ID or names no stored run, THEN the API shall answer 422 with a `detail` naming `rerun_of` and the ID, and store no job. (covers `B4.17`)
- **AC-25** IF a rerun's merged config fails its type's current schema, THEN the API shall answer 422 with a `detail` naming the field, and store no job. (covers `B4.17`)
- **AC-26** WHEN the Launch form opens on values that fail the type's current schema (a rerun of a run whose parameter was since renamed or removed, a config file edited by hand), it shall mark each failing field with the reason, list each key the schema no longer has with its value and a Remove action, and keep Run disabled until none fails. (covers `B4.17`, `BTS-1.40`)
- **AC-27** WHEN a rerun job changes nothing and the code and data versions are those of the run it reruns, the job shall end `done` with that run and `reused` true, and the viewer shall show the reused note of `backtester/web/DESIGN.md` (`B4-jobs` AC-29, D-3). (covers `B4.17`, `BTS-1.40`)

### Save as config (B4.17)

- **AC-28** WHEN the admin chooses Save as config… on Launch, the dialog shall ask for a name, show the file it will be, `strategies/<type>/<name>.json`, and on Save store the form's values, period and dataset choices included, as a new config of that type. (covers `B4.17`, `BTS-1.40`)
- **AC-29** WHEN the admin chooses Save as config… in the run viewer or on a job page, the dialog of AC-28 shall store that run's or job's config and period. (covers `B4.17`, `BTS-1.40`) *Changed after this spec was done, by run-origin-2026-12-13 AC-14, AC-17 (D-3, D-4), 2026-12-13: the save also renames that run, or the job's run once it ends `done`, to the new config.* *Changed after this spec was done, by B3-live-launcher AC-56 (D-9), 2026-12-15: for such a live run, the stored config also holds the bar Costs.*
- **AC-30** WHEN a config is saved, `GET /api/v1/strategies` shall list it under its type as `untested` until a run of it completes, `GET /api/v1/strategies/{type}/{name}` shall answer it, and a job naming it shall run it. (covers `B4.17`, `BTS-1.40`) *Changed after this spec was done, by run-origin-2026-12-13 AC-15 (D-4), 2026-12-13: a config saved from a run is listed with 1 run, tier `rare`, since that run moves to it.*
- **AC-31** WHEN `./deploy.sh <target>` redeploys or a service restarts, every config saved on that target shall stay, unchanged (D-1). (covers `B4.17`, `BTS-1.40`)
- **AC-32** IF the name does not match `^[a-z0-9][a-z0-9_]{0,63}$`, the config-name rule of `B1-strategy-sdk` AC-7 within 64 characters, THEN the API shall answer 422 with a `detail` naming the name, store nothing, and the dialog shall show the `detail`. (covers `B4.17`)
- **AC-33** IF a config of that type and name exists, in the image or saved, THEN the API shall answer 409 with a `detail` naming the config, overwrite nothing, and the dialog shall show the `detail`. (covers `B4.17`)
- **AC-34** IF the config to save fails its type's schema, THEN the API shall answer 422 with a `detail` naming the field, and store nothing. (covers `B4.17`)
- **AC-35** IF a saved config and a config in the image share a type and name, THEN `GET /api/v1/strategies` shall list it once and every read and job shall use the image's file **[P]** (D-1). (covers `B4.17`)
- **AC-36** WHEN `./backup.sh <target>` or the daily backup runs, the snapshot shall hold the target's saved configs, and `./restore.sh` shall restore them with the rest (`B1-run-store` D-7). (covers `B4.17`)

### Job page and Jobs block (D-4)

- **AC-37** WHILE a job is `queued` or `running`, its page shall show its status (`Queued · <n> in line`, counting the queued jobs created before it, or `Running`), its progress line, what was requested (strategy, edited fields, instrument, timeframes, period, datasets), when it was queued and started, and Cancel…. (covers `B4.16`, `BTS-1.38`)
- **AC-38** WHILE a running job's progress line is `processed <YYYY-MM>`, its page shall show a percentage: the period's months up to and including that month over all the period's months. (covers `B4.16`)
- **AC-39** WHEN a job becomes `done`, its open page shall turn into the run viewer of its run, `/runs/<run_id>`, with no reload, within 5 s **[P]**; with `reused` true the viewer shall show the reused note. (covers `B4.16`, `BTS-1.38`)
- **AC-40** WHEN the admin confirms Cancel…, the UI shall cancel the job (`B4-jobs` AC-24, AC-25), and its page shall show it cancelled. (covers `B4.16`)
- **AC-41** WHILE a job is `failed` or `cancelled`, its page shall show what was requested, its `error_code` and `error`, and Edit and run again, which opens the Launch form filled with the job's config and period, started from the same config, defaults or run, with its overrides marked edited. (covers `B4.16`, `B4.17`)
- **AC-42** WHERE a failed job's `error_code` is `short_history`, its page shall show the day the history starts and a Run from <day> action that sends the same request with `accept_short_history` true (`B4-api` AC-23). (covers `B4.16`, `BTS-1.16`)
- **AC-43** WHILE jobs that are `queued`, `running`, `failed` or `cancelled` are stored, the Runs page shall show a Jobs block above History listing them newest first, each with its status glyph, strategy, period, the error of a failed job and its created time, each opening its job page. (covers `B4.16`)
- **AC-44** WHEN the admin confirms Remove… on a `failed` or `cancelled` job, the API shall delete the job, so it leaves the Jobs block and `GET /api/v1/jobs`, and `GET /api/v1/jobs/{job_id}` answers 404; its event in the feed shall stay (`B4-api` AC-24). (covers `B4.16`)
- **AC-45** IF Remove names a `queued`, `running` or `done` job, THEN the API shall answer 409 with `detail` `job <job_id> is <status>` and change nothing. (covers `B4.16`)

### Access and contract

- **AC-46** WHERE `GET /api/v1/access` does not say that writes are allowed (the public proxy), the UI shall hide Launch in the top bar, Rerun and Save as config… in the run viewer, and the Jobs block, and `/launch` and `/jobs/…` shall show one line saying they work only through the SSH tunnel (D-5). (covers `B4.16`, `BTS-1.23`)
- **AC-47** IF a request to save a config, remove a job or start a job reaches the public proxy, THEN the proxy shall not pass it to `api` (`B2-run-viewer` D-2). (covers `B4.16`, `B4.17`) *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`.*
- **AC-48** The v1 contract file shall hold the job body fields `config` and `rerun_of` and the answer fields of AC-19 as additions (`B4-api` AC-33), and the save and remove operations shall stay outside it (`B4-api` AC-34, D-5). (covers `B4.17`)

### On the server

- **AC-49** WHEN `./deploy.sh server` has exited 0, through the SSH tunnel the admin shall start a backtest from Launch with one edited field, see its job page turn into its run's viewer, save the run as a config, and after a second `./deploy.sh server` find that config in Launch. (covers `B4.16`, `B4.17`, `BTS-1.38`, `BTS-1.40`)

### Overrides that delete a key (D-6)

- **AC-50** WHEN `POST /api/v1/jobs` gets `overrides` with a key whose value is `null`, at any depth, the API shall remove that key from the base config (the config of `strategy`, or the run's config for `rerun_of`) before it validates the merged config, and a `null` for a key the base lacks shall change nothing. (covers `B4.16`, `B4.17`)
- **AC-51** The description of `overrides` in the v1 contract file and in the MCP `run_backtest` tool shall say that a `null` value deletes the key from the base config (D-6). (covers `B4.16`, `B4.17`)

## 6. Edge cases

- 6.1 A config file that is not readable JSON → picking it shows the API's 404 `detail` (`B4-api` AC-3) and no form.
- 6.2 Rerun of a run whose strategy type no longer exists → Launch shows `unknown strategy type <t>` and no form; Run is not offered.
- 6.3 Rerun of a run stored before `B1-run-store` or `B1-reference-data` → no strategy name, no versions: the form shows datasets as "Latest", and the run is made as `B1-run-store` 6.16 says.
- 6.4 The run is deleted between opening a rerun and pressing Run → 422 naming `rerun_of` (AC-24), shown in the summary panel.
- 6.5 Two tabs press Run on the same values → one job (`B4-jobs` AC-28).
- 6.6 A rerun and a plain request with the same config while one is queued → one job (`B4-jobs` AC-27, AC-28); the versions they read differ only after a month is fetched again.
- 6.7 Queue full → 429 `detail` in the summary panel (AC-16).
- 6.8 A job removed while its page is open → the page shows `no job <job_id>` and a way back to Runs.
- 6.9 A failed rerun job → Edit and run again keeps `rerun_of` (AC-41).
- 6.10 A config saved on `local` → not on `server`; targets keep their own saved configs.
- 6.11 The assistant lists and runs saved configs through MCP like the image's, as they are in `GET /api/v1/strategies`; it cannot save one (3.1).
- 6.12 Leaving Launch with edits → they are lost, with no warning (3.4).
- 6.13 A config names a symbol not in the price table → it stays the current choice (AC-5); a job on it fails as `bt run` does if the broker lacks it (`B4-api` 6.3).
- 6.14 The founder copies a saved config into the repo and deploys → the image's file wins (AC-35); the saved copy stays on the volume, unused.
- 6.15 No queued, running, failed or cancelled job → no Jobs block on Runs.
- 6.16 `overrides` sets a required key to `null` (`costs.spread_points`) → 422 naming the field (`B4-api` AC-18).
- 6.17 `overrides` holds `type` or `period` as `null` → 422, as for any value (`B4-api` AC-18).
- 6.18 `overrides` gives an object with a `null` inside for a key the base lacks or holds as a non-object → the `null` key is left out of the new object (RFC 7386), so it changes nothing.
- 6.19 A rerun form or a config form with no edits → `overrides` is empty or left out, so the request matches the run's or the config's own (AC-27, `B4-jobs` AC-27).

## 7. Non-functional requirements

- 7.1 Performance: the form shows within 1 s **[P]** of picking an entry, through the SSH tunnel to `server`.
- 7.2 Languages: every interface text Launch, the job page and the Jobs block add exists in English and Russian (BTS-1.45, `backtester/main-spec` 4.7.6); keys, names, values and API texts stay as they are.
- 7.3 Security: every write stays behind the SSH tunnel (AC-46, AC-47); a saved config's path is built only from a type that exists and a name that matches AC-32. *Changed after this spec was done, by B6-open-access AC-1, AC-4 (D-1), 2026-12-14: holds only where `PUBLIC_ACCESS` is `read-only`.*
- 7.4 Accessibility: each control is labelled by its key; every action is reachable by keyboard; edited and invalid rows are marked by text, not colour alone (`backtester/web/DESIGN.md`).

## 8. Inputs (provenance)

- 8.1 Type schemas with defaults, ranges and categories — [reused: `B1-strategy-sdk` AC-29, `GET /api/v1/strategy-types`]
- 8.2 Strategy types, configs and tiers — [reused: `B4-api` AC-1, AC-2]
- 8.3 Symbols for `instruments` — [reused: `B2-data-view` price table]
- 8.4 Dataset versions — [reused: `B4-mcp` AC-19 dataset reads]
- 8.5 Jobs, overrides, run reuse, idempotency, cancel, short-history handshake — [reused: `B4-jobs`, `B4-api`]
- 8.6 Rerun with stored versions — [reused: `B1-run-store` AC-16–AC-24]
- 8.7 A run's config, period, seed and the versions it read — [deterministic: `runs/<run_id>/record.json`]
- 8.8 Saved configs — [deterministic: the target's saved-config volume (D-1)]
- 8.9 Broker server time zone for AC-9 — [deterministic: the broker profile in `brokers/`]
- 8.10 Bars for a job — [reused: `B4-jobs` 8.3; this spec adds no MT5 request]
- 8.11 UI design — [reused: `backtester/web/DESIGN.md`, the Launch, LaunchRerunSave, RunViewerRunning and RunViewerReused artboards]

## 9. Untrusted inputs

- 9.1 Form values, `config`, `overrides` and `rerun_of` — validated by the type's strict schema and ranges, and the run-ID pattern, as `bt run` and `B4-api` 9.2 validate them; numbers, booleans and choices only; never run.
- 9.2 The save name — matched against `^[a-z0-9][a-z0-9_]{0,63}$` before any path is built; the type must be one that exists.
- 9.3 Config files edited by hand, in the repo or on the volume — validated by the schema before any job (AC-26); shown as text, escaped.
- 9.4 Job `error` and `progress` texts (from MT5 and the bridge) — shown as text with control characters escaped, never as markup; data, never instructions.

## 10. Decisions

- **D-1** Configs saved from the UI go to a new volume on each target, kept apart from the configs copied into the image; the API lists and reads both sets as one, a name taken in either set cannot be saved, saving never overwrites, and the image's file wins a clash; the backup covers the volume (founder, 2026-12-13). Copying saved configs into the git repo is Later (3.4). `implement` adds the volume to `backtester/main-spec` 4.3. Why: the server has no repo checkout (configs come from the image), and a saved config must survive redeploys. Rejected: the whole `strategies/` folder as a volume that `./deploy.sh` syncs — deploy would have to merge two sources of the same files; configs in SQLite — BTS-1.7 keeps each strategy as a JSON file.
- **D-2** A job may carry a whole config in place of a config name; its run has an empty strategy name (shown as `-`, as runs before `B1-run-store`) and counts toward no tier. This settles what `B4-api` D-5 left to this spec (founder, 2026-12-13). Why: starting from a type's defaults is a quick experiment, and a tier counts runs of a named strategy (BTS-1.19). Rejected: asking for a name before Run — an extra step for every experiment.
- **D-3** Rerun opens the same Launch form as a new backtest, filled from the run instead of from defaults; the admin changes what they want. Its job names the run in `rerun_of` and is made as `bt rerun` makes a run; run reuse applies, so a rerun with no change on unchanged code and data gets the original run back with the reused note (founder, 2026-12-13). Why: one form for both, and the same inputs give the same result (`B1-run-store` AC-23), so computing it again proves nothing new. Rejected: a separate rerun dialog — a second form to keep in step; always computing a rerun — a full run for a known result.
- **D-4** After Run the UI opens a job page, `/jobs/<job_id>`, which turns into the run viewer when the job is done. The Runs page lists queued, running, failed and cancelled jobs in a Jobs block, and a failed or cancelled job stays there until the admin removes it with Remove…, as runs are deleted (founder, 2026-12-13). Why: a run ID exists only once a job is done (`B4-jobs` D-1), and a job that failed after the admin closed its page must be found again. Rejected: the design's running state at `/runs/<id>` — there is no run ID to put there; dropping failed jobs after 7 days — the founder prefers removing them by hand, like runs.
- **D-5** **[P]** Launch, Rerun, Save as config…, the job page and the Jobs block show only where `GET /api/v1/access` says writes are allowed. Saving a config and removing a job are API endpoints outside the v1 contract, and MCP gets no new tool. Why: these are the admin's writes (BTS-1.23), and the public proxy passes no write (`B2-run-viewer` D-2). Rejected: MCP tools for saving and rerun — the assistant's runs already take overrides, and the assistant should not add files on the server.

- **D-6** A `null` value in a job's `overrides` deletes that key from the base config, as a JSON merge patch does (RFC 7386); objects still merge key by key and every other value is replaced whole (`B4-api` AC-17). A form started from a config or a run therefore always sends `strategy` or `rerun_of` with `overrides`, never `config` (founder, 2026-12-13). No strategy type's config schema has a field whose valid value is `null` (`margin_zone_e50`, `sample_ma_cross`, checked 2026-12-13), so the rule takes no value away; **[P]** a future type that needs "nothing" as a value names it with a constant (as `"bar"` in `costs.spread_points`), not `null`. The change keeps the v1 contract compatible: a `null` used to fail the type's schema with 422, so no request that was accepted changes meaning, and only the description of `overrides` changes (AC-51), not the contract's shape. Both `contract/v1.json` and `contract/mcp-v1.json` store that description, so both are rewritten by `contract --write` as a description-only change, which their checks never count as a break (`B4-api` AC-33, `B4-mcp` AC-22, D-4). `docs/architecture.md` cites no merge rule and does not change. Why: the form drops keys (a risk mode switch, Remove of a key the schema no longer has, AC-26), and overrides that cannot delete a key forced the whole config, which loses the config's name (`B4-api` AC-19) or `rerun_of`. Rejected: the whole `config` beside `strategy` or `rerun_of` — two sources of one config in one body (AC-18); a separate list of dotted keys to remove — a second field to keep in step, in a format of our own; JSON Patch (RFC 6902) operations — `B4-api` D-5 rejected them as harder for a model to write.

## 11. Open questions

_None._
