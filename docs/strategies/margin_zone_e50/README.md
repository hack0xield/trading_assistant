# Margin Zone E50 (`margin_zone_e50`)

The founder's first strategy, the B1.32 reference type. Source: the founder's files in `source/`, received 2026-12-06.

## 1. Method in brief

- **1.1** Margin Zone (MZ): from the CME maintenance margin of the matching futures contract, compute two distances from an H4 ZigZag extremum: `FMZ = MM / (PP × NP)` to the near edge and `IMZ = 1.1 × FMZ` to the far edge. A zone from a high lies below it; a zone from a low lies above it.
- **1.2** E50: the level halfway from the extremum to the zone's midpoint (`MZ50`).
- **1.3** Daily close: the CFD price just before the broker's daily rollover break (00:00 Kyiv time on the current broker).
- **1.4** Entry: two consecutive daily closes cross E50 toward the zone. A cross away from the zone is a "False" crossing and gives no entry.
- **1.5** Exit: take profit at the near edge `MZ0`; stop `SL = 2 × entry − MZ100`; early exit after two consecutive daily closes back beyond E50 on the extremum's side.
- **1.6** Chain (revision 2): after each take profit, a new zone is built from the closed trade's E50 in the same direction, entered by a daily cross or a limit order back at the new E50.

## 2. Source files

| File | What | Language |
|---|---|---|
| [source/margin-zones.md](source/margin-zones.md) | Indicator: zone geometry, E50, rollover points, True/False crossings, chart drawing | English |
| [source/e50-near-tp-exit2c.md](source/e50-near-tp-exit2c.md) | Strategy rev 1 (2026-09-05), ID `E50_NEAR_TP_ORIGINAL_SL_EXIT_2C`: entry, TP/SL, two-close exit, causality, records, runs A–C | Russian; [English](source/eng/e50-near-tp-exit2c.md) |
| [source/e50-near-tp-exit2c-chain.md](source/e50-near-tp-exit2c-chain.md) | Strategy rev 2, ID `E50_NEAR_TP_ORIGINAL_SL_EXIT_2C_CHAIN`: rev 1 plus the chain after TP (§14), run D | Russian; [English](source/eng/e50-near-tp-exit2c-chain.md) |

- **2.1** Rev 2 contains all of rev 1; rev 1 is kept as run C's description.
- **2.2** Where `margin-zones.md` and the strategy files differ, the strategy files win: the strategy anchors zones on the provisional ZigZag candidate, not on a confirmed extremum.

## 3. Variants

The source compares four runs (rev 2 §12). **[P]** They become configs of this one type:

| Run | TP | Early exit | Chain |
|---|---|---|---|
| A | `MZ100` | no | no |
| B | `MZ0` | no | no |
| C | `MZ0` | two closes | no |
| D | `MZ0` | two closes | yes, with limit entry |

## 4. Inputs

What the source calls "existing" components does not exist in this repo yet. Each one is decided as below.

- **4.1** ZigZag: defined by the spike B1.37 during implementation, then built as a common indicator (BTS-1.44).
- **4.2** Instruments: chosen per config; each symbol maps to its CME futures contract and its own NP. Open points: §5.
- **4.3** CME maintenance margin history (MM, PP): needs a procedure to fetch it from CME and import it as an effective-dated reference dataset (B1.7.1, B1.9). The source names CME's historical margins page as the starting point.
- **4.4** Daily rollover time in history: MT5 gives only the current session schedule, so a source for past rollover times and holidays is still to be found (B1.7.1). Until then, no point in history may be guessed (source `margin-zones.md` §5.2).
- **4.5** Execution: position size, spread, commission and slippage are set in the config or taken from MT5 (B1.21).
- **4.6** The earlier "HTML backtest" the source cites (stop formula, −127.4 and +192.2 pips) is not available: no code or data. Built from scratch; those figures are not a reference.

## 5. Open questions

- **5.1** [NEEDS CLARIFICATION] Which futures contract counts at a given time (front month, or the next one near expiry), and from what moment a CME margin change applies (CME's effective date, at which time and zone).
- **5.2** [NEEDS CLARIFICATION] How FMZ/IMZ convert to a price distance for symbols quoted inversely to their futures (USDJPY vs 6J, USDCHF vs 6S, USDCAD vs 6C) and for metals, where NP=2 does not fit.

Answer these when the spec is written or planned.

## 6. Spec

- **6.1** Two specs for B1.32, so each fits one plan (`docs/README.md` 8.2): first runs A–C (zones, entry, TP/SL, two-close exit), then the chain, run D (rev 2 §14).
- **6.2** Neither is started. Next: the `spec-creator` interview for the first one.

## 7. Decisions taken

What `B1-mz-e50-core` decided (founder, 2026-12-10). Where an item here differs from an earlier section or from the source, this one wins; the spec's decisions hold the reasons.

- **7.1** Daily close (changes 1.3, 4.4): the close of the last M1 bar before 17:00 America/New_York, the broker's real rollover, set per broker profile as `daily_close`. It is not the D1 close or 00:00 Kyiv: in the US/EU DST gap weeks those fall an hour after the rollover. The trading calendar only says which days are open (`B1-mz-e50-core` D-2, AC-8–AC-10).
- **7.2** A daily close is invalid when the day is not open in the trading calendar, or when its last M1 bar opens more than 120 min before the rollover. An invalid close forms no crossing and breaks the pair (AC-9).
- **7.3** ZigZag (settles 4.1 and B1.37): MT5's own `Examples\ZigZag` on H4, with Depth 12, Deviation 5 points and Backstep 3 as parameters, computed on the bars closed so far. Its newest point is the provisional candidate. The founder checks it against the terminal's chart before the spec is done (D-1).
- **7.4** Margin changes (replaces source rev 1 §4.4 in part): a zone keeps the margin valid when its candidate appeared; a margin change alone makes no new zone version. Why: from 2026-01-13 the GC margin changes every business day, and the source rule would leave XAUUSD with no entries (D-3).
- **7.5** Contract and timing (answers 5.1): the margin is CME's front month, the row its file marks `-01`, and it applies from 17:00 America/Chicago on its business date. No futures contract calendar is needed (D-4).
- **7.6** Zone distance (answers 5.2 for EURUSD, GBPUSD and XAUUSD): `dFMZ = MM / contract unit` (6E 125,000, 6B 62,500, GC 100 oz), with no NP. It equals the source formula with NP = 2 for EURUSD, is twice the literal NP = 2 value for GBPUSD, and is MM / 100 USD for XAUUSD. Other symbols, inversely quoted pairs and other metals are refused (D-5, AC-31).
- **7.7** CME margins (settles 4.3): the founder downloads the PDFs by hand; `bt data convert cme-margins` turns them into a CSV of front-month rows that `bt data import cme_margins -` imports (D-6).
- **7.8** Variants (confirms 3): runs A–C are parameters of one type (`take_profit` `mz0` or `mz100`, `early_exit`), with configs `<symbol>_<a|b|c>.json` for EURUSD, GBPUSD and XAUUSD. Run D stays with `B1-mz-e50-chain` (D-8).
- **7.9** Execution (settles 4.5): a fixed volume of 1.0 lot. An entry beyond MZ0 is skipped in every variant. The stop `2E − MZ100` is set one M1 step after the fill, so the fill's own M1 bar has a take profit but no stop (D-7).
- **7.10** Records: diagnostics are signals and chart elements; source §11's per-trade columns and §12's breakdowns are left for later (D-9).
- **7.11** Specs (updates 6.2): `B1-mz-e50-core` (runs A–C) is drafted; `B1-mz-e50-chain` (run D) is not started.
