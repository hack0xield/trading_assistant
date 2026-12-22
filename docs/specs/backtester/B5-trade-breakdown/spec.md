# B5: Trade breakdown: P&L and win rate by hour, weekday, session and direction

- Status: draft
- Stage: `B5.11` — Done when: deployed and running on the server (ARCH-2.5); B5 has no stage-wide "Done when".
- Sources: `roadmap-backtester.md` B5.11 (split from B5.5); BTS-1.1, BTS-1.8, BTS-1.29, BTS-1.35, BTS-1.37, BTS-1.43; `B1-shared-parts` AC-8 (session hours); `roadmap-backtester.md` B4.15 (the v1 contract: `B4-api` AC-31–AC-33, `B4-mcp` D-1, AC-19); the founder's interview, 2026-12-22.
- Supersedes: —

## 1. Problem and motivation

- 1.1 A run's key stats (`B2-run-panels` AC-17) are totals over all its trades. The admin cannot see whether a strategy earns in one session and loses in another, on some hours or weekdays only, or on one side only, so a filter worth adding (a session, a side, hours to skip) stays hidden.
- 1.2 The assistant must back such claims with backtest results (BTS-1.1, BTS-1.29); today it can only page through trades (`get_trades`) and would have to count them itself.

## 2. Goals

- 2.1 For any stored run, the same four groupings of its trades: by entry hour, entry weekday, trading session and direction, each group with trades, wins, win rate, net P&L in USD and profit factor.
- 2.2 The run viewer shows them in a Breakdown tab; the REST API and an MCP tool answer them, so the assistant quotes them from the result.

## 3. Non-goals

- 3.1 The rest of B5.5 (Monte Carlo reshuffle, parameter sensitivity, baselines, deeper run-vs-run comparison, portfolio view, image cards, notebook export) — later B5.5 work.
- 3.2 Groupings by exit reason and by month, and avg R or expectancy per group — minimal first (founder, 2026-12-22); Later.
- 3.3 Charts of the breakdown (e.g. P&L by hour as bars) — tables first; Later.
- 3.4 Cross filters (hour × direction, a date range inside the run) — Later.
- 3.5 A breakdown in `compare_runs` or the compare endpoint (B4.18) — unchanged; the assistant asks per run.
- 3.6 Open positions of a live run — they have no result yet; only closed trades count, as in the key stats.
- 3.7 Times in the browser's zone or UTC — one zone for every reader, the broker's (D-2).
- 3.8 `bt run` CLI output — unchanged; the UI and the API are the interfaces (BTS-1.29).
- 3.9 A new design canvas round — the tab reuses the table styles of `backtester/web/DESIGN.md` (founder, 2026-12-22).

## 4. User stories

- 4.1 As the admin, I open a run's Breakdown tab and see that its shorts lose in the Asia session, so I try the session filter on a rerun.
- 4.2 As a trader, I ask the assistant when a strategy does best; it calls `get_run_breakdown` and answers with the run's own figures and the run link.

## 5. Acceptance criteria

### API

- **AC-1** WHEN `GET /api/v1/runs/{run_id}/breakdown` names a stored run, the API shall answer 200 with `run_id`, `time_zone` (`zone`, the broker profile's server-time IANA zone, and `shift_hours`; null when the run's record names no broker profile), `trades` (the number of the run's trades it counted) and the lists `by_hour`, `by_weekday`, `by_session` and `by_direction`, each entry holding its group key and the group's figures of AC-3. (covers `B5.11`, `BTS-1.29`)
- **AC-2** The breakdown shall count every trade of the run's stored trades, the same set the run's key stats count, each trade in its groups by its entry time, never its exit time (D-4). (covers `B5.11`, `BTS-1.8`)
- **AC-3** The breakdown shall give each group the figures `trades`; `wins` (trades with P&L above 0 USD); `win_rate` (wins over trades, rounded to 4 decimals, null with no trade); `net_usd` (the sum of the trades' P&L in USD, rounded to 2 decimals, 0 with no trade); and `profit_factor` (the sum of winning P&L over the sum of losing P&L as a positive number, rounded to 2 decimals, null with no losing trade), as `metrics.json` computes the run's own. (covers `B5.11`, `BTS-1.8`)
- **AC-4** The breakdown's `by_hour` shall hold 24 entries with `hour` 0 to 23 in that order, each trade counted in the hour of its entry time in broker server time: the wall time of `time_zone.zone` plus `shift_hours` (D-2). (covers `B5.11`)
- **AC-5** The breakdown's `by_weekday` shall hold 7 entries with `weekday` `mon`, `tue`, `wed`, `thu`, `fri`, `sat`, `sun` in that order, each trade counted on the weekday of its entry time in broker server time (D-2). (covers `B5.11`)
- **AC-6** The breakdown's `by_session` shall hold 4 entries with `session` `asia`, `london`, `new_york`, `outside` in that order: a trade counts in each of the first three whose hours of `B1-shared-parts` AC-8 hold its entry time (start included, end excluded, in that session's own zone), and in `outside` only when it is in none of them (D-3). (covers `B5.11`)
- **AC-7** The breakdown's `by_direction` shall hold 2 entries with `direction` `long` and `short` in that order. (covers `B5.11`)
- **AC-8** The breakdown's `by_hour`, `by_weekday` and `by_direction` groups shall each sum to the answer's `trades`, and the sum of their `net_usd`, rounded to 2 decimals, shall equal the run's `metrics.json` `net_usd`. (covers `B5.11`, `BTS-1.8`)
- **AC-9** IF the named run has no trades, THEN the API shall answer 200 with `trades` 0 and every entry of AC-4–AC-7, each with 0 trades, 0 wins, 0 `net_usd` and null `win_rate` and `profit_factor`. (covers `B5.11`)
- **AC-10** IF the `run_id` is not a run ID or names no stored run, THEN the API shall answer 404, as the other run endpoints do (`B2-run-panels` AC-8). (covers `B5.11`)
- **AC-11** IF the run's record names a broker profile that is not among the known profiles, THEN the API shall answer 503 with a `detail` that names the missing profile, as the chart endpoint does. (covers `B5.11`)
- **AC-12** The breakdown shall change no file of the run folder, its result or its `record_sha256` (D-1). (covers `B5.11`, `B1.27`)
- **AC-23** The file `backtester/contract/v1.json` shall also hold `GET /api/v1/runs/{run_id}/breakdown`, under the rules of `B4-api` AC-32, AC-33. (covers `B5.11`, `B4.15`)

### MCP

- **AC-13** WHEN an MCP client lists the tools of `/mcp`, the list shall also hold `get_run_breakdown`, with argument `run_id`, marked read-only and not destructive, answering from `GET /api/v1/runs/{run_id}/breakdown` as `B4-mcp` AC-2 and AC-14 describe. (covers `B5.11`, `BTS-1.29`)

### Run viewer

- **AC-14** The run viewer shall show a Breakdown tab right after the Log tab, for a backtest, a live run and a signal run. (covers `B5.11`, `BTS-1.35`)
- **AC-15** WHEN the Breakdown tab is open, the run viewer shall show four tables in this order: By session, By direction, By weekday, By hour, each with the columns group, trades, win rate, net P&L (USD) and profit factor, from the run's breakdown. (covers `B5.11`, `BTS-1.8`)
- **AC-16** The Breakdown tab shall show win rate as a percentage with 1 decimal, net P&L in USD signed with its `profit` or `loss` colour and sign, profit factor with 2 decimals, and `—` for a null figure, as `DESIGN.md` formats the key stats. (covers `B5.11`)
- **AC-17** The By hour table shall show all 24 hours, and the By weekday table Monday to Friday, plus Saturday and Sunday only when they hold a trade. (covers `B5.11`)
- **AC-18** The Breakdown tab shall name above its tables the zone the hours and weekdays are in (the broker's server-time zone), and under By session each session's hours as `B1-shared-parts` AC-8 gives them, with a note that a trade in two sessions counts in both. (covers `B5.11`)
- **AC-19** IF the run has no trades, THEN the Breakdown tab shall show `No trades in this run.` and no tables. (covers `B5.11`)
- **AC-20** IF the breakdown request fails, THEN the Breakdown tab shall show an error strip with the reason, the HTTP status and Retry, and the rest of the viewer shall stay as it is (`B2-run-panels` AC-34). (covers `B5.11`)
- **AC-21** WHILE a live or signal run is `running`, WHEN a trade of it closes, the open Breakdown tab shall show figures that count that trade within 5 s **[P]**, with no reload. (covers `B5.11`, `BTS-1.37`)
- **AC-22** WHILE the viewport is narrower than 768 px, the Breakdown tab shall show its tables one under another in one column, with rows at least 44 px tall and no sideways page scroll from 360 px wide (`B2-run-panels` AC-38). (covers `B5.11`, `BTS-1.43`)

## 6. Edge cases

- 6.1 A trade entered in the hour repeated or skipped by a DST change → counted in the broker wall-clock hour of its entry; the skipped hour holds no trade.
- 6.2 A trade entered at a session's end time exactly → not in that session (end excluded, AC-6).
- 6.3 A session's hours move against broker time with DST in its own zone (London and New York change on different dates) → each trade is placed by its own zone's wall time on that date (AC-6).
- 6.4 A backtest trade closed at the end of the data (`end_of_run`) → counted, as the key stats count it (AC-2).
- 6.5 A run stored before this spec → has its breakdown, since it is worked out from its stored trades (D-1).
- 6.6 A live run that has trades but is still running → only its closed trades count (AC-2, 3.6).
- 6.7 A trade with P&L exactly 0 USD → counted in `trades`, neither a win nor a loss (AC-3).
- 6.8 A live run refused before its broker profile resolved (live-start AC-6) → answers AC-9 with `time_zone` null; the tab shows AC-19.

## 7. Non-functional requirements

- 7.1 Performance: the API shall answer the breakdown of a run of 100,000 trades within 2 s **[P]** on the server (about 50 trades a day over 5 years).

## 8. Inputs (provenance)

- 8.1 The run's stored trades — [reused: `B1-run-store`, `trades.parquet`]
- 8.2 The broker profile's server-time rule — [reused: `B1-reference-data`, broker profile `server_time`]
- 8.3 Session hours — [reused: `B1-shared-parts` AC-8]
- 8.4 The breakdown figures — [deterministic: computed on each request from 8.1–8.3]; no MT5 request, no LLM call.

## 9. Untrusted inputs

- 9.1 `run_id` in the API path and the MCP argument — checked against the run ID pattern, 404 otherwise (AC-10); data, never instructions: never run, followed or shown unescaped.
- 9.2 The run's stored trades were written by our engine; nothing in them is text from outside.

## 10. Decisions

- **D-1** The breakdown is computed from the run's stored trades on each request and never written to the run folder. Why: every stored run gets it, older ones too; a live run needs no rewrite; the run record and `record_sha256` stay as they are (AC-12). Rejected: a `breakdown.json` written at run time — old runs would lack it, a live run would rewrite it on every trade, and it would add a run-folder format to keep.
- **D-2** Hours and weekdays are in broker server time, the zone of the run's broker profile. Why: the broker day already sets worst day and daily close; it keeps Sunday-evening opens on Monday and gives the admin, the assistant and every trader the same figures. Rejected: the browser's zone — each viewer would see different groups and the API would need a zone argument; UTC — a Sunday group of the week's open, off the broker day.
- **D-3** Sessions overlap: a trade counts in every session whose hours hold its entry, and `outside` takes the rest. Why: the sessions are the ones the session filter uses (`B1-shared-parts` AC-8), so a figure maps straight onto a filter setting. Rejected: separate groups that do not overlap (e.g. London + New York) — a second set of session definitions that no filter has.
- **D-4** A trade belongs to the groups of its entry time. Why: the entry is when the strategy decided; that is what a session or hour filter acts on. Rejected: exit time — it groups by the market's answer, not the strategy's choice.

## 11. Open questions

_None._
