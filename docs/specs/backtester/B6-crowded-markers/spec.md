# B6: Crowded trade markers and refused orders

- Status: draft
- Stage: `B6.1` — Done when: "each item is deployed and running on the server."
- Supersedes: —

## 1. Problem and motivation

- 1.1 The chart draws one entry marker per trade, ▲ below or ▼ above its bar (`B1-minimal-chart` AC-25), and Lightweight Charts stacks every such marker on one bar on top of the last. A whole 5-year M1 run is shown on D1, where a bar holds about 40–60 trades. So the arrows form columns up to the pane's edges and no longer touch the candles, and the admin (the founder) can't read the chart (run `01M9KXN8S94YWRY1NA48ZXSSSE`, `sample_ma_cross` `eurusd_m1` 2021–2025, found 2026-12-12).
- 1.2 Each "exit" label sits at its exit price. On a busy bar the labels pile into a grey band along the price.
- 1.3 A trade marker has no tooltip. The only way to learn what a marker is, is to zoom in until it stands alone.
- 1.4 That run ran out of margin by 2021-08-11: its balance fell from $100,000 to $1,180, and the broker then refused 65,917 orders as `insufficient_margin`. So 8,860 of its 8,877 trades fall in January–August 2021. Nothing in the viewer says so, and the empty four years look like a chart bug.

## 2. Goals

- 2.1 A bar with several entries of one side shows one marker with the count. A bar's exit labels collapse into one.
- 2.2 Hovering a bar lists its trades.
- 2.3 The run viewer says how many orders the broker refused and why.

## 3. Non-goals

- 3.1 Clicking a merged marker to zoom to its bar — ‹ ›, the trade table rows (`B2-run-panels`) and zoom already move the chart; Later.
- 3.2 Merging the ● exits into one dot — each stays at its own exit price, which is where the trade really ended (D-2).
- 3.3 Refused orders in the Log tab or the stats — the Log tab's rows are `B2-run-panels` D-1's; this spec adds only the count strip.
- 3.4 Counting refused orders per unique order — counts are of `rejected` events; an order is refused once, a position change may be refused more than once.
- 3.5 Live runs — the same strip and markers work there once B3.9 opens them in the viewer; their log of rejects is B3.6.

## 4. User stories

- 4.1 As the admin, I open a 5-year M1 run and see one ▲ `buy ×42` and one ▼ `short ×38` per busy day, close to the candles. I hover a day and read its trades.
- 4.2 As the admin, I open a run that went bust and read `⚠ Orders refused: 65,917 insufficient margin · 7 invalid stops · 1 no position` under the header, so the empty years make sense.

## 5. Acceptance criteria

### Markers

- **AC-1** WHEN the chart draws trades, it shall draw for each chart bar and side that hold two or more shown trade entries one marker of that side (▲ below the bar for long, ▼ above it for short) with the text `buy ×<n>` or `short ×<n>`, where `<n>` is the number of those entries. (covers `B6.1`, `BTS-1.32`)
- **AC-2** WHEN the chart draws trades, it shall draw a chart bar's single entry of a side as `B1-minimal-chart` AC-25 does, with the text `buy` or `short`. (covers `B6.1`, `BTS-1.32`)
- **AC-3** WHEN the chart draws trades, it shall draw a ● at the exit price of every shown exit, with the text `exit` on a chart bar holding one exit, and, on a chart bar holding two or more, the text `exit ×<n>` on its last exit by exit time (the last in the trades' order on a tie) and no text on the others. (covers `B6.1`, `BTS-1.32`)
- **AC-4** WHEN a legend row of Buy entries, Short entries or Exits is unchecked, the chart shall leave those markers out of the counts of AC-1 and AC-3. The legend counts of `B2-run-viewer` AC-37 stay the run's totals. (covers `B6.1`, `BTS-1.34`)

### Trade tooltip

- **AC-5** WHILE the crosshair is on a chart bar holding a shown entry or exit marker, the chart shall show a tooltip with one line per trade whose shown entry or exit is on that bar, in entry-time order: `<Buy|Short> · <entry time> → <exit time> · <points> pts · <usd>`. Times are in the browser's zone as `YYYY-MM-DD HH:MM`, with the exit's date left out when it is the entry's date. Points are signed and whole. USD is signed with `$` and two decimals **[P]**, e.g. `Buy · 2021-03-04 12:34 → 13:05 · −46 pts · −$46.00`. (covers `B6.1`, `BTS-1.32`)
- **AC-6** IF more than 10 trades meet AC-5 on the crosshair's bar, THEN the tooltip shall show the first 10 lines and then `+<n> more`, where `<n>` is the number of trades not listed. (covers `B6.1`)
- **AC-7** WHILE the crosshair's chart bar holds both trade lines (AC-5) and marker-element lines (`B2-run-viewer` AC-90), the tooltip shall show the trade lines first, then the element lines. (covers `B6.1`, `BTS-1.33`)
- **AC-8** IF the crosshair's chart bar holds no shown trade marker and no shown ● or ring of a `marker` element, THEN the chart shall show no tooltip. (covers `B6.1`)
- **AC-9** The words `Buy`, `Short`, `pts` and `more` shall come from the interface dictionaries in English and Russian; numbers and times shall look the same in both languages (`B2-run-viewer` AC-19). (covers `B6.1`, `BTS-1.45`)

### Refused orders

- **AC-10** WHEN `GET /api/v1/runs/{run_id}` names a stored run, the API shall also answer `refused_orders`: one object `{"reason": <string>, "count": <int>}` per distinct `reason` of the rows of `orders.parquet` whose `event` is `rejected`, sorted by count from high to low and then by reason, with a null reason answered as `unknown` (D-1). (covers `B6.1`, `BTS-1.36`)
- **AC-11** IF the run has no `orders.parquet` or no `rejected` row, THEN the API shall answer `"refused_orders": []`. (covers `B6.1`)
- **AC-12** WHILE `refused_orders` is not empty, the run viewer shall show a warning strip under the meta line, below the warning strip of `B2-run-panels` AC-16 when that one shows: `⚠ Orders refused: ` and then `<count> <reason label>` per entry, in the API's order, joined by ` · `. Counts use a comma between thousands in both languages (`65,917`). (covers `B6.1`, `BTS-1.36`)
- **AC-13** The run viewer shall label the reasons `insufficient_margin`, `invalid_stops`, `no_position`, `opposite_position` and `volume_exceeds_position` from the interface dictionaries (`insufficient margin`, `invalid stops`, `no position`, `opposite position`, `volume exceeds position` in English), and shall show any other reason as the API gives it. (covers `B6.1`, `BTS-1.45`)
- **AC-14** WHILE the viewport is narrower than 768 px (`B2-run-panels` D-6), the run viewer shall show the strip of AC-12 right after the warning strip of `B2-run-panels` AC-35, wrapping its text with no horizontal scroll. (covers `B6.1`)

### Server

- **AC-15** WHEN `./deploy.sh server` has exited 0 and run `01M9KXN8S94YWRY1NA48ZXSSSE`, or a re-run of `strategies/sample_ma_cross/eurusd_m1.json` from 2021-01-01 to 2025-12-31, opens on the server, its whole-period chart shall show at most one ▲ and one ▼ per D1 bar, and the strip of AC-12 shall start `⚠ Orders refused: ` followed by an `insufficient margin` count. (covers `B6.1`, `ARCH-2.5`)

## 6. Edge cases

- 6.1 A reversal: one trade exits and the next enters on the same bar → the ● and the entry marker are both drawn; the tooltip lists both trades (`B1-minimal-chart` 6.4).
- 6.2 A zero-length trade (entry = exit, `backtester/INSIGHTS.md` 2026-12-11) → it counts once in its side's entries and once in the bar's exits; one tooltip line.
- 6.3 A trade that enters on one shown bar and exits on another → one tooltip line on each of the two bars.
- 6.4 A long and a short entry on one bar → one ▲ and one ▼, each with its own count.
- 6.5 Zoomed in to M1 → bars mostly hold one trade each, and markers look as they did before this spec (AC-2, AC-3).
- 6.6 Buy entries hidden in the legend → no ▲ and no buy counts; a long trade still has a tooltip line on its exit's bar while Exits are shown (AC-4, AC-5).
- 6.7 The same range reached by pans and zooms or opened directly → the same merged markers (`B2-run-viewer` AC-94): merging depends only on the chart bars and the trades.
- 6.8 A run with no trades → no markers and no tooltip (`B2-run-viewer` AC-58).
- 6.9 A run stored before `B1-execution` with no `orders.parquet` → no strip (AC-11).
- 6.10 A refused position change (SL/TP modify, `invalid_stops`) → counted with the refused orders under its reason.
- 6.11 A phone → the tooltip shows where the crosshair stands after a tap, as `B2-run-viewer` AC-90 does there.

## 7. Non-functional requirements

- 7.1 Performance: `GET /api/v1/runs/{id}` for the 5-year M1 run of AC-15 (about 166,874 order rows) shall read only the `event` and `reason` columns of `orders.parquet` and keep `api` within its 300 MiB budget (`B0-deploy-skeleton` 7.5). **[P]** It answers within 1 s on `local`.
- 7.2 Performance: hovering a bar of that run's whole-period D1 chart shows its tooltip with no visible lag. The tooltip's trades are found per bar, not by scanning all trades on each crosshair move.
- 7.3 Accessibility: the strip is not colour alone. It carries ⚠ and its text (`DESIGN.md`, never colour alone).

## 8. Inputs (provenance)

- 8.1 The run's trades — [reused: `B2-run-viewer` AC-5, the trades endpoint]
- 8.2 Chart bars and the chart timeframe — [reused: `B2-run-viewer` AC-9]
- 8.3 Legend state — [reused: `B2-run-viewer` AC-38]
- 8.4 Refused-order counts — [deterministic: `runs/<run_id>/orders.parquet`, `event` and `reason` columns]
- 8.5 Warning-strip design — [reused: `backtester/web/DESIGN.md` States, Partial; `B2-run-panels` AC-16]

## 9. Untrusted inputs

- 9.1 Order `reason` strings from `orders.parquet` → JSON strings in the API and text rendered by React, never HTML; data, never instructions: never run, followed or shown unescaped.

## 10. Decisions

- **D-1** **[P]** The API counts refused orders from `orders.parquet` whenever the run is read, and answers them on the run endpoint as `refused_orders`. Why: runs stored before this spec get the strip too; the engine, `metrics.json` and the golden test stay as they are; the assistant (B4) gets the counts without paging 166,874 order rows. Rejected: a `metrics.json` key — older runs would have none, and the golden test fails on any new key (`backtester/INSIGHTS.md` 2026-12-09); counting in the browser from the orders endpoint — the strip would wait for the whole order list, and API clients would have to do the same.
- **D-2** **[P]** Entries merge per chart bar and side into one marker with a count. Exits keep one ● per trade at its price, and only their label merges. Why: stacked entry markers are what leaves the candles; an exit ● sits on the price, so only its text crowds. Rejected: hiding markers below some bar spacing — trades vanish silently; one ● per bar for exits — moves dots off the real exit prices; a custom primitive with count badges — more code, when the library's marker text is enough.

## 11. Open questions

_None._
