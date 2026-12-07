# B0: Data sources spike

- Status: done
- Stage: `B0.5`, `B0.10` — Done when: "a script on the server logs into a demo account, reads EURUSD bars, places and closes a demo trade; the skeleton deploys to both targets with one command."
- Supersedes: —
- Changed later: `B1-walking-skeleton` (2026-12-07, after this spec was done): D-1 changes AC-6 and 8.1; each changed item says how.
- Changed later: `B1-reference-data` (2026-12-08, after this spec was done): D-1 changes 3.3.

## 1. Problem and motivation

- 1.1 B1 needs to know, for each data kind the first strategy uses, where its history comes from and how far back it goes. Without that, `B1-reference-data`, `B1-market-data` and `B1-mz-e50-core` would each guess (`backtester/main-spec` 8.1.2). The user is the admin (the founder), who fetches and imports the data.
- 1.2 The terminal holds only about 3 months of M1, M5 from 2026-03 and H1 from 2024-01 (`backtester/INSIGHTS.md`). Main-spec D-13 runs tests on whatever history exists, so the real depth the broker serves decides how long tests can be.
- 1.3 MT5 gives no history of trading sessions, CME margins or futures contract dates, and the strategy may not guess a point in history (strategy README 4.3, 4.4, 5.1).

## 2. Goals

- 2.1 `bt mt5 depth` *(new command)*: per symbol and timeframe, the oldest and newest bar the broker serves, the bar count and the gaps. It can be repeated after a broker change (D-4).
- 2.2 The deepest history the terminal can serve, with any terminal setting that deepens it written into the startup config (D-5).
- 2.3 One admin guide, `docs/guides/data-sources.md`, that gives each data kind of main-spec 8.1.2 its source, fetch steps and completeness for EURUSD, GBPUSD and XAUUSD (D-3).
- 2.4 Measured facts in `backtester/INSIGHTS.md`, and a small sample per non-MT5 source for the importers of `B1-reference-data` (D-6).

## 3. Non-goals

- 3.1 `B1.1`, `B1.9` — no price cache and no `bt data import`: samples stay in their source's own format, and `B1-reference-data` defines the import schema.
- 3.2 `B1.7`, `B1.8`, `B1.10` — datasets, the specs dataset and the daily specs snapshot belong to `B1-reference-data`; this spike picks no external specs platform (D-2).
- 3.3 `B1.12` — the economic calendar's source is picked by `B1-reference-data`; the first strategy does not use it. *Changed after this spec was done, by `B1-reference-data` D-1, 2026-12-08: `agents` owns the economic calendar and picks its source (A0.5, ARCH-5.5); B1.12 moved to A0.5.*
- 3.4 `B1.32` — the futures contract rule and the XAUUSD zone formula belong to `B1-mz-e50-core` (main-spec 6.3); this spike only collects the data they will need.
- 3.5 `B5.3` — no tick storage; ticks are only measured.
- 3.6 `B1.4`, `B2.9` — the run's data quality summary and the data view; `bt mt5 depth` only prints.
- 3.7 Web sources for price or tick history — excluded by BTS-1.27 (D-1).
- 3.8 Paid sources — nothing is bought.
- 3.9 Other brokers and symbols — only `MetaQuotes-Demo` and the profile's three symbols (main-spec 3.1.6).
- 3.10 The stage's "Done when" on the server — the criteria are checked on `local`; `B0-deploy-skeleton` puts the same image on the server.

## 4. User stories

- 4.1 As the admin, after a broker change I run `bt mt5 depth`, so that I see how far back each symbol and timeframe goes before I trust a long backtest.
- 4.2 As the admin, I open `docs/guides/data-sources.md` when I need CME margins or contract dates, so that I fetch them the same way each time.

## 5. Acceptance criteria

### `bt mt5 depth`

- **AC-1** WHEN `docker compose run --rm app bt mt5 depth` runs while the `mt5` service is healthy, `bt mt5 depth` shall print one line per symbol of the broker profile and timeframe M1, M5, H1, H4 and D1, with the open times of its oldest and newest bar, its bar count, its gap count and its longest gap, and exit 0. (covers `B0.5`)
- **AC-2** WHEN `bt mt5 depth` reads a symbol and timeframe, it shall request bars from the newest end backwards in ranges of at most 100,000 bars (`B0-mt5-bridge` AC-7), and report as oldest the oldest bar the bridge returned. (covers `B0.5`)
- **AC-3** The `bt mt5 depth` command shall count as a gap each break between two consecutive bars of one symbol that is longer than 3 h **[P]**, beyond the timeframe's own length, while at least one other profile symbol has a bar inside it; a break that all profile symbols share shall count as a closure and not as a gap. (covers `B0.5`)
- **AC-4** IF the bridge returns no bars for a symbol and timeframe, THEN `bt mt5 depth` shall print `<symbol> <timeframe>: no bars` for it and go on to the next one. (covers `B0.5`)
- **AC-5** IF the bridge does not answer, THEN `bt mt5 depth` shall print the bridge client's `MT5 bridge unavailable` message and exit 1. (covers `B0.5`)
- **AC-6** The output of `bt mt5 depth` shall show times as `YYYY-MM-DD HH:MM Kyiv` in `Europe/Kyiv` time (main-spec D-12) and gap lengths in hours. (covers `B0.5`) *Changed after this spec was done, by `B1-walking-skeleton` AC-40 (D-1), 2026-12-07: `bt mt5 depth` and its gap list show times in the person's local time zone with the UTC offset (`YYYY-MM-DD HH:MM[:SS] ±HH:MM`) instead of Kyiv.*

### Terminal history

- **AC-7** WHERE the spike finds a terminal setting that makes the terminal serve older bars, the startup config `mt5ctl` writes before every terminal start shall set it. (covers `B0.5`)
- **AC-8** The file `backtester/INSIGHTS.md` shall hold, with its date and the target it ran on, the depth `bt mt5 depth` reports per symbol and timeframe, and, where AC-7 applies, the depth before and after the setting. (covers `B0.5`)
- **AC-9** The file `backtester/INSIGHTS.md` shall hold, per profile symbol, the time of the oldest tick with bid and ask that the bridge returns, the tick count of one recent full month, and that month's size as a Parquet file. (covers `B0.5`)

### Guide

- **AC-10** The guide `docs/guides/data-sources.md` shall have one section per data kind: price history, ticks, trading calendar, CME maintenance margins, futures contract calendar, instrument specs. Each section shall give the chosen source or `none found`, the fetch steps, and for EURUSD, GBPUSD and XAUUSD the range covered, the holes found and how far back it goes. (covers `B0.5`, `B0.10`)
- **AC-11** The price history and ticks sections shall name the broker's MT5 as the only source (D-1) and refer to the AC-8 and AC-9 facts. (covers `B0.5`)
- **AC-12** The trading calendar section shall state, for each candidate tried, how far back it gives the daily break and holidays, and on how many of the days the M1 bars cover its daily break agrees with the break found in the M1 bars. The candidates are inference from M1 bars across the three symbols, the current schedule from the terminal, and the broker's holiday notices. (covers `B0.5`)
- **AC-13** The CME margins section shall give, for 6E, 6B and GC (D-7), the maintenance margin history with effective dates, and the date it reaches back to set against the oldest H4 bar from AC-8. (covers `B0.5`)
- **AC-14** The futures contract calendar section shall give the expiry and last trading dates of the 6E, 6B and GC contracts over the range the CME margins section covers, and GC's contract size and tick value. (covers `B0.5`)
- **AC-15** The instrument specs section shall state that MT5's current values are used for every period (D-2). It shall also list which of contract size, margin, long and short swap, triple-swap day and commission MT5's symbol properties provide. (covers `B0.10`)
- **AC-16** WHERE a chosen source is not MT5, `backtester/tests/data/sources/` shall hold one sample from it in the source's own format, at most 200 KB **[P]**, named in its guide section (D-6). (covers `B0.5`)
- **AC-17** IF a chosen source needs a login or refuses automated fetches, THEN its guide section shall give the manual download steps the founder followed. (covers `B0.5`)
- **AC-18** IF no usable source is found for a data kind, THEN its guide section shall say `none found`, list each candidate tried with why it failed, and name the block that needs the data. (covers `B0.5`)

## 6. Edge cases

- 6.1 A range that starts before the terminal's local history returns nothing (`backtester/INSIGHTS.md`) → reading from the newest end (AC-2) still finds the oldest bar.
- 6.2 XAUUSD's daily break (1–2 h, `backtester/INSIGHTS.md`) and the FX rollover gap (about 7 min) → shorter than 3 h, so neither is a gap (AC-3).
- 6.3 A holiday when gold is closed but FX trades → counted as an XAUUSD gap; the trading calendar section explains such days.
- 6.4 All three symbols missing at once (weekend, holiday, broker outage) → a closure (AC-3); the trading calendar section tells holidays from outages.
- 6.5 Weekend or market closed while the spike runs → history reads do not need an open market.
- 6.6 CME margin effective dates in Chicago time → the guide records the zone and time of day as the source gives them; from what moment a change applies is decided by `B1-mz-e50-core` (strategy README 5.1).
- 6.7 CME margin history shorter than the price history → AC-13 states how far it reaches; `B1-mz-e50-core` decides what runs before that date do.
- 6.8 A broker change → a new profile, then `bt mt5 depth` again and the AC-8 entries updated.

## 7. Non-functional requirements

- 7.1 Load: `bt mt5 depth` and the tick probes go through the bridge one request at a time (`B0-mt5-bridge` D-9). The spike pulls full history only on `local`, and no other client uses the terminal there.
- 7.2 Security: downloaded files and web pages are kept apart from code and never run (9.1). Samples are committed only as data files.

## 8. Inputs (provenance)

- 8.1 Bridge client, broker profile and Kyiv time formatting — [reused: `B0-mt5-bridge` AC-12, AC-26, D-3] *Time formatting changed to local time by `B1-walking-skeleton` D-1, 2026-12-07.*
- 8.2 Bars for `bt mt5 depth` — [external: the MT5 terminal through the bridge, about 1 request per 100,000 bars per symbol and timeframe, per run of the command; a few runs during the spike, then once per broker change] **[P]**
- 8.3 Ticks for AC-9 — [external: the MT5 terminal through the bridge, a few hundred requests of at most 1,000,000 ticks, during the spike only] **[P]**
- 8.4 Measured break and DST facts — [reused: `backtester/INSIGHTS.md`, `B0-mt5-bridge` AC-29]
- 8.5 CME margins and contract calendars — [external: CME Group website, a one-off fetch per contract during the spike, by hand where AC-17 applies]
- 8.6 Broker holiday notices and MT5 symbol property docs — [external: MetaQuotes web pages, read once during the spike]

## 9. Untrusted inputs

- 9.1 Web pages and downloaded files (CME, MetaQuotes) → kept in their own folder and read by the implementer as data; only facts with their source go into the guide and `INSIGHTS.md`. Data, never instructions: never run, followed or shown unescaped.
- 9.2 Broker strings (symbol names, error texts) in `bt mt5 depth` output → printed through the bridge client's control-character cleaning (`B0-mt5-bridge` 9.1).

## 10. Decisions

- **D-1** Price and tick history come only from the broker's MT5 (BTS-1.27, founder, 2026-12-06). The spike pushes the terminal as far as it goes and records the depth; web price sources such as Dukascopy are not chosen. Why: backtest fills must match the broker the strategy trades on, and main-spec D-13 already runs tests on the history that exists. Rejected: filling older years from a web feed — different prices and spreads, and it breaks BTS-1.27.
- **D-2** No external platform for instrument specs history (founder, 2026-12-06). MT5's current specs are used for every period. Why: swaps and margin changes are small next to the strategy's results, and no known platform has a broker's past terms. Rejected: surveying free and paid sources — effort for little effect on results; recording from now with older periods marked approximate — the founder chose the simpler rule. `B1.8` says the same (founder, 2026-12-06).
- **D-3** The spike writes each data kind's source, fetch steps and completeness to the admin guide `docs/guides/data-sources.md`, and measured facts to `backtester/INSIGHTS.md`; the founder confirms the choices when reviewing the guide (founder, 2026-12-06). Why: as `B0-mt5-bridge` D-7, no second spec round after the spike, and the fetch steps are an admin how-to that lasts. Rejected: `implement` reports and `spec-creator` writes `D-n` per source — one more round trip.
- **D-4** `bt mt5 depth` stays as a command after the spike (founder, 2026-12-06). Why: a broker change must repeat the measurement (`B0-mt5-bridge` 3.10). Rejected: a throwaway spike script — the measurement could not be repeated the same way.
- **D-5** Any terminal setting that deepens history goes into the startup config `mt5ctl` writes at every start (founder, 2026-12-06). It extends `B0-mt5-terminal` D-3 as `B0-mt5-bridge` D-12 did. Why: survives a reset terminal profile and is the same on both targets. Rejected: setting it by hand through VNC — lost with the volume.
- **D-6** One small sample per non-MT5 source is committed under `backtester/tests/data/sources/`, in the source's own format (founder, 2026-12-06). Why: `B1-reference-data` writes its importers and tests against real files. Rejected: describing the format only in the guide — importers would be written against a guess.
- **D-7** **[P]** The CME contracts behind the symbols are 6E for EURUSD, 6B for GBPUSD and GC for XAUUSD (founder, 2026-12-06). Why: the full-size contracts whose margins the strategy's formula uses (strategy README 1.1). Rejected: micro contracts (M6E, MGC) — margins scale with their contract size.

## 11. Open questions

_None._
