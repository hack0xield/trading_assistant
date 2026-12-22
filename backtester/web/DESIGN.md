---
colors:
  light:
    background: "#f7f8fa"
    surface: "#ffffff"
    surface-2: "#f1f3f5"
    border: "#e3e6ea"
    border-strong: "#cfd4da"
    foreground: "#16181d"
    muted-foreground: "#5f6672"
    primary: "#16181d"
    primary-foreground: "#ffffff"
    warning: "#8a6100"
    warning-bg: "#fff6dc"
    error: "#b42318"
    error-bg: "#fdecea"
    buy: "#2563eb"
    short: "#e8590c"
    profit: "#0b7285"
    loss: "#c92a2a"
    exit: "#57606a"
    element-1: "#7048e8"
    element-2: "#9c6d00"
    element-3: "#c2255c"
    element-4: "#2f9e44"
    element-5: "#8d5a3b"
    candle: "#7d8590"
    grid: "#eef0f2"
  dark:
    background: "#0b0c0e"
    surface: "#111316"
    surface-2: "#181b1f"
    border: "#24282e"
    border-strong: "#333941"
    foreground: "#e6e8eb"
    muted-foreground: "#9aa1ab"
    primary: "#e6e8eb"
    primary-foreground: "#111316"
    warning: "#e0b341"
    warning-bg: "#2a2310"
    error: "#f97066"
    error-bg: "#2c1513"
    buy: "#5b8def"
    short: "#f2884b"
    profit: "#3bc9db"
    loss: "#ff6b6b"
    exit: "#9aa3ad"
    element-1: "#9b87f5"
    element-2: "#d4a72c"
    element-3: "#f783ac"
    element-4: "#69db7c"
    element-5: "#c8956c"
    candle: "#6b737d"
    grid: "#1b1e23"
typography:
  family: { sans: "Geist", mono: "Geist Mono" }
  numbers: tabular-nums
  page-title: { size: 20px, weight: 600 }
  title: { size: 16px, weight: 600 }
  stat: { size: 14px, weight: 500 }
  body: { size: 13px, weight: 400, line-height: 1.4 }
  label: { size: 12px, weight: 500 }
  caption: { size: 11px, weight: 400 }
  mono: { size: 12px, weight: 400 }
  phone: { body: 15px, input: 16px }
rounded:
  default: 4px
  badge: 4px
  pill: none
spacing:
  grid: [4, 8, 12, 16, 24, 32]
  control-desktop: 32px
  control-phone: 44px
  table-row: 28px
components:
  button-primary: { fill: primary, text: primary-foreground, height: 32px, radius: 4px }
  button-outline: { fill: surface, text: foreground, border: border-strong, height: 32px }
  button-ghost: { fill: transparent, text: foreground }
  input: { fill: surface, border: border-strong, height: 32px, error-border: error }
  tab: { text: muted-foreground, active-text: foreground, active-underline: "2px primary" }
  badge-tier: { untested: outline muted, rare: outline, popular: filled foreground }
  strip-warning: { fill: warning-bg, text: warning }
  strip-error: { fill: error-bg, text: error }
  dialog: { fill: surface, border: border-strong, shadow: "0 12px 32px rgba(0,0,0,.24)" }
  focus: { outline: "2px primary", offset: 2px }
---

# Backtester web UI design

## Overview

- **Source**: the Design canvas "Backtester web UI design", https://claude.ai/artifact/KQe3UogwWk9uvPmKE91s91. Six rounds: 1–4 approved 2026-12-11, round 5 (`fixes-2026-12-13`) and round 6 (`run-origin-2026-12-13`) on 2026-12-13; the agreed decisions are its Foundations artboard, sections 8–13. Open an artboard there when building its screen. A copy is in the repo: `design/canvas/` (the artboards' `.dc.html` sources and `canvas.json`) and `design/screens/<artboard>.png`, one picture per artboard, kept in sync by the `design-sync` skill.
- **Users**: the admin (the founder) on desktop, using Runs, Launch, Data and the run viewer; traders on phones, opening run links from chat, using the run viewer only (BTS-1.43).
- **Main job**: judge a run quickly: what the strategy did, where and why it entered and exited, how it performed.
- **Character**: a precise analysis instrument. The data carries the page. Chrome is neutral grey; the only action colour is ink (`primary`); colour is kept for what the strategy did. No gradients, glass or identical card grids.
- **Screens**: Runs (`/strategies/:type`), run viewer (`/runs/:id`: completed, live, running, failed, reused, not found), Launch (control panel), Data. Top nav: Runs · Launch · Data, language switch and theme toggle at the right.
- **Language**: English and Russian, switched in the top nav (BTS-1.45); English is the source text. Only interface words change: number and time formats, names and API texts stay the same. Russian runs about 20–30% longer, so labels and buttons must not clip. Times in the browser's zone, named once per view.
- **Theme**: follows the device, with a toggle. Light and dark come from one token set.

## Colors

Contrast is against `surface` (`#ffffff` light, `#111316` dark). Text needs 4.5:1, lines and markers 3:1.

| Role | Used for | Light | Dark |
| --- | --- | --- | --- |
| background | App background behind panels | `#f7f8fa` | `#0b0c0e` |
| surface | Chart background, panels, tables, inputs | `#ffffff` | `#111316` |
| surface-2 | Hover rows, selected rows, skeletons | `#f1f3f5` | `#181b1f` |
| border · strong | Dividers, table lines · inputs, outline buttons | `#e3e6ea` · `#cfd4da` | `#24282e` · `#333941` |
| foreground | Body text, numbers | `#16181d` 17.8:1 | `#e6e8eb` 15.2:1 |
| muted-foreground | Labels, axes, captions | `#5f6672` 5.8:1 | `#9aa1ab` 7.1:1 |
| primary | Primary buttons, focus, selected tab and segment | `#16181d` | `#e6e8eb` |
| ▲ buy | Long entries, buy orders | `#2563eb` 5.2:1 | `#5b8def` 5.8:1 |
| ▼ short | Short entries, sell orders; graphics only | `#e8590c` 3.6:1 | `#f2884b` 7.4:1 |
| + profit | Positive P&L, take-profit lines | `#0b7285` 5.6:1 | `#3bc9db` 9.4:1 |
| − loss | Negative P&L, stop-loss lines, drawdown | `#c92a2a` 5.5:1 | `#ff6b6b` 6.7:1 |
| ● exit | Exit markers, entry→exit connector | `#57606a` 6.4:1 | `#9aa3ad` 7.3:1 |
| element 1–5 | Chart elements in the type's declaration order; a 6th starts again at 1 | `#7048e8` `#9c6d00` `#c2255c` `#2f9e44` `#8d5a3b` | `#9b87f5` `#d4a72c` `#f783ac` `#69db7c` `#c8956c` |
| candle | Candles: up hollow, down filled | `#7d8590` 3.7:1 | `#6b737d` 3.9:1 |
| grid | Chart grid lines | `#eef0f2` | `#1b1e23` |
| warning | Data gaps, partial data, disconnected, stalled | `#8a6100` on `#fff6dc` 5.1:1 | `#e0b341` on `#2a2310` 7.9:1 |
| error | Failed loads, failed runs, invalid fields | `#b42318` on `#fdecea` 5.8:1 | `#f97066` on `#2c1513` 6.2:1 |

- Profit is teal, not green, so profit and loss stay apart for red-green colour blindness (simulated ΔE profit↔loss 67/43 light, 58/39 dark; buy↔short 143/125 light, 111/97 dark).
- Short is for graphics only (3.6:1 in light); in text it is the ▼ glyph plus the word.
- Warning and error are chrome colours and never appear on the chart.

## Typography

- Geist for everything, Geist Mono for IDs, hashes, versions and file paths. Tabular figures on every number.
- Scale (size / weight): 20/600 page title and the Net P&L value · 16/600 run title, section heading, dialog title · 14/500 stat values, tab labels · 13/400 base: body, table cells, controls · 12/500 labels, table headers (with units) · 11/400 chart axes, captions · Mono 12.
- Phone: base 15, inputs 16 (no zoom on focus), headings 18.

## Layout

- **Desktop** (1440 reference): top nav 44 px. Pages with a list on the left (Runs, Launch) use a 240–280 px left panel and a fluid main area; side panels stack below the main area at narrow widths, never sticky.
- **Run viewer, desktop**: 48 px left rail (opens the strategy tree); breadcrumb, title row with tier badge, status and actions (Rerun, Save as config…, Stop… for live); a meta line; warning strip if any; one row of key stats (Net P&L first, 20 px, then points, trades, win rate, avg R, profit factor, expectancy, max drawdown, losses in a row, worst day); then the chart (largest element) with the legend beside it (220–280 px); then tabs Trades · Orders · Signals · Log · Run details. Run details: the Edited from block (max width 880), then Parameters, then Run record, Account and costs and Data quality side by side (artboards RunViewerDetails, RunViewerDetailsDark). Live and signal runs show the same Equity and Drawdown panes as a backtest, from the run's stored balance of closed trades; the open position's floating P&L shows only in the key stats (Open P&L, then Running for) (`B3-live-view` D-3).
- **Run viewer, phone (390)**: one column; 48 px top bar; title, tier, status, Stop… for live; headline Net P&L; chart edge to edge with prev/next trade and a Legend button that opens a bottom sheet; stats in a 2-column grid; tables as two-line rows; 44 px targets.
- **Runs**: strategy types and their configs on the left with tier badges; the right shows Live now (pinned) above History, filtered by the selection.
- **Launch**: left tree of types (defaults) and configs; main form with Backtest / Live / Signal; a summary panel on the right (run summary, errors, primary action, price-data or demo-account check). Field row: key and description (300 px) · control (230 px) · the type's default and range, with Undo edit and Set to default under them; Undo all edits in the header. Under `period.from` and `period.to` a line converts the broker day to the browser's zone as it is typed, both with their UTC offset (main-spec 4.7.5).
  - Live and Signal (`B3-live-launcher` D-2, changed from LaunchLiveDark): the Backtest · Live · Signal segments sit in the form header with a one-line note of the pressed mode; a rerun form has none. `period.from` and `period.to` give way to one read-only row. The Account rows (balance, leverage) stay editable and say the run sizes its orders from this balance and its own P&L, not from the demo account's (the canvas's "balance · leverage from MT5" is dropped). Costs: Live shows one read-only row (the run pays the broker's real spread and commission), Signal keeps the rows. A read-only Demo account group follows Datasets: server, login, for Live the check row (`✓ Demo account` or why live refuses the account), and the Send trade signals to the assistant check box (Off in Live, On and disabled in Signal). The summary panel shows the account in place of the period, and its button reads Start live run… or Start signal run…. Beside it a Demo account now panel (same width, outline card): terminal (connected with the read time, or not answering), server and login, balance and equity in USD as read once when Launch opened, the running runs, a Live now › link and a note that all runs share the account. Not answering shows `—` for account, balance and equity. The start confirmation is a dialog of the Dialogs rule: title, one text line naming the strategy, Cancel (ghost) and the start button.
- **Data**: max width 1360. Price data table (one row per symbol), the open symbol's month grid with gaps, outliers and closed weekdays, then reference datasets and the open dataset's versions. A click, Enter or Space on a row opens it; the tables have no button column.
- **Running backtest, failed run**: max width 1120; status strip or progress, then "What was requested" and timing side by side, stacking on phones.

## Chart

Drawn with Lightweight Charts; colours read from the CSS variables with `getComputedStyle` at creation and on theme change. Markers are limited to ▲ ▼ ● ■. Zones and time-bounded order lines are small series primitives. Solid is what happened; dashed is what was pending, and final values that differed from the used ones (BTS-1.33).

| Element kind | Colour token | Line style | Shape |
| --- | --- | --- | --- |
| Buy entry | buy | — | ▲ below the bar |
| Short entry | short | — | ▼ above the bar |
| Exit | exit | Thin solid connector from its entry | ● at the exit price |
| Limit / stop order | buy or short, by side | Dashed, from placed to filled, cancelled or expired; label `BUY LMT`, `SELL STP` + price | — |
| Initial SL / TP | loss / profit | Dashed, from entry to exit | — |
| Indicator, used value | element n | Solid 1.5 px | — |
| Indicator, final value where it differed | element n | Dashed 1 px | — |
| Level | element n | Solid 1 px, steps when it changes | — |
| Zone | element n | Fill at 12 % with a 1 px edge | — |
| Marker | element n | — | ● at its price, text on hover |
| Candles | candle | Up hollow, down filled, 1 px wick | — |
| Equity · drawdown panes | foreground · loss | Line · area at 20 % with a 1 px line | — |

## States

Every data view designs these; mock numbers appear only in mockups.

- **Loading**: skeletons in the real layout's shape (`surface-2`); no spinners on the page.
- **Empty**: a title, one line saying why and what to do, and an action when there is one (e.g. "No trades in this run … Open signals ›").
- **Error**: an error strip with the reason and the HTTP status, and Retry.
- **Partial**: a warning strip (gaps, warnings, short history) linking to the Log tab; the page still shows everything it has.
- **Live**: `● Live · updated HH:MM:SS`, and `● Signal · updated HH:MM:SS` for a signal run; reconnecting (the page lost the server), terminal off (the run lost MT5), stopped.
- **Running backtest**: `◌ Queued · Nth in line`, `◌ Loading price data`, `◌ Running · 46%`; stages ✓ ◌ ○; progress from months simulated; last progress time; stalled warning. Turns into the results with no reload.
- **Not found**: a run link with an unknown or cut-off ID opens its own page: the ID, why it did not open, and a way on (Open Runs on desktop; ask the assistant again on phones). A load error is different: the viewer keeps its layout with an error strip and Retry.
- **Reused run** (B4.8): when Run in Launch matches an existing run, the viewer opens that run with a neutral note (`surface-2`, border, no glyph): "Same inputs as the run of <time>; opened it instead of running again." Dismissable.
- **Failed / cancelled**: what was requested, how far it got, the error and technical details; Rerun. No chart, stats or tables. Cancelled uses a neutral `■ Cancelled` and no red strip.
- **Status glyphs**: ✓ Completed · ◌ Running/Queued · ● Live · ■ Stopped/Cancelled · ⚠ Disconnected/Stalled · ✕ Failed. Never colour alone.
- **Action errors** stay in the dialog or panel that started the action, with the reason; no toasts.

## Components

- **Buttons**: 32 px (44 on phones), radius 4. Primary = ink fill, one per view. Outline = surface with strong border, for Rerun, Save as config…, Stop…, Cancel…; small outline (24 px, 12 px text) for a Launch row's Undo edit and Set to default. Ghost for Cancel in dialogs and Undo all edits. Destructive actions are outline buttons with a confirmation, never red.
- **Segmented control**: bordered group, as wide as its buttons (never stretched to its column), pressed segment filled with `primary` (Backtest / Live / Signal, risk mode, spread mode).
- **Inputs**: 32 px, strong border, numbers right-aligned with the unit after (`pts`, `bars`, `lots`, `USD`, `%`); invalid = error border, message under the field, row tinted `error-bg`.
- **Field row (Launch)**: label = the config key (e.g. `zigzag_depth`), the schema description under it, the control, then the aside "`margin_zone_e50` default: 12 · 2 to 100": the type's name in mono, the default as its control shows it (On/Off, Fixed, mz0, 1:100) in `foreground`, the range muted. With no type default (instruments, period, spread, risk percent and money, dataset choices): "`margin_zone_e50` default: none". Rows with no control (instrument_specs, live read-only rows) keep a plain muted note.
  - `edited` outline badge beside the key while the value differs from the one the page opened with; under the aside, **Undo edit** puts that value back. **Set to default** shows while the value differs from the type's default, and not when it would set the same value as Undo edit. Both carry the value in their tooltip and `aria-label` ("Undo edit: back to 4", "Set to default: 0").
  - A value the type fixes is plain text with no control (timeframes "M1 + H4"), aside "Fixed by `margin_zone_e50`".
- **Tabs**: text tabs with a 2 px `primary` underline on the active one and a count in muted text.
- **Tier badge**: `untested` outline muted, `rare · N` outline, `popular · N` filled foreground. Always shown with the strategy and in the stats.
- **Tables**: 28 px rows, 1 px lines, headers 12/500 muted with units in the header, numbers right-aligned; hover `surface-2`; a row that opens something (Data, run viewer) is the control itself: focusable, opens on click, Enter or Space; the open row has `surface-2`, its key cell at 600 and `aria-current`, focus is the 2 px `primary` ring inside the row; paging in a footer bar; wide tables scroll in their box.
- **Strips**: warning and error strips, radius 4, glyph first, link to details at the right.
- **Dialogs**: 420–460 px, surface, strong border, the only shadow (`0 12px 32px rgba(0,0,0,.24)`); confirmations for Stop, Cancel, live/signal start, Save as config.
- **Save as config dialog**: title, Name, File, Cancel and Save; no explanatory text (founder, 2026-12-14: what the save does belongs in the docs, not the UI). The canvas artboards (RunViewerSave, LaunchRerunSave) still show the old explanatory lines.
- **Edited from block** (Run details, first): heading 13/600 "Edited from `eurusd_c`" or "Edited from `margin_zone_e50` defaults" (the name in mono), then "· Saved as `test1`" when the run's name differs from its base's. Then a table (Tables rules): Key · `<base> at launch` (or `<type> defaults at launch`) · → · This run, one row per changed key as a dotted path in mono, then a `period` row when the periods differ; the run's value at 600; values left-aligned, as they mix kinds. A base value the base config did not set reads as on Launch: muted "`margin_zone_e50` default: " then the value in `foreground`; a side with no value: muted `—`. The arrow column is `aria-hidden`.
  - Base changed or deleted since the run: a note above the table, styled as the reused-run note (`surface-2`, 1 px border, 12 px), not a warning: "eurusd_c has changed since this run. The lines below compare with it as it was when the run started." / "eurusd_c no longer exists. The lines below compare with it as it was when the run started."
  - No changes: one muted line, "No changes: the run used eurusd_c as it was when the run started." Not recorded (older runs, base not found): heading "Origin not recorded" and the muted line "This run was stored without a copy of the config it was edited from, so there is nothing to compare. Parameters show its values."; no table.
  - Phone: the same block; each changed key is a two-line row (key in mono; then base → run, run at 600), 14 px.
- **Parameters** (Run details, second): one row per leaf key of the run's config, no `period`; key in mono and muted, value at the right as Launch shows it (On/Off, Fixed, mz0, 1:100; lists and empty objects as JSON text). Desktop: rows 24 px in CSS columns at least 340 px wide (three at 1440); phone: one column, 28 px rows. A changed key carries the `edited` outline badge (11 px, `foreground` border) after it: text, never colour alone.
- **Russian** (round 6): «Изменён относительно eurusd_c», «Изменён относительно значений по умолчанию margin_zone_e50», «Сохранён как test1», «Без изменений: прогон использовал eurusd_c в том виде, каким он был при запуске.», «Происхождение не записано», «Параметры», «изменено», «Этот прогон перейдёт в новый конфиг: в «Прогонах» он будет числиться под test1, а не под eurusd_c.»
- **Log tab** (BTS-1.46): beside Run details on desktop and phone. A level control (segmented: Info · ⚠ Warning · ✕ Error, with the number of rows each shows: its own level and every level above, B2-run-panels D-4) and a note; then a table: time, level (Info muted, ⚠ Warning in `warning`, ✕ Error in `error`), source, message, related trade, order or signal. Clicking a row moves the chart to its time. Backtest: bar time, oldest first; the tab label shows its count and `⚠ n`. Live: clock time, newest first, rows appear on their own (rejected and requoted orders, terminal lost and reconnected, restarts with catch-up, start and stop); the tab label shows `✕ n`. On phones, two-line rows: glyph and message, then time and source. Empty: "Nothing logged: the run met no warnings or errors."; a level with no rows in a log that has rows: "No rows at this level." (B2-run-panels AC-53).
- **Drift tab** (B3.10, `B3-drift-check` D-6, no canvas round): between Log and Run details, for live and signal runs only. An outline `Check drift` button (`Check again` once there is a replay; disabled with a note while the run has stored no bar after its start, and while a replay job is queued or running; absent when writes are not allowed), then the job's status with a link to its page, or a failed/cancelled strip in the error style with the job's error. Below, a header line (cut-off, replay link, Costs used, when it was started), the summary as a two-column label/value list (three label/value pairs per line on desktop), a times caption, and a Trades-style table with one row per pair, missed and extra trade, newest entry first: result (`Paired`, `Missed · <reason>`, `Extra · <reason>`), side, then the run's and the replay's value side by side for entry time, price, exit time, price, reason and volume, with slippage, extra costs and net difference as single columns; a side the row lacks reads `—`, an open trade's exit reads `open`. Slippage per trade is signed whole points, averages signed with one decimal, USD signed with cents; P&L takes the profit and loss text colour beside its sign. Rows select like Orders rows and move the chart to the entry time. With neither side trading, the header and one line, no table. On phones the table becomes two-line rows: result, side and net difference, then entry and exit slippage and the entry time. In Run details a replay's origin block is headed `Replay of <run_id>` with the run linked, and its lines read `Replayed run` against `This replay`.
- **Legend**: checkbox rows 28 px with a line/shape sample; hover highlights the element on the chart; hidden elements muted.
- **Data month grid**: 28×20 cells; cached `surface-2` with border, cached with gaps `warning-bg` + count, not cached dashed border, current month dashed ink `·`, before history blank; a legend under it.
- **Focus**: 2 px `primary` outline, 2 px offset.

## Do's and Don'ts

- Do make the chart the largest element of the run viewer.
- Do keep data colours (buy, short, profit, loss, exit, elements, candle) for data only. Don't use them on buttons, links, tabs or chrome.
- Do pair every colour with a shape, sign or word: ▲/▼ for direction, +/− for P&L.
- Do format numbers by rule: prices in the instrument's digits; P&L with sign, currency in the header; points signed whole; R with two decimals and `R`; rates one decimal `%`; volume two decimals in lots; times `YYYY-MM-DD HH:MM`.
- Do show only API values in built screens; never estimate or invent a number.
- Do show the strategy tier wherever stats are shown.
- Don't use shadows except on menus, sheets and dialogs; depth comes from borders.
- Don't use pills, gradients, glass, left-border cards or emoji.
- Don't use toasts for action results; show them where the action started.
- Don't make a destructive button red.

## Known Gaps

- Signal-run tables; the drawer behind the viewer's left rail (it opens the same strategy tree as Runs).
- A live run that ends in error (`backtester/main-spec` 3.5.2) reuses the failed-run strip on the live viewer.
- The service-wide errors and warnings log (B5.10).
- Launch: a config JSON preview; Data: which configs use a dataset; Data on phones (desktop-first).
- Run viewer chart header and legend, added without a canvas round (`B2-run-viewer` plan 1.5 (f)): `Zoom <f>× · Price auto|<f>×` as muted 12 px text after the visible days, Auto as a ghost button before Whole run, and Hide all beside Show all. On phones the header takes three rows (symbol and `#n of N`; ‹ › Legend − +; then Auto and Whole run). The History row's focus outline is inset, because the table's scroll box clips an outward one. The Runs artboard still says "click a run ID to open it"; the whole row opens the run now.
- Trade tooltip (`B6-crowded-markers` plan 1.7), not on the canvas: the chart tooltip lists up to 10 trade lines (`Buy · 2021-03-04 12:34 → 13:05 · −46 pts · −$46.00`) then `+<n> more`; it is up to 30 rem wide and never wider than the chart less 2 rem, so a line stays on one line on desktop and wraps on a phone. It opens right of the crosshair, or left of it when it would pass the chart's right edge. Merged entry markers read `buy ×<n>` / `short ×<n>`; a bar's exits keep one ● each, labelled once (`exit ×<n>`).
- Refused-orders strip (`B6-crowded-markers` AC-12), not on the canvas: a second Partial strip with the warning strip's look and no button, right after it on desktop and phone: `⚠ Orders refused: <count> <reason> · …`.
- Table top bar (`B6-table-navigation` plan 1.8), not on the canvas: every paged table (Trades, Orders, Signals, Log) shows a bar above its rows with the times caption left and the range text with ‹ › right, the footer bar's pattern. On phones it takes two lines: the caption, then the sort button (`↑ Oldest first` / `↓ Newest first`, 44 px; Trades, Orders and Signals only) left and range and ‹ › (44 px) right. On desktop the sort is the `#` header (`Order ID` for Orders) as a button `# ↑|↓` with `aria-sort`. The Log tab's bar sits under its level control and has no sort.
- Delete config (`B6-open-access` plan 1.7), not on the canvas: an outline `Delete…` button after `Save as config…` in the Launch form header, only for a saved config. Its dialog follows the run delete dialog: title `Delete config <type>/<name>?`, the file, the run count (or "No runs"), then Cancel and a `Delete config` button in the destructive style; a refusal shows `<reason> · HTTP <status>` and the dialog stays open.
- Breakdown tab (`B5-trade-breakdown` plan 1.7, founder 2026-12-22), not on the canvas: built from the table pattern of the run tables with no canvas round. After Log, a muted 12 px line names the broker server-time zone, then four titled tables (14 px semibold) in the order By session, By direction, By weekday, By hour, each with the columns group, Trades, Win rate, Net P&L (USD), Profit factor (right-aligned, `tabular-nums`; net P&L signed in `profit`/`loss`, `—` for a null figure). Hours read `00:00`–`23:00`, weekdays by full name (Saturday and Sunday only with a trade), sessions Asia, London, New York, Outside sessions; a muted line under By session gives each session's hours and says a trade in two sessions counts in both. Phones keep the tables, one under another: rows 44 px, 12 px headers that wrap, cell padding 4 px so five columns fit 360 px. The tab is not clickable (no row opens a trade). The canvas should get a Breakdown artboard next time the founder opens a round.
- Per-element chart colours stay a Later item (`B1-strategy-sdk` 3.7); colours follow declaration order.
- Run panels (`B2-run-panels` 2.7), not on the canvas: the selected table row is highlighted with the `muted` fill (`aria-current` on desktop rows, `aria-pressed` on phone rows) until another row is clicked, a chart bar is clicked or ‹ › goes to a trade (`B6-table-navigation` D-3); the Log level control is a 32 px segmented control (44 px on phones) with counts in `tabular-nums`; a phone chart header shows `#n of N` after the symbol and timeframe and drops the visible days and the zoom text.
- Top bar on phones (fixes-2026-12-13, founder 2026-12-13), not on the canvas: below 640 px the bar hides the `backtester` name and its gaps shrink to 12 px, so the admin's bar with Launch fits 360 px; the public read-only bar has no Launch link.
