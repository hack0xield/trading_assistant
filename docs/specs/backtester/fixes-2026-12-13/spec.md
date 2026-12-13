# Fixes 2026-12-13: Launch form rows, equity panes, Data page rows

- Status: in progress
- Stage: — (a bug-fix spec has no stage item, `backtester/main-spec` 8.9). Fixes `bugs_2026-12-13.md` 1.1, 1.2, 1.3, 2.2, 5.1, and the issues like them found in analysis.
- Supersedes: —

## 1. Problem and motivation

- 1.1 The founder (the only user, acting as admin) found five faults in the web UI on 2026-12-13 (`bugs/bugs_2026-12-13.md`). They make the Launch form fail or mislead, cut the equity curve short and make the Data page behave unlike the run viewer.
- 1.2 Launch from the defaults of `margin_zone_e50` cannot run (bug 1.1). The type fixes `timeframes` to M1 and H4, but the form starts with none and shows the empty value as JSON text that can't be edited. Run is not blocked either, though `B4-launcher` AC-8 says an empty required field keeps Run disabled: the form checks every control but the JSON one. The API then refuses the job with 422 `timeframes: Field required`. With `timeframes` filled it still refuses it, with 422 `datasets: margin_zone_e50 needs datasets cme_margins and trading_calendar`: the type needs both datasets, but its schema's `datasets` defaults to an empty list, so the defaults entry starts with none, and the form cannot add one (`B4-launcher` 3.4). All 15 saved `margin_zone_e50` configs list exactly these two (found in implementation, 2026-12-13).
- 1.3 A boolean row reads as the opposite of its default (bug 1.3). From `eurusd_a`, which sets `"early_exit": false`, `params.early_exit` shows an unticked box, "Off" and "Default On". "Default" is the type's default from the strategy code (`MarginZoneE50Params.early_exit = True`), but the row doesn't say whose default it is, so it reads as the opened config's. Reset adds to it: "Reset to Off" puts back the value the page opened with, not the default. The cause is the meaning of "default", not the On/Off wording (founder, 2026-12-13).
- 1.4 Run details shows a value the run did not use, which is the same kind of misleading display. Its Parameters group lists the config's `period` (2020-10-01 to 2026-09-30 for `eurusd_a`) while the run covered the period the job asked for (2025-10-01 to 2026-09-30, `bugs_2026-12-13.md` 3.1 "Also"). The run header already shows the run's real period.
- 1.5 The spread mode switch's border spans the whole 230 px control column, leaving an empty box beside its two buttons (bug 1.2).
- 1.6 The Equity and Drawdown panes end at the last trade, not at the end of the run (bug 2.2). The same cause hides them entirely on a view between two trades: each pane gets one point at the first loaded bar and no line.
- 1.7 On the Data page, a symbol's panel opens only from the Details button at the end of its row, and a dataset's versions only from the Versions button at the end of its row (bug 5.1). The run viewer's rows open on a click anywhere on the row.

## 2. Goals

- 2.1 Launch from any type's defaults can run with no edits beyond the period.
- 2.2 Every Launch row names whose default it shows, and its buttons say whether they undo an edit or set the default; the controls stay as they are.
- 2.3 Run details shows no period other than the run's.
- 2.4 The equity and drawdown panes cover every loaded bar of the run.
- 2.5 Data page rows open their panel on a click, as the run viewer's rows do.
- 2.6 The Design canvas, `DESIGN.md` and the repo copy of the canvas show all of this before the code does.
- 2.7 Changes items of done specs, each through a `docs/README.md` 5.4 note written by `implement`: `B4-launcher` AC-2, AC-4, AC-6, AC-7; `B1-mz-e50-core` AC-32 (a config that leaves `datasets` out now runs, AC-23); `B2-run-panels` AC-18; `B2-run-viewer` AC-35; `B2-data-view` AC-16, AC-19, AC-21, AC-32, 7.3.

## 3. Non-goals

- 3.1 Bugs 2.1 (a trade jump redraws the chart) and 4.1 (the first sort flip makes the page jump) — hard graphical bugs; they go to a separate spec (founder, 2026-12-13).
- 3.2 Bugs 3.1 and 3.2 (the record keeps what a launched run was edited from; Save as config… moves the run) — a feature that changes the `record.json` format and the API; it gets its own spec (founder, 2026-12-13). This spec only removes the wrong period of 1.4.
- 3.3 Floating P&L of open positions in the Equity pane — the equity file holds the closed-trade balance (`B1-run-store` AC-9), and the panes keep showing it.
- 3.4 Accepting a config or job without `timeframes` for a type that fixes them — D-1.
- 3.5 Closing a symbol's or dataset's panel by clicking its row again — not asked for; the run viewer's rows don't toggle either.
- 3.6 Other tables — the Runs list and the run viewer's tables already open from a click on the row.
- 3.7 Adding or removing datasets in the Launch form — stays in `B4-launcher` 3.4 Later; the type's default datasets (D-7) are enough for AC-3 (founder, 2026-12-13).

## 4. User stories

- 4.1 As the founder, I open Launch on `margin_zone_e50` defaults, set a period and press Run, and the job starts.
- 4.2 As the founder, I open Launch from `eurusd_a` and read an unticked box with Off beside `margin_zone_e50 default: On` and Set to default; when I tick it, the row shows `edited` and Undo edit.
- 4.3 As the founder, I click a symbol's row on the Data page and its month grid opens, as a trade row opens its trade in the run viewer.

## 5. Acceptance criteria

### Launch: fixed values and required fields (bug 1.1)

- **AC-1** WHEN Launch opens on a type's defaults, the form shall start each field the type's schema allows only one value for at that value: `timeframes` of `margin_zone_e50` at M1 and H4. (covers `BTS-1.38`, `B4.16`)
- **AC-2** The form shall show a field the type's schema allows only one value for as that value, with a note that the type fixes it, and no control. (covers `B4.16`)
- **AC-3** WHEN the admin opens Launch on `margin_zone_e50` defaults, sets a valid period and presses Run, the API shall accept the job, and its `config` shall hold `timeframes` M1 and H4 and `datasets` `cme_margins` and `trading_calendar` (AC-22). (covers `BTS-1.38`, `B4.16`)
- **AC-4** IF a field the schema requires has no value, whatever its control, a value shown as JSON text included, THEN the form shall show under the field that it is required and keep Run disabled. (covers `B4.16`)

### Type default datasets (like bug 1.1)

- **AC-22** The `margin_zone_e50` config schema in `GET /api/v1/strategy-types` shall give `datasets` the default `["cme_margins", "trading_calendar"]` (D-7). (covers `B4.16`, `B1.16`)
- **AC-23** WHEN a `margin_zone_e50` config file, `bt run` config or `POST /api/v1/jobs` request leaves `datasets` out, the run shall read the latest versions of `cme_margins` and `trading_calendar`, and its record shall list both, as if the config listed them unpinned (D-7). (covers `B1.16`, `B1.11`)

### Launch: switch width (bug 1.2)

- **AC-5** The Launch form shall draw each segmented control as wide as its buttons, with no bordered empty space beside them. (covers `B4.16`)

### Launch: defaults and undo (bug 1.3)

- **AC-6** The aside of each Launch row shall name the type's default with the type's name (`margin_zone_e50 default: On`), or say that the type gives none. (covers `B4.16`, `BTS-1.38`)
- **AC-7** WHEN the admin switches `risk.mode` away from the mode the page opened with and back, the form shall restore that mode's fields to the values the page opened with (D-6; `eurusd_c_money`: `risk.money` 1000, which today comes back empty and blocks Run), not to the type's defaults. (covers `B4.16`)
- **AC-8** WHILE a field's value differs from the value the page opened with (D-6), its row shall show `edited` and Undo edit, which puts back the value the page opened with. (covers `B4.16`, `BTS-1.38`)
- **AC-9** WHILE a field's value differs from the type's default, its row shall show Set to default, which sets the type's default named in the aside. (covers `B4.16`, `BTS-1.38`)
- **AC-10** IF Undo edit and Set to default would set the same value, THEN the row shall show only Undo edit. (covers `B4.16`)
- **AC-11** WHILE any field differs from the value the page opened with, the form header shall offer Undo all edits, which puts back every field, the period and the dataset choices to the values the page opened with (D-6). (covers `B4.16`)

### Run details: the run's period only (like bug 1.3)

- **AC-12** The Run details Parameters group shall list each key of the run's config except `period`, so the only period shown for a run is the one it ran on. (covers `BTS-1.10`)

### Equity panes (bug 2.2)

- **AC-13** WHILE the run's equity is shown, the `Equity, USD` and `Drawdown, USD` panes shall have a value at every loaded chart bar from the run's first equity row on: the `balance` and `−drawdown_usd` of the last equity row whose time falls in that bar or before it, so a row's value starts on the bar holding its time, the bar of its exit marker (`B2-run-viewer` AC-35). (covers `BTS-1.8`, `B2.2`)
- **AC-14** WHEN the view holds bars after the run's last trade, the panes shall run flat at the last balance and drawdown to the last loaded bar: for a historical run the last bar of its period, for a live run its latest bar. (covers `BTS-1.8`, `B2.2`)
- **AC-15** WHEN the view lies between two trades, with no equity row in the loaded bars, the panes shall draw a flat line across the view at the balance and drawdown then in force. (covers `BTS-1.8`, `B2.2`)

### Data page rows (bug 5.1)

- **AC-16** WHEN the admin clicks a row of the Price data table, or presses Enter or Space on it, the Data page shall show that symbol's panel as `B2-data-view` AC-19 describes, and mark that row as the open one. (covers `BTS-1.41`, `B2.9`)
- **AC-17** WHEN the admin clicks a row of the Reference datasets table, or presses Enter or Space on it, the Data page shall show that dataset's versions as `B2-data-view` AC-32 describes, and mark that row as the open one. (covers `BTS-1.42`, `B2.9`)
- **AC-18** The Price data and Reference datasets tables shall have no Details or Versions button and no empty column where it was. (covers `B2.9`)

### Design

- **AC-19** WHEN the founder has approved the change on the Design canvas, the Foundations, Launch, LaunchRerunSave and LaunchLiveDark artboards shall show the Launch rows of AC-2 and AC-5–AC-11, and the Data and DataDark artboards the rows of AC-16–AC-18. (covers `B4.16`, `B2.9`)
- **AC-20** WHEN the canvas change is approved, `backtester/web/DESIGN.md` (Field row, Segmented control, Buttons, the Launch and Data screens) shall describe it, and `backtester/web/design/canvas/` and `design/screens/` shall hold the approved artboards (`design-sync`). (covers `B4.16`, `B2.9`)
- **AC-21** The built Launch and Data pages shall match the approved artboards, in light and dark, checked with screenshots (skill `ui-design`). (covers `B4.16`, `B2.9`)

## 6. Edge cases

- 6.1 From `eurusd_a`, untouched → unticked box, Off, `margin_zone_e50 default: On`, Set to default; no `edited`.
- 6.2 From the type's defaults, untouched → no `edited`, no buttons on any row.
- 6.3 From the type's defaults, a field switched away from its default → `edited` and Undo edit only (AC-10).
- 6.4 From `eurusd_a`, `costs.min_spread_points` typed from 4 to 6 → `edited`, Undo edit (back to 4) and Set to default (to 0).
- 6.5 Set to default pressed on a config's value (`early_exit` Off → On) → the row shows `edited` and Undo edit, which puts back Off.
- 6.6 A field with no type default (`costs.spread_points`) → the aside says the type gives none, and no Set to default.
- 6.7 The admin switches `risk.mode` to a mode the opened config does not use → that mode's fields start at the type's defaults; switching back restores the opened values (AC-7).
- 6.8 A type whose timeframes are not fixed (`sample_ma_cross`: one timeframe from a list) → the row keeps its choice and starts empty from defaults, and AC-4 keeps Run disabled until one is picked.
- 6.9 A run with one equity row and no trade → the panes are flat at the starting balance and zero drawdown across every loaded bar.
- 6.10 A view wholly before the run's first equity row → the panes show nothing there.
- 6.11 Clicking the open row again → its panel stays open, nothing reloads (3.5).
- 6.12 A click on text inside a row (to select and copy a symbol) → opens the row's panel, as in the run viewer.
- 6.13 Edit and run again on a failed job started from `eurusd_a` with `early_exit` On and its own period → the form opens with On and the job's period, both marked `edited` (`B4-launcher` AC-41); Undo edit on `early_exit` puts back Off, and Undo all edits puts back `eurusd_a`'s values and period (D-6).
- 6.14 A trade exits at 10:30 while the chart shows H1 bars → the panes take its new balance from the 10:00 bar, the bar of its exit marker. On a chart timeframe coarser than the run's, a balance can show up to one chart bar before its exit (founder, 2026-12-13).
- 6.15 A live run gets a new bar → the panes extend flat to it at the last balance and drawdown (AC-14). No live run view exists yet (B3 builds it), so a historical run proves the rule here.
- 6.16 A `margin_zone_e50` config that lists `datasets` without one of the two, or as `[]` → refused as now (`B1-mz-e50-core` AC-32); only a config that leaves the key out takes the default (AC-23).
- 6.17 A config listing `cme_margins@3` and `trading_calendar` → read as listed; the default does not apply.
- 6.18 Launch from `margin_zone_e50` defaults → the dataset choices show `cme_margins` and `trading_calendar` at "Latest when the run starts" (`B4-launcher` AC-10); their aside stays "`margin_zone_e50` default: none" as designed (DESIGN.md Field row), since the type's default names the datasets, not a version **[P]**.

## 7. Non-functional requirements

- 7.1 Accessibility: clickable rows take keyboard focus, open on Enter and Space and mark the open row for screen readers (`aria-current`), as the run viewer's rows do; no state is shown by colour alone (skill `ui-design`).
- 7.2 Languages: every new text is in English and Russian (`?lang=ru`).

## 8. Inputs (provenance)

- 8.1 Bug reports and their analysis — [reused: `docs/specs/backtester/bugs/bugs_2026-12-13.md` 1.1, 1.2, 1.3, 2.2, 3.1, 5.1]
- 8.2 Type config schemas, with `timeframes` fixed by `required_timeframes` (`items.enum` M1, H4, `minItems` = `maxItems` = 2) — [reused: `GET /api/v1/strategy-types`, `B1-mz-e50-core` D-10]
- 8.3 The Launch form, its rows, starting values and checks — [reused: `B4-launcher` AC-2–AC-8]
- 8.4 The run's equity rows (period start, then one per trade exit) and its chart bars — [reused: `B1-run-store` AC-9, `B2-run-viewer` AC-35, D-1]
- 8.5 The run record's config and period — [reused: `B2-run-panels` AC-18]
- 8.6 Price data and reference dataset tables and panels — [reused: `B2-data-view` AC-16–AC-21, AC-32]
- 8.7 Design canvas "Backtester web UI design", round 5 approved 2026-12-13 (Foundations section 12), and its repo copy — [reused: `backtester/web/DESIGN.md`, `backtester/web/design/canvas/`, `design/screens/`]

- 8.8 The type's dataset check (`margin_zone_e50 needs datasets cme_margins and trading_calendar`) and the 15 saved `margin_zone_e50` configs, each listing exactly these two — [reused: `B1-mz-e50-core` AC-32, D-10; `strategies/margin_zone_e50/`]

## 9. Untrusted inputs

- 9.1 Dataset names, scopes and sources from imported files — data: shown as plain text, as now.

## 10. Decisions

- **D-1** Only the form fills a value the type fixes; config files, `bt run` and `POST /api/v1/jobs` still require `timeframes`. `datasets` is not such a value: it is an optional key, and a type's default for it applies everywhere (D-7). Why: a config says what it runs on, and the API contract (`contract/v1.json`) stays as it is. Rejected: the API fills a missing fixed `timeframes` — a contract change that hides what a config runs on.
- **D-2** The design changed first, in its own session before `implement`: design round 5 on the Design canvas (Foundations section 12), approved by the founder on 2026-12-13, then `DESIGN.md` and the repo copy (`design-sync`), commit `54c57d8`. `implement` builds from the approved `DESIGN.md` and `design/screens/`; a design gap it finds goes back to the canvas in a design session, not into the code. Why: `DESIGN.md` is the source of truth and changes only after the canvas is approved (skill `ui-design`; founder, 2026-12-13), and `implement` runs its steps in subagents that can't edit the canvas or wait for the founder (planning review, 2026-12-13). Rejected: the implementing session changing the canvas and waiting for approval — the flow has no step for it; `DESIGN.md` only, canvas in a later round — the canvas and its pictures would show the Details button and the old Field row.
- **D-3** The panes' flat ends and spans are drawn from the equity rows the API already serves; the equity file and the API stay as they are. Why: runs stored before the fix get it too, and no run artifact changes. Rejected: adding an end-of-period row to `equity.parquet` — it changes the run artifacts and leaves old runs as they are.
- **D-4** Run details leaves the config's `period` out of Parameters. Why: the run never used that period, and a labelled copy would still invite the misreading of 1.4. Rejected: labelling it "config period" — the run-origin spec (3.2) will show what a run changed from its config.
- **D-5** The default stays the type's default; the row names the type (`margin_zone_e50 default: On`), and the old Reset splits into Undo edit (back to the opened value) and Set to default (founder, 2026-12-13). Why: the founder read the unnamed "Default" as the opened config's value and "Reset" as going to that default. Rejected: "Default" as the opened value — it hides the type's default (founder, 2026-12-13, after first choosing it); "strategy default" — in the glossary a strategy is a named config, the very confusion; the type's name on the buttons — too long for a button (founder). The controls keep their wording (On/Off): the founder found the meaning of "default" was the cause, not the wording (2026-12-13). Rejected: `true`/`false` or `early_exit = false` in the control — a change that fixes nothing.
- **D-6** The value a Launch row "opened with" is the value of the config, the type's defaults or the run the form started from (`B4-launcher` AC-2, AC-3, AC-20), for every entry. Edit and run again (`B4-launcher` AC-41) opens with the job's values, but they count as edits of what the job started from: its overrides stay marked `edited`, and Undo edit and Undo all edits go back to that config, defaults or run, never to the job's values (founder, 2026-12-13). Why: one baseline for every entry keeps the form simple, and AC-41 keeps showing what the job changed. Rejected: the job's values as the baseline — nothing would show what the failed job changed, and AC-41 would no longer hold.

- **D-7** `margin_zone_e50` declares its default `datasets`, `cme_margins` and `trading_calendar` unpinned, in its config schema, and config validation applies that default wherever `datasets` is left out: Launch defaults, config files, `bt run` and `POST /api/v1/jobs` (founder, 2026-12-13). A listed `datasets` is checked as before (`B1-mz-e50-core` AC-32). No `contract/v1.json` change: it holds no per-type schema. Changes `B1-mz-e50-core` AC-32 for a config that leaves the key out. Why: a job from the type's defaults must run (AC-3, 2.1), the form cannot add datasets (3.7), every saved config lists exactly these two, and a schema default means the same in the form, a file and the API. Rejected: the default only in the form, as for `timeframes` (D-1) — the schema would give a default that validation ignores; adding datasets in the form — `B4-launcher` 3.4 Later; datasets as a fixed value like `timeframes` — a config may pin versions (`<name>@<n>`), so the list is not one value.

## 11. Open questions

_None._
